// Words for the portfolio risk card (PortfolioRisk.jsx): the desk's model portfolio and the journal's real holdings.
// The numbers come from services/portfolio_mc.py; nothing here is a forecast or advice.
const minus = (v) => `${v < 0 ? '−' : ''}${Math.abs(v)}`        // the same minus sign as the figures on the card
const one = (v) => Number(v).toFixed(1)                                 // calibration percentages: always one decimal
export const plain = (v, digits = 2) => { const t = Math.abs(v).toFixed(digits); return `${v < 0 && +t !== 0 ? '−' : ''}${t}` }   // a number with that minus sign, never "−0.00"

export const RISK = {
  zh: {
    title: { model: '组合风险（蒙特卡洛模拟）', account: '我的持仓风险（蒙特卡洛模拟）' },
    sub: {
      model: (n, paths) => `把模型现在选的 ${n} 只股票各买一份、拿着不动，模拟 ${paths.toLocaleString('en-US')} 种未来。给的是范围，不是预测。`,
      account: (paths) => `按你现在的持仓和现金比例，模拟 ${paths.toLocaleString('en-US')} 种未来。给的是范围，不是预测。`,
    },
    k1: '一年后的坏情况', k1note: '20 次里最差的那 1 次', k2: '年内最深回撤的坏情况', k2note: '从高点跌下来最多多少',
    k3: '一年后亏钱的可能', k3note: (mid) => `中间情况 ${mid}`,
    basis: { now: (cash) => `按趋势规则现在的仓位算：${100 - cash}% 股票，${cash}% 现金`, full: '按全部买成股票算', account: (cash) => (cash ? `含 ${cash}% 现金` : '全部是股票') },
    chartLabel: '未来一年组合价值的可能范围', axisMonths: (n) => `${n} 个月`,
    chartNote: '深色带：一半的情况落在里面；浅色带：九成的情况落在里面；线：中间情况。',
    months: { 21: '1 个月', 63: '3 个月', 126: '6 个月', 252: '12 个月' },
    hzCols: ['多久以后', '坏情况', '一般范围（一半的情况）', '中间', '好情况'],
    cmpTitle: '和别的拿法比（一年后）',
    cmpCols: ['', '坏情况', '中间', '好情况', '年内最深回撤（坏情况）', '亏钱的可能'],
    rows: { now: (cash) => `模型 ${100 - cash}% + 现金 ${cash}%（现在）`, full: '模型 50 只，全部买入', index: '只买大盘指数', account: '我的持仓', spy: '只买标普 500（SPY）' },
    stressTitle: '历史压力测试：同样这些股票放回当年',
    stressSub: {
      model: () => '不靠模拟，直接看当年的真实价格。今天这 50 只都是活过那几年的公司，所以这个结果只会偏乐观。',
      account: (g) => `不靠模拟，直接看当年的真实价格（按现在的持仓比例）。价格记录只有十年，所以 2008 年那一行是估算：看每只股票在大盘大跌的日子里跟着跌多少（不低于它近三年的 β），再套上当年大盘的跌幅。${g?.error ? `这种估算在真实的 2008 年上检验过：按现在的集中程度（相当于 ${g.effective_holdings} 只股票平分），估算和实际平均相差 ${g.error} 个百分点，十次里有一次实际比估算还深 ${g.deeper} 个点以上。` : ''}`,
    },
    stressCols: ['那一次', '这个组合最深跌了', '大盘最深跌了', '当时已上市'],
    stressName: { gfc_2008: '2008 金融危机', covid_2020: '2020 疫情崩盘', bear_2022: '2022 熊市' },
    stressOf: (a, b) => `${a} / ${b} 只`, stressNone: '当时上市的太少，没法算', estimateTag: '（估算）', estimateNote: (b) => `按危机时的 β ${b} 估算`,
    shareTitle: '谁给组合带来的风险最多',
    shareSub: { model: (w, cash) => `每只股票占 ${w}% 的钱${cash ? `，另外 ${cash}% 是现金` : ''}。"占坏情况"是指：在最差的 5% 的年份里，亏的钱有多少来自它。`, account: () => '"占坏情况"是指：在最差的 5% 的年份里，亏的钱有多少来自它。比"占资金"高很多，说明它的风险比它的仓位大。' },
    shareCols: ['股票', '占资金', '占坏情况', '跟大盘的幅度（β）', '年波动'],
    shortHistory: '上市不久，按高风险估算',
    spread: (avg, port, corr) => `单只股票平均年波动 ${avg}%，放在一起是 ${port}%：分散确实有用。${corr >= 0.3 ? `但股票之间平均相关 ${plain(corr)}，大盘一跌它们还是会一起跌。` : `这三年里它们的平均相关只有 ${plain(corr)}，平时各走各的；可是到了危机，股票往往一起跌，分散的效果会比平时差。`}`,
    calTitle: '这些范围准不准',
    calMarket: (m) => `大盘那一部分用的波动率模型，另外在 ${m.years} 年的 ${m.starts.toLocaleString('en-US')} 个月末起点上单独检验过（美国全部上市股票的日收益，每次只给它当时已有的历史）：九成区间在 1 个月和 12 个月装住了 ${one(m.h['21'].in90)}% 和 ${one(m.h['252'].in90)}%，一年的“坏情况”被跌破 ${one(m.h['252'].below5)}%，年内最深回撤超出“坏情况”的有 ${one(m.worst_drop_beyond_bad_case)}%。`,
    calSmall: (m) => `只有几只股票的小组合也回放过：同样这些年里随机抽的 ${m.portfolios.toLocaleString('en-US')} 个组合，每个 3 到 12 只股票、仓位不平均。一年的“坏情况”实际被跌破 ${one(m.h['252'].below5)}%，年内最深回撤超出“坏情况”的有 ${one(m.worst_drop_beyond_bad_case)}%（理想都是 5%）；九成区间在 12 个月装住了 ${one(m.h['252'].in90)}%。`,
    cal: (c) => `用模型的 50 只股票组合在 ${c.years} 年里 ${c.starts} 个起点回放检验过：九成区间在 1 个月、3 个月、12 个月实际装住了 ${one(c.h['21'].in90)}%、${one(c.h['63'].in90)}%、${one(c.h['252'].in90)}% 的真实结果（理想是 90%）；一年的“坏情况”本该只有 5% 的年份被跌破，实际是 ${one(c.h['252'].below5)}%；年内最深回撤超出“坏情况”的有 ${one(c.worst_drop_beyond_bad_case)}%（理想 5%）。${c.h['252'].in50 ? `“一半的情况”那条深色带偏宽：12 个月时实际有 ${one(c.h['252'].in50)}% 的结果落在里面。` : ''}大盘那一部分记住了 1998 年以来的全部历史，所以以前的危机在模拟里仍然可能发生；每只股票跟大盘的幅度，不低于它在过去十年大盘大跌的日子里的表现，近三年没怎么动的股票不会被当成抗跌。${c.crisis_2008 ? `最难的还是 2008 年：实际跌了约 ${Math.abs(c.crisis_2008.real)}%，模拟的坏情况是 ${minus(c.crisis_2008.simulated_from)}% 到 ${minus(c.crisis_2008.simulated_to)}%。所以` : ''}“坏情况”不是底线，真正的危机可以更糟：上面的历史压力测试就是为这个准备的。`,
    foot: '风险计算里每只股票都用同一个长期预期收益（每年约 10%），不因为过去涨得多就算它更安全。这是风险的估计，不是收益的承诺。',
    loading: '正在模拟…', empty: '还没有持仓，记下第一笔买入后这里会显示组合风险。', failed: '暂时算不出来，请稍后再试。',
  },
  en: {
    title: { model: 'Portfolio risk (Monte Carlo simulation)', account: 'Risk of my holdings (Monte Carlo simulation)' },
    sub: {
      model: (n, paths) => `Buy the model's current ${n} stocks in equal parts and hold them: ${paths.toLocaleString('en-US')} simulated futures. A range, not a forecast.`,
      account: (paths) => `Your holdings and cash as they stand today: ${paths.toLocaleString('en-US')} simulated futures. A range, not a forecast.`,
    },
    k1: 'Bad case after a year', k1note: 'the worst 1 in 20', k2: 'Bad case for the deepest drop', k2note: 'largest fall from a high inside the year',
    k3: 'Chance of a loss after a year', k3note: (mid) => `middle case ${mid}`,
    basis: { now: (cash) => `At the trend rule's current position: ${100 - cash}% stocks, ${cash}% cash`, full: 'Fully invested in stocks', account: (cash) => (cash ? `Includes ${cash}% cash` : 'All in stocks') },
    chartLabel: 'Possible range of the portfolio’s value over the next year', axisMonths: (n) => `${n} mo`,
    chartNote: 'Dark band: half of the cases fall inside; light band: nine in ten; line: the middle case.',
    months: { 21: '1 month', 63: '3 months', 126: '6 months', 252: '12 months' },
    hzCols: ['After', 'Bad case', 'Usual range (half the cases)', 'Middle', 'Good case'],
    cmpTitle: 'Compared with other ways to hold (after a year)',
    cmpCols: ['', 'Bad case', 'Middle', 'Good case', 'Deepest drop (bad case)', 'Chance of a loss'],
    rows: { now: (cash) => `Model ${100 - cash}% + cash ${cash}% (now)`, full: 'Model, 50 stocks, fully invested', index: 'The large-cap index alone', account: 'My holdings', spy: 'The S&P 500 alone (SPY)' },
    stressTitle: 'Stress test: the same stocks put back into past crashes',
    stressSub: {
      model: () => 'No simulation, the real prices of those years. Today’s 50 are companies that survived them, so this can only flatter.',
      account: (g) => `No simulation, the real prices of those years at today’s weights. Prices go back ten years, so the 2008 row is an estimate: how hard each holding fell on the market’s worst days (never less than its three-year β), applied to the index’s fall of that time.${g?.error ? ` The method was checked on the real 2008: for money spread like this (the same as ${g.effective_holdings} equal holdings) the estimate was off by ${g.error} points on average, and one time in ten the real drop was more than ${g.deeper} points deeper.` : ''}`,
    },
    stressCols: ['Episode', 'This portfolio’s deepest drop', 'The market’s deepest drop', 'Listed at the time'],
    stressName: { gfc_2008: '2008 financial crisis', covid_2020: '2020 COVID crash', bear_2022: '2022 bear market' },
    stressOf: (a, b) => `${a} of ${b}`, stressNone: 'too few were listed then', estimateTag: ' (estimate)', estimateNote: (b) => `from a crisis β of ${b}`,
    shareTitle: 'Which holdings carry the most risk',
    shareSub: { model: (w, cash) => `Each stock is ${w}% of the money${cash ? `, and ${cash}% is cash` : ''}. "Share of bad cases" is how much of the loss in the worst 5% of years comes from it.`, account: () => '"Share of bad cases" is how much of the loss in the worst 5% of years comes from it. Far above its share of the money means its risk is larger than its position.' },
    shareCols: ['Stock', 'Share of money', 'Share of bad cases', 'Moves with the market (β)', 'Yearly volatility'],
    shortHistory: 'recently listed, counted as high risk',
    spread: (avg, port, corr) => `One stock on its own swings about ${avg}% a year; held together they swing ${port}%: spreading helps. ${corr >= 0.3 ? `But their average correlation is ${plain(corr)}: when the market falls they still fall together.` : `Their average correlation over these three years is only ${plain(corr)}, so day to day they go their own ways; in a crisis stocks tend to fall together, and spreading helps less than in calm times.`}`,
    calTitle: 'How honest are these ranges',
    calMarket: (m) => `The volatility model of the market part was also tested on its own from ${m.starts.toLocaleString('en-US')} month-ends over ${m.years} (the daily return of every US-listed stock, each time with only the history it would have had): the nine-in-ten band held ${one(m.h['21'].in90)}% and ${one(m.h['252'].in90)}% at 1 and 12 months, the one-year “bad case” was breached ${one(m.h['252'].below5)}% of the time, and the deepest drop went beyond its bad case ${one(m.worst_drop_beyond_bad_case)}% of the time.`,
    calSmall: (m) => `Small portfolios were replayed too: ${m.portfolios.toLocaleString('en-US')} random ones over the same years, 3 to 12 stocks each with uneven weights. Their one-year “bad case” was breached ${one(m.h['252'].below5)}% of the time and the deepest drop went beyond its bad case ${one(m.worst_drop_beyond_bad_case)}% of the time (ideal 5% for both); the nine-in-ten band held ${one(m.h['252'].in90)}% at 12 months.`,
    cal: (c) => `Replayed on the model’s 50-stock portfolio from ${c.starts} start dates over ${c.years}: the nine-in-ten band held ${one(c.h['21'].in90)}%, ${one(c.h['63'].in90)}% and ${one(c.h['252'].in90)}% of real outcomes at 1, 3 and 12 months (ideal 90%); the one-year “bad case” should be breached in 5% of years and was in ${one(c.h['252'].below5)}%; the deepest drop went beyond its bad case in ${one(c.worst_drop_beyond_bad_case)}% (ideal 5%). ${c.h['252'].in50 ? `The dark “half of the cases” band is too wide: at 12 months ${one(c.h['252'].in50)}% of real outcomes fell inside it. ` : ''}The market part remembers everything since 1998, so the crashes of earlier years stay possible in the simulation; and each stock moves with the market at least as hard as it did on the market’s worst days of the last ten years, so a stock that sat still for three years is not taken to be crash-proof. ${c.crisis_2008 ? `2008 is still the hardest: the real drop was about ${Math.abs(c.crisis_2008.real)}%, the simulated bad case ${minus(c.crisis_2008.simulated_from)}% to ${minus(c.crisis_2008.simulated_to)}%. So the` : 'The'} “bad case” is not a floor; a real crisis can be worse, which is what the stress test above is for.`,
    foot: 'Every stock gets the same long-run expected return here (about 10% a year); a stock is not counted as safer for having risen. This estimates risk; it promises no return.',
    loading: 'Simulating…', empty: 'No holdings yet. After your first recorded buy the portfolio’s risk appears here.', failed: 'Could not compute it right now. Try again later.',
  },
}

export const riskStrings = (lang) => RISK[lang === 'zh' ? 'zh' : 'en']

export const signedPct = (x, digits = 1) => (x == null || !Number.isFinite(Number(x)) ? '—' : `${x > 0 ? '+' : x < 0 ? '−' : ''}${Math.abs(x).toFixed(digits)}%`)
