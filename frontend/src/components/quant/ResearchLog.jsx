import { RT, complete, tally } from './researchText'

// The research record of the full desk: signals.json → research_log (research/trial_log.py). One row per
// experiment: what was tried, what the development data showed, what was decided. The data file is built on
// another machine and can be older than this code, so every field is checked.

export default function ResearchLog({ log, validation, lang }) {
  const L = RT[lang === 'zh' ? 'zh' : 'en']
  const t = tally(log)
  if (!t || !Array.isArray(log.experiments)) return null
  const rows = log.experiments.filter((e) => e && L.what[e.key])
  const fx = log.factors
  // the audit's range of the trend rule's worst drop over the five possible check days (validation card's numbers)
  const day = validation?.trend_by_check_day?.dev
  const byDay = Array.isArray(day?.max_drawdown) && day.max_drawdown.length === 2 && day.max_drawdown.every(Number.isFinite)
    ? { drop: day.max_drawdown, index: day.index_max_drawdown } : null
  const extra = Array.isArray(log.unassigned) ? log.unassigned.filter((n) => typeof n === 'string') : []
  if (!rows.length && !extra.length) return null
  return (
    <section className="qp-card dk" aria-label={L.title}>
      <div className="qp-head"><div>
        <h3 className="qp-h">{L.title}</h3>
        <p className="qd-sub">{L.sub}</p>
      </div></div>
      <div className="fl-table-wrap dk-gap">
        <table className="fl-table dk-table dk-text">
          <thead><tr>{L.cols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
          <tbody>
            {Number.isFinite(fx?.tested) && Number.isFinite(fx.in_use) && (
              <tr>
                <td>{L.what.factors}</td>
                <td>{L.result.factors(fx)}</td>
                <td><b>{L.verdict.kept}</b><span className="dk-why">{L.why.factors}</span></td>
              </tr>
            )}
            {rows.map((e) => (
              <tr key={e.key}>
                <td>{L.what[e.key]}{Number.isFinite(e.runs) && <span className="dk-why">{L.runs(e)}</span>}</td>
                <td>{complete(e) ? L.result[e.key](e.figures, byDay) : '—'}</td>
                <td><b>{L.verdict[e.verdict] || '—'}</b><span className="dk-why">{L.why[e.key]}</span></td>
              </tr>
            ))}
            {extra.length > 0 && <tr><td>{L.other}</td><td colSpan={2}>{extra.join(' · ')}</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="qd-foot">{L.foot(t)}</p>
      <p className="qd-foot">{L.outside}</p>
    </section>
  )
}
