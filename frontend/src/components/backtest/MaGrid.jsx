import { useEffect, useState } from 'react'
import { getMaGrid } from '../../api/stockApi'
import { isShortHistory, shortHistoryText } from '../../utils/shortHistory'
import './maGrid.css'

// Under the moving-average back-test: the same rule with every window pair of a grid, and the honest experiment
// (services/backtest_engine.ma_grid): the pair that did best on the first half of the period, on the second half.
// The point for a student: one good-looking back-test is one cell of this table.

const S = {
  zh: {
    title: '换一组参数会怎样', sub: (from, to) => `同一条规则、同一只股票、${from} 到 ${to}，只改两条均线的天数。每格是这段时间的总收益。`,
    longOnly: '（这张表只算做多，不含做空。）', fast: '快线', slow: '慢线', day: (n) => `${n} 日`, hold: (r) => `一直拿着不动：${r}`,
    summary: (n, of, best, worst) => `${of} 组参数里有 ${n} 组赢过"一直拿着不动"。最好的一组 ${best}，最差的一组 ${worst}：差别全在参数，而事先没人知道该选哪一组。`,
    wfTitle: '更诚实的检验：用前一半挑参数，看后一半',
    wf: (w) => `在前一半（到 ${w.split}）表现最好的是 ${w.fast}/${w.slow} 日，赚了 ${w.first}（同期拿着不动 ${w.holdFirst}）。把它用到后一半：${w.second}，拿着不动是 ${w.holdSecond}，在 ${w.of} 组里排第 ${w.rank}（中间那组 ${w.median}）。`,
    wfGood: '这一次它在后一半也赢了拿着不动。一只股票一次成立不能说明规律，换只股票再看。',
    wfBad: '在过去看起来最好的参数，往后不一定好：这就是"过拟合"。',
    note: '成交价是信号出现后第二天的收盘价，已扣手续费。慢线需要的天数不够时，那一列不显示。',
    loading: '正在计算参数网格…', failed: '参数网格暂时算不出来。',
  },
  en: {
    title: 'What if the windows were different', sub: (from, to) => `The same rule, the same stock, ${from} to ${to}; only the two averages’ lengths change. Each cell is the total return over the period.`,
    longOnly: ' (This table is long-only; the short side is not in it.)', fast: 'Fast', slow: 'Slow', day: (n) => `${n}d`, hold: (r) => `Buy and hold: ${r}`,
    summary: (n, of, best, worst) => `${n} of ${of} window pairs beat buying and holding. The best made ${best}, the worst ${worst}: the whole difference is the choice of windows, and nobody knew the right one in advance.`,
    wfTitle: 'The honest test: pick on the first half, look at the second',
    wf: (w) => `On the first half (to ${w.split}) the best pair was ${w.fast}/${w.slow} days with ${w.first} (buy and hold ${w.holdFirst}). Applied to the second half: ${w.second} against ${w.holdSecond} for buy and hold, rank ${w.rank} of ${w.of} (the middle pair made ${w.median}).`,
    wfGood: 'This time it beat holding on the second half too. One stock, once, is not a pattern: try another.',
    wfBad: 'The windows that looked best in the past need not stay best: that is overfitting.',
    note: 'Trades are at the close of the day after the signal, after fees. A column is left out when there are too few days for its slow average.',
    loading: 'Computing the grid…', failed: 'The grid could not be computed right now.',
  },
}
const pct = (v) => (v == null ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)}%`)

export default function MaGrid({ symbol, market, period, lang, active, short }) {
  const L = S[lang === 'zh' ? 'zh' : 'en']
  const [res, setRes] = useState({ key: '', data: null, failed: false })
  const key = `${market}|${symbol}|${period}`
  useEffect(() => {
    let live = true
    getMaGrid(symbol, period, market).then((r) => { if (live) setRes({ key, data: r.data, failed: false }) })
      .catch((e) => { if (live) setRes({ key, data: null, failed: true, body: e.response?.data }) })
    return () => { live = false }
  }, [symbol, market, period, key])
  const g = res.key === key ? res.data : null
  if (res.key === key && res.failed) {
    return <p className="mg-note" role="status">{isShortHistory(res.body) ? shortHistoryText(res.body, lang) : L.failed}</p>
  }
  if (!g) return <p className="mg-note" role="status">{L.loading}</p>
  if (!g.cells?.length) return null
  const slows = g.slow_windows.filter((s) => g.cells.some((c) => c.slow === s))
  const fasts = g.fast_windows.filter((f) => g.cells.some((c) => c.fast === f))
  const cell = (f, s) => g.cells.find((c) => c.fast === f && c.slow === s)
  const w = g.walk_forward
  return (
    <section className="mg" aria-label={L.title}>
      <h3 className="mg-h">{L.title}</h3>
      <p className="mg-sub">{L.sub(g.from, g.to)}{short ? L.longOnly : ''}</p>
      <div className="mg-wrap">
        <table className="mg-table">
          <thead>
            <tr><th scope="col">{L.fast} \ {L.slow}</th>{slows.map((s) => <th key={s} scope="col">{L.day(s)}</th>)}</tr>
          </thead>
          <tbody>
            {fasts.map((f) => (
              <tr key={f}>
                <th scope="row">{L.day(f)}</th>
                {slows.map((s) => {
                  const c = cell(f, s)
                  if (!c) return <td key={s} className="is-empty" />
                  const beat = c.total_return > g.hold_return
                  const mine = active && active[0] === f && active[1] === s
                  return <td key={s} className={`${beat ? 'is-beat' : 'is-behind'}${mine ? ' is-mine' : ''}`}>{pct(c.total_return)}</td>
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mg-key"><span className="mg-dot is-beat" />{L.hold(pct(g.hold_return))}</p>
      <p className="mg-text">{L.summary(g.beat_hold, g.cells.length, pct(g.spread.best), pct(g.spread.worst))}</p>
      {w && (
        <>
          <h4 className="mg-h4">{L.wfTitle}</h4>
          <p className="mg-text">{L.wf({ split: g.split, fast: w.fast, slow: w.slow, first: pct(w.first_half), holdFirst: pct(w.hold_first),
            second: pct(w.second_half), holdSecond: pct(w.hold_second), rank: w.rank_second, of: w.of, median: pct(w.median_second) })}</p>
          <p className="mg-text mg-lesson">{w.second_half > w.hold_second ? L.wfGood : L.wfBad}</p>
        </>
      )}
      <p className="mg-note">{L.note}</p>
    </section>
  )
}
