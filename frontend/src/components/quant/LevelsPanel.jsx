import { useState } from 'react'
import { DASH, fmtPrice, fmtSigned, isNum } from '../quotepage/format'

// Under the desk's chart: the support and resistance the program worked out for the series on show, how such
// levels did on this series' own history and (US stocks, daily candles) on many stocks, beside control lines
// tested the same way. Every figure comes from /api/admin/quant/levels; the AI only puts them into words.

const count = (n) => (isNum(n) ? n.toLocaleString('en-US') : DASH)
const share = (x) => (isNum(x) ? `${x.toFixed(1)}%` : DASH)
const signed = (x) => fmtSigned(x, 1)

function TestTable({ T, record }) {
  const b = record.both
  const line = (label, r, total) => (
    <tr key={label} className={total ? 'dk-total' : undefined}>
      <td>{label}</td><td>{count(r.tests)}</td><td>{count(r.turned)}</td><td>{count(r.went_on)}</td><td>{count(r.undecided)}</td><td>{share(r.share)}</td>
    </tr>
  )
  return (
    <div className="fl-table-wrap">
      <table className="fl-table dk-table lv-table">
        <thead><tr>{T.histCols.map((c, i) => <th key={c || i} scope="col">{c}</th>)}</tr></thead>
        <tbody>
          {['support', 'control_support', 'resistance', 'control_resistance'].map((k) => line(T.rows[k], record[k]))}
          {line(T.rows.level, b.level, true)}
          {line(T.rows.control, b.control, true)}
        </tbody>
      </table>
    </div>
  )
}

// The AI's explanation, asked for by the reader. Kept apart so it starts over when the bars or the language change.
function Explain({ T, lang, token, inst, interval, stamp, onStale }) {
  const [st, setSt] = useState({ status: 'idle', text: null })
  const ask = async () => {
    setSt({ status: 'busy', text: null })
    try {
      const q = `inst=${encodeURIComponent(inst)}&interval=${interval}&lang=${lang === 'zh' ? 'zh' : 'en'}`
      const r = await fetch(`/api/admin/quant/levels/explain?${q}`, { method: 'POST', headers: { Authorization: `Bearer ${token}` }, cache: 'no-store' })
      if (!r.ok) throw new Error(`HTTP ${r.status}`)
      const j = await r.json()
      // told on newer bars than the tables above: read the bars again instead of showing words that do not match
      if (j.stamp !== stamp) { onStale(); setSt({ status: 'idle', text: null }); return }
      setSt({ status: j.text ? 'ok' : 'none', text: j.text || null })
    } catch {
      setSt({ status: 'failed', text: null })
    }
  }
  return (
    <div className="lv-ai">
      <h4 className="lv-h">{T.aiTitle}</h4>
      {st.status === 'ok' && <p className="lv-ai-text">{st.text}</p>}
      {st.status === 'busy' && <p className="lv-lead" role="status" aria-live="polite">{T.aiBusy}</p>}
      {st.status === 'none' && <p className="lv-lead" role="status">{T.aiNone}</p>}
      {st.status === 'failed' && <p className="dc-bad" role="alert">{T.aiFail}</p>}
      {st.status !== 'ok' && st.status !== 'busy' && <button type="button" className="dc-btn lv-ask" onClick={ask}>{T.aiBtn}</button>}
      <p className="qp-note">{T.aiNote}</p>
    </div>
  )
}

