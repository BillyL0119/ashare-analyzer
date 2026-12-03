import { DT, distanceNow, one, sg, sizeTest, styleWords } from './deskText'
import { SECTOR_ZH } from './simpleText'

// What today's 50 bet on against the index: signals.json → exposure (research/exposure.py). Four plain sentences;
// detail adds the sector, style and position tables of the full desk. It describes the basket and changes no rank.
// test = signals.json → size_test: the one-off trial of a basket without the size bet, said in one sentence here and
// with its table of results and conditions in detail.

export default function Exposure({ data, lang, detail = false, bare = false, evidence = null, test = null }) {
  const zh = lang === 'zh'
  const L = DT[zh ? 'zh' : 'en']
  const e = data
  // the data file is built weekly on another machine and can be older than this code: every block is checked
  if (!e?.risk || !e.giants?.tickers || !Array.isArray(e.sectors) || !e.styles) return null
  const te = distanceNow(e)
  const Wrap = bare ? 'div' : 'section'
  const max = Math.max(1, ...e.sectors.map((s) => Math.abs(s.active)))
  const shares = [e.risk.from_styles, e.risk.from_stocks, e.risk.from_sectors].every(Number.isFinite)
  // what the gap really was in the back-test (research/evidence_study.py), next to today's estimate
  const past = { all: evidence?.periods?.all?.tracking_error, holdout: evidence?.periods?.holdout?.tracking_error }
  const share = (v) => (Number.isFinite(v) ? `${v < 0 ? '−' : ''}${Math.abs(v)}%` : '—')
  const st = sizeTest(test)
  const pct = (v, d = 2) => `${v < 0 ? '−' : ''}${Math.abs(v).toFixed(d)}%`
  return (
    <Wrap className={bare ? 'dk' : 'qp-card dk'} aria-label={L.exTitle}>
      <div className="qp-head"><div>
        <h3 className="qp-h">{L.exTitle}</h3>
        <p className="qd-sub">{L.exSub}</p>
      </div></div>
      <ul className="dk-list">
        {Number.isFinite(e.giants.index_weight) && <li>{L.giants(e.giants)}</li>}
        {e.sectors.some((x) => Math.abs(x.active) >= 2) && <li>{L.sectors(e.sectors)}</li>}
        {Object.keys(e.styles).length > 0 && <li>{L.styles(styleWords(e.styles, zh ? 'zh' : 'en'))}</li>}
        {te != null && shares && <li>{L.distance(te, e.risk)}</li>}
        {st && <li>{L.sizeTest(st)}</li>}
      </ul>

      {detail && e.sectors.length > 0 && (
        <>
          <div className="fl-table-wrap dk-gap">
            <table className="fl-table dk-table">
              <thead><tr>{L.secCols.map((c) => <th key={c} scope="col">{c}</th>)}<th aria-hidden="true" /></tr></thead>
              <tbody>
                {e.sectors.map((s) => (
                  <tr key={s.sector}>
                    <td>{zh ? SECTOR_ZH[s.sector] || s.sector : s.sector}</td>
                    <td>{one(s.basket)}%</td><td>{one(s.index)}%</td><td>{sg(s.active)}</td>
                    <td className="dk-bar-cell" aria-hidden="true">
                      <span className="dk-bar"><i style={{ width: `${(Math.abs(s.active) / max) * 50}%`, [s.active < 0 ? 'right' : 'left']: '50%' }} /></span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="fl-table-wrap dk-gap">
            <table className="fl-table dk-table dk-narrow">
              <thead><tr>{L.styCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
              <tbody>
                {Object.entries(e.styles).map(([k, x]) => (
                  <tr key={k}><td>{L.styleName[k] || k}</td><td>{sg(x, 2)}</td><td>{share(e.risk.by_style?.[k])}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="qd-foot">{L.styNote}</p>

          {e.positions?.length > 0 && (
            <>
              <h4 className="qr-h4 pr-h4">{L.posTitle}</h4>
              <div className="fl-table-wrap">
                <table className="fl-table dk-table dk-narrow">
                  <thead><tr>{L.posCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                  <tbody>
                    {e.positions.map((p) => (
                      <tr key={p.ticker}><td><b>{p.ticker}</b></td><td>{one(p.basket)}%</td><td>{one(p.index)}%</td><td>{sg(p.active)}</td><td>{share(p.risk_share)}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
          {te != null && [e.risk.basket_vol, e.risk.index_vol, e.risk.beta].every(Number.isFinite) && <p className="qd-note">{L.riskLine(e, te, Number.isFinite(past.all) && Number.isFinite(past.holdout) ? past : null)}</p>}
          <p className="qd-foot">{L.exFoot}</p>

          {st && (
            <>
              <h4 className="qr-h4 pr-h4">{L.stTitle(st)}</h4>
              <div className="fl-table-wrap">
                <table className="fl-table dk-table">
                  <thead><tr>{L.stCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                  <tbody>
                    {['current', 'matched', 'mix'].map((k) => (
                      <tr key={k}>
                        <td>{L.stRow[k](st)}</td><td>{pct(st[k].cagr)}</td><td>{pct(st.at_broker_cost[k])}</td>
                        <td>{pct(st[k].tracking_error, 1)}</td><td>{pct(st[k].deepest_behind, 1)}</td><td>{pct(st[k].max_drawdown, 1)}</td>
                      </tr>
                    ))}
                    <tr><td>{L.stRow.index(st)}</td><td>{pct(st.index.cagr)}</td><td>{pct(st.index.cagr)}</td><td>—</td><td>—</td><td>{pct(st.index.max_drawdown, 1)}</td></tr>
                  </tbody>
                </table>
              </div>
              <div className="fl-table-wrap dk-gap">
                <table className="fl-table dk-table">
                  <thead><tr>{L.stRuleCols.map((c, i) => <th key={i} scope="col">{c}</th>)}</tr></thead>
                  <tbody>
                    {st.rule.filter((r) => L.stNeed[r.key]).map((r) => (
                      <tr key={r.key}><td>{L.stNeed[r.key](st)}</td><td>{L.stGot[r.key](st)}</td><td className={r.ok ? '' : 'dk-fail'}>{L.stOk[!!r.ok]}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="qd-foot">{L.stFoot(st, e.risk.tracking_error)}</p>
            </>
          )}
        </>
      )}
    </Wrap>
  )
}
