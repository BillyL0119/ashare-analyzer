// Words and small sums for two desk cards that read the model the way an institutional desk would:
//   Exposure.jsx   what today's 50 bet on against the index (signals.json → exposure, research/exposure.py)
//   Evidence.jsx   how strong the record's evidence is and what the live record can and cannot show
//                  (signals.json → evidence / monitor / quality: research/evidence_study.py, signal_monitor.py,
//                  quality_gate.py)
// Also here: the one-off test of a basket without the size bet (signals.json → size_test, research/size_study.py)
// and what a currency conversion fee on every trade takes from the rules (signals.json → costs, broker_cost.py).
// Shared by the desktop desk (both modes) and the phone page. They describe; they never tell anyone what to buy.
import { SECTOR_ZH } from './simpleText'

export const sg = (x, d = 1) => { const t = Math.abs(x).toFixed(d); return `${+t === 0 ? '' : x > 0 ? '+' : '−'}${t}` }
export const one = (x) => Number(x).toFixed(1)
const Z95 = 1.96

// ── sums ──
// the yearly gap to the index the basket should be expected to show today, in points (one standard deviation):
// the risk model's figure times how far that model has run low (evidence_study: realised gap / predicted gap)
export function distanceNow(exposure) {
  const te = exposure?.risk?.tracking_error
  if (!Number.isFinite(te)) return null
  return te * (Number.isFinite(exposure.risk.bias) && exposure.risk.bias > 0 ? exposure.risk.bias : 1)
}

// the range that 95 of 100 rules WITHOUT any edge would stay inside after `days` trading days, in points
export const bandAfter = (te, days) => Z95 * te * Math.sqrt(Math.max(days, 0) / 252)

export function liveReading(live, te) {
  const m = live?.returns?.model, i = live?.returns?.index
  if (![m, i, te, live?.trading_days].every(Number.isFinite)) return null
  const gap = m - i
  const band = bandAfter(te, live.trading_days)
  const toReview = live.next_review_after && live.started
    ? Math.round((Date.parse(live.next_review_after) - Date.parse(live.started)) / 86400000 * 252 / 365) : null
  return { days: live.trading_days, model: m, index: i, gap, band, inside: Math.abs(gap) <= band,
    reviewDate: live.next_review_after, reviewBand: Number.isFinite(toReview) ? bandAfter(te, toReview) : null }
}

// the audited yearly gap (validation card) with the study's 95% half-width around it
export function edgeRange(validation, evidence, period) {
  const gap = validation?.[period]?.['model (step E)']?.vs_cap_weight
  const p = evidence?.periods?.[period]
  if (![gap, p?.half_width_95, p?.tracking_error].every(Number.isFinite)) return null
  return { gap, lo: gap - p.half_width_95, hi: gap + p.half_width_95, te: p.tracking_error, years: p.months / 12,
    ir: p.tracking_error > 0 ? gap / p.tracking_error : null }
}

// trial 38: the basket without the bet on company size, with the sums the sentences need (null if a field is missing)
export function sizeTest(t) {
  const c = t?.current, m = t?.matched, x = t?.mix, b = t?.at_broker_cost
  const nums = [c?.cagr, c?.tracking_error, c?.deepest_behind, c?.max_drawdown, m?.cagr, m?.tracking_error, m?.deepest_behind,
    m?.max_drawdown, x?.cagr, x?.tracking_error, x?.deepest_behind, x?.max_drawdown, x?.share_in_basket, b?.current, b?.matched, b?.mix,
    t?.index?.cagr, t?.index?.max_drawdown, t?.limits?.te_cut, t?.limits?.return_slack, t?.limits?.drop_slack, t?.groups, t?.per_group]
  if (!nums.every(Number.isFinite) || !Array.isArray(t.rule) || typeof t.passed !== 'boolean' || c.tracking_error <= 0) return null
  const failed = t.rule.filter((r) => !r.ok).map((r) => r.key)
  const gap = m.cagr - x.cagr, gapCost = b.matched - b.mix
  return { ...t, cut: (1 - m.tracking_error / c.tracking_error) * 100, gap, gapCost, failed,
    // the one way it actually failed: fine at the assumed cost, short of the mix once every trade pays the conversion fee
    onCostOnly: failed.length === 1 && failed[0] === 'return' && gap >= -t.limits.return_slack && gapCost < -t.limits.return_slack,
    years: `${String(t.period || '').slice(0, 4)}–${String(t.period || '').slice(-7, -3)}` }
}

// the validation table measured the same rule over the same years on an earlier data download: worth a sentence
// where the two figures stand on one page and differ
const otherDownload = (t) => Number.isFinite(t.audited?.cagr) && Math.abs(t.audited.cagr - t.current.cagr) >= 0.05
  && typeof t.audited.at === 'string' && typeof t.ran_at === 'string'

