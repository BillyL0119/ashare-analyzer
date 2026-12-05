import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useNavigate } from 'react-router-dom'
import useAuthStore from '../../store/authStore'
import useAlertsStore from '../../store/alertsStore'
import { openSignIn } from '../../lib/meApi'
import { enablePush, permission, pushSupport } from '../../lib/push'
import { markPushOwner } from '../../hooks/useAccountSync'
import Icon from '../Icon'
import { Icon as PhoneIcon } from '../../mobile/icons'
import useQuoteApi from '../quotepage/useQuoteApi'
import { alertLabel, alertState, alertStrings, money, moneyApart } from './alertText'
import './alerts.css'

const MOVES = [3, 5, 7, 10]
const MA_PICKS = ['ma50', 'ma200', 'cross']

// The "Alert" button next to a stock's name, and the panel it opens: a price target, a daily move, for US stocks a
// moving-average alert, and the alerts already set on this stock. variant="phone" is the round icon button of the
// phone UI with a bottom sheet.
export default function AlertButton({ market, code, name, price, lang, variant = 'desktop' }) {
  const L = alertStrings(lang)
  const [open, setOpen] = useState(false)
  const all = useAlertsStore((s) => s.alerts)
  const mine = useMemo(() => all.filter((a) => a.market === market && a.code === code), [all, market, code])
  const active = mine.filter((a) => a.active).length
  const wrap = useRef(null)

  useEffect(() => {
    if (!open || variant === 'phone') return undefined
    const away = (e) => { if (wrap.current && !wrap.current.contains(e.target)) setOpen(false) }
    const esc = (e) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', esc) }
  }, [open, variant])

  if (!code) return null
  const label = active ? `${L.button} · ${active}` : L.button

  if (variant === 'phone') {
    return (
      <>
        <button type="button" className={`m-iconbtn al-phone-btn${active ? ' is-on' : ''}`} onClick={() => setOpen(true)}
          aria-label={L.setFor(code)} aria-haspopup="dialog">{active ? PhoneIcon.bellOn : PhoneIcon.bell}</button>
        {/* At the root of the page: the phone header it sits in would otherwise hold the fixed sheet inside itself */}
        {open && createPortal(
          <div className="m-sheet-back" onClick={(e) => { if (e.target === e.currentTarget) setOpen(false) }}>
            <div className="m-sheet al-sheet" role="dialog" aria-label={L.setFor(name || code)}>
              <div className="al-sheet-head">
                <h2>{L.setFor(name || code)}</h2>
                <button type="button" className="al-x" onClick={() => setOpen(false)} aria-label={L.close}>×</button>
              </div>
              <AlertPanel market={market} code={code} name={name} price={price} lang={lang} mine={mine} onDone={() => setOpen(false)} />
            </div>
          </div>,
          document.querySelector('.m-app') || document.body,
        )}
      </>
    )
  }

  return (
    <div className="al-wrap" ref={wrap}>
      <button type="button" className={`al-btn${active ? ' is-on' : ''}`} onClick={() => setOpen((v) => !v)}
        aria-expanded={open} aria-haspopup="dialog" title={L.setFor(code)}>
        <Icon name="bell" size={15} strokeWidth={1.8} />{label}
      </button>
      {open && (
        <div className="al-pop" role="dialog" aria-label={L.setFor(name || code)}>
          <AlertPanel market={market} code={code} name={name} price={price} lang={lang} mine={mine} onDone={() => setOpen(false)} />
        </div>
      )}
    </div>
  )
}

