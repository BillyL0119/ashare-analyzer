import { useEffect, useRef, useState } from 'react'
import CompanyLogo from '../CompanyLogo'
import { useQuoteLive } from './useQuoteApi'
import { extendedSessionNow } from './session'
import { isNum, fmtPrice, fmtSigned, fmtSignedPct, fmtShortDate, changeColor } from './format'
import summaryStrings, { fill } from './summaryStrings'
import useWatchlistStore from '../../store/watchlistStore'
import AlertButton from '../alerts/AlertButton'
import { T } from '../../i18n/translations'
import './quotepage.css'
import './summary.css'

// The quote header every quote tab opens with, as Yahoo shows it above all its tabs: name, ticker, exchange,
// price and change, when the price is from, and the pre-market, after-hours or overnight price.


function statusLine(d, lang, S) {
  const time = d.trade_time
  if (d.market_status === 'open' && time) return fill(S.statusOpen, { time })
  if (d.trade_date && time) return fill(S.statusClosed, { date: fmtShortDate(d.trade_date, lang), time })
  if (d.trade_date) return fill(S.statusDateOnly, { date: fmtShortDate(d.trade_date, lang) })
  return d.as_of_text || ''
}

/** A slim bar under the site header with the ticker, price and change. It appears once the big price has
 * scrolled out of view, so the number stays on screen while reading the rest of the page (as on Yahoo and
 * TradingView). Same data as the header, so it is hidden from screen readers. */
function MiniBar({ d, lang, targetRef }) {
  const [state, setState] = useState({ show: false, top: 0 })
  useEffect(() => {
    const check = () => {
      const chrome = document.querySelector('[data-bfs-chrome]')
      const top = chrome ? Math.round(chrome.getBoundingClientRect().bottom) : 0
      const r = targetRef.current?.getBoundingClientRect()
      const show = Boolean(r && r.bottom < top)
      setState((s) => (s.show === show && s.top === top ? s : { show, top }))
    }
    check()
    window.addEventListener('scroll', check, { passive: true })
    window.addEventListener('resize', check)
    return () => { window.removeEventListener('scroll', check); window.removeEventListener('resize', check) }
  }, [targetRef])
  if (!state.show) return null
  const digits = isNum(d.price) && Math.abs(d.price) < 1 ? 4 : 2
  const color = changeColor(d.change_pct)
  return (
    <div className="qs-mini" style={{ top: state.top }} aria-hidden="true">
      <span className="sym">{d.symbol}</span>
      <span className="nm">{d.name}</span>
      <span className="px">{isNum(d.price) ? fmtPrice(d.price, lang, digits) : '—'}</span>
      {isNum(d.change_pct) && (
        <span className="ch" style={{ color }}>
          {isNum(d.change) ? `${fmtSigned(d.change, digits)} ` : ''}({fmtSignedPct(d.change_pct)})
        </span>
      )}
    </div>
  )
}

// Add / remove this stock from the watchlist (the star list in the site header), as the K-line cards do
function WatchButton({ symbol, name, lang }) {
  const t = T[lang] || T.en
  const on = useWatchlistStore((s) => s.list.some((x) => x.code === symbol))
  const add = useWatchlistStore((s) => s.add)
  const remove = useWatchlistStore((s) => s.remove)
  if (!symbol) return null
  const label = on ? t.watchRemove : t.watchAdd
  return (
    <button type="button" className={`qs-watch${on ? ' is-on' : ''}`} aria-pressed={on} title={label}
      onClick={() => (on ? remove(symbol) : add({ code: symbol, name: name || symbol, market: 'us' }))}>
      <span aria-hidden="true">{on ? '★' : '☆'}</span>{label}
    </button>
  )
}

export function QuoteHeaderView({ d, lang }) {
  const S = summaryStrings(lang)
  const priceRef = useRef(null)
  const digits = isNum(d.price) && Math.abs(d.price) < 1 ? 4 : 2
  const color = changeColor(d.change_pct)
  const ext = d.extended
  const extTime = ext?.as_of_text?.match(/\d{1,2}:\d{2} [AP]M/)?.[0]
  return (
    <header className="qs-head">
      <div className="qs-title-row">
        <CompanyLogo symbol={d.symbol} size={36} className="qs-logo" wide placeholder={false} />
        <h1 className="qs-name">{d.name || d.symbol}<span className="sym">{d.symbol}</span></h1>
        <div className="qs-head-actions">
          <AlertButton market="us" code={d.symbol} name={d.name} price={d.price} lang={lang} />
          <WatchButton symbol={d.symbol} name={d.name} lang={lang} />
        </div>
      </div>
      <div className="qs-exch">{fill(S.exchangeLine, { exchange: d.exchange || '', currency: d.currency || 'USD' })}</div>
      <div className="qs-price-row" ref={priceRef}>
        <span className="qs-price">{isNum(d.price) ? fmtPrice(d.price, lang, digits) : '—'}</span>
        {isNum(d.change_pct) && (
          <span className="qs-chg" style={{ color }}>
            {isNum(d.change) ? `${fmtSigned(d.change, digits)} ` : ''}({fmtSignedPct(d.change_pct)})
          </span>
        )}
      </div>
      <MiniBar d={d} lang={lang} targetRef={priceRef} />
      <div className="qs-status">{statusLine(d, lang, S)}</div>
      {ext && isNum(ext.price) && (
        <div className="qs-ext">
          {ext.session === 'pre' ? S.extPre : ext.session === 'overnight' ? S.extNight : S.extPost}
          <b>${fmtPrice(ext.price, lang, digits)}</b>
          {isNum(ext.change_pct) && <span style={{ color: changeColor(ext.change_pct) }}>{fmtSignedPct(ext.change_pct)}</span>}
          {extTime && <span className="t">{extTime} ET</span>}
        </div>
      )}
    </header>
  )
}

/** The header for tabs other than Summary: fetches the same live quote (shared cache, so no extra request
 * when Summary was open). A placeholder of the same height holds its place while it loads, so the tab below
 * does not jump; if the quote fails the header is left out rather than blocking the tab. */
export default function QuoteHeader({ code, lang }) {
  const live = useQuoteLive(code, { ttl: 10_000, poll: extendedSessionNow() ? 15_000 : 120_000 })
  if (live.loading) return <div className="qp-skel" style={{ height: 112 }} aria-hidden="true" />
  if (!live.data) return null
  return <QuoteHeaderView d={live.data} lang={lang} />
}