export default function LevelsPanel({ T, lang, token, inst, interval, code, status, view, onRetry, onStale }) {
  if (status !== 'ok' || !view) {
    return (
      <section className="qp-card lv" aria-label={T.title}>
        <div className="qp-head"><h3 className="qp-h">{T.title}</h3></div>
        {status === 'failed'
          ? <div className="dc-msg is-inline" role="alert"><p>{T.failed}</p><button type="button" className="dc-btn" onClick={onRetry}>{T.retry}</button></div>
          : <div className="qp-skel" style={{ height: 160 }} role="status" aria-label={T.loading} />}
      </section>
    )
  }
  const m = view.method
  const price = (v) => fmtPrice(v, lang, view.decimals)
  const res = view.levels.filter((v) => v.side === 'resistance')
  const sup = view.levels.filter((v) => v.side === 'support')
  const near = [res[res.length - 1], sup[0]]
  const h = view.history
  const p = view.pooled
  const levelRow = (v) => (
    <tr key={`${v.side}${v.price}`}>
      <td>{T.side[v.side]}</td>
      <td className={near.includes(v) ? 'strong' : undefined}>{price(v.price)}</td>
      <td>{price(v.lo) === price(v.hi) ? price(v.lo) : `${price(v.lo)} – ${price(v.hi)}`}</td>
      <td>{T.turns(v)}</td>
      <td>{v.last}</td>
      <td>{T.dist(`${signed(v.dist_pct)}%`, Math.abs(v.dist_atr).toFixed(1))}{v.inside && <span className="lv-in">{T.inside}</span>}</td>
    </tr>
  )
  const noneRow = (side) => <tr key={side}><td>{T.side[side]}</td><td colSpan={5} className="lv-none">{T.none[side]}</td></tr>
  const hidden = ['resistance', 'support'].map((side) => [side, view.found[side] - (side === 'resistance' ? res : sup).length]).filter(([, n]) => n > 0)
  const years = p ? p.years.filter((y) => isNum(y.level) || isNum(y.control)) : []

  return (
    <section className="qp-card lv" aria-label={T.title}>
      <div className="qp-head"><div>
        <h3 className="qp-h">{T.title}</h3>
        <p className="qd-sub">{T.sub(m)}</p>
      </div></div>

      <p className="lv-lead">{T.asOf(view.as_of, price(view.close), view.atr ? price(view.atr) : null, m, view.forming)}</p>
      {!view.atr ? <p className="lv-lead">{T.noAtr}</p> : (
        <>
          <div className="fl-table-wrap">
            <table className="fl-table dk-table lv-table">
              <thead><tr>{T.cols.map((c, i) => <th key={c || i} scope="col">{c}</th>)}</tr></thead>
              <tbody>
                {res.length ? res.map(levelRow) : noneRow('resistance')}
                <tr className="lv-now"><td>{T.closeRow}</td><td>{price(view.close)}</td><td colSpan={4} /></tr>
                {sup.length ? sup.map(levelRow) : noneRow('support')}
              </tbody>
            </table>
          </div>
          {hidden.map(([side, n]) => <p key={side} className="qp-note">{T.more(n, side)}</p>)}
          {isNum(view.control)
            ? <p className="qp-note">{T.control(price(view.control))}</p>
            : res.length > 0 && sup.length > 0 && <p className="qp-note">{T.controlNear(m)}</p>}
        </>
      )}

      <h4 className="lv-h">{T.histTitle(code)}</h4>
      {!h ? <p className="lv-lead">{T.tooShort(m)}</p> : (
        <>
          <p className="lv-lead">{T.histLead(h, m)}</p>
          <TestTable T={T} record={h} />
          <p className="qp-note">{T.shareNote}</p>
          <p className="lv-verdict">
            {isNum(h.both.gap) && T.gap(signed(h.both.gap), isNum(h.both.z) ? signed(h.both.z) : null)}
            {h.both.verdict === 'few' ? T.verdict.few(m) : T.verdict[h.both.verdict]}
          </p>
          {isNum(h.both.z) && <p className="qp-note">{T.zNote(m)}</p>}
        </>
      )}

      {view.kind === 'us' && view.interval === '1d' && (
        <>
          <h4 className="lv-h">{p ? T.poolTitle(p) : T.poolTitleNone}</h4>
          {!p && <p className="lv-lead">{T.poolMissing}</p>}
          {p && (
            <>
              <p className="lv-lead">{T.poolLead(p)}{p.sample && T.poolSample(p.sample)}</p>
              <TestTable T={T} record={p} />
              <p className="lv-verdict">
                {isNum(p.both.gap) && T.poolGap(signed(p.both.gap))}
                {isNum(p.quarters.t) && T.poolQuarters(p.quarters, signed(p.quarters.mean_gap), signed(p.quarters.t), p.bars)}
                {T.poolVerdict[p.verdict]}
                {p.verdict === 'more' && isNum(p.quarters.mean_gap) && T.poolSize(Math.abs(p.quarters.mean_gap).toFixed(1))}
              </p>
              {p.by_stock.n > 0 && <p className="lv-lead">{T.poolStocks(p.by_stock, signed(p.by_stock.median_gap))}</p>}
              {years.length > 0 && (
                <>
                  <h5 className="lv-h5">{T.yearTitle}</h5>
                  <div className="fl-table-wrap">
                    <table className="fl-table dk-table dk-narrow">
                      <thead><tr>{T.yearCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                      <tbody>
                        {years.map((y) => (
                          <tr key={y.year}>
                            <td>{y.year}</td><td>{share(y.level)}</td><td>{share(y.control)}</td>
                            <td>{isNum(y.level) && isNum(y.control) ? signed(Math.round((y.level - y.control) * 10) / 10) : DASH}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
              <p className="qp-note">{T.poolLimits}</p>
            </>
          )}
        </>
      )}
      <p className="qp-note">{T.notProfit}</p>

      <Explain key={`${view.stamp}|${lang}`} T={T} lang={lang} token={token} inst={inst} interval={interval} stamp={view.stamp} onStale={onStale} />

      <details className="lv-method">
        <summary>{T.methodTitle}</summary>
        <ul>
          {T.method(m).map((t) => <li key={t}>{t}</li>)}
          {p?.bars && <li>{T.methodPool(p.bars)}</li>}
        </ul>
        <p>{T.methodFixed}</p>
      </details>
    </section>
  )
}
