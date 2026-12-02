// Words for the pairs trading lab (PairsLab.jsx). The method is in backend/services/pairs.py.
const pct = (v) => {
  if (v == null) return '—'
  const digits = Math.abs(v).toFixed(1)
  return `${digits === '0.0' ? '' : v > 0 ? '+' : '−'}${digits}%`            // no "−0.0%"
}

// The chance that at least k of n tests pass by luck alone when each passes 5% of the time (unrelated stocks).
// Neighbouring learning years share half their days, so the tests are not quite independent: the page says "about".
export const luckTail = (k, n, p = 0.05) => {
  let below = 0, ways = 1
  for (let i = 0; i < k; i++) { below += ways * p ** i * (1 - p) ** (n - i); ways = ways * (n - i) / (i + 1) }
  return Math.max(0, 1 - below)
}

export const PAIRS = {
  zh: {
    title: '配对交易实验室',
    sub: '配对交易（统计套利）的想法：两只做同样生意的股票，价格会互相拉扯；差距拉大时，买便宜的、卖空贵的，等差距合上。这里用真实价格把它完整检验一遍。',
    pickTitle: '选两只股票', pickSub: '最好是同一行业、做同一门生意的两家公司。',
    with: (a) => `和 ${a} 配对`, classics: '教科书里常用的配对', other: '另一只股票的代码', go: '检验', change: '换一对',
    loading: '正在取两只股票最多十年的价格并计算…',
    errors: { same_stock: '请选两只不同的股票。', too_short: '两只股票共同的交易日不到一年半，没法检验。', no_history: '没取到价格数据，请稍后再试，或换一只股票。', unknown: '没认出这个代码，检查一下再试。', failed: '暂时算不出来，请稍后再试。' },
    step1: '第一步：它们真的绑在一起吗', step2: '第二步：价差现在在哪', step3: '第三步：照规则交易，结果如何',
    how: (d) => `价格从 ${d.from} 到 ${d.to}。做法和学术研究里的一样：每年 1 月和 7 月初，用之前一年的价格学习一次（算对冲比例，做协整检验），接下来的半年照规则交易。每个半年用的参数，只来自它之前的那一年。`,
    verdict: {
      strong: (t, from) => `最近一年（${from} 起）：价差会稳定地回到平均水平（协整检验 t = ${t}，比 1% 的门槛 −3.90 还低）。`,
      yes: (t, from) => `最近一年（${from} 起）：价差会回到平均水平（协整检验 t = ${t}，过了 5% 的门槛 −3.34）。`,
      weak: (t, from) => `最近一年（${from} 起）：价差回归的迹象很弱（协整检验 t = ${t}，只过了 10% 的门槛 −3.04，没过 5% 的 −3.34）。`,
      no: (t, from) => `最近一年（${from} 起）：没有证据表明价差会回到平均水平（协整检验 t = ${t}，没过门槛 −3.04）。两只股票可能只是一起涨跌，差距却越走越远。`,
      unknown: () => '数据不够，做不了协整检验。',
    },
    history: (k, n) => `回头看过去 ${n} 个半年：开始前那一年通过检验（5% 门槛）的有 ${k} 个。`,
    historyNote: (k, n) => (k === 0 ? '一次都没通过：这段历史里，没有证据表明这两只股票的差距会合上。'
      : luckTail(k, n) > 0.1 ? `这和碰运气分不开：用 5% 的门槛检验 ${n} 次，就算两只股票毫无关系，碰巧通过至少 ${k} 次的机会也有约 ${Math.round(luckTail(k, n) * 100)}%。`
        : k / n < 0.6 ? '这比碰运气多，但通过和没通过交替出现：这种关系时有时无，上一年成立，不代表下一年还成立。'
          : '大多数时候都通过：在这段历史里，这是一对比较稳定的配对。'),
    corrNote: (c) => `最近一年的相关性是 ${c}。相关性说的是“每天是不是一起涨跌”；协整说的是“差距会不会合上”。配对交易要的是后者，相关性高并不够。`,
    periodCols: ['半年', '之前一年的 t 值', '检验', '对冲比例', '交易笔数', '这半年照规则做'],
    pass: { strong: '通过', yes: '通过', weak: '没通过（偏弱）', no: '没通过', unknown: '—' },
    periodsNote: '“没通过”的半年，有纪律的做法不交易；最后一列是如果照做会怎样。',
    showAll: (n) => `显示全部 ${n} 个半年`, showLess: '只看最近几个',
    facts: { corr: '最近一年的日涨跌相关性', beta: '对冲比例（这半年在用）', betaNote: (a, b, beta) => `买 1 元 ${a}，卖空 ${beta} 元 ${b}`, betaNeg: '方向相反，构不成配对', half: '差距减半要多久', halfDays: (d) => `约 ${d} 个交易日`, halfNone: '看不出回归', z: '现在的价差', zNote: (z, a) => (Math.abs(z) < 0.3 ? '基本在平均水平' : z > 0 ? `${a} 相对偏贵 ${Math.abs(z).toFixed(1)} 个标准差` : `${a} 相对偏便宜 ${Math.abs(z).toFixed(1)} 个标准差`) },
    chartPrices: '两只股票的价格（起点都记作 100）', chartZ: '价差（z 值）：离平均水平几个标准差', chartEquity: '从第一个交易的半年起，100 元变成多少',
    legendStrict: '只在通过检验时交易', legendEvery: '每个半年都交易', legendHold: '两只各买一半拿着', entry: '开仓', learnArea: '第一个学习期',
    bandsNote: '虚线是 ±2（开仓）和 ±4（认错离场），实线是 0（平仓）。灰色的半年，之前一年没通过检验。每个半年的 z 值用它自己的参数算，所以交界处会跳一下；超出 ±8 的部分不画。',
    rule: (r) => `规则：每个半年（1 月初、7 月初）开始前，用之前一年（${r.learn_days} 个交易日）的价格重新算对冲比例、价差的平均水平和波动，这半年里固定不变。价差超过 ±${r.entry} 个标准差开仓，回到 0 平仓，超过 ±${r.stop} 认错离场，半年结束时一律平仓。信号出现后第二天收盘成交，每次买卖两边各扣 ${r.cost_bp / 100}% 的成本，卖空的那一边按年化 ${r.borrow_pct}% 付借券费。${r.cash_rate != null ? `账户里的现金按同期美国国库券利率计息（平均每年 ${r.cash_rate}%）。` : ''}`,
    notTradable: '每个学习期算出来的对冲比例都是负的：这两只股票方向相反，构不成“买一只、卖空另一只”的配对，所以没有交易。',
    wayCols: ['做法', '交易笔数', '总收益', '年化', '最大回撤', '有仓位的时间'],
    ways: { strict: (k, n) => `有纪律：只在通过检验的 ${k} 个半年交易（共 ${n} 个）`, every: '每个半年都交易', hold: '两只各买一半，一直拿着', cash: '什么都不做，钱放在国库券里' },
    years: (y) => `以下是 ${y.toFixed(1)} 年的结果。`,
    cashNote: '没有仓位的时候，钱按国库券利率收利息，所以一笔交易不做也有收益。',
    noPass: '没有一个半年通过检验，按纪律一笔都不该做。下面的交易明细只是演示：如果每个半年都硬做，会发生什么。',
    detail: (s) => (s.closed ? `平仓的 ${s.closed} 笔里 ${s.wins} 笔赚钱，${s.stopped} 笔因为差距继续拉大而认错离场，${s.period_end} 笔拿到半年结束时被平仓；平均持有 ${s.avg_days} 个交易日。` : '价差没有走到开仓线，一笔交易都没有。'),
    tradesOf: { strict: '最近的交易（只在通过检验的半年）', every: '最近的交易（每个半年都做）' },
    cols: ['方向', '开仓', '平仓', '持有天数', '盈亏', '结果'],
    side: { long_a: (a, b) => `买 ${a} / 卖空 ${b}`, short_a: (a, b) => `卖空 ${a} / 买 ${b}` },
    reason: { converged: '差距合上', stopped: '认错离场', period_end: '半年到期', open: '还没平仓' },
    readTitle: '看这个结果之前',
    read: [
      '配对交易要卖空。大多数学生和普通账户做不了卖空。这里按年化 1% 算了借券费，价格也含分红（卖空的人要替别人付分红）；难借的股票，借券费会贵得多。',
      '协整检验只用一年的数据，把握有限：真正绑在一起的两只股票也可能通不过；毫无关系的两只，大约每 20 次会碰巧通过 1 次。“通过”是一条线索，不是保证。',
      '一对股票只是一个例子，不是证据。换一对、换一段时间，结论可能完全相反；美股页面下方有几百对配对的统计。',
      '“过去绑在一起”经常会断：公司并购、换管理层、行业变化都会让差距一去不回。认错线和“每半年重新学一次”就是为这种情况准备的。',
      '这是 1980 年代就公开的方法，容易赚的钱早被机构用更快的系统赚走了。它值得学，是因为它把“相对价值”“均值回归”“样本外检验”讲得很清楚。',
    ],
    foot: '仅供学习，不是投资建议。价格为复权日线，数据可能有延迟或错误。“学一年、做半年”的安排来自 Gatev、Goetzmann 和 Rouwenhorst（2006）的研究。',
    openFromRating: '在配对实验室里看',
  },
  en: {
    title: 'Pairs trading lab',
    sub: 'The idea of pairs trading (statistical arbitrage): two companies in the same business pull on each other’s prices; when the gap widens, buy the cheap one, sell the dear one short and wait for the gap to close. Here it is tested from start to finish on real prices.',
    pickTitle: 'Choose two stocks', pickSub: 'Best with two companies in the same industry and the same line of business.',
    with: (a) => `Pair with ${a}`, classics: 'Pairs the textbooks use', other: 'The other stock’s ticker', go: 'Test', change: 'Another pair',
    loading: 'Fetching up to ten years of prices for both and computing…',
    errors: { same_stock: 'Choose two different stocks.', too_short: 'The two stocks share less than a year and a half of trading days: too little to test.', no_history: 'No price data came back. Try again later, or another stock.', unknown: 'That ticker was not recognised.', failed: 'Could not compute it right now. Try again later.' },
    step1: 'Step 1: are they really tied together', step2: 'Step 2: where the spread is now', step3: 'Step 3: trading the rule, and the result',
    how: (d) => `Prices from ${d.from} to ${d.to}. The method is the one academic studies use: at the start of each January and July, learn on the year of prices before it (the hedge ratio and a cointegration test), then trade the rule for that half-year. Each half-year’s parameters come only from the year before it.`,
    verdict: {
      strong: (t, from) => `The latest year (from ${from}): the spread reliably returned to its average (cointegration test t = ${t}, beyond the 1% bar of −3.90).`,
      yes: (t, from) => `The latest year (from ${from}): the spread returned to its average (cointegration test t = ${t}, past the 5% bar of −3.34).`,
      weak: (t, from) => `The latest year (from ${from}): the pull back was weak (cointegration test t = ${t}: past the 10% bar of −3.04, short of the 5% bar of −3.34).`,
      no: (t, from) => `The latest year (from ${from}): no evidence that the spread returns to its average (cointegration test t = ${t}, short of −3.04). The two may rise and fall together while the gap keeps drifting.`,
      unknown: () => 'Too little data for the cointegration test.',
    },
    history: (k, n) => `Looking back over ${n} half-years: in ${k} of them the year before passed the test (5% level).`,
    historyNote: (k, n) => (k === 0 ? 'It never passed: this history gives no evidence that the gap between these two closes.'
      : luckTail(k, n) > 0.1 ? `That cannot be told apart from luck: with a 5% bar and ${n} tests, two unrelated stocks would pass at least ${k === 1 ? 'once' : `${k} times`} with a chance of about ${Math.round(luckTail(k, n) * 100)}%.`
        : k / n < 0.6 ? 'That is more than luck would give, but passes and failures alternate: the relationship comes and goes, and holding last year is no promise for the next.'
          : 'It passed most of the time: over this history the pair was fairly stable.'),
    corrNote: (c) => `The correlation over the latest year is ${c}. Correlation says whether they rise and fall on the same days; cointegration says whether the gap closes. Pairs trading needs the second, and a high correlation is not enough.`,
    periodCols: ['Half-year', 't of the year before', 'Test', 'Hedge ratio', 'Trades', 'Trading the rule'],
    pass: { strong: 'passed', yes: 'passed', weak: 'failed (weak)', no: 'failed', unknown: '—' },
    periodsNote: 'In a half-year marked “failed” the disciplined way does not trade; the last column shows what trading anyway would have done.',
    showAll: (n) => `Show all ${n} half-years`, showLess: 'Latest only',
    facts: { corr: 'Correlation of daily moves, latest year', beta: 'Hedge ratio (in use this half-year)', betaNote: (a, b, beta) => `$1 of ${a} against $${beta} of ${b} sold short`, betaNeg: 'opposite directions: not a pair', half: 'Time for a gap to halve', halfDays: (d) => `about ${d} trading days`, halfNone: 'no pull back visible', z: 'The spread now', zNote: (z, a) => (Math.abs(z) < 0.3 ? 'about at its average' : z > 0 ? `${a} is ${Math.abs(z).toFixed(1)} sd rich` : `${a} is ${Math.abs(z).toFixed(1)} sd cheap`) },
    chartPrices: 'The two prices (both start at 100)', chartZ: 'The spread (z): standard deviations from its average', chartEquity: 'What $100 became from the first traded half-year',
    legendStrict: 'Trading only after a pass', legendEvery: 'Trading every half-year', legendHold: 'Half in each, held', entry: 'Entry', learnArea: 'First learning year',
    bandsNote: 'Dashed lines: ±2 (open) and ±4 (give up); solid line: 0 (close). In a grey half-year the year before failed the test. Each half-year’s z uses its own parameters, so the line jumps at the joins; values beyond ±8 are not drawn.',
    rule: (r) => `The rule: before each half-year (from the first trading day of January and of July) the hedge ratio and the spread’s average and size are worked out again from the year before (${r.learn_days} trading days) and kept fixed for the half-year. Open beyond ±${r.entry} sd, close at 0, give up beyond ±${r.stop}, and close everything when the half-year ends. Trades at the next day’s close after a signal; each buy or sell costs ${r.cost_bp / 100}% on both legs, and the leg sold short pays ${r.borrow_pct}% a year to borrow the shares.${r.cash_rate != null ? ` Cash in the account earns the US Treasury bill rate of the time (${r.cash_rate}% a year on average).` : ''}`,
    notTradable: 'The hedge ratio came out negative in every learning year: the two move in opposite directions, so there is no “buy one, short the other” pair and nothing was traded.',
    wayCols: ['Way of trading', 'Trades', 'Total return', 'A year', 'Maximum drawdown', 'Time in a position'],
    ways: { strict: (k, n) => `Disciplined: only the ${k} half-years that passed (of ${n})`, every: 'Every half-year', hold: 'Half in each stock, held', cash: 'Doing nothing: Treasury bills' },
    years: (y) => `Results over ${y.toFixed(1)} years.`,
    cashNote: 'With no position open the money earns the Treasury bill rate, so there is a return even without a single trade.',
    noPass: 'No half-year passed the test, so by the rules nothing should have been traded. The trades below only show what trading every half-year anyway would have done.',
    detail: (s) => (s.closed ? `Closed trades: ${s.closed}. Made money: ${s.wins}. Given up as the gap kept widening: ${s.stopped}. Closed because the half-year ended: ${s.period_end}. Average holding: ${s.avg_days} trading days.` : 'The spread never reached the entry line: no trades.'),
    tradesOf: { strict: 'Latest trades (only half-years that passed)', every: 'Latest trades (every half-year)' },
    cols: ['Direction', 'Opened', 'Closed', 'Days held', 'Gain / loss', 'Outcome'],
    side: { long_a: (a, b) => `Buy ${a} / short ${b}`, short_a: (a, b) => `Short ${a} / buy ${b}` },
    reason: { converged: 'gap closed', stopped: 'given up', period_end: 'half-year ended', open: 'still open' },
    readTitle: 'Before reading the result',
    read: [
      'Pairs trading needs short selling, which most student and ordinary accounts cannot do. A borrowing fee of 1% a year is counted here, and prices include dividends (a short seller pays them); hard-to-borrow shares cost far more.',
      'A cointegration test on one year of data is not powerful: two stocks that really are tied together can fail it, and two unrelated ones pass about one time in twenty by luck. A pass is a clue, not a guarantee.',
      'One pair is an example, not evidence. Another pair or another period can say the opposite; under the US lab there is a count over hundreds of pairs.',
      '“Tied together in the past” often breaks: a merger, new management or a change in the industry can open a gap for good. The give-up line and learning again every half-year exist for that.',
      'The method has been public since the 1980s and the easy money went long ago to institutions with faster systems. It is worth learning because it makes relative value, mean reversion and out-of-sample testing concrete.',
    ],
    foot: 'For learning only, not investment advice. Prices are adjusted daily closes and may be late or wrong. Learning for a year and trading for half a year follows Gatev, Goetzmann and Rouwenhorst (2006).',
    openFromRating: 'Open in the pairs lab',
  },
}

export const pairsStrings = (lang) => PAIRS[lang === 'zh' ? 'zh' : 'en']
export { pct as pairPct }
