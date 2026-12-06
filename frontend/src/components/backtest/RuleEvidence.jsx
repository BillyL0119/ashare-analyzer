import { useEffect, useState } from 'react'
import { postRuleOnStocks } from '../../api/stockApi'
import { ruleKey } from './ruleKinds'
import { sampleSays, survivorsSay } from './sampleText'
import './maGrid.css'

// Under a built rule's result (US stocks): the same rule on every large US-listed stock with five years of prices
// (POST /api/rules/many: the stocks, the window and the money rules of the report card of classic rules). A rule
// tuned on one chart has to face the other five hundred.

const S = {
  zh: {
    title: (n) => `不只看这一只：同一条规则放到 ${n} 只美股大公司股票上`,
    sub: (w) => `最近五年（${w.from} 到 ${w.to}）。规则、手续费、现金利息都和上面一样：条件读图上的收盘价，盈亏含分红。`,
    cols: ['赢过“一直拿着”的股票', '赢过“同样仓位”的股票', '中间那只股票差多少', '所有股票平均：规则 / 拿着', '最大回撤更浅的股票', '中间的最大回撤：规则 / 拿着', '持仓时间', '中间那只股票买入次数'],
    pts: (v) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)} 个百分点`,
    mine: (c, n) => `${c.symbol} 自己（最近五年）：规则 ${c.rule > 0 ? '+' : ''}${c.rule}%，${c.steady == null ? '' : `同样仓位 ${c.steady > 0 ? '+' : ''}${c.steady}%，`}一直拿着 ${c.hold > 0 ? '+' : ''}${c.hold}%。按“规则比拿着多赚多少”在这 ${n} 只股票里排，它超过了 ${c.percentile}% 的股票。`,
    lose: (beat) => `在大多数股票上，这条规则赚得比“一直拿着”少（只有 ${beat}% 的股票赢）。`,
    ddYes: (dd) => `它换来的是少跌：${dd}% 的股票最大回撤变浅了。`,
    ddNo: (dd) => `回撤也没有普遍变浅（只有 ${dd}% 的股票更浅）。`,
    cash: (t) => `不过中间那只股票上，它只有 ${t}% 的时间持有股票，其余时间拿着现金：回撤浅主要是因为很少入场。`,
    steady: (t, b) => `再和“同样仓位”比，也就是不看信号、每只股票一直拿 ${t}% 的仓位、其余拿现金：${b < 50 ? `规则只在 ${b}% 的股票上赢了。照信号进出，还不如一直拿同样多的仓位` : b > 50 ? `规则在 ${b}% 的股票上赢了` : '规则在一半的股票上赢了，和随机进出差不多'}。`,
    ddSteady: (d) => `最大回撤比“同样仓位”浅的股票只有 ${d}%：不看信号、一直只拿一部分仓位，在多数股票上回撤还要浅。所以少跌说明不了规则躲开了下跌，少拿股票本身就能做到。`,
    win: (beat) => `这条规则在 ${beat}% 的股票上赢过了“一直拿着”。先别急着下结论：这只是最近五年、一个市场，换一段时间可能就不一样。`,
    winLess: (r, h) => `不过所有股票平均下来，规则赚得还是比“一直拿着”少（${r} 对 ${h}）：它输的时候输得更多。`,
    lucky: '它在你选的这只股票上赢了，在多数股票上却没有。只在一只股票上好看的规则，多半是碰巧合了这张图。',
    never: (k) => `有 ${k} 只股票五年里一次也没有触发买入条件。`,
    mostIdle: (k, n) => `这 ${n} 只股票里有 ${k} 只五年里一次也没有触发买入条件。这条规则很少出手，上面比的主要是“拿现金”和“拿着股票”，说明不了规则本身。`,
    allIdle: (n) => `这 ${n} 只股票五年里都没有触发过买入条件，上面的数字只是现金利息，没有检验到这条规则。可能是条件太严，或者几个条件很难在同一天成立。`,
    caveat: (u) => `${sampleSays.zh(u)}${survivorsSay.zh}这会抬高“一直拿着”的收益，也会抬高“跌了就买”这类规则的收益。数据截至 ${u.as_of}。`,
    loading: '正在把这条规则放到几百只股票上…',
    notReady: '多只股票的统计暂时拿不到。',
    busy: '请求太频繁了，多只股票的统计请稍后再看。',
  },
  en: {
    title: (n) => `Not just this stock: the same rule on ${n} large US-listed stocks`,
    sub: (w) => `Last five years (${w.from} to ${w.to}). The same rule, fees and cash interest as above: the conditions are read from quoted closes, the returns include dividends.`,
    cols: ['Stocks where it beat holding', 'Stocks where it beat the same share', 'The middle stock’s gap', 'Average of all stocks: rule / hold', 'Stocks with a shallower worst drop', 'Middle worst drop: rule / hold', 'Time invested', 'Buys on the middle stock'],
    pts: (v) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)} pts`,
    mine: (c, n) => `${c.symbol} itself (last five years): the rule ${c.rule > 0 ? '+' : ''}${c.rule}%, ${c.steady == null ? '' : `the same share ${c.steady > 0 ? '+' : ''}${c.steady}%, `}buy and hold ${c.hold > 0 ? '+' : ''}${c.hold}%. Ranked by how much the rule made over holding, it sits above ${c.percentile}% of these ${n} stocks.`,
    lose: (beat) => `On most stocks the rule made less than buying and holding (it won on only ${beat}%).`,
    ddYes: (dd) => `What it bought is falling less: the worst drop was shallower on ${dd}% of stocks.`,
    ddNo: (dd) => `The worst drop was not generally shallower either (on ${dd}% of stocks only).`,
    cash: (t) => `Note that on the middle stock it held shares only ${t}% of the time and sat in cash the rest: the shallower drops come mostly from rarely being invested.`,
    steady: (t, b) => `Against the same share, which is no signals at all, each stock kept at ${t}% all along and the rest in cash: ${b < 50 ? `the rule did better on only ${b}% of stocks. Going in and out on the signals did worse than keeping the same share all along` : b > 50 ? `the rule did better on ${b}% of stocks` : 'the rule did better on half of the stocks, about what going in and out at random would do'}.`,
    ddSteady: (d) => `The worst drop was shallower than the same share’s on only ${d}% of stocks: on most stocks, holding a part of the position all along, with no signals, fell less. So the shallower drops are no proof that the rule stepped aside before the falls: holding less stock does that by itself.`,
    win: (beat) => `The rule beat buying and holding on ${beat}% of stocks. Before concluding anything: this is one market over the last five years, and another period may look different.`,
    winLess: (r, h) => `Averaged over all the stocks it still made less than holding (${r} against ${h}): where it lost, it lost by more.`,
    lucky: 'It won on the stock you picked and not on most others. A rule that looks good on one stock only has most likely just fitted that chart.',
    never: (k) => (k === 1 ? 'On one stock the buy side never came true in five years.' : `On ${k} stocks the buy side never came true in five years.`),
    mostIdle: (k, n) => `On ${k} of these ${n} stocks the buy side never came true in five years. The rule rarely acts, so the figures above mostly compare holding cash with holding the stock and say little about the rule itself.`,
    allIdle: (n) => `The buy side never came true on any of these ${n} stocks in five years: the figures above are cash interest only and did not test the rule. The conditions may be too strict, or hard to meet on the same day.`,
    caveat: (u) => `${sampleSays.en(u)} ${survivorsSay.en} That flatters buying and holding, and it also flatters rules that buy after a fall. Data to ${u.as_of}.`,
    loading: 'Running the rule on a few hundred stocks…',
    notReady: 'The many-stock figures are not available right now.',
    busy: 'Too many requests: the many-stock figures will be back in a moment.',
  },
}
const pct = (v, d = 0) => (v == null ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(d)}%`)

export default function RuleEvidence({ rule, symbol, lang }) {
  const L = S[lang === 'zh' ? 'zh' : 'en']
  const json = ruleKey(rule)                   // the rule as text: a new object with the same conditions is not asked for again
  const key = `${symbol}|${json}`
  const [res, setRes] = useState({ key: '', data: null })
  useEffect(() => {
    let live = true
    postRuleOnStocks(JSON.parse(json), symbol)
      .then((r) => { if (live) setRes({ key, data: r.data }) })
      .catch((e) => { if (live) setRes({ key, data: { ready: false, busy: e.response?.status === 429 } }) })
    return () => { live = false }
  }, [json, symbol, key])
  const d = res.key === key ? res.data : null
  if (!d) return <p className="mg-note" role="status">{L.loading}</p>
  if (!d.ready) return <p className="mg-note" role="status">{d.busy ? L.busy : L.notReady}</p>
  const s = d.summary
  const mine = d.stock
  // A rule that never bought on most stocks was cash against stocks: no verdict on the rule is read from that
  const idle = s.never_bought >= s.n ? 'all' : s.never_bought * 2 > s.n ? 'most' : ''
  return (
    <section className="mg" aria-label={L.title(s.n)}>
      <h3 className="mg-h">{L.title(s.n)}</h3>
      <p className="mg-sub">{L.sub(d)}</p>
      <div className="mg-wrap mg-ev">
        <table className="mg-ev-table mg-ev-one">
          <thead><tr>{L.cols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
          <tbody>
            <tr>
              <td>{s.beat.toFixed(0)}%</td>
              <td>{s.beat_steady == null ? '—' : `${s.beat_steady.toFixed(0)}%`}</td>
              <td className={s.median_diff < 0 ? 'neg' : 'pos'}>{L.pts(s.median_diff)}</td>
              <td>{pct(s.avg_rule)} / {pct(s.avg_hold)}</td>
              <td>{s.dd_shallower.toFixed(0)}%</td>
              <td>−{s.median_dd_rule.toFixed(0)}% / −{s.median_dd_hold.toFixed(0)}%</td>
              <td>{s.median_time_in_market.toFixed(0)}%</td>
              <td>{s.median_buys.toFixed(0)}</td>
            </tr>
          </tbody>
        </table>
      </div>
      {idle === 'all' && <p className="mg-text mg-lesson">{L.allIdle(s.n)}</p>}
      {idle === 'most' && <p className="mg-text mg-lesson">{L.mostIdle(s.never_bought, s.n)}</p>}
      {mine && idle !== 'all' && <p className="mg-text">{L.mine(mine, s.n)}</p>}
      {!idle && (
        <p className="mg-text mg-lesson">
          {s.beat < 50 ? `${L.lose(s.beat.toFixed(0))}${lang === 'zh' ? '' : ' '}${s.dd_shallower >= 50 ? L.ddYes(s.dd_shallower.toFixed(0)) : L.ddNo(s.dd_shallower.toFixed(0))}` : L.win(s.beat.toFixed(0))}
        </p>
      )}
      {!idle && s.beat >= 50 && s.avg_rule < s.avg_hold && <p className="mg-text">{L.winLess(pct(s.avg_rule), pct(s.avg_hold))}</p>}
      {!idle && s.beat_steady != null && <p className="mg-text">{L.steady(Math.round(s.time), Math.round(s.beat_steady))}</p>}
      {!idle && s.dd_shallower >= 50 && (s.median_time_in_market < 20 ? <p className="mg-text">{L.cash(s.median_time_in_market.toFixed(0))}</p>
        : s.dd_shallower_steady != null && Math.round(s.dd_shallower_steady) < 50 && <p className="mg-text">{L.ddSteady(Math.round(s.dd_shallower_steady))}</p>)}
      {!idle && mine && mine.rule > mine.hold && s.beat < 50 && <p className="mg-text">{L.lucky}</p>}
      {!idle && s.never_bought > 0 && <p className="mg-text">{L.never(s.never_bought)}</p>}
      <p className="mg-note">{L.caveat({ ...d.universe, as_of: d.as_of })}</p>
    </section>
  )
}