function AlertPanel({ market, code, name, price, lang, mine, onDone }) {
  const L = alertStrings(lang)
  const nav = useNavigate()
  const user = useAuthStore((s) => s.user)
  const { create, remove, pushKey, devices, load } = useAlertsStore()
  const id = useId()
  const [target, setTarget] = useState('')
  const [move, setMove] = useState(5)
  const [maPick, setMaPick] = useState('ma50')
  // Where the stock stands against its averages (US stocks, signed in): said under the moving-average row
  const stand = useQuoteApi(market === 'us' && user ? `/api/us/quote/${encodeURIComponent(code)}/ma` : null, { ttl: 10 * 60_000 })
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  const [ok, setOk] = useState('')
  const [pushState, setPushState] = useState(() => permission())

  if (!user) {
    return (
      <div className="al-panel">
        <p className="al-text">{L.signIn}</p>
        <button type="button" className="al-primary" onClick={() => { onDone(); openSignIn() }}>{L.signInBtn}</button>
      </div>
    )
  }

  const value = Number(target)
  const valid = target !== '' && Number.isFinite(value) && value > 0
  const preview = valid && price ? (value > price ? L.willRise(money(market, value)) : value < price ? L.willFall(money(market, value)) : '') : ''

  // row: 'price' | 'move' | 'ma' (the moving-average row sends kind "ma" with 50 or 200, or kind "cross")
  const save = async (row) => {
    setBusy(row); setError(''); setOk('')
    const what = row === 'price' ? { kind: 'price', value } : row === 'move' ? { kind: 'move', value: move }
      : maPick === 'cross' ? { kind: 'cross' } : { kind: 'ma', value: maPick === 'ma200' ? 200 : 50 }
    try {
      await create({ market, code, name, ref: price, ...what })
      setOk(row)
    } catch (e) {
      setError(L.errors[e.detail] || L.errors.failed)
    }
    setBusy('')
  }
  // No price history at all for this ticker (the server answers 404): nothing could ever be judged
  const maNoData = /\b404\b/.test(stand.error?.message || '')
  const turnOnPush = async () => {
    try {
      const r = await enablePush(pushKey)
      setPushState(r === 'granted' ? 'granted' : r)
      if (r === 'granted') { markPushOwner(user.id); load() }
    } catch { setPushState('failed') }
  }
  const askPush = pushSupport() === 'yes' && pushKey && (pushState !== 'granted' || devices === 0) && pushState !== 'denied'

  return (
    <div className="al-panel">
      <form className="al-row" onSubmit={(e) => { e.preventDefault(); if (valid) save('price') }}>
        <label htmlFor={`${id}-price`}>{L.price}</label>
        <div className="al-inline">
          <input id={`${id}-price`} type="number" inputMode="decimal" step="any" min="0" value={target}
            placeholder={price ? String(roundNice(price)) : ''}
            onChange={(e) => { setTarget(e.target.value); setOk(''); setError('') }} />
          <button type="submit" className="al-primary" disabled={!valid || busy === 'price'}>
            {busy === 'price' ? L.saving : ok === 'price' ? L.saved : L.save}
          </button>
        </div>
        <small>{price ? L.priceNow(money(market, price)) : ''}{preview ? ` · ${preview}` : ''}</small>
      </form>
      <form className="al-row" onSubmit={(e) => { e.preventDefault(); save('move') }}>
        <label htmlFor={`${id}-move`}>{L.move}</label>
        <div className="al-inline">
          <select id={`${id}-move`} value={move} onChange={(e) => { setMove(Number(e.target.value)); setOk(''); setError('') }}>
            {MOVES.map((m) => <option key={m} value={m}>±{m}%</option>)}
          </select>
          <button type="submit" className="al-primary" disabled={busy === 'move'}>
            {busy === 'move' ? L.saving : ok === 'move' ? L.saved : L.save}
          </button>
        </div>
      </form>
      {market === 'us' && (
        <form className="al-row" onSubmit={(e) => { e.preventDefault(); if (!maNoData) save('ma') }}>
          <label htmlFor={`${id}-ma`}>{L.ma}</label>
          <div className="al-inline">
            <select id={`${id}-ma`} value={maPick} onChange={(e) => { setMaPick(e.target.value); setOk(''); setError('') }}>
              {MA_PICKS.map((k) => <option key={k} value={k}>{L.maOptions[k]}</option>)}
            </select>
            <button type="submit" className="al-primary" disabled={busy === 'ma' || maNoData}>
              {busy === 'ma' ? L.saving : ok === 'ma' ? L.saved : L.save}
            </button>
          </div>
          {maNoData ? <small>{L.maNoData}</small> : (
            <>
              <small>{maPick === 'cross' ? L.crossWhat : L.maWhat(maPick === 'ma200' ? 200 : 50)}</small>
              <small className="al-stand" aria-live="polite">{standText(stand.data, maPick, lang, L)}</small>
            </>
          )}
        </form>
      )}
      {error && <p className="al-error" role="alert">{error}</p>}

      <div className="al-mine">
        <h3>{L.mine}</h3>
        {mine.length === 0 ? <p className="al-muted">{L.none}</p> : (
          <ul>
            {mine.map((a) => (
              <li key={a.id} className={a.active ? '' : 'is-fired'}>
                <span>{alertLabel(a, lang)}</span>
                <span className="al-muted">{alertState(a, lang)}</span>
                <button type="button" className="al-del" onClick={() => remove(a.id)} aria-label={L.removeOne(alertLabel(a, lang))}>
                  <Icon name="trash" size={15} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {askPush && (
        <div className="al-push">
          <span>{L.pushAsk}</span>
          <button type="button" className="al-secondary" onClick={turnOnPush}>{L.pushOn}</button>
        </div>
      )}
      {pushState === 'failed' && <p className="al-error" role="alert">{L.pushFailed}</p>}
      <a className="al-manage" href="/alerts" onClick={(e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); onDone(); nav('/alerts') }}>{L.manage}</a>
    </div>
  )
}

const day = (iso, lang, opts) => new Date(`${iso}T12:00:00Z`).toLocaleDateString(lang === 'zh' ? 'zh-CN' : 'en-US', { timeZone: 'UTC', ...opts })

// Where the stock stood at its last close against the line (or lines) the chosen alert watches, from
// /api/us/quote/{symbol}/ma. Empty while it loads or when it could not be loaded: the alert can be set all the same.
function standText(d, pick, lang, L) {
  if (!d) return ''
  const gap = lang === 'zh' ? '' : ' '                       // Chinese sentences follow each other without a space
  if (pick === 'cross') {
    if (d.ma200 == null) return L.maNoLine(200)
    const [a50, a200] = moneyApart('us', d.ma50, d.ma200)
    const last = d.last?.cross
    return L.crossStand({ a50, a200, trend: d.trend }) + gap + (last
      ? L.crossLast({ day: day(last.day, lang, { year: 'numeric', month: 'short', day: 'numeric' }), golden: last.dir === 'golden' })
      : L.crossNever)
  }
  const n = pick === 'ma200' ? 200 : 50
  const avg = d[`ma${n}`]
  if (avg == null) return L.maNoLine(n)
  const [close, line] = moneyApart('us', d.close, avg)
  const count = d.crossed_1y?.[n]
  return L.maStand({ day: day(d.day, lang, { month: 'short', day: 'numeric' }), close, n, line, side: d[`side${n}`] })
    + (count == null ? '' : gap + L.maCount(count))
}

// 231.47 -> 231.5, 1688.3 -> 1688, 0.4123 -> 0.412: a starting value that is easy to edit
function roundNice(p) {
  if (p >= 1000) return Math.round(p)
  if (p >= 10) return Math.round(p * 10) / 10
  if (p >= 1) return Math.round(p * 100) / 100
  return Math.round(p * 1000) / 1000
}
