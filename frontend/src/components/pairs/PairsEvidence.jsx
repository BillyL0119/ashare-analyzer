import { useEffect, useState } from 'react'
import { getPairsEvidence } from '../../api/stockApi'
import { pairPct } from './pairsText'

// Under the pairs lab (US stocks): every S&P 500 stock paired with its closest same-sector peer, all put through the
// same two-half test (backend/services/strategy_evidence.py, rebuilt weekly). One pair is an anecdote; this is the count.

const SECTOR_ZH = { Technology: '科技', 'Health Care': '医疗保健', Financials: '金融', 'Consumer Discretionary': '非必需消费', Industrials: '工业',
  'Real Estate': '房地产', Energy: '能源', Utilities: '公用事业', Materials: '原材料', 'Consumer Staples': '必需消费', 'Communication Services': '通信服务' }

const S = {
  zh: {
    title: (n) => `不只看这一对：标普 500 里的 ${n} 对同行业股票`,
    how: (d) => `做法：${d.stocks} 只股票，每只在自己的行业里找出学习期（${d.from} 起，到 ${d.split} 之前）涨跌最同步的那一只，去掉重复后共 ${d.pairs} 对。选谁和谁配对只看学习期，不看后面发生了什么。`,
    luck: (d) => `学习期通过协整检验的有 ${d.learn_pass} 对。要注意：用 5% 的门槛去检验 ${d.pairs} 对，就算没有一对真的绑在一起，也会有大约 ${d.expected_by_luck} 对碰巧通过。`,
    held: (d) => `这 ${d.learn_pass} 对到了检验期（${d.split} 到 ${d.to}），仍然通过检验的有 ${d.still_pass} 对${d.learn_pass ? `（${Math.round(100 * d.still_pass / d.learn_pass)}%）` : ''}。`,
    cols: ['', '多少对', '规则的收益（中间那对）', '规则赚钱的比例', '平均交易次数', '至少认错离场一次', '两只各买一半拿着（中间那对）'],
    groups: { passed: '学习期通过检验的', failed: '学习期没通过的', all: '全部配对' },
    lesson: (d) => {
      const p = d.rule.passed, f = d.rule.failed
      if (!p.n) return '学习期没有配对通过检验。'
      const kept = d.learn_pass ? d.still_pass / d.learn_pass : 0
      return `通过检验的配对，检验期照规则交易，中间那对的收益是 ${pairPct(p.median_return)}，${p.profitable?.toFixed(0)}% 是赚钱的`
        + (f.n ? `；没通过的是 ${pairPct(f.median_return)}。` : '。')
        + `同期什么都不做、两只各买一半拿着，中间那对是 ${pairPct(p.median_hold_both)}：照规则交易${p.median_return >= p.median_hold_both ? '比拿着多赚' : '还不如拿着'}。`
        + (kept < 0.5 ? '而且通过检验的配对里，一大半到后来就不成立了。' : `这一次通过检验的配对里，${Math.round(kept * 100)}% 后来仍然成立。`)
    },
    topTitle: '学习期绑得最紧的 10 对，后来怎样了', topSub: '点一行可以在上面打开这一对。',
    topCols: ['配对', '行业', '学习期 t 值', '检验期 t 值', '检验期还成立吗', '规则的收益', '各买一半拿着'],
    yes: '成立', no: '不成立', weak: '变弱',
    note: (d) => `规则：超过 ±${d.settings.entry} 个标准差开仓，回到 0 平仓，超过 ±${d.settings.stop} 认错；次日收盘成交，每次买卖两边各 ${d.settings.cost_bp / 100}% 成本，卖空的一边按年化 ${d.settings.borrow_pct}% 付借券费。样本是还在上市的公司，数据截至 ${d.as_of}，每周更新。`,
  },
  en: {
    title: (n) => `Not just this pair: ${n} same-sector pairs from the S&P 500`,
    how: (d) => `How: ${d.stocks} stocks, each matched with the stock of its own sector whose daily moves were closest to its own in the learning period (from ${d.from} until ${d.split}); ${d.pairs} pairs after removing repeats. Who is paired with whom is decided on the learning period alone.`,
    luck: (d) => `${d.learn_pass} pairs pass the cointegration test in the learning period. Note that testing ${d.pairs} pairs at the 5% level lets about ${d.expected_by_luck} pass by luck even if none is truly tied together.`,
    held: (d) => `Of those ${d.learn_pass}, ${d.still_pass} still pass in the test period (${d.split} to ${d.to})${d.learn_pass ? ` (${Math.round(100 * d.still_pass / d.learn_pass)}%)` : ''}.`,
    cols: ['', 'Pairs', 'The rule’s return (middle pair)', 'Share where the rule made money', 'Average trades', 'Gave up at least once', 'Half in each, held (middle pair)'],
    groups: { passed: 'Passed in the learning period', failed: 'Did not pass', all: 'All pairs' },
    lesson: (d) => {
      const p = d.rule.passed, f = d.rule.failed
      if (!p.n) return 'No pair passed the test in the learning period.'
      const kept = d.learn_pass ? d.still_pass / d.learn_pass : 0
      return `For pairs that passed, the rule’s middle return in the test period is ${pairPct(p.median_return)}, and ${p.profitable?.toFixed(0)}% of them made money`
        + (f.n ? `; for those that did not pass it is ${pairPct(f.median_return)}. ` : '. ')
        + `Doing nothing, half in each stock, made ${pairPct(p.median_hold_both)} for the middle pair: trading the rule ${p.median_return >= p.median_hold_both ? 'made more than holding' : 'did worse than holding'}. `
        + (kept < 0.5 ? 'And most of the pairs that passed stopped holding later.' : `This time ${Math.round(kept * 100)}% of the pairs that passed still held later.`)
    },
    topTitle: 'The 10 most tightly tied pairs of the learning period, and what happened next', topSub: 'Click a row to open that pair above.',
    topCols: ['Pair', 'Sector', 'Learning t', 'Test t', 'Still tied?', 'The rule’s return', 'Half in each, held'],
    yes: 'yes', no: 'no', weak: 'weaker',
    note: (d) => `Rule: open beyond ±${d.settings.entry} sd, close at 0, give up beyond ±${d.settings.stop}; next-day close, ${d.settings.cost_bp / 100}% per leg per trade, ${d.settings.borrow_pct}% a year on the leg sold short. The sample is companies still listed; data to ${d.as_of}, rebuilt weekly.`,
  },
}
const t2 = (v) => (v == null ? '—' : `${v < 0 ? '−' : ''}${Math.abs(v).toFixed(2)}`)

