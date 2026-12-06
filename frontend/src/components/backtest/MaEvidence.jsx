import { useEffect, useState } from 'react'
import { getMaEvidence } from '../../api/stockApi'
import './maGrid.css'

// Under the window grid (US stocks): the same crossover on every S&P 500 company with ten years of prices
// (backend/services/strategy_evidence.py, rebuilt weekly). One stock's back-test is an anecdote; this is the count.

const S = {
  zh: {
    title: (n) => `不只看这一只：同一条规则放到 ${n} 只标普 500 股票上`,
    sub: '规则、手续费、现金利息都和上面一样：均线读图上的收盘价，盈亏含分红。每一行是一组均线参数。',
    win: { '5y': (w) => `最近五年（${w.from} 到 ${w.to}）`, all: (w) => `全部历史（${w.from} 到 ${w.to}）` },
    cols: ['快线/慢线', '赢过“一直拿着”的股票', '中间那只股票差多少', '所有股票平均：规则 / 拿着', '最大回撤更浅的股票', '中间的最大回撤：规则 / 拿着', '持仓时间'],
    day: (p) => `${p.replace('/', ' / ')} 日`, pts: (v) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)} 个百分点`,
    mine: (sym, p, c, n) => `${sym} 自己（${p.replace('/', '/')} 日，最近五年）：规则 ${c.rule > 0 ? '+' : ''}${c.rule}%，一直拿着 ${c.hold > 0 ? '+' : ''}${c.hold}%。按“规则比拿着多赚多少”在这 ${n} 只股票里排，它超过了 ${c.percentile}% 的股票。`,
    lessonLose: (beat, dd) => `在大多数股票上，这条规则赚得比“一直拿着”少（只有 ${beat}% 的股票赢）。它真正的用处在另一边：${dd}% 的股票最大回撤变浅了。均线规则买的是“少跌一些”，代价是“少赚不少”。`,
    lessonWin: (beat) => `这一组参数在 ${beat}% 的股票上赢过了“一直拿着”。先别急着下结论：看看另一个时间段和其他参数，是不是也这样。`,
    caveat: (u) => `样本：今天的标普 500 成分股 ${u.today} 只，加上已经离开指数但还在上市的 ${u.past_members} 只。破产或被收购的公司没有免费价格，所以样本偏向活下来的公司，这对“一直拿着”有利。数据截至 ${u.as_of}，每周更新。`,
    notReady: '多只股票的统计还在准备中。',
  },
  en: {
    title: (n) => `Not just this stock: the same rule on ${n} S&P 500 companies`,
    sub: 'The same rule, fees and cash interest as above: the averages are read from quoted closes, the returns include dividends. Each row is one pair of windows.',
    win: { '5y': (w) => `Last five years (${w.from} to ${w.to})`, all: (w) => `Whole history (${w.from} to ${w.to})` },
    cols: ['Fast / slow', 'Stocks where it beat holding', 'The middle stock’s gap', 'Average of all stocks: rule / hold', 'Stocks with a shallower worst drop', 'Middle worst drop: rule / hold', 'Time invested'],
    day: (p) => `${p.replace('/', ' / ')} days`, pts: (v) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)} pts`,
    mine: (sym, p, c, n) => `${sym} itself (${p} days, last five years): the rule ${c.rule > 0 ? '+' : ''}${c.rule}%, buy and hold ${c.hold > 0 ? '+' : ''}${c.hold}%. Ranked by how much the rule made over holding, it sits above ${c.percentile}% of these ${n} stocks.`,
    lessonLose: (beat, dd) => `On most stocks the rule made less than buying and holding (it won on only ${beat}%). Its real use is on the other side: the worst drop was shallower on ${dd}% of stocks. A moving-average rule buys “fall less” and pays with “earn a good deal less”.`,
    lessonWin: (beat) => `This pair of windows beat buying and holding on ${beat}% of stocks. Before concluding anything, check the other period and the other windows.`,
    caveat: (u) => `Sample: ${u.today} of today’s S&P 500 members plus ${u.past_members} that left the index but are still listed. Companies that went bankrupt or were bought out have no free prices, so the sample leans towards survivors, which favours buying and holding. Data to ${u.as_of}, rebuilt weekly.`,
    notReady: 'The many-stock statistics are still being prepared.',
  },
}
const pct = (v, d = 0) => (v == null ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(d)}%`)

export default function MaEvidence({ symbol, lang, active }) {
  const L = S[lang === 'zh' ? 'zh' : 'en']
  const [res, setRes] = useState({ sym: '', data: null })
  useEffect(() => {
    let live = true
    getMaEvidence(symbol).then((r) => { if (live) setRes({ sym: symbol, data: r.data }) }).catch(() => { if (live) setRes({ sym: symbol, data: { ready: false } }) })
    return () => { live = false }
  }, [symbol])
  const d = res.sym === symbol ? res.data : null
  if (!d) return null
  if (!d.ready) return <p className="mg-note" role="status">{L.notReady}</p>
  const mineKey = active ? `${active[0]}/${active[1]}` : d.presets[0]
  const five = d.windows['5y']
  const n = five?.summary?.[mineKey]?.n ?? d.universe.priced
  const s5 = five?.summary?.[mineKey]
  const mine = d.stock?.['5y']?.[d.presets.indexOf(mineKey)]
  return (
    <section className="mg" aria-label={L.title(n)}>
      <h3 className="mg-h">{L.title(n)}</h3>
      <p className="mg-sub">{L.sub}</p>
      {['5y', 'all'].filter((w) => d.windows[w]).map((w) => (
        <div key={w} className="mg-wrap mg-ev">
          <table className="mg-ev-table">
            <caption>{L.win[w](d.windows[w])}</caption>
            <thead><tr>{L.cols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
            <tbody>
              {d.presets.map((p) => {
                const s = d.windows[w].summary[p]
                if (!s) return null
                return (
                  <tr key={p} className={p === mineKey ? 'is-mine' : ''}>
                    <th scope="row">{L.day(p)}</th>
                    <td>{s.beat.toFixed(0)}%</td>
                    <td className={s.median_diff < 0 ? 'neg' : 'pos'}>{L.pts(s.median_diff)}</td>
                    <td>{pct(s.avg_rule)} / {pct(s.avg_hold)}</td>
                    <td>{s.dd_shallower.toFixed(0)}%</td>
                    <td>−{s.median_dd_rule.toFixed(0)}% / −{s.median_dd_hold.toFixed(0)}%</td>
                    <td>{s.median_time_in_market.toFixed(0)}%</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      ))}
      {mine && <p className="mg-text">{L.mine(symbol, mineKey, mine, n)}</p>}
      {s5 && <p className="mg-text mg-lesson">{s5.beat < 50 ? L.lessonLose(s5.beat.toFixed(0), s5.dd_shallower.toFixed(0)) : L.lessonWin(s5.beat.toFixed(0))}</p>}
      <p className="mg-note">{L.caveat({ ...d.universe, as_of: d.as_of })}</p>
    </section>
  )
}