// what a conversion fee on every trade takes, points a year (null if a field is missing)
export function costReading(c) {
  const a = c?.per_trade_pct?.assumed, w = c?.per_trade_pct?.with_conversion
  const md = c?.model?.dev, mh = c?.model?.holdout, td = c?.trend?.dev, th = c?.trend?.holdout
  if (![a, w, md, mh].every(Number.isFinite) || w <= a) return null
  const span = (p, q) => (one(Math.min(p, q)) === one(Math.max(p, q)) ? one(p) : `${one(Math.min(p, q))}–${one(Math.max(p, q))}`)
  return { assumed: a, fee: +(w - a).toFixed(2), dev: md, holdout: mh, model: span(md, mh), trend: [td, th].every(Number.isFinite) ? span(td, th) : null }
}

const degree = (x, lang) => (Math.abs(x) >= 1 ? (lang === 'zh' ? '明显更' : 'clearly ') : (lang === 'zh' ? '略' : 'slightly '))
const STYLE_WORDS = {
  zh: {
    size: (x) => `公司${degree(x, 'zh')}${x < 0 ? '小' : '大'}`,
    value: (x) => `股价${degree(x, 'zh')}${x > 0 ? '便宜' : '贵'}`,
    momentum: (x) => `过去一年涨得${degree(x, 'zh')}${x > 0 ? '多' : '少'}`,
    volatility: (x) => `股价波动${degree(x, 'zh')}${x > 0 ? '大' : '小'}`,
    beta: (x) => `跟着大盘涨跌的幅度${degree(x, 'zh')}${x > 0 ? '大' : '小'}`,
  },
  en: {
    size: (x) => `${degree(x, 'en')}${x < 0 ? 'smaller' : 'larger'} companies`,
    value: (x) => `${degree(x, 'en')}${x > 0 ? 'cheaper' : 'more expensive'} shares`,
    momentum: (x) => `${degree(x, 'en')}${x > 0 ? 'bigger' : 'smaller'} gains over the past year`,
    volatility: (x) => `${degree(x, 'en')}${x > 0 ? 'larger' : 'smaller'} price swings`,
    beta: (x) => `${degree(x, 'en')}${x > 0 ? 'stronger' : 'weaker'} moves with the market`,
  },
}
export const styleWords = (styles, lang) => Object.entries(styles || {})
  .filter(([k, x]) => STYLE_WORDS[lang][k] && Math.abs(x) >= 0.25)
  .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1])).map(([k, x]) => STYLE_WORDS[lang][k](x))

const sectorName = (s, lang) => (lang === 'zh' ? SECTOR_ZH[s] || s : s)
const biggestStyle = (risk) => Object.entries(risk?.by_style || {}).sort((a, b) => b[1] - a[1])[0]?.[0]