export default function PairsEvidence({ lang, onPick }) {
  const zh = lang === 'zh'
  const L = S[zh ? 'zh' : 'en']
  const [d, setD] = useState(null)
  useEffect(() => {
    let live = true
    getPairsEvidence().then((r) => { if (live) setD(r.data) }).catch(() => {})
    return () => { live = false }
  }, [])
  if (!d?.ready) return null
  const held = (v) => (v === 'yes' || v === 'strong' ? L.yes : v === 'weak' ? L.weak : L.no)
  return (
    <section className="pl-step pl-evidence" aria-label={L.title(d.pairs)}>
      <h3>{L.title(d.pairs)}</h3>
      <p className="pl-text">{L.how(d)}</p>
      <p className="pl-text">{L.luck(d)}</p>
      <p className="pl-text">{L.held(d)}</p>
      <div className="fl-table-wrap">
        <table className="fl-table pl-table">
          <thead><tr>{L.cols.map((c, i) => <th key={i} scope="col">{c}</th>)}</tr></thead>
          <tbody>
            {['passed', 'failed', 'all'].map((g) => {
              const r = d.rule[g]
              if (!r?.n) return null
              return (
                <tr key={g}>
                  <td>{L.groups[g]}</td><td>{r.n}</td>
                  <td className={r.median_return > 0 ? 'up' : r.median_return < 0 ? 'down' : ''}>{pairPct(r.median_return)}</td>
                  <td>{r.profitable.toFixed(0)}%</td><td>{r.avg_trades.toFixed(1)}</td><td>{r.stopped.toFixed(0)}%</td>
                  <td>{pairPct(r.median_hold_both)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      <p className="pl-verdict is-weak">{L.lesson(d)}</p>

      {d.strongest?.length > 0 && (
        <>
          <h4 className="pl-h4">{L.topTitle}</h4>
          <p className="pl-muted">{L.topSub}</p>
          <div className="fl-table-wrap">
            <table className="fl-table pl-table pl-top">
              <thead><tr>{L.topCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
              <tbody>
                {d.strongest.map((r) => (
                  <tr key={`${r.a}-${r.b}`}>
                    <td><button type="button" className="pl-link pl-rowlink" onClick={() => onPick?.(r.a, r.b)}>{r.a} ↔ {r.b}</button></td>
                    <td>{zh ? SECTOR_ZH[r.sector] || r.sector : r.sector}</td>
                    <td>{t2(r.learn_t)}</td><td>{t2(r.test_t)}</td><td>{held(r.test)}</td>
                    <td className={r.total_return > 0 ? 'up' : r.total_return < 0 ? 'down' : ''}>{pairPct(r.total_return)}</td>
                    <td>{pairPct(r.hold_both)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <p className="pl-note">{L.note(d)}</p>
    </section>
  )
}
