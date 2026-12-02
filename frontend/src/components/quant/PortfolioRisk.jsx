import { plain, riskStrings, signedPct } from './riskText'

// The portfolio risk card: Monte Carlo ranges, the comparison with an index fund, past crashes replayed and the
// holdings that carry the most risk. kind="model": signals.json → portfolio_risk (the desk's 50 stocks);
// kind="account": /api/admin/journal/risk (the real holdings). Text only plus one fan chart; nothing is a forecast.

function Fan({ path, label, unit }) {
  if (!path?.length) return null
  const W = 640, H = 190, L = 44, R = 58, T = 10, B = 24
  const pts = [[0, 0, 0, 0, 0, 0], ...path]
  const lo = Math.min(...pts.map((p) => p[1])), hi = Math.max(...pts.map((p) => p[5]))
  const pad = (hi - lo) * 0.06 || 1
  const x = (t) => L + (t / 252) * (W - L - R)
  const y = (v) => T + ((hi + pad - v) / (hi - lo + 2 * pad)) * (H - T - B)
  const band = (a, b) => [...pts.map((p) => `${x(p[0]).toFixed(1)},${y(p[b]).toFixed(1)}`), ...[...pts].reverse().map((p) => `${x(p[0]).toFixed(1)},${y(p[a]).toFixed(1)}`)].join(' ')
  const last = pts[pts.length - 1]
  const ends = [[5, last[5]], [3, last[3]], [1, last[1]]]
  return (
    <svg className="pr-fan" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} preserveAspectRatio="xMidYMid meet">
      <polygon className="pr-band-wide" points={band(1, 5)} />
      <polygon className="pr-band" points={band(2, 4)} />
      <line className="pr-zero" x1={L} x2={W - R} y1={y(0)} y2={y(0)} />
      <polyline className="pr-mid" points={pts.map((p) => `${x(p[0]).toFixed(1)},${y(p[3]).toFixed(1)}`).join(' ')} />
      <text className="pr-axis" x={L - 6} y={y(0) + 4} textAnchor="end">0%</text>
      {ends.map(([k, v]) => <text key={k} className={`pr-end${k === 3 ? ' is-mid' : ''}`} x={W - R + 6} y={y(v) + 4}>{signedPct(v, 0)}</text>)}
      {[63, 126, 189, 252].map((t) => <text key={t} className="pr-axis" x={x(t)} y={H - 6} textAnchor={t === 252 ? 'end' : 'middle'}>{unit(t / 21)}</text>)}
    </svg>
  )
}