export const DT = {
  zh: {
    // exposure
    exTitle: '这 50 只押了什么（和大盘比）',
    exSub: '机构每天都看这张表：组合和指数差在哪，差距带来多少风险。这里只是描述，不改排名。',
    giants: (g) => `大盘（按市值加权，类似标普 500）把 ${one(g.index_weight)}% 的钱放在最大的 10 家公司里（${g.tickers.slice(0, 3).join('、')} 等）。这 50 只里${g.held === 0 ? '一家都没有' : `只有 ${g.held} 家`}。`,
    sectors: (rows) => {
      const under = rows.filter((r) => r.active <= -2).sort((a, b) => a.active - b.active).slice(0, 3)
      const over = rows.filter((r) => r.active >= 2).slice(0, 3)
      const u = under.map((r) => (r.names === 0 ? `${sectorName(r.sector, 'zh')}一只没有（大盘里占 ${one(r.index)}%）` : `${sectorName(r.sector, 'zh')}少 ${one(-r.active)} 个点`))
      const o = over.map((r) => `${sectorName(r.sector, 'zh')}多 ${one(r.active)} 个点`)
      return `行业上，和大盘比：${[...u, ...o].join('，')}。`
    },
    styles: (words) => (words.length ? `风格上，这 50 家和“大盘的钱所在的公司”比：${words.join('、')}。` : '风格上，这 50 家和大盘里的公司差不多。'),
    distance: (te, r) => `这些差别加在一起，它一年的收益大约三分之二的时候落在大盘上下 ${Math.round(te)} 个百分点以内，其余时候差得更多。这份差距约 ${r.from_styles}% 来自风格（最主要是${DT.zh.styleName[biggestStyle(r)] || '风格'}），${r.from_stocks}% 来自这 50 家公司各自的事，${r.from_sectors}% 来自行业。所以某一年比大盘多几个点或少几个点，多半只是这些押注在起作用，不说明规则变好或变坏。`,
    styleName: { size: '公司大小', value: '便宜程度', momentum: '过去一年涨幅', volatility: '股价波动', beta: '跟大盘的联动' },
    secCols: ['行业', '这 50 只', '大盘', '相差（百分点）'],
    styCols: ['风格', '偏离', '占差距风险'],
    styNote: '偏离的单位是标准差：0 = 和大盘的钱所在的公司一样，−1 = 小（或贵、波动小）一个标准差。',
    posTitle: '最大的单只差别（持有的和没持有的）', posCols: ['股票', '这 50 只', '大盘', '相差', '占差距风险'],
    riskLine: (e, te, past) => `风险模型估计：一年和大盘的差距（跟踪误差）${one(e.risk.tracking_error)}%${Number.isFinite(e.risk.bias) ? `；这个模型历史上低估了约 ${Math.round((e.risk.bias - 1) * 100)}%，所以按 ${one(te)}% 看` : ''}。${past ? `回测里实际的差距是每年 ${one(past.all)}%（2005 至今），2020 年 11 月以后 ${one(past.holdout)}%；今天的估计更高，因为大盘比过去更集中在少数几家大公司上，而这 50 只一家都没有。` : ''}组合自身波动 ${one(e.risk.basket_vol)}%，大盘 ${one(e.risk.index_vol)}%，对大盘的 β ${e.risk.beta}。和大盘不重合的部分（主动份额）${e.active_share}%；大盘的钱相当于平均放在 ${e.index_effective_names} 家公司上。`,
    exFoot: '风险模型：11 个行业 + 5 种风格 + 每只股票自己的部分，只用过去的月份估计（research/risk_model.py）。它描述组合，不参与选股。',
    // trial 38
    sizeTest: (t) => {
      const head = `能不能不押“公司大小”这一注？测过一次（第 ${t.trial} 次试验，规则先写好再跑）。换成“按大盘的大小分布来买”后，${t.years} 年和大盘的差距小了 ${Math.round(t.cut)}%，最深的落后从 ${one(Math.abs(t.current.deepest_behind))}% 变成 ${one(Math.abs(t.matched.deepest_behind))}%，回报分不出高低。`
      if (t.passed) return `${head}事先定的 ${t.rule.length} 条都过了。`
      return t.onCostOnly
        ? `${head}但在每笔买卖都要付换汇费的账户里，它比“一部分钱照规则买、其余买指数基金”每年少 ${one(Math.abs(t.gapCost))} 个点，超过了事先定的 ${t.limits.return_slack} 个点的界线，所以没有采用，规则不变。`
        : `${head}但事先定的 ${t.rule.length} 条里有 ${t.failed.length} 条没过，所以没有采用，规则不变。`
    },
    stTitle: (t) => `第 ${t.trial} 次试验：不押公司大小的买法（${t.years}，只跑一次）`,
    stCols: ['买法', '每年回报', '每笔付换汇费时', '和大盘的差距', '最深落后大盘', '最大跌幅'],
    stRow: { current: () => '现在的规则：分数最高的 50 只，等额', matched: (t) => `按大小分 ${t.groups} 段，每段 ${t.per_group} 只`, mix: (t) => `${Math.round(t.mix.share_in_basket)}% 的钱照规则买，其余买指数`, index: () => '大盘（指数基金）' },
    stRuleCols: ['事先写好的条件', '结果', ''],
    stNeed: {
      te: (t) => `和大盘的差距至少小 ${Math.round(t.limits.te_cut)}%`,
      return: (t) => `每年回报不比“混合”少超过 ${t.limits.return_slack} 个点，两种成本都要`,
      behind: () => '最深落后大盘的幅度比“混合”浅',
      drop: (t) => `最大跌幅不比现在的规则深 ${Math.round(t.limits.drop_slack)} 个点以上`,
    },
    stGot: {
      te: (t) => `小了 ${Math.round(t.cut)}%`,
      return: (t) => `每笔 0.1%：${sg(t.gap, 2)}；每笔付换汇费：${sg(t.gapCost, 2)}`,
      behind: (t) => `${sg(t.matched.deepest_behind)}% 对 ${sg(t.mix.deepest_behind)}%`,
      drop: (t) => `${sg(t.matched.max_drawdown)}% 对 ${sg(t.current.max_drawdown)}%`,
    },
    stOk: { true: '通过', false: '未通过' },
    stFoot: (t, teNow) => `“混合”= 一部分钱照现在的规则买，其余买指数，比例取到和新买法差距一样大；指数那部分按不用交易算。条件在运行之前写进代码并提交，只跑这一次，不会换段数、只数或界线重跑。${Number.isFinite(t.returns_apart?.matched_vs_current?.t) && Number.isFinite(t.returns_apart?.matched_vs_mix?.t) ? `回报的差别在统计上分不出来（和现在的规则比 t ${sg(t.returns_apart.matched_vs_current.t, 2)}，和混合比 t ${sg(t.returns_apart.matched_vs_mix.t, 2)}）。` : ''}${Number.isFinite(t.size_exposure?.current) && Number.isFinite(t.size_exposure?.matched) ? `它确实去掉了这一注：公司大小的偏离从 ${sg(t.size_exposure.current, 2)} 变成 ${sg(t.size_exposure.matched, 2)}。` : ''}${Number.isFinite(t.today?.tracking_error) && Number.isFinite(teNow) ? `按这个买法，今天风险模型估计的差距是 ${one(t.today.tracking_error)}%，现在的 50 只是 ${one(teNow)}%。` : ''}${otherDownload(t) ? `表里“现在的规则”是每年 ${t.current.cagr.toFixed(2)}%，“四种用法的检验结果”那张表里同一条规则、同一段时间是 ${t.audited.cagr.toFixed(2)}%：那张表是 ${t.audited.at} 量的，这次是 ${t.ran_at}，中间数据商修订过历史数据。这里的三种买法用的是同一份数据，互相可比。` : ''}`,
    // evidence
    evTitle: '证据有多强',
    evSub: '“每年多 4.5 个点”还不够。机构会接着问：区间有多宽、要多久才能确认、正常能差到什么程度、钱从哪来。',
    lead: { sure: '有多确定', cost: '成本吃掉多少', wait: '要等多久', bad: '“正常”能有多差', live: '实盘到现在', from: '多出来的钱从哪来', tried: '试过多少办法', signal: '排名本身准不准' },
    cost: (c, h, d) => `回测按每笔交易 ${c.assumed}% 的成本算。如果账户每次买卖美股都要换汇（每笔再付 ${c.fee}%），选股规则每年要再少约 ${c.model} 个点${h ? `：2020 年 11 月以来的 ${sg(h.gap)} 会变成约 ${sg(h.gap - c.holdout)}` : ''}${h && d ? `，2005–2020 年的 ${sg(d.gap)} 会变成约 ${sg(d.gap - c.dev)}` : ''}。${c.trend ? `按月进出的趋势规则每年还要再少约 ${c.trend} 个点。` : ''}没有逐笔换汇费的账户不受这一条影响。`,
    sure: (h, d) => `2020 年 11 月以来，规则每年比大盘多 ${one(h.gap)} 个百分点（这段只检验过一次）。但只有 ${Math.round(h.years)} 年，它每年又能和大盘差出 ${Math.round(h.te)} 个点，所以真实水平在每年 ${sg(h.lo)} 到 ${sg(h.hi)} 之间都说得通，其中包括“没有优势”。${d ? `2005–2020 年是 ${sg(d.gap)}（${sg(d.lo)} 到 ${sg(d.hi)}）。` : ''}`,
    wait: (y) => `如果规则真的每年多赚 ${y[0].edge} 个点，要大约 ${y[0].years} 年的记录才能和运气分开；每年多 ${y[1].edge} 个点也要 ${y[1].years} 年。所以实盘记录在几年内证明不了规则有效；它能做的是发现规则明显失效。`,
    bad: (p) => `回测里，从 ${p.relative_drawdown.from} 到 ${p.relative_drawdown.to} 的 ${p.relative_drawdown.months} 个月，它相对大盘累计落后了 ${one(Math.abs(p.relative_drawdown.depth))}%${p.relative_drawdown.open ? `，到现在还差 ${one(Math.abs(p.relative_drawdown.now))}% 没追回` : ''}。任意连续 3 年里，有 ${p.rolling['36'].behind_pct}% 的时候是落后的。`,
    live: (r, p) => `${r.days} 个交易日：规则 ${sg(r.model, 2)}%，大盘 ${sg(r.index, 2)}%，相差 ${sg(r.gap, 2)} 个点。这么短的时间，没有任何优势的规则也会在 ±${one(r.band)} 个点里晃，所以${r.inside ? '现在什么都说明不了' : '这已经超出了正常范围，值得看看原因'}。${r.reviewBand ? `到第一次季度检查（${r.reviewDate} 之后），正常范围约 ±${Math.round(r.reviewBand)} 个点。` : ''}${p?.rolling?.['12'] && p.rolling['36'] ? `往后看：一年后落后超过 ${Math.round(Math.abs(p.rolling['12'].p5))} 个点，或三年后落后超过 ${Math.round(Math.abs(p.rolling['36'].p5))} 个点，才比回测里最差的 5% 还差。` : ''}`,
    from: (a) => {
      const rest = a.sectors + a.styles.momentum + a.styles.volatility + a.styles.beta
      return `2020 年 11 月以来每年多出的约 ${one(a.total)} 个点里：买得便宜 ${sg(a.styles.value)}，没买大公司 ${sg(a.styles.size)}，行业和其他常见风格合计 ${sg(rest)}，剩下 ${sg(a.stocks)} 是这些都解释不了的部分：规则自己挑的公司，也可能只是运气。`
    },
    signalWait: (m) => `从 ${m.first || '下次更新'} 起，每周的完整排名都会原样存档（现在 ${m.archives} 份）。存档满 ${m.min_gap_days} 天后，这里会出现第一个读数：排名和之后实际涨跌的相关程度（IC）。回测里它每月平均只有 ${m.backtest ? m.backtest.mean.toFixed(3) : '0.014'}，上下波动 ${m.backtest ? m.backtest.sd.toFixed(2) : '0.11'}，所以单看一两个月同样说明不了什么。`,
    signalNow: (m) => `实盘 ${m.steps.length} 个月：排名和之后实际涨跌的相关程度（IC）平均 ${sg(m.mean_ic, 3)}，${m.positive} 个月为正。回测里每月平均 ${m.backtest ? m.backtest.mean.toFixed(3) : '0.014'}，上下波动 ${m.backtest ? m.backtest.sd.toFixed(2) : '0.11'}${Number.isFinite(m.z_vs_backtest) ? `；实盘离回测平均 ${sg(m.z_vs_backtest, 1)} 个标准误${Math.abs(m.z_vs_backtest) < 2 ? '，在正常范围内' : '，已经不寻常'}` : ''}。`,
    rangeCols: ['时期', '每年比大盘', '95% 区间', '每年和大盘的差距（跟踪误差）', '信息比率'],
    period: { dev: '2005–2020（开发期）', holdout: '2020-11 以后（只测一次）', all: '2005 至今' },
    waitTitle: '要多少年的记录才能确认', waitCols: ['如果真实优势是每年', '需要的年数（t 达到 2）'],
    waitNote: (te, now) => `按回测里每年 ${one(te)}% 的跟踪误差算${now && now > te ? `；按今天估计的 ${one(now)}% 算，这些年数还要乘以 ${one((now / te) ** 2)}` : ''}。华尔街不是靠等：他们同时做上千只、多空都做、加杠杆，把同样微小的优势重复很多次，几年就能看清。一个只做多、50 只的个人账户做不到这一点。`,
    rollTitle: '任意一段时间里，和大盘的差距（回测，2005 至今）', rollCols: ['拿多久', '落后的时候占', '中间情况', '最差的 5%', '最差一次'],
    rollRow: { 12: '任意 12 个月', 36: '任意 3 年' },
    attrTitle: '每年和大盘的差距从哪来（百分点）', attrCols: ['来源', '2005–2020', '2020-11 以后', '2005 至今'],
    attrRow: { sectors: '行业权重', size: '公司大小（没买大公司）', value: '便宜程度', momentum: '过去一年涨幅', volatility: '股价波动', beta: '跟大盘的联动', stocks: '以上都解释不了的部分', total: '合计（扣费前）' },
    attrNote: '“解释不了的部分”包含规则自己看的指标（现金流、销售额、资产赚钱效率、回购），这些不在五种常见风格里；它不等于被证明的选股能力。',
    icTitle: '排名的预测力（IC）', icCols: ['时期', '每月平均 IC', '波动', 't', 'IC 为正的月份'],
    monTitle: '实盘信号监控', monCols: ['从', '到', '股票数', 'IC', 'A 档比全体', 'D 档比全体'],
    measured: (e) => `按审计后的口径重算（次日成交、持股不动到下次检查、退市损失、每次交易 10 个基点），${e.ran_at.slice(0, 10)} 的数据。没有新候选、没有挑选，不计入试验次数。同一条规则隔一周的数据，年化差距就会差零点几，所以这里的区间以验证表里审计过的数为中心。`,
    quality: (q) => `数据质检：${q.passed}/${q.total} 项通过${q.compared_with ? `（对比 ${q.compared_with} 的文件）` : ''}`,
    qualityWarn: (n) => `，${n} 项提醒`,
  },
  en: {
    exTitle: 'What these 50 bet on (against the market)',
    exSub: 'The table an institutional desk reads every day: where the basket differs from the index and how much risk that carries. It describes; it changes no rank.',
    giants: (g) => `The market (cap-weighted, like the S&P 500) keeps ${one(g.index_weight)}% of its money in its 10 largest companies (${g.tickers.slice(0, 3).join(', ')} and others). These 50 hold ${g.held === 0 ? 'none of them' : `only ${g.held}`}.`,
    sectors: (rows) => {
      const under = rows.filter((r) => r.active <= -2).sort((a, b) => a.active - b.active).slice(0, 3)
      const over = rows.filter((r) => r.active >= 2).slice(0, 3)
      const u = under.map((r) => (r.names === 0 ? `no ${r.sector} at all (${one(r.index)}% of the market)` : `${one(-r.active)} points less ${r.sector}`))
      const o = over.map((r) => `${one(r.active)} points more ${r.sector}`)
      return `By sector, against the market: ${[...u, ...o].join(', ')}.`
    },
    styles: (words) => (words.length ? `By style, against the companies where the market’s money sits: ${words.join(', ')}.` : 'By style, these 50 look much like the market’s companies.'),
    distance: (te, r) => `Together these differences put its yearly return within about ${Math.round(te)} points of the market’s roughly two years in three, and further away the rest of the time. About ${r.from_styles}% of that gap comes from style (mostly ${DT.en.styleName[biggestStyle(r)] || 'style'}), ${r.from_stocks}% from the 50 companies’ own news and ${r.from_sectors}% from sectors. So a year a few points ahead of or behind the market is mostly these bets at work, not the rule getting better or worse.`,
    styleName: { size: 'company size', value: 'cheapness', momentum: 'past-year gain', volatility: 'price swings', beta: 'link to the market' },
    secCols: ['Sector', 'These 50', 'Market', 'Difference (points)'],
    styCols: ['Style', 'Tilt', 'Share of the gap’s risk'],
    styNote: 'Tilts are in standard deviations: 0 = like the companies where the market’s money sits, −1 = one standard deviation smaller (or dearer, or calmer).',
    posTitle: 'Largest single differences (held and not held)', posCols: ['Stock', 'These 50', 'Market', 'Difference', 'Share of the gap’s risk'],
    riskLine: (e, te, past) => `The risk model’s estimate of the yearly gap to the market (tracking error) is ${one(e.risk.tracking_error)}%${Number.isFinite(e.risk.bias) ? `; that model has run about ${Math.round((e.risk.bias - 1) * 100)}% low in the past, so read it as ${one(te)}%` : ''}. ${past ? `In the back-test the gap really was ${one(past.all)}% a year (2005 to now) and ${one(past.holdout)}% since November 2020; today’s estimate is higher because the market is more concentrated in a few giants than it used to be, and these 50 hold none of them. ` : ''}The basket’s own volatility is ${one(e.risk.basket_vol)}%, the market’s ${one(e.risk.index_vol)}%, beta to the market ${e.risk.beta}. The part that does not overlap with the market (active share) is ${e.active_share}%; the market’s money is as concentrated as ${e.index_effective_names} equal holdings.`,
    exFoot: 'Risk model: 11 sectors + 5 styles + each stock’s own part, estimated from past months only (research/risk_model.py). It describes the basket and takes no part in picking.',
    sizeTest: (t) => {
      const head = `Could the basket drop its bet on company size? Tested once (trial ${t.trial}, the rule written before the run). Bought in the market’s own size proportions, its gap to the market over ${t.years} shrank by ${Math.round(t.cut)}%, its deepest fall behind went from ${one(Math.abs(t.current.deepest_behind))}% to ${one(Math.abs(t.matched.deepest_behind))}%, and its return could not be told apart. `
      if (t.passed) return `${head}All ${t.rule.length} conditions set in advance held.`
      return t.onCostOnly
        ? `${head}But in an account that pays a conversion fee on every trade it made ${one(Math.abs(t.gapCost))} points a year less than simply keeping part of the money in the rule and the rest in an index fund, past the ${t.limits.return_slack}-point limit set in advance. So it was not adopted and the rule stays.`
        : `${head}But ${t.failed.length} of the ${t.rule.length} conditions set in advance failed, so it was not adopted and the rule stays.`
    },
    stTitle: (t) => `Trial ${t.trial}: a basket without the bet on company size (${t.years}, run once)`,
    stCols: ['Way of buying', 'Per year', 'With a conversion fee on every trade', 'Gap to the market', 'Deepest fall behind', 'Worst drop'],
    stRow: { current: () => 'The rule now: the 50 best-scored, equal amounts', matched: (t) => `${t.groups} size groups, ${t.per_group} in each`, mix: (t) => `${Math.round(t.mix.share_in_basket)}% in the rule, the rest in the index`, index: () => 'The market (an index fund)' },
    stRuleCols: ['Condition written in advance', 'Result', ''],
    stNeed: {
      te: (t) => `Gap to the market at least ${Math.round(t.limits.te_cut)}% smaller`,
      return: (t) => `No more than ${t.limits.return_slack} points a year behind the mix, at both costs`,
      behind: () => 'Deepest fall behind the market shallower than the mix’s',
      drop: (t) => `Worst drop no more than ${Math.round(t.limits.drop_slack)} points deeper than the rule’s`,
    },
    stGot: {
      te: (t) => `${Math.round(t.cut)}% smaller`,
      return: (t) => `At 0.1% a trade: ${sg(t.gap, 2)}; with the conversion fee: ${sg(t.gapCost, 2)}`,
      behind: (t) => `${sg(t.matched.deepest_behind)}% against ${sg(t.mix.deepest_behind)}%`,
      drop: (t) => `${sg(t.matched.max_drawdown)}% against ${sg(t.current.max_drawdown)}%`,
    },
    stOk: { true: 'Held', false: 'Failed' },
    stFoot: (t, teNow) => `The mix keeps part of the money in the rule as it is and the rest in the index, in the proportion that gives the same gap as the new way; its index part is counted as never traded. The conditions were written into the code and committed before the run; it was run once and will not be re-run with other group counts, numbers of stocks or limits. ${Number.isFinite(t.returns_apart?.matched_vs_current?.t) && Number.isFinite(t.returns_apart?.matched_vs_mix?.t) ? `The differences in return cannot be told from noise (t ${sg(t.returns_apart.matched_vs_current.t, 2)} against the rule, ${sg(t.returns_apart.matched_vs_mix.t, 2)} against the mix). ` : ''}${Number.isFinite(t.size_exposure?.current) && Number.isFinite(t.size_exposure?.matched) ? `It did remove the bet: the size tilt went from ${sg(t.size_exposure.current, 2)} to ${sg(t.size_exposure.matched, 2)}. ` : ''}${Number.isFinite(t.today?.tracking_error) && Number.isFinite(teNow) ? `Bought this way today, the risk model’s estimate of the gap is ${one(t.today.tracking_error)}%, against ${one(teNow)}% for the 50 now. ` : ''}${otherDownload(t) ? `The rule shows ${t.current.cagr.toFixed(2)}% a year here and ${t.audited.cagr.toFixed(2)}% in “Four ways to use it, tested” for the same years: that table was measured on ${t.audited.at}, this trial on ${t.ran_at}, and the data vendor revised its history in between. The three ways of buying here share one set of data, so they compare like with like.` : ''}`,
    evTitle: 'How strong the evidence is',
    evSub: '“+4.5 points a year” is not the end of it. A desk goes on to ask how wide the range is, how long it takes to know, how bad normal gets, and where the gain came from.',
    lead: { sure: 'How sure', cost: 'What costs take', wait: 'How long to know', bad: 'How bad “normal” gets', live: 'The live record so far', from: 'Where the extra came from', tried: 'How much was tried', signal: 'Is the ranking itself any good' },
    cost: (c, h, d) => `The back-tests assume ${c.assumed}% a trade. If the account converts currency on every US trade (another ${c.fee}% each time), the stock rule gives up about ${c.model} more points a year${h ? `: the ${sg(h.gap)} since November 2020 becomes about ${sg(h.gap - c.holdout)}` : ''}${h && d ? `, and the ${sg(d.gap)} of 2005–2020 about ${sg(d.gap - c.dev)}` : ''}. ${c.trend ? `The monthly trend rule gives up about ${c.trend} more. ` : ''}An account without a per-trade conversion fee is not affected.`,
    sure: (h, d) => `Since November 2020 the rule made ${one(h.gap)} points a year more than the market (tested once). But that is only ${Math.round(h.years)} years, and it strays about ${Math.round(h.te)} points from the market in a year, so anything from ${sg(h.lo)} to ${sg(h.hi)} a year fits the record, including no edge at all. ${d ? `For 2005–2020 it is ${sg(d.gap)} (${sg(d.lo)} to ${sg(d.hi)}).` : ''}`,
    wait: (y) => `If the rule truly earned ${y[0].edge} points a year, it would take about ${y[0].years} years of record to tell it from luck; at ${y[1].edge} points a year, still ${y[1].years} years. So the live record cannot prove the rule works within a few years; what it can do is show a clear failure.`,
    bad: (p) => `In the back-test, over the ${p.relative_drawdown.months} months from ${p.relative_drawdown.from} to ${p.relative_drawdown.to}, it fell ${one(Math.abs(p.relative_drawdown.depth))}% behind the market${p.relative_drawdown.open ? `, and is still ${one(Math.abs(p.relative_drawdown.now))}% short of where it stood before` : ''}. In ${p.rolling['36'].behind_pct}% of all three-year stretches it ended behind.`,
    live: (r, p) => `${r.days} trading days: the rule ${sg(r.model, 2)}%, the market ${sg(r.index, 2)}%, a gap of ${sg(r.gap, 2)} points. Over so short a time a rule with no edge at all wanders within ±${one(r.band)} points, so ${r.inside ? 'this says nothing yet' : 'this is outside the normal range and worth a look'}. ${r.reviewBand ? `By the first quarterly review (after ${r.reviewDate}) the normal range is about ±${Math.round(r.reviewBand)} points. ` : ''}${p?.rolling?.['12'] && p.rolling['36'] ? `Further out: more than ${Math.round(Math.abs(p.rolling['12'].p5))} points behind after a year, or ${Math.round(Math.abs(p.rolling['36'].p5))} after three, would be worse than the worst 5% of the back-test.` : ''}`,
    from: (a) => {
      const rest = a.sectors + a.styles.momentum + a.styles.volatility + a.styles.beta
      return `Of the roughly ${one(a.total)} extra points a year since November 2020: buying cheap gave ${sg(a.styles.value)}, not owning the giants ${sg(a.styles.size)}, sectors and the other common styles ${sg(rest)} together, and ${sg(a.stocks)} is the part none of these explain: the rule’s own choice of companies, or simply luck.`
    },
    signalWait: (m) => `From ${m.first || 'the next update'} on, every week’s full ranking is kept as published (${m.archives} so far). Once a kept ranking is ${m.min_gap_days} days old the first reading appears here: how well the ranking lined up with what the stocks then did (the IC). In the back-test it averaged only ${m.backtest ? m.backtest.mean.toFixed(3) : '0.014'} a month with swings of ${m.backtest ? m.backtest.sd.toFixed(2) : '0.11'}, so one or two months will say nothing either.`,
    signalNow: (m) => `${m.steps.length} live month${m.steps.length === 1 ? '' : 's'}: the ranking’s correlation with what the stocks then did (IC) averages ${sg(m.mean_ic, 3)}, positive in ${m.positive}. The back-test averaged ${m.backtest ? m.backtest.mean.toFixed(3) : '0.014'} a month with swings of ${m.backtest ? m.backtest.sd.toFixed(2) : '0.11'}${Number.isFinite(m.z_vs_backtest) ? `; the live mean is ${sg(m.z_vs_backtest, 1)} standard errors from it${Math.abs(m.z_vs_backtest) < 2 ? ', inside the normal range' : ', which is unusual'}` : ''}.`,
    rangeCols: ['Period', 'Per year vs the market', '95% range', 'Yearly gap to the market (tracking error)', 'Information ratio'],
    period: { dev: '2005–2020 (development)', holdout: 'Since 2020-11 (tested once)', all: '2005 to now' },
    waitTitle: 'Years of record needed to be sure', waitCols: ['If the true edge is, per year', 'Years needed (t reaches 2)'],
    waitNote: (te, now) => `At the back-test’s tracking error of ${one(te)}% a year${now && now > te ? `; at today’s estimate of ${one(now)}% these take ${one((now / te) ** 2)} times as long` : ''}. Wall Street does not get there by waiting: it runs the same tiny edge across thousands of stocks, long and short, with leverage, so a few years are enough to see it. A long-only personal account of 50 stocks cannot do that.`,
    rollTitle: 'The gap to the market over any stretch (back-test, 2005 to now)', rollCols: ['Held for', 'Ended behind', 'Middle case', 'Worst 5%', 'Worst ever'],
    rollRow: { 12: 'Any 12 months', 36: 'Any 3 years' },
    attrTitle: 'Where the yearly gap to the market came from (points)', attrCols: ['Source', '2005–2020', 'Since 2020-11', '2005 to now'],
    attrRow: { sectors: 'Sector weights', size: 'Company size (no giants)', value: 'Cheapness', momentum: 'Past-year gain', volatility: 'Price swings', beta: 'Link to the market', stocks: 'Explained by none of these', total: 'Total (before costs)' },
    attrNote: 'The unexplained part includes the measures only this rule uses (cash flow, sales, return on assets, buybacks), which are not among the five common styles; it is not proven stock-picking skill.',
    icTitle: 'The ranking’s predictive power (IC)', icCols: ['Period', 'Mean monthly IC', 'Swing', 't', 'Months with IC above 0'],
    monTitle: 'Live signal monitor', monCols: ['From', 'To', 'Stocks', 'IC', 'Level A vs all', 'Level D vs all'],
    measured: (e) => `Measured the audited way (next-day trades, shares held between reviews, delisting losses, 10 bp a trade) on the data of ${e.ran_at.slice(0, 10)}. No new candidate, nothing chosen, not counted as a trial. The same rule a week of data apart moves the yearly gap by a few tenths, so the ranges here are centred on the audited figures of the validation table.`,
    quality: (q) => `Data checks: ${q.passed} of ${q.total} passed${q.compared_with ? ` (against the file of ${q.compared_with})` : ''}`,
    qualityWarn: (n) => `, ${n} warning${n === 1 ? '' : 's'}`,
  },
}
