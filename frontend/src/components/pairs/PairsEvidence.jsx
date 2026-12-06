import { useEffect, useState } from 'react'
import { getPairsEvidence } from '../../api/stockApi'
import { pairPct } from './pairsText'

// Under the pairs lab (US stocks): every large US-listed stock of the site's list paired with its closest
// same-sector peer, the pairs chosen on the first half of the history and traded on the second, a year of learning
// and half a year of trading at a time (backend/services/strategy_evidence.py, rebuilt weekly). One pair is an
// anecdote; this is the count.

const SECTOR_ZH = { Technology: '科技', 'Information Technology': '信息技术', 'Health Care': '医疗保健', Financials: '金融', 'Consumer Discretionary': '非必需消费', Industrials: '工业',
  'Real Estate': '房地产', Energy: '能源', Utilities: '公用事业', Materials: '原材料', 'Consumer Staples': '必需消费', 'Communication Services': '通信服务' }

const worst = (rows, key) => Math.min(...rows.map((r) => r[key]))
const gap = (v) => Math.abs(v).toFixed(1)

const S = {
  zh: {
    title: (n) => `不只看这一对：美股大公司里的 ${n} 对同行业股票`,
    how: (d) => `做法：${d.stocks} 只股票，每只在自己的行业里找出前半段（${d.from} 起，到 ${d.split} 之前）涨跌最同步的那一只，去掉重复的、去掉同一家公司的两种股份之后，共 ${d.pairs} 对。谁和谁配对只看前半段。之后从 ${d.by_period[0].from} 到 ${d.to} 分成 ${d.periods} 个半年（每年 1 月、7 月初换一次），每个半年都是先学一年、再照规则交易半年。`,
    luck: (d) => `${d.pairs} 对 × ${d.periods} 个半年，一共做了 ${d.tests} 次协整检验，通过 ${d.tests_passed} 次（${d.pass_rate}%）。用 5% 的门槛，就算没有一对真的绑在一起，也会有大约 ${d.expected_by_luck} 次碰巧通过。${d.tests_passed <= d.expected_by_luck * 1.2 ? '通过的次数和纯靠运气差不多：从这份数据里，看不出哪些配对是真的绑在一起。' : `比碰运气多出 ${d.tests_passed - d.expected_by_luck} 次。`}`,
    again: (d) => (d.pass_again?.n ? `通过之后呢？这些通过的检验里，紧接着的下一年还通过的占 ${d.pass_again.share}%（所有检验的平均通过率是 ${d.pass_rate}%）${d.pass_again.share < 50 ? '：这一年绑在一起，下一年多半就不是了。' : '。'}` : ''),
    cellTitle: '通过检验的半年，照规则做得更好吗',
    cellCols: ['', '多少个', '有交易的比例', '比现金多赚（平均每半年）', '有交易时赚钱的比例', '有交易时认错离场的比例'],
    cellRows: { passed: '之前一年通过检验的半年', failed: '没通过的半年' },
    portTitle: '把通过检验的配对都做一遍：一个半年一个半年地看',
    portSub: '每个半年里，把钱平均分给所有通过检验的配对（一对都没有就拿现金）。',
    portCols: ['半年', '通过检验的配对', '只做通过的', '每一对都做', '这些股票各买一半拿着'],
    total: (y) => `${y} 个半年合计（复利）`,
    lesson: (d) => {
      const p = d.portfolio
      const first = `只做通过检验的配对，合计 ${pairPct(p.strict)}；同一段时间把钱放在国库券里是 ${pairPct(p.cash)}，把这些股票各买一半拿着是 ${pairPct(p.hold)}。`
      const versus = p.strict <= p.cash ? `照规则做配对，比把钱放在国库券里还少 ${gap(p.cash - p.strict)} 个百分点。`
        : p.strict < p.hold ? `配对规则比国库券多 ${gap(p.strict - p.cash)} 个百分点，比直接拿着股票少 ${gap(p.hold - p.strict)} 个百分点。`
          : `这段时间里，配对规则比拿着股票多 ${gap(p.strict - p.hold)} 个百分点。`
      const calm = `最差的一个半年：配对 ${pairPct(worst(d.by_period, 'strict'))}，拿着股票 ${pairPct(worst(d.by_period, 'hold'))}。配对交易一边买一边卖空，所以大盘涨跌对它影响小：大盘涨的时候它跟不上，跌的时候它也亏得少。`
      return `${first}${versus}${calm}`
    },
    topTitle: '检验期里通过次数最多的 10 对', topSub: '这 10 对是事后挑出来的，只用来看看“比较稳定”的配对长什么样。点一行可以在上面打开这一对。',
    topCols: ['配对', '行业', '前半段的相关性', '通过的半年', '只做通过的', '每个半年都做', '各买一半拿着'],
    of: (k, n) => `${k} / ${n}`,
    note: (d) => `规则：超过 ±${d.settings.entry} 个标准差开仓，回到 0 平仓，超过 ±${d.settings.stop} 认错，半年结束一律平仓；次日收盘成交，每次买卖两边各 ${d.settings.cost_bp / 100}% 成本，卖空的一边按年化 ${d.settings.borrow_pct}% 付借券费${d.cash_rate != null ? `，现金按国库券利率计息（平均每年 ${d.cash_rate}%）` : ''}。${d.skipped?.no_partner ? `有 ${d.skipped.no_partner} 只股票在行业里找不到涨跌相近的同行（相关性低于 ${d.settings.min_corr}），没有配对。` : ''}样本是还在上市的公司，数据截至 ${d.as_of}，每周更新。`,
  },
  en: {
    title: (n) => `Not just this pair: ${n} same-sector pairs of large US-listed stocks`,
    how: (d) => `How: ${d.stocks} stocks, each matched with the stock of its own sector whose daily moves were closest to its own in the first half (from ${d.from} until ${d.split}); ${d.pairs} pairs after removing repeats and two share classes of one company. Who is paired with whom is decided on the first half alone. After that, ${d.by_period[0].from} to ${d.to} is cut into ${d.periods} half-years (a new one each January and July), each traded after a year of learning.`,
    luck: (d) => `${d.pairs} pairs × ${d.periods} half-years make ${d.tests} cointegration tests, of which ${d.tests_passed} pass (${d.pass_rate}%). At the 5% level about ${d.expected_by_luck} would pass by luck even if no pair were truly tied together. ${d.tests_passed <= d.expected_by_luck * 1.2 ? 'The passes are about as many as luck alone would give: this data does not show which pairs, if any, are truly tied together.' : `That is ${d.tests_passed - d.expected_by_luck} more than luck would give.`}`,
    again: (d) => (d.pass_again?.n ? `And after a pass? Of those passes, ${d.pass_again.share}% passed again the year after (the pass rate over all tests is ${d.pass_rate}%)${d.pass_again.share < 50 ? ': tied together this year, most often not the next.' : '.'}` : ''),
    cellTitle: 'Does the rule do better in half-years that passed the test',
    cellCols: ['', 'How many', 'Share with a trade', 'Earned over cash (average per half-year)', 'Made money, when traded', 'Gave up at least once, when traded'],
    cellRows: { passed: 'Half-years after a year that passed', failed: 'Half-years after a year that failed' },
    portTitle: 'Trading every pair that passed, half-year by half-year',
    portSub: 'In each half-year the money is split equally across all pairs that passed the test (cash when none did).',
    portCols: ['Half-year', 'Pairs that passed', 'Only those that passed', 'Every pair', 'Half in each stock, held'],
    total: (y) => `All ${y} half-years, compounded`,
    lesson: (d) => {
      const p = d.portfolio
      const first = `Trading only the pairs that passed made ${pairPct(p.strict)} in all; over the same time Treasury bills made ${pairPct(p.cash)} and holding half in each of these stocks made ${pairPct(p.hold)}. `
      const versus = p.strict <= p.cash ? `Trading pairs by the rule made ${gap(p.cash - p.strict)} points less than Treasury bills. `
        : p.strict < p.hold ? `The pairs rule made ${gap(p.strict - p.cash)} points more than Treasury bills and ${gap(p.hold - p.strict)} points less than simply holding the stocks. `
          : `Over this period the pairs rule made ${gap(p.strict - p.hold)} points more than holding the stocks. `
      const calm = `The worst half-year: pairs ${pairPct(worst(d.by_period, 'strict'))}, holding the stocks ${pairPct(worst(d.by_period, 'hold'))}. A pair is long one stock and short another, so the market’s direction matters little to it: it does not keep up when the market rises and loses little when it falls.`
      return `${first}${versus}${calm}`
    },
    topTitle: 'The 10 pairs that passed most often in the second half', topSub: 'These 10 were picked afterwards, only to show what a fairly stable pair looks like. Click a row to open that pair above.',
    topCols: ['Pair', 'Sector', 'Correlation, first half', 'Half-years passed', 'Only after a pass', 'Every half-year', 'Half in each, held'],
    of: (k, n) => `${k} of ${n}`,
    note: (d) => `Rule: open beyond ±${d.settings.entry} sd, close at 0, give up beyond ±${d.settings.stop}, close everything when the half-year ends; next-day close, ${d.settings.cost_bp / 100}% per leg per trade, ${d.settings.borrow_pct}% a year on the leg sold short${d.cash_rate != null ? `, cash earning the Treasury bill rate (${d.cash_rate}% a year on average)` : ''}. ${d.skipped?.no_partner ? `${d.skipped.no_partner} stocks have no same-sector stock that moves with them (correlation under ${d.settings.min_corr}) and form no pair. ` : ''}The sample is companies still listed; data to ${d.as_of}, rebuilt weekly.`,
  },
}
const share = (v) => (v == null ? '—' : `${v.toFixed(0)}%`)
const pts = (v) => (v == null ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(2)}%`)
const tone = (v) => (v > 0 ? 'up' : v < 0 ? 'down' : '')

export default function PairsEvidence({ lang, onPick }) {
  const zh = lang === 'zh'
  const L = S[zh ? 'zh' : 'en']
  const [d, setD] = useState(null)
  useEffect(() => {
    let live = true
    getPairsEvidence().then((r) => { if (live) setD(r.data) }).catch(() => {})
    return () => { live = false }
  }, [])
  if (!d?.ready || !d.by_period?.length) return null
  return (
    <section className="pl-step pl-evidence" aria-label={L.title(d.pairs)}>
      <h3>{L.title(d.pairs)}</h3>
      <p className="pl-text">{L.how(d)}</p>
      <p className="pl-text">{L.luck(d)} {L.again(d)}</p>

      <h4 className="pl-h4">{L.cellTitle}</h4>
      <div className="fl-table-wrap">
        <table className="fl-table pl-table">
          <thead><tr>{L.cellCols.map((c, i) => <th key={i} scope="col">{c}</th>)}</tr></thead>
          <tbody>
            {['passed', 'failed'].map((g) => {
              const r = d.cells[g]
              if (!r?.n) return null
              return (
                <tr key={g}>
                  <th scope="row">{L.cellRows[g]}</th><td>{r.n}</td><td>{share(r.traded)}</td>
                  <td className={tone(r.mean)}>{pts(r.mean)}</td><td>{share(r.positive)}</td><td>{share(r.stopped)}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <h4 className="pl-h4">{L.portTitle}</h4>
      <p className="pl-muted">{L.portSub}</p>
      <div className="fl-table-wrap">
        <table className="fl-table pl-table">
          <thead><tr>{L.portCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
          <tbody>
            {d.by_period.map((r) => (
              <tr key={r.from}>
                <td>{r.from} → {r.to}</td><td>{r.passed}</td>
                <td className={tone(r.strict)}>{pairPct(r.strict)}</td><td className={tone(r.every)}>{pairPct(r.every)}</td><td className={tone(r.hold)}>{pairPct(r.hold)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="is-main">
              <th scope="row">{L.total(d.by_period.length)}</th><td>{d.tests_passed}</td>
              <td className={tone(d.portfolio.strict)}>{pairPct(d.portfolio.strict)}</td><td className={tone(d.portfolio.every)}>{pairPct(d.portfolio.every)}</td>
              <td className={tone(d.portfolio.hold)}>{pairPct(d.portfolio.hold)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <p className="pl-verdict is-weak">{L.lesson(d)}</p>

      {d.top?.length > 0 && (
        <>
          <h4 className="pl-h4">{L.topTitle}</h4>
          <p className="pl-muted">{L.topSub}</p>
          <div className="fl-table-wrap">
            <table className="fl-table pl-table pl-top">
              <thead><tr>{L.topCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
              <tbody>
                {d.top.map((r) => (
                  <tr key={`${r.a}-${r.b}`}>
                    <td><button type="button" className="pl-link pl-rowlink" onClick={() => onPick?.(r.a, r.b)}>{r.a} ↔ {r.b}</button></td>
                    <td>{zh ? SECTOR_ZH[r.sector] || r.sector : r.sector}</td>
                    <td>{r.corr.toFixed(2)}</td><td>{L.of(r.passed, r.periods)}</td>
                    <td className={tone(r.strict)}>{pairPct(r.strict)}</td><td className={tone(r.every)}>{pairPct(r.every)}</td>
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
