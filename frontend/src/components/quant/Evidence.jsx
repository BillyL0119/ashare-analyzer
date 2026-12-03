import { DT, costReading, distanceNow, edgeRange, liveReading, one, sg } from './deskText'
import { RT, tally } from './researchText'

// How strong the evidence for the stock rule is: signals.json → evidence (research/evidence_study.py, fixed
// numbers), the live record read against its normal range, and the weekly archive's signal monitor. Plain
// sentences first; detail adds the tables of the full desk.

const STYLES = ['size', 'value', 'momentum', 'volatility', 'beta']

export default function Evidence({ d, lang, detail = false, bare = false }) {
  const zh = lang === 'zh'
  const L = DT[zh ? 'zh' : 'en']
  const ev = d?.evidence
  const all = ev?.periods?.all
  // the data file is built weekly on another machine and can be older than this code: every block is checked
  if (!all || !Number.isFinite(all.tracking_error)) return null
  const hold = edgeRange(d.validation, ev, 'holdout')
  const dev = edgeRange(d.validation, ev, 'dev')
  const teNow = distanceNow(d.exposure)
  const live = liveReading(d.live, teNow ?? all.tracking_error)
  const years = ev.years_to_know || []
  const pick = [years.find((x) => x.edge === 2), years.find((x) => x.edge === 5)].filter((x) => x && Number.isFinite(x.years))
  const dd = all.relative_drawdown
  const at = ev.periods.holdout?.attribution
  const m = d.monitor
  const cost = costReading(d.costs)
  const tried = tally(d.research_log)
  const Wrap = bare ? 'div' : 'section'
  const periods = ['dev', 'holdout', 'all'].filter((p) => ev.periods[p])
  const attr = (p, k) => { const a = ev.periods[p]?.attribution; const v = STYLES.includes(k) ? a?.styles?.[k] : a?.[k]; return Number.isFinite(v) ? sg(v, 2) : '—' }
  return (
    <Wrap className={bare ? 'dk' : 'qp-card dk'} aria-label={L.evTitle}>
      <div className="qp-head"><div>
        <h3 className="qp-h">{L.evTitle}</h3>
        <p className="qd-sub">{L.evSub}</p>
      </div></div>
      <ul className="dk-list">
        {hold && <li><b>{L.lead.sure}</b>{L.sure(hold, dev)}</li>}
        {cost && <li><b>{L.lead.cost}</b>{L.cost(cost, hold, dev)}</li>}
        {pick.length === 2 && <li><b>{L.lead.wait}</b>{L.wait(pick)}</li>}
        {dd?.from && dd.to && all.rolling?.['36'] && <li><b>{L.lead.bad}</b>{L.bad(all)}</li>}
        {live && <li><b>{L.lead.live}</b>{L.live(live, all)}</li>}
        {at?.styles && Number.isFinite(at.stocks) && <li><b>{L.lead.from}</b>{L.from(at)}</li>}
        {tried && <li><b>{L.lead.tried}</b>{RT[zh ? 'zh' : 'en'].tried(tried)}</li>}
        {detail && Number.isFinite(m?.min_gap_days) && Number.isFinite(m.archives) && <li><b>{L.lead.signal}</b>{m.steps?.length && Number.isFinite(m.mean_ic) ? L.signalNow(m) : L.signalWait(m)}</li>}
      </ul>

      {detail && (
        <>
          {(hold || dev) && (
            <div className="fl-table-wrap dk-gap">
              <table className="fl-table dk-table">
                <thead><tr>{L.rangeCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                <tbody>
                  {[['dev', dev], ['holdout', hold]].filter(([, r]) => r).map(([p, r]) => (
                    <tr key={p}><td>{L.period[p]}</td><td>{sg(r.gap)}</td><td>{sg(r.lo)} ~ {sg(r.hi)}</td><td>{one(r.te)}%</td><td>{r.ir != null ? sg(r.ir, 2) : '—'}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {years.length > 0 && (
            <>
              <h4 className="qr-h4 pr-h4">{L.waitTitle}</h4>
              <div className="fl-table-wrap">
                <table className="fl-table dk-table dk-narrow">
                  <thead><tr>{L.waitCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                  <tbody>{years.map((x) => <tr key={x.edge}><td>{sg(x.edge, 0)}</td><td>{x.years}</td></tr>)}</tbody>
                </table>
              </div>
              <p className="qd-foot">{L.waitNote(all.tracking_error, teNow)}</p>
            </>
          )}

          {all.rolling?.['12'] && all.rolling['36'] && (
            <>
              <h4 className="qr-h4 pr-h4">{L.rollTitle}</h4>
              <div className="fl-table-wrap">
                <table className="fl-table dk-table">
                  <thead><tr>{L.rollCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                  <tbody>
                    {['12', '36'].map((w) => {
                      const r = all.rolling[w]
                      return <tr key={w}><td>{L.rollRow[w]}</td><td>{r.behind_pct}%</td><td>{sg(r.median)}</td><td>{sg(r.p5)}</td><td>{sg(r.worst)}</td></tr>
                    })}
                  </tbody>
                </table>
              </div>
            </>
          )}

          {periods.some((p) => ev.periods[p].attribution) && (
            <>
              <h4 className="qr-h4 pr-h4">{L.attrTitle}</h4>
              <div className="fl-table-wrap">
                <table className="fl-table dk-table">
                  <thead><tr>{L.attrCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                  <tbody>
                    {['sectors', ...STYLES, 'stocks', 'total'].map((k) => (
                      <tr key={k} className={k === 'total' ? 'dk-total' : ''}><td>{L.attrRow[k]}</td>{periods.map((p) => <td key={p}>{attr(p, k)}</td>)}</tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="qd-foot">{L.attrNote}</p>
            </>
          )}

          {periods.some((p) => ev.periods[p].ic) && (
            <>
              <h4 className="qr-h4 pr-h4">{L.icTitle}</h4>
              <div className="fl-table-wrap">
                <table className="fl-table dk-table">
                  <thead><tr>{L.icCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                  <tbody>
                    {periods.filter((p) => ev.periods[p].ic).map((p) => {
                      const ic = ev.periods[p].ic
                      return <tr key={p}><td>{L.period[p]}</td><td>{sg(ic.mean, 3)}</td><td>{ic.sd.toFixed(3)}</td><td>{ic.t != null ? sg(ic.t, 2) : '—'}</td><td>{ic.positive_pct}%</td></tr>
                    })}
                  </tbody>
                </table>
              </div>
            </>
          )}

          {m?.steps?.length > 0 && (
            <>
              <h4 className="qr-h4 pr-h4">{L.monTitle}</h4>
              <div className="fl-table-wrap">
                <table className="fl-table dk-table">
                  <thead><tr>{L.monCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                  <tbody>
                    {m.steps.map((s) => (
                      <tr key={s.from}><td>{s.from}</td><td>{s.to}</td><td>{s.stocks}</td><td>{sg(s.ic, 3)}</td>
                        <td>{Number.isFinite(s.levels?.A) ? sg(s.levels.A, 2) : '—'}</td><td>{Number.isFinite(s.levels?.D) ? sg(s.levels.D, 2) : '—'}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
          {ev.ran_at && <p className="qd-foot">{L.measured(ev)}</p>}
        </>
      )}
    </Wrap>
  )
}
