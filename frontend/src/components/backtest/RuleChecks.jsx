import './ruleBuilder.css'

// Two plain checks under a built rule's result: the same rule on each half of the window, and how many rules the
// reader has tried on this stock in this visit. Both say the same thing: a good-looking back-test is easy to find.

const S = {
  zh: {
    title: (d) => `把这段时间从中间切开（${d}）`,
    cols: ['', '这条规则', '一直拿着', '买入次数'],
    first: '前半段', second: '后半段',
    both: '两段里规则都比“一直拿着”赚得多。这比只在一段里好要可信一些，但仍然只是一只股票、一段历史。',
    neither: '两段里规则都没有赢过“一直拿着”。',
    one: (which) => `规则只在${which}赢过“一直拿着”。只在一段时间里管用的规则，多半是碰上了合适的行情。`,
    none: '两段里规则都一次也没有买入：这段时间其实没有检验到这条规则，表里的数字只是现金利息。',
    half: (idle, busy, won) => `${idle}一次也没有买入，这一段没有检验到规则。有买入的只有${busy}：这一段规则${won ? '比“一直拿着”赚得多' : '没有赢过“一直拿着”'}。只有一段可看，说明不了多少。`,
    tries: (n, code) => `这次在 ${code} 上已经试了 ${n} 条规则。试得越多，越容易碰上一条只是凑巧好看的：从 ${n} 条里挑出最好的那条，不等于找到了规律。`,
  },
  en: {
    title: (d) => `The window cut in the middle (${d})`,
    cols: ['', 'This rule', 'Buy and hold', 'Buys'],
    first: 'First half', second: 'Second half',
    both: 'The rule made more than buying and holding in both halves. That is worth more than winning in one of them, and it is still one stock and one stretch of history.',
    neither: 'The rule did not beat buying and holding in either half.',
    one: (which) => `The rule beat buying and holding in the ${which} only. A rule that works in one stretch has most likely met the market that suits it.`,
    none: 'The rule did not buy once in either half: this window did not really test it, and the figures in the table are cash interest only.',
    half: (idle, busy, won) => `The rule did not buy once in the ${idle}, so that part did not test it. It bought in the ${busy} only, where it ${won ? 'made more than buying and holding' : 'did not beat buying and holding'}. One half is not much to go on.`,
    tries: (n, code) => `${n} rules have been tried on ${code} in this visit. The more you try, the easier it is to hit one that only looks good by chance: picking the best of ${n} is not the same as finding a pattern.`,
  },
}
const pct = (v) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)}%`

export default function RuleChecks({ halves, tries, code, lang }) {
  const zh = lang === 'zh'
  const L = S[zh ? 'zh' : 'en']
  if (!halves && !(tries >= 3)) return null
  const two = halves ? [halves.first, halves.second] : []
  const won = two.map((h) => h.rule > h.hold)
  const buys = two.map((h) => h.buys ?? h.trades)          // a position still open at the half's end counts
  const name = (i) => (zh ? [L.first, L.second][i] : [L.first, L.second][i].toLowerCase())
  // A half in which the rule never bought was cash against the stock, not a test of the rule: say so and judge the other
  const verdict = () => {
    if (!buys[0] && !buys[1]) return L.none
    if (!buys[0] || !buys[1]) { const b = buys[0] ? 0 : 1; return L.half(name(1 - b), name(b), won[b]) }
    return won[0] && won[1] ? L.both : !won[0] && !won[1] ? L.neither : L.one(name(won[0] ? 0 : 1))
  }
  return (
    <section className="rb-halves">
      {halves && (
        <>
          <h3>{L.title(halves.split)}</h3>
          <table>
            <thead><tr>{L.cols.map((c, i) => <th key={i} scope="col">{c}</th>)}</tr></thead>
            <tbody>
              {two.map((h, i) => (
                <tr key={i}>
                  <th scope="row">{[L.first, L.second][i]}</th>
                  <td>{pct(h.rule)}</td>
                  <td>{pct(h.hold)}</td>
                  <td>{buys[i]}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p>{verdict()}</p>
        </>
      )}
      {tries >= 3 && <p>{L.tries(tries, code)}</p>}
    </section>
  )
}
