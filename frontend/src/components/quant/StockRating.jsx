import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import useCompareStore from '../../store/compareStore'
import { FLAG_NOTE, SECTOR_ZH, T, flagTags, reasons, risks } from './simpleText'
import { splitSummary } from './splitText'
import { RT, WEAK, findStocks, levelOf } from './ratingText'
import { TIMING, timingVerdict } from './timingText'

// "单只股票评级": type a ticker or name, get the desk rule's level (A-D) for it, marked as a long-term rating, with
// how stocks of that level did at 1 / 3 / 6 / 12 months. Shown at the top of the desk in both modes and on the phone.

const pct = (v) => (v == null ? '—' : `${v.toFixed(0)}%`)
const ex = (v) => (v == null ? '—' : Math.abs(v) < 0.05 ? '0.0%' : `${v > 0 ? '+' : '−'}${Math.abs(v).toFixed(1)}%`)
const tone = (v) => (v == null || Math.abs(v) < 0.05 ? '' : v > 0 ? 'up' : 'down')

export default function StockRating({ d, lang }) {
  const zh = lang === 'zh'
  const R = RT[zh ? 'zh' : 'en']
  const L = T[zh ? 'zh' : 'en']
  const navigate = useNavigate()
  const [q, setQ] = useState('')
  const [asked, setAsked] = useState('')
  const [row, setRow] = useState(null)
  const [choices, setChoices] = useState([])
  const size = d.universe?.size || d.ranking.length
  const keepN = d.ranking.filter((r) => r.keep).length
  const study = d.rating
  const hold = study?.holding

  const submit = (e) => {
    e.preventDefault()
    const found = findStocks(d.ranking, q, d.unrated || [])
    setAsked(q.trim())
    setRow(found.length === 1 ? found[0] : null)
    setChoices(found.length > 1 ? found : [])
  }
  const open = (r, view) => {
    useCompareStore.getState().switchMarketAndAddSymbol('us', { code: r.ticker, name: r.name || r.ticker })
    if (view) useCompareStore.getState().setViewMode(view)
    navigate(`/stock/us/${encodeURIComponent(r.ticker)}`)
  }

  const level = row && !row.unrated ? levelOf(row, size) : null
  const lv = level ? R.level[level] : null
  const weak = row ? Object.entries(row.factors || {}).filter(([, v]) => v != null && v <= 15)
    .sort((a, b) => a[1] - b[1]).slice(0, 3).map(([f]) => WEAK[zh ? 'zh' : 'en'][f]).filter(Boolean) : []
  const res = study?.results || {}
  const TM = TIMING[zh ? 'zh' : 'en']
  const verdict = timingVerdict(d.timing)
  const oneMonth = res['1'] || {}
  // The basket's own record (signals.validation): one stock is a coin flip, the rule is judged on the 50 together.
  // The data file is built on another machine and can be older than this code, so every figure is checked.
  const basket = (() => {
    const v = d.validation
    const dm = v?.dev?.['model (step E)']?.cagr, di = v?.dev?.index?.cagr
    const hm = v?.holdout?.['model (step E)']?.cagr, hi = v?.holdout?.index?.cagr
    const [behind, years] = String(v?.holdout?.['model (step E)']?.years_behind_cap_weight || '').split('/').map(Number)
    if (![dm, di, hm, hi, behind, years].every(Number.isFinite)) return null
    const one = (x) => x.toFixed(1)
    return { devModel: one(dm), devIndex: one(di), hoModel: one(hm), hoIndex: one(hi), behind, years }
  })()

  return (
    <section className="qp-card qr-card" aria-labelledby="qr-title">
      <div className="qp-head"><div>
        <h3 className="qp-h" id="qr-title">{R.title}</h3>
        <p className="qd-sub">{R.sub}</p>
      </div></div>
      <form className="qr-form" onSubmit={submit} role="search">
        <label htmlFor="qr-q" className="sr-only">{R.title}</label>
        <input id="qr-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={R.placeholder}
          autoComplete="off" spellCheck="false" />
        <button type="submit" className="qd-btn" disabled={!q.trim()}>{R.go}</button>
      </form>

      {choices.length > 0 && (
        <div className="qr-choices">
          <p className="qd-sub">{R.pick}</p>
          <div className="qr-choice-row">
            {choices.map((c) => (
              <button key={c.ticker} type="button" className="qd-btn qd-btn-quiet" onClick={() => { setRow(c); setChoices([]) }}>
                {c.ticker} · {zh && c.name_zh ? c.name_zh : c.name}
              </button>
            ))}
          </div>
        </div>
      )}

      {asked && !row && choices.length === 0 && <p className="qr-none">{R.none(asked)}</p>}

      {row?.unrated && (
        <div className="qr-result" aria-live="polite">
          <div className="qr-top">
            <div>
              <p className="qr-name"><b>{zh && row.name_zh ? row.name_zh : row.name}</b> <span>{row.ticker} · {zh ? SECTOR_ZH[row.sector] || row.sector : row.sector}</span></p>
              {row.mcap_bn != null && <p className="qd-sub">{R.mcap(row.mcap_bn)}</p>}
            </div>
            <span className="qr-level is-C">{R.unratedLabel}</span>
          </div>
          <p className="qr-line">{row.factors_known === 0 && row.first_price_date && Date.parse(d.as_of) - Date.parse(row.first_price_date) < 400 * 86400000
            ? R.newListing(row.first_price_date, row.factors_needed) : R.partial(row.factors_known, row.factors_needed)}</p>
          <div className="qd-tags qr-tags"><button type="button" className="qr-open" onClick={() => open(row)}>{R.open} →</button></div>
          <p className="qd-foot">{R.foot}</p>
        </div>
      )}

      {row && !row.unrated && (
        <div className="qr-result" aria-live="polite">
          <div className="qr-top">
            <div>
              <p className="qr-name"><b>{zh && row.name_zh ? row.name_zh : row.name}</b> <span>{row.ticker} · {zh ? SECTOR_ZH[row.sector] || row.sector : row.sector}</span></p>
              <p className="qd-sub">{R.score(row.score)}</p>
            </div>
            <span className={`qr-level is-${level}`}>{lv.label}</span>
          </div>
          <p className="qr-line">{lv.line(row.rank, size, keepN)}</p>

          <div className="qd-tags qr-tags">
            {reasons(row, zh ? 'zh' : 'en').map((w) => <span key={w} className="qd-tag good">{w}</span>)}
            {weak.map((w) => <span key={w} className="qd-tag warn">{w}</span>)}
            {risks(row, L, d.short_interest?.high_pct ?? 10).map((w) => <span key={w} className="qd-tag warn">{w}</span>)}
            {flagTags(row, zh ? 'zh' : 'en').map((w) => <span key={w} className="qd-tag peak">{w}</span>)}
            <button type="button" className="qr-open" onClick={() => open(row)}>{R.open} →</button>
          </div>
          {row.flags?.length > 0 && (
            <p className="qd-foot">{FLAG_NOTE[zh ? 'zh' : 'en'](d.ranking.filter((r) => r.top && r.flags?.length).length, d.ranking.filter((r) => r.top).length)}</p>
          )}

          {row.timing && (
            <div className="qr-timing">
              <h4>{TM.title}</h4>
              <ul>
                {row.risk?.tail_share != null && <li>{TM.risk(row.risk)}</li>}
                <li>{row.timing.ma_gap != null ? TM.ma(row.timing.ma_gap) : TM.maNone}</li>
                <li>{row.timing.pair ? TM.pair(row.timing.pair) : TM.pairNone}</li>
              </ul>
              {verdict && <p>{TM.note(verdict)}</p>}
              <button type="button" className="qr-open" onClick={() => open(row, 'backtest')}>{TM.backtest} →</button>
              {row.timing.pair && (
                <button type="button" className="qr-open" style={{ marginLeft: 16 }} onClick={() => {
                  open(row)
                  useCompareStore.getState().addSymbol({ code: row.timing.pair.ticker, name: row.timing.pair.ticker })
                  useCompareStore.getState().setViewMode('pairs')
                }}>{TM.pairsLab(row.ticker, row.timing.pair.ticker)} →</button>
              )}
            </div>
          )}

          {hold && (
            <div className="qr-horizon">
              <h4>{R.horizonTitle}</h4>
              <ul>
                <li><span className="qr-hz long">{zh ? '长线' : 'Long'}</span>{R.long(hold)}</li>
                <li><span className="qr-hz short">{zh ? '短线' : 'Short'}</span>{R.short(oneMonth.dev?.A?.hit_rate?.toFixed(0) ?? '—', oneMonth.holdout?.A?.hit_rate?.toFixed(0) ?? '—')}</li>
              </ul>
            </div>
          )}

          {study && (
            <>
              <h4 className="qr-h4">{R.evTitle(level)}</h4>
              <p className="qd-sub">{R.evWho(level)}</p>
              <div className="fl-table-wrap">
                <table className="fl-table qr-table">
                  <thead>
                    <tr><th scope="col" rowSpan={2}>{R.evCols[0]}</th><th scope="colgroup" colSpan={2}>{R.evCols[1]}</th><th scope="colgroup" colSpan={2}>{R.evCols[2]}</th></tr>
                    <tr>{[0, 1, 0, 1].map((i, k) => <th key={k} scope="col">{R.evSub[i]}</th>)}</tr>
                  </thead>
                  <tbody>
                    {(study.horizons || []).map((h) => {
                      const a = res[String(h)]?.dev?.[level] || {}
                      const b = res[String(h)]?.holdout?.[level] || {}
                      return (
                        <tr key={h}>
                          <td>{R.hz[h]}</td>
                          <td>{pct(a.hit_rate)}</td><td>{pct(b.hit_rate)}</td>
                          <td className={tone(a.mean_excess)}>{ex(a.mean_excess)}</td>
                          <td className={tone(b.mean_excess)}>{ex(b.mean_excess)}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
              <h4 className="qr-h4">{R.ladderTitle}</h4>
              <div className="fl-table-wrap">
                <table className="fl-table qr-table qr-ladder">
                  <thead><tr>{R.ladderCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                  <tbody>
                    {['A', 'B', 'C', 'D'].map((x) => {
                      const a = res['12']?.dev?.[x]?.mean_excess
                      const b = res['12']?.holdout?.[x]?.mean_excess
                      return (
                        <tr key={x} className={x === level ? 'is-you' : ''}>
                          <td>{R.level[x].label}{x === level ? ` ← ${R.you}` : ''}</td>
                          <td className={tone(a)}>{ex(a)}</td><td className={tone(b)}>{ex(b)}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
              <p className="qd-foot">{R.evNote}</p>
              {basket && <p className="qr-market">{R.basket(basket)}</p>}
            </>
          )}

          {d.trend?.split && <p className="qr-market"><b>{R.market}</b> {splitSummary(d.trend.split, zh)}</p>}
          <p className="qd-foot">{R.foot}</p>
        </div>
      )}
    </section>
  )
}
