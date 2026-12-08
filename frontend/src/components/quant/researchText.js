// Words for the research record (signals.json → research_log, research/trial_log.py): every logged trial sorted
// into the experiment it belonged to, what it showed and what was decided. The figures come from the log.
import { sg } from './deskText'

const pct = (v) => `${v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)}%`
const all = (f, keys) => keys.every((k) => Number.isFinite(f?.[k]))

// which figures a result sentence needs: without them the cell shows a dash
export const NEEDS = {
  new_factors: ['old', 'new'], risk_layer: ['base', 'base_drop', 'trend', 'trend_drop', 'inv_vol', 'inv_vol_drop', 'vol_target', 'vol_target_drop'],
  index_trend: ['cagr', 'drop'], short_interest: ['dev_t', 'later_t'], optimiser: ['enhanced', 'concentrated'],
  mid_cap: ['gap', 'with_trend'], timing: ['ma_t', 'pair_t', 'ma_filter', 'pair_filter'], size_matched: ['te', 'te_now'],
}
export const complete = (e) => all(e.figures, NEEDS[e.key] || [])

export const RT = {
  zh: {
    title: '研究记录：试过什么，留下了什么',
    sub: '每一次用历史数据比较方案，都记进一份只增不减的日志。试得越多，碰巧好看的可能越大，所以这份记录和结果本身一样重要。',
    cols: ['试了什么', '结果（2005–2020 年，只用开发期的数据）', '结论'],
    what: {
      factors: '单项因子：逐个检验哪些指标能把之后涨得多和涨得少的股票分开',
      new_factors: '再加一批新因子：内部人买卖、机构持仓变化、接近 52 周高点、行业动量、剔除大盘后的动量、股东回报、盈利稳定性、财报后的股价反应',
      risk_layer: '给 50 只加风险控制：按波动分配资金、行业上限 25%、目标波动 15%、趋势规则，以及它们的组合',
      index_trend: '不选股，只对指数用趋势规则：指数低于 10 个月均线的月份持有现金',
      short_interest: '做空比例（FINRA 公开数据，2018 年起）能不能帮助选股',
      optimiser: '机构式的组合优化（风险模型加优化器）：贴近指数的“增强版”和集中持股版',
      mid_cap: '同一套规则用到中盘股（按成交额排第 1001–3000 名）',
      timing: '两个价格信号：50/200 日均线，和“配对价差”（跟最相近的同行业股票比）',
      size_matched: '不押公司大小的买法：按大盘的大小分布分 5 段，每段买 10 只',
    },
    result: {
      factors: (x) => `检验了 ${x.tested} 个，现在的排名用其中 ${x.in_use} 个（估值、盈利质量、少发新股）`,
      new_factors: (f) => `50 只组合每年比大盘：只用原来的因子 ${sg(f.old, 2)} 个点，加上新因子 ${sg(f.new, 2)} 个点`,
      risk_layer: (f) => `什么都不加：每年 ${f.base}%，最大跌幅 ${pct(f.base_drop)}。加趋势规则：${f.trend}%，${pct(f.trend_drop)}。按波动分配：${f.inv_vol}%，${pct(f.inv_vol_drop)}。目标波动：${f.vol_target}%，${pct(f.vol_target_drop)}`,
      index_trend: (f, day) => `每年 ${f.cagr}%，最大跌幅 ${pct(f.drop)}${day ? `。后来的审计按每天的数据重算：只要换一个检查日，最大跌幅就在 ${pct(day.drop[1])} 到 ${pct(day.drop[0])} 之间${Number.isFinite(day.index) ? `（指数自己 ${pct(day.index)}）` : ''}` : ''}`,
      short_interest: (f) => `和之后涨跌的关系：2018–2020 年 t ${sg(f.dev_t, 2)}，2020 年 11 月以后 t ${sg(f.later_t, 2)}（后一段不是留出来检验的数据）`,
      optimiser: (f) => `每年比大盘：增强版 ${sg(f.enhanced, 2)} 个点，集中版 ${sg(f.concentrated, 2)} 个点`,
      mid_cap: (f) => `50 只中盘组合每年比中盘指数 ${sg(f.gap, 2)} 个点；加趋势规则 ${sg(f.with_trend, 2)} 个点`,
      timing: (f) => `信号本身 t ${sg(f.ma_t, 2)} 和 ${sg(f.pair_t, 2)}（门槛是 2）；当作买入前的过滤条件，每年比不加 ${sg(f.ma_filter, 2)} 和 ${sg(f.pair_filter, 2)} 个点`,
      size_matched: (f) => `和大盘的差距从每年 ${f.te_now.toFixed(1)}% 降到 ${f.te.toFixed(1)}%，回报分不出高低；但每笔都付换汇费时，输给“一部分钱照规则、其余买指数”的混合，超过了事先定的界线`,
    },
    verdict: { kept: '在用', not_adopted: '未采用', partly: '部分采用', replaced: '采用后已替换', info: '仅作参考' },
    why: {
      factors: '排名只用通过检验的这几个',
      new_factors: '加了反而更差，一个都没进排名',
      risk_layer: '留下趋势规则，作为第二条规则；“按波动分配 + 行业上限 + 趋势”进了最后检验的四种用法；目标波动没有采用',
      index_trend: '2026-11-25 改成把钱分五份、在五个不同的交易日检查，去掉“恰好哪天检查”的运气',
      short_interest: '没进排名；做空比例 ≥10% 的股票在名单里标出来，当风险提示',
      optimiser: '组合的构造改变的是风险的形状，没有带来更多回报',
      mid_cap: '因子在中盘更明显，但做成 50 只组合后没有赢过指数',
      timing: '没进规则；在单只股票评级旁边作为参考显示',
      size_matched: '规则不变；详情在“这 50 只押了什么”一栏',
    },
    runs: (e) => (e.repeats > 0 ? `运行 ${e.runs} 次，其中 ${e.repeats} 次是重复测量` : `运行 ${e.runs} 次`),
    other: '还没有写说明的试验',
    foot: (t) => `日志里一共 ${t.runs} 次运行，是 ${t.candidates} 个不同的方案；另外 ${t.repeats} 次是把同一个方案再量一遍（改了现金利息的记法、原样重跑，或把规则本身当基准再量）。重复的也计进 ${t.runs}，宁可多算。`,
    outside: '不在这个数里的有五件事。① 2020 年 11 月以后那段数据：四种用法定下来以后检验过一次；之后的重算（现金利息的记法、审计）和描述（评级、证据统计）没有用来挑方案。② 趋势规则改成分五份检查：是看过两段数据按检查日分开的结果以后做的改动，取的是五天的平均，没有调参数，也没有另留数据检验。③ 风险模拟（蒙特卡洛）的校准：那是风险工具，不参与选股。④ 图表视图里支撑压力位的检验：方法和数字在看到任何结果之前定下，只跑一次，用的是公开行情；它只用来说明图上的线，不是候选的交易规则。⑤ 策略广场：把成绩单上那几条固定的规则放到每只大盘股和每个币上排名，再和运气基准比。方法和数字也是先定下的，用的是公开行情，行情更新后会重新生成；它只用来看，不从里面挑规则。',
    tried: (t) => `到现在，日志里记了 ${t.runs} 次试验运行，是 ${t.candidates} 个不同的方案。留下来的是现在的选股规则和趋势规则；其余的没有通过事先定的标准，或者只作为参考显示。试得越多，碰巧好看的可能越大，所以上面的数字要带着这一点来看。`,
  },
  en: {
    title: 'Research record: what was tried and what stayed',
    sub: 'Every comparison on past data goes into a log that only grows. The more is tried, the likelier something looks good by chance, so this record matters as much as the results.',
    cols: ['What was tried', 'Result (2005–2020, development data only)', 'Decision'],
    what: {
      factors: 'Single factors: testing one measure at a time for whether it separates later winners from later losers',
      new_factors: 'A batch of new factors: insider trades, change in institutional holders, nearness to the 52-week high, industry momentum, momentum net of the market, shareholder yield, earnings stability, the price reaction to earnings',
      risk_layer: 'Risk controls on the 50: weights by volatility, a 25% sector cap, a 15% volatility target, the trend rule, and combinations of them',
      index_trend: 'No stock picking, only the trend rule on the index: cash in months that start below the 10-month average',
      short_interest: 'Whether short interest (public FINRA data, from 2018) helps pick stocks',
      optimiser: 'Institutional portfolio construction (risk model plus optimiser): an index-hugging “enhanced” version and a concentrated one',
      mid_cap: 'The same rule on mid caps (ranked 1001–3000 by trading volume)',
      timing: 'Two price signals: the 50/200-day moving averages, and the pair spread against the closest stock in the same sector',
      size_matched: 'A basket without the bet on company size: 5 size groups in the market’s proportions, 10 stocks in each',
    },
    result: {
      factors: (x) => `${x.tested} tested; the ranking now uses ${x.in_use} of them (value, quality of earnings, few new shares)`,
      new_factors: (f) => `The 50 against the market, per year: ${sg(f.old, 2)} points with the original factors, ${sg(f.new, 2)} with the new ones added`,
      risk_layer: (f) => `Nothing added: ${f.base}% a year, worst drop ${pct(f.base_drop)}. With the trend rule: ${f.trend}%, ${pct(f.trend_drop)}. Weights by volatility: ${f.inv_vol}%, ${pct(f.inv_vol_drop)}. Volatility target: ${f.vol_target}%, ${pct(f.vol_target_drop)}`,
      index_trend: (f, day) => `${f.cagr}% a year, worst drop ${pct(f.drop)}${day ? `. The later audit, on daily data, found that checking on another day puts the worst drop anywhere from ${pct(day.drop[1])} to ${pct(day.drop[0])}${Number.isFinite(day.index) ? ` (the index itself: ${pct(day.index)})` : ''}` : ''}`,
      short_interest: (f) => `Link with later returns: t ${sg(f.dev_t, 2)} in 2018–2020 and t ${sg(f.later_t, 2)} since November 2020 (the later stretch was not data set aside for testing)`,
      optimiser: (f) => `Against the market, per year: enhanced ${sg(f.enhanced, 2)} points, concentrated ${sg(f.concentrated, 2)} points`,
      mid_cap: (f) => `50 mid caps against the mid-cap index: ${sg(f.gap, 2)} points a year; with the trend rule ${sg(f.with_trend, 2)}`,
      timing: (f) => `The signals themselves: t ${sg(f.ma_t, 2)} and ${sg(f.pair_t, 2)} (the bar is 2). As a filter before buying: ${sg(f.ma_filter, 2)} and ${sg(f.pair_filter, 2)} points a year against no filter`,
      size_matched: (f) => `Gap to the market down from ${f.te_now.toFixed(1)}% to ${f.te.toFixed(1)}% a year, returns not distinguishable; but with a conversion fee on every trade it lost to a mix of the rule and an index fund by more than the limit set in advance`,
    },
    verdict: { kept: 'In use', not_adopted: 'Not adopted', partly: 'Partly adopted', replaced: 'Adopted, then replaced', info: 'Information only' },
    why: {
      factors: 'The ranking uses only the ones that passed',
      new_factors: 'Adding them made it worse; none entered the ranking',
      risk_layer: 'The trend rule stayed, as a second rule; volatility weights + sector cap + trend went into the final four ways tested; the volatility target was dropped',
      index_trend: 'Replaced on 2026-11-25 by five parts checked on five different trading days, which takes the luck of the check day out',
      short_interest: 'Not in the ranking; stocks with 10% or more sold short are marked in the list as a risk note',
      optimiser: 'Construction changes the shape of the risk; it added no return',
      mid_cap: 'The factors are stronger in mid caps, but the 50-stock portfolio did not beat its index',
      timing: 'Not in the rule; shown beside a stock’s rating as information',
      size_matched: 'The rule stays; details under “What these 50 bet on”',
    },
    runs: (e) => (e.repeats > 0 ? `${e.runs} runs, ${e.repeats} of them ${e.repeats === 1 ? 'a repeat measurement' : 'repeat measurements'}` : `${e.runs} ${e.runs === 1 ? 'run' : 'runs'}`),
    other: 'Trials not yet described',
    foot: (t) => `The log holds ${t.runs} runs of ${t.candidates} different candidates; the other ${t.repeats} measured a candidate again (a change in how cash interest is counted, a plain re-run, or the rule itself as the baseline). Repeats count towards the ${t.runs}: better to count too many.`,
    outside: 'Five things are not in that number. (1) The data since November 2020: tested once after the four ways were fixed; the later re-measurements (cash interest, the audit) and descriptions (ratings, evidence figures) were not used to pick anything. (2) The trend rule in five parts: a change made after seeing both periods’ results by check day; it takes the average of the five days, no parameter was tuned, and no data was set aside to test it. (3) The calibration of the risk simulation (Monte Carlo): a risk tool that picks no stocks. (4) The test of support and resistance in the chart view: its method and numbers were fixed before any result was seen, it is run once, on public prices; it only describes the lines on the chart and is not a candidate trading rule. (5) The strategy board: the fixed rules of the report card ranked on every large stock and every coin, beside what luck would give. Its method and numbers were fixed in advance too, it uses public prices and is built again when they are newer; it is for looking at only, and nothing is chosen from it.',
    tried: (t) => `The log holds ${t.runs} test runs of ${t.candidates} different candidates. What stayed is the stock rule as it is and the trend rule; the rest failed the bar set for them or are shown as information only. The more is tried, the likelier something looks good by chance, so the figures above are read with that in mind.`,
  },
}

// the totals a sentence needs, or null
export function tally(log) {
  return log && [log.runs, log.candidates, log.repeats].every(Number.isFinite) && log.runs > 0 ? log : null
}