export default function PortfolioRisk({ data, lang, kind = 'model', state = 'ok', bare = false }) {
  const S = riskStrings(lang)
  const Wrap = bare ? 'div' : 'section'
  const head = (
    <div className="qp-head"><div>
      <h3 className="qp-h">{S.title[kind]}</h3>
      {data && !data.empty && <p className="qd-sub">{kind === 'model' ? S.sub.model(data.stocks, data.paths) : S.sub.account(data.paths)}</p>}
    </div></div>
  )
  if (state !== 'ok' || !data || data.empty) {
    return (
      <Wrap className={bare ? 'pr' : 'qp-card pr'} aria-label={S.title[kind]}>
        {head}
        <p className="qd-note" role="status">{state === 'loading' ? S.loading : state === 'failed' ? S.failed : S.empty}</p>
      </Wrap>
    )
  }
  const main = kind === 'model' ? (data.now || data.full) : data.risk
  const cash = main.cash_pct || 0
  const basis = kind === 'model' ? (data.now ? S.basis.now(cash) : S.basis.full) : S.basis.account(cash)
  const year = main.horizons['252']
  const rows = kind === 'model'
    ? [[data.now ? S.rows.now(cash) : null, data.now], [S.rows.full, data.full], [S.rows.index, data.index]]
    : [[S.rows.account, data.risk], [S.rows.spy, data.index]]
  const top = (data.holdings || []).slice(0, 6)
  const evenWeight = kind === 'model' ? 100 / data.stocks : null
  const invested = 1 - cash / 100                               // the part of the money that is in stocks
  const c = data.calibration
  return (
    <Wrap className={bare ? 'pr' : 'qp-card pr'} aria-label={S.title[kind]}>
      {head}
      <p className="pr-basis">{basis}</p>
      <dl className="pr-keys">
        <div><dt>{S.k1}</dt><dd className="is-bad">{signedPct(year.p5)}</dd><dd className="pr-key-note">{S.k1note}</dd></div>
        <div><dt>{S.k2}</dt><dd className="is-bad">{signedPct(main.worst_drop.bad)}</dd><dd className="pr-key-note">{S.k2note}</dd></div>
        <div><dt>{S.k3}</dt><dd>{year.prob_loss}%</dd><dd className="pr-key-note">{S.k3note(signedPct(year.p50))}</dd></div>
      </dl>

      <Fan path={main.path} label={S.chartLabel} unit={S.axisMonths} />
      <p className="qd-foot pr-chart-note">{S.chartNote}</p>

      <div className="fl-table-wrap">
        <table className="fl-table pr-table">
          <thead><tr>{S.hzCols.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
          <tbody>
            {['21', '63', '126', '252'].map((h) => {
              const v = main.horizons[h]
              return <tr key={h}><td>{S.months[h]}</td><td className="neg">{signedPct(v.p5)}</td><td>{signedPct(v.p25)} ~ {signedPct(v.p75)}</td><td>{signedPct(v.p50)}</td><td className="pos">{signedPct(v.p95)}</td></tr>
            })}
          </tbody>
        </table>
      </div>

      <h4 className="qr-h4 pr-h4">{S.cmpTitle}</h4>
      <div className="fl-table-wrap">
        <table className="fl-table pr-table">
          <thead><tr>{S.cmpCols.map((h, i) => <th key={i} scope="col">{h}</th>)}</tr></thead>
          <tbody>
            {rows.filter(([name, v]) => name && v).map(([name, v]) => {
              const y = v.horizons['252']
              return <tr key={name} className={v === main ? 'is-you' : ''}><td>{name}</td><td className="neg">{signedPct(y.p5)}</td><td>{signedPct(y.p50)}</td><td className="pos">{signedPct(y.p95)}</td><td className="neg">{signedPct(v.worst_drop.bad)}</td><td>{y.prob_loss}%</td></tr>
            })}
          </tbody>
        </table>
      </div>

      {data.stress?.length > 0 && (
        <>
          <h4 className="qr-h4 pr-h4">{S.stressTitle}</h4>
          <p className="qd-sub pr-sub">{S.stressSub[kind](data.stress.find((s) => s.estimate))}</p>
          <div className="fl-table-wrap">
            <table className="fl-table pr-table">
              <thead><tr>{S.stressCols.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
              <tbody>
                {data.stress.map((s) => (
                  <tr key={s.name}>
                    <td>{S.stressName[s.name] || s.name}{s.estimate ? S.estimateTag : ''}</td>
                    <td className="neg">{s.portfolio != null ? signedPct(s.portfolio) : S.stressNone}</td>
                    <td className="neg">{signedPct(s.index)}</td>
                    <td>{s.estimate ? S.estimateNote(s.beta) : S.stressOf(s.stocks, s.of)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {top.length > 0 && (
        <>
          <h4 className="qr-h4 pr-h4">{S.shareTitle}</h4>
          <p className="qd-sub pr-sub">{S.shareSub[kind](+((evenWeight || 0) * invested).toFixed(1), Math.round(cash))}</p>
          <div className="fl-table-wrap">
            <table className="fl-table pr-table">
              <thead><tr>{S.shareCols.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
              <tbody>
                {top.map((h) => {
                  const w = h.weight ?? evenWeight * invested
                  const fair = invested > 0 ? w / invested : w          // its share of the money that is in stocks: cash carries none of the loss
                  return (
                    <tr key={h.ticker}>
                      <td><b>{h.ticker}</b>{h.short_history && <span className="pr-flag">{S.shortHistory}</span>}</td>
                      <td>{w.toFixed(1)}%</td>
                      <td className={h.tail_share > fair * 1.5 ? 'neg' : ''}>{h.tail_share != null ? `${h.tail_share.toFixed(1)}%` : '—'}</td>
                      <td>{h.beta != null ? plain(h.beta) : '—'}</td>
                      <td>{h.vol != null ? `${h.vol}%` : '—'}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
          {data.spread?.average_correlation != null && (
            <p className="qd-note">{S.spread(data.spread.average_stock_vol?.toFixed(0), data.spread.portfolio_vol?.toFixed(0), data.spread.average_correlation)}</p>
          )}
        </>
      )}

      {/* the data file is built weekly on another machine and can be older than this code: every figure is checked before use */}
      {['21', '63', '252'].every((h) => c?.h?.[h]) && (<><h4 className="qr-h4 pr-h4">{S.calTitle}</h4><p className="qd-note pr-cal">{S.cal(c)}</p>
        {kind === 'account' && c.small?.h?.['252'] && <p className="qd-note pr-cal">{S.calSmall(c.small)}</p>}
        {c.market_century?.h?.['252'] && c.market_century.h['21'] && <p className="qd-note pr-cal">{S.calMarket(c.market_century)}</p>}</>)}
      <p className="qd-foot">{S.foot}</p>
    </Wrap>
  )
}
