// Words of the desk's strategy board (StrategyBoard.jsx; data: GET /api/admin/quant/board, built by
// backend/services/strategy_board.py). Chinese and English; every other site language reads the English, as the
// rest of the desk does. No sentence here states a result by itself: each one is put together from the figures
// of the file, so it stays true after every rebuild.

import { TEXT as CLASSIC } from '../backtest/classicText.js'
import { sampleSays, survivorsSay } from '../backtest/sampleText.js'

export const DASH = '—'
const ok = (v) => typeof v === 'number' && Number.isFinite(v)
const sign = (v) => (v > 0 ? '+' : v < 0 ? '−' : '')
const n0 = (x) => Number(x).toLocaleString('en-US')
const num = (x) => String(Number(x))                     // 95.0 -> "95", 0.1 -> "0.1"

/** A return with its sign: +51.5%, −7.1%, 0.0% */
export const ret = (v) => (ok(v) ? `${sign(v)}${Math.abs(v).toFixed(1)}%` : DASH)
/** A drop, which the server gives as a positive number: −52% */
export const drop = (v) => (ok(v) ? (Math.round(v) === 0 ? '0%' : `−${Math.round(v)}%`) : DASH)
export const whole = (v) => (ok(v) ? `${Math.round(v)}%` : DASH)
/** Timing, 0 to 100 */
export const score = (v) => (ok(v) ? String(Math.round(v)) : DASH)
export const one = (v) => (ok(v) ? v.toFixed(1) : DASH)
/** A rank correlation: +0.18, −0.02, 0.00 */
export const rho = (v) => (ok(v) ? `${sign(v)}${Math.abs(v).toFixed(2)}` : DASH)
/** The share of the trades that were sold for more than was paid, or a dash when nothing was sold */
export const wonShare = (r) => (r.closed > 0 ? whole((100 * r.won) / r.closed) : DASH)

/** How many of the three halves' figures are outside the luck boards' range; null when one of them is unknown. */
export function outside(memory) {
  const three = [memory.ret, memory.timing, memory.stay].map((x) => x.where)
  return three.includes('unknown') ? null : three.filter((w) => w !== 'within').length
}

// What backend/tools/strategy_board_size.py printed on 2026-12-07 for the method as it stands (VERSION 1 of
// services/strategy_board.py), 100 luck boards a market: "plain 160 40", "wild 160 40" and "wild 120 150". A change
// of the method needs the tool run again and these figures with it.
const CHECK = {
  zh: '检验：这把尺子在造出来的、没有任何规律的行情上试过（tools/strategy_board_size.py）。七项比较落在范围外的次数合起来是：涨跌大小平稳的 160 个市场 10.1%，大涨大跌扎堆出现的 160 个市场 10.0%，标的多到 150 个的 120 个扎堆市场 11.3%。单看一项在 7% 到 16% 之间，这么多市场只能把一项估准到上下 2 到 3 个百分点。',
  en: 'Check: the yardstick was tried on made-up markets with nothing to find (tools/strategy_board_size.py). Taken together, the seven comparisons fell outside the range 10.1% of the time on 160 markets with moves of a steady size, 10.0% on 160 whose big moves come in clusters, and 11.3% on 120 such markets with 150 instruments each. One comparison alone was between 7% and 16%; this many markets pin one down only to within 2 or 3 points.',
}

const ZH = {
  view: '策略广场',
  sub: '教科书上的经典规则在美股大盘股和数字货币上的排行榜，每个数字都和运气基准放在一起看。用的是公开行情数据，不是 Sharadar 的数据。',
  title: '策略广场',
  cardSub: '一条规则加一个标的算一个策略。规则就是经典策略成绩单上的那几条，参数是书上最常见的，先定好再看结果，没有按结果调过。',
  marketLabel: '市场',
  market: { us: '美股大盘股', crypto: '数字货币' },
  loading: '正在取榜单…',
  failed: '榜单没有取到，请稍后再试。',
  retry: '重试',
  notBuilt: '榜单还没有生成。在服务器上运行 tools/strategy_board_build.py 之后刷新。',
  notBuiltHere: { us: '美股大盘股的榜单还没有生成。', crypto: '数字货币的榜单还没有生成。' },
  rule: (id) => CLASSIC.zh.name(id),
  says: (id) => CLASSIC.zh.says(id),
  range: (a, b) => `${a} 到 ${b}`,

  lead: (b) => `${n0(b.instruments)} ${b.market === 'us' ? '只股票' : '个币'} × ${b.rules.length} 条规则 = ${n0(b.entries)} 个策略。${b.from} 到 ${b.to}，约 ${num(b.years)} 年${b.market === 'crypto' ? '，一天按 UTC 时间算' : ''}。`,
  leftOut: (codes) => `${codes.join('、')} 在这段时间里行情不全（多半是上市太晚），没有收进来。`,
  money: (b) => `算法和网站的回测页一样：信号读收盘价，${b.market === 'us' ? '下一个交易日' : '下一天'}的收盘价成交，买和卖各收 ${num(b.fee_pct[0])}% 手续费${b.market === 'us' ? '，盈亏含分红' : ''}，${b.cash_rule === 'tbill' ? '空仓时现金按国库券利率计息' : '空仓时现金不计息'}。`,
  noFutures: '期货不收：连续合约在换月时没有调整价格，换月那天的跳空会被回测当成盈亏。',
  asOf: (b) => `数据截至 ${b.as_of}，榜单生成于 ${b.built.slice(0, 10)}。`,

  onTitle: '榜单上有什么',
  luckTitle: '运气基准是什么',
  luckOne: '每个标的每一天涨了多少、跌了多少都原样留着，只把这些日子的先后顺序打乱，再让同样的规则在打乱后的行情上重新跑一遍。一天是整天一起换位置，所以同一天各个标的一起涨跌的关系还在；前一半和后一半的日子各自打乱，所以每个标的在两半里各涨了多少也没变。买入持有的结果和真实的一模一样，没有了的只是日子的顺序里可能藏着的规律：涨了接着涨，或者跌多了会反弹。',
  luckBoards: (b) => `这样跑出来的一整张榜单叫“运气榜”，一共 ${n0(b.boards)} 张。一个策略的“择时”，是它真实的成绩超过了多少比例的运气榜上的同一个策略（同一条规则、同一个标的）。下面说“运气榜的范围”，指的是十张运气榜里有九张落在的范围。`,

  topTitle: '榜首有多少是运气',
  top: (t) => `榜单前 ${t.n} 名的年化收益平均 ${ret(t.real)}。运气榜上，前 ${t.n} 名平均是 ${ret(t.luck.median)}（范围 ${ret(t.luck.lo)} 到 ${ret(t.luck.hi)}）。`,
  topWhere: {
    within: '真榜单在这个范围里：榜首这样的成绩，运气榜上也排得出来。',
    above: '真榜单高于这个范围：榜首比运气榜通常排出来的要好。',
    below: '真榜单低于这个范围：榜首比运气榜通常排出来的还差。',
    unknown: '',
  },
  best: (t) => `第 1 名是 ${ret(t.best.real)}；运气榜的第 1 名是 ${ret(t.best.luck.median)}（范围 ${ret(t.best.luck.lo)} 到 ${ret(t.best.luck.hi)}）。`,
  beat: (x, m) => `${n0(x.defined)} 个策略里，择时不低于 ${num(m.level)} 的有 ${n0(x.real)} 个，也就是真实的成绩超过了自己在 ${num(m.level)}% 的运气榜上的成绩。日子的顺序里就算什么都没有，也会有 ${num(100 - m.level)}% 左右，约 ${n0(x.expected)} 个；运气榜上是 ${n0(x.luck.lo)} 到 ${n0(x.luck.hi)} 个。`,
  beatWhere: {
    within: '这个数目在运气的范围内。',
    above: '这个数目超出了运气榜的范围。',
    below: '这个数目比运气榜的范围还少。',
    unknown: '',
  },

  boardTitle: '榜单',
  sortLabel: '排序',
  sort: { cagr: '按年化收益', lead: '按领先买入持有', timing: '按择时' },
  ruleLabel: '规则',
  allRules: '全部规则',
  find: '搜索标的',
  findPh: { us: '代码，例如 AAPL', crypto: '代码或名称，例如 BTC' },
  groups: { rule: '照规则做', hold: '买入持有', luck: '运气基准' },
  cols: {
    rank: '名次', rule: '规则', code: '标的', cagr: '年化收益', dd: '最大回撤', time: '持仓时间', trades: '交易', won: '胜率',
    holdCagr: '年化收益', holdDd: '最大回撤', luckCagr: '年化收益', pct: '择时',
  },
  openChart: (code) => `打开 ${code} 的图表`,
  count: (shown, total) => `显示 ${n0(shown)} 个，共 ${n0(total)} 个`,
  more: (n) => `再显示 ${n} 个`,
  none: '没有符合条件的策略。',
  tableNotes: (m) => [
    '名次是在整张榜单里按年化收益排的，换一种排序或筛选之后不变。交易只算已经卖出的；胜率是其中卖出时比买入时钱多的比例，手续费算在内。',
    `运气基准的年化收益：同一条规则在同一个标的上，所有运气榜里中间那个结果。择时：这个策略真实的成绩超过了多少比例的运气榜上的自己，0 到 100；日子的顺序对规则没有用的话在 50 左右，不低于 ${num(m.level)} 才算“超过了 ${num(m.level)}% 的运气榜”。在每一张运气榜上成绩都一样的策略（比如从头到尾一直持仓）谈不上择时，记作“—”。`,
  ],

  rulesTitle: (k) => `${k} 条规则的择时，和运气比`,
  rulesSub: '每条规则在所有标的上的择时，取中间那个标的。',
  rulesCols: (m) => ['规则', '择时', '运气榜的范围', '', `择时不低于 ${num(m.level)} 的比例`, '前 100 名里', '年化收益', '持仓时间'],
  rulesKey: { band: '灰色的带：运气榜的范围', dot: '圆点：真榜单', mid: '竖线：50' },
  rulesNote: '择时、年化收益和持仓时间都是这条规则在所有标的上中间那个标的的数字。“前 100 名里”是整张榜单按年化收益排的前 100 名里，这条规则占了几个。',
  nine: (k) => `${k} 条规则就是 ${k} 次机会，总会有一条碰巧靠边，所以不逐条下结论，只看最高和最低的那一条。`,
  nineBest: (x, name) => `择时最高的一条：${name}，${one(x.real)}。运气榜上最高的那条是 ${one(x.luck.median)}（范围 ${one(x.luck.lo)} 到 ${one(x.luck.hi)}）。`,
  nineWorst: (x, name) => `最低的一条：${name}，${one(x.real)}。运气榜上最低的那条是 ${one(x.luck.median)}（范围 ${one(x.luck.lo)} 到 ${one(x.luck.hi)}）。`,
  nineBestWhere: { within: '在范围内。', above: '高于这个范围：日子的真实顺序对这条规则有利，不像是碰巧。', below: '低于这个范围。', unknown: '' },
  nineWorstWhere: { within: '在范围内。', above: '高于这个范围。', below: '低于这个范围：日子的真实顺序对这条规则不利，不像是碰巧。', unknown: '' },

  memTitle: '榜单有没有记性',
  memLead: (h) => `把这段时间从正中间分成两半：${h[0].from} 到 ${h[0].to}，和 ${h[1].from} 到 ${h[1].to}。规则要是真有本事，前一半排在前面的策略，后一半也应该排在前面。`,
  memCols: ['', '真榜单', '运气榜（中间那张）', '运气榜的范围', '比较'],
  memRows: {
    ret: '两半收益排名的相关',
    timing: '两半择时排名的相关',
    stay: (n) => `前一半排在前十分之一的 ${n0(n)} 个策略，后一半还在前十分之一的比例`,
  },
  where: { within: '在范围内', above: '高于范围', below: '低于范围', unknown: DASH },
  memNote: '相关在 −1 和 1 之间：1 是两半的排名完全一样，0 是毫无关系。运气榜上每个标的在前后两半各涨了多少和真实的一样，所以它上面的收益相关通常不是 0：一个标的两半都涨的话，放在它上面的任何规则两半都好看，那是标的的功劳，不是规则的。要看的是真榜单有没有超出运气榜的范围。前十分之一要是随便挑，留下来的比例是 10%。',
  memSay: (k) => (k === 0 ? '三项都在运气榜的范围内：除了标的本身，前一半的排名对后一半没有更多的说明。' : `三项里有 ${k} 项超出了运气榜的范围，见上表。`),
  decTitle: '按前一半的收益分成十组，看后一半',
  decCols: ['组', '策略数', '前一半的年化收益', '后一半的年化收益', '后一半的名次'],
  group: (g, total) => (g === 1 ? '1（前一半最好）' : g === total ? `${g}（前一半最差）` : String(g)),
  decNote: '年化收益和名次都是每组中间那个策略的数字。名次从 0 到 100：100 是后一半最好，0 是最差。每一组都在 50 左右的话，前一半的排名对后一半就没有说明。第 1 组高于 50 不等于规则有本事：标的本身接着涨也会这样，所以要对照上面那张表里运气榜的数字。',

  methodTitle: '方法和固定的数字',
  method: (b, m) => [
    `规则：经典策略成绩单上的 ${m.rules} 条，参数是书上最常见的，${m.fixed} 定下。`,
    b.market === 'us'
      ? `标的和时间：价格库里从头到尾都有价格的美股大盘股。时间是价格库的全部历史，去掉开头的 ${m.run_in} 个交易日，留给指标起算。`
      : `标的和时间：研究台图表里的数字货币，币安现货对 USDT。时间是最近 ${n0(m.crypto_days)} 天，再往前的 ${m.run_in} 天留给指标起算；这段时间一开始就没有行情、或者缺了 5 天以上的币不收。`,
    b.market === 'us'
      ? `钱怎么算：信号读没有按分红调整的收盘价（和图上看到的一样），在下一个交易日的收盘价成交，盈亏按含分红的价格算。买和卖各收 ${num(b.fee_pct[0])}%。${b.cash_rule === 'tbill' ? '空仓的钱按三个月国库券利率计息。' : '空仓的钱不计息。'}`
      : `钱怎么算：信号读收盘价，在下一天的收盘价成交。买和卖各收 ${num(b.fee_pct[0])}%，和币安现货的标准费率一样。空仓的钱不计息。`,
    `运气榜：这段时间里每一天的涨跌（所有标的同一天的涨跌，连同那天的现金利息）换一个先后顺序，前一半和后一半各自打乱；这段时间之前留给指标起算的日子保持原样。规则在打乱后的行情上重新跑一遍，算钱的办法不变。一共 ${n0(m.boards)} 张，顺序由固定的随机数种子（${m.seed}）决定，所以同样的行情每次重算结果都一样。`,
    '择时：一个策略真实的成绩超过了多少比例的运气榜上的自己，打平算一半。运气榜上的每个策略也照这样算（和真榜单以及其余的运气榜比），所以两边用的是同一把尺子。',
    `比较：真榜单的数字落在运气榜第 5 到第 95 百分位之间算“在范围内”。日子的顺序里要是什么都没有，真榜单和运气榜就没有分别，每一项比较大约十次里有一次会落在范围外。${m.rules} 条规则只看择时最高和最低的一条，对的是每张运气榜上最高和最低的一条。`,
    '记性：时间从正中间分开，两半各自算收益和择时，再比两半的排名。',
    CHECK.zh,
  ],
  limitsTitle: '这张榜单不能说明什么',
  limits: (b) => [
    b.market === 'us'
      ? `${sampleSays.zh(b)}${survivorsSay.zh}活下来的公司里，跌下去又涨回来的多，一路跌到退市的不在，所以“跌多了就买”这类规则在这里占便宜。只有一个市场、${num(b.years)} 年左右的数据。`
      : `只有 ${n0(b.instruments)} 个币、${num(b.years)} 年的数据，而且收的是今天排在前面的币：已经归零或下架的币不在里面，所以样本偏向活下来的币，“跌多了就买”这类规则在这里占便宜。`,
    '就算日子的顺序里什么都没有，每一项比较十次里也有一次会落在运气榜的范围外，而两个市场加起来有十几项比较，所以出现一两项“范围外”并不稀奇：它是“值得再看”，不是证明。',
    '排在前面，多半是因为标的本身涨得多，不是因为规则挑对了日子：把“照规则做”和旁边的“买入持有”“运气基准”对着看。',
    '榜单是用来看清这一点的，不是用来挑规则的，也不说明以后会怎样。',
  ],
  fixed: (m) => `规则和这些数字在 ${m.fixed} 定下，不会为了让结果好看而改动。运气基准在定稿之前改过一次：最初的做法是把每个策略的持仓安排整体挪到别的日期，它在没有任何规律的模拟行情上会偏向某一类规则，所以换成了现在的打乱顺序。依据是模拟行情上的检验，不是榜单上的结果；那时服务器上的正式榜单还没有生成，只在本机用少量行情试跑过。榜单不会自己更新：行情更新以后要手动重新生成一次，方法不变。榜单只用来看：它不是候选的交易规则，不从里面挑规则，也不计入研究记录里的试验次数。`,
}

const s = (n, single, many) => (n === 1 ? single : many)

const EN = {
  view: 'Strategy board',
  sub: 'The textbook rules ranked on large US stocks and on coins, every figure beside what luck would give. Public market data, not Sharadar’s.',
  title: 'Strategy board',
  cardSub: 'One rule on one instrument is one entry. The rules are those of the report card of classic rules, with the textbook settings, fixed before any result was seen and never tuned.',
  marketLabel: 'Market',
  market: { us: 'Large US stocks', crypto: 'Crypto' },
  loading: 'Loading the board…',
  failed: 'The board could not be loaded. Try again later.',
  retry: 'Retry',
  notBuilt: 'The board has not been built yet. Run tools/strategy_board_build.py on the server, then reload.',
  notBuiltHere: { us: 'The board of large US stocks has not been built yet.', crypto: 'The crypto board has not been built yet.' },
  rule: (id) => CLASSIC.en.name(id),
  says: (id) => CLASSIC.en.says(id),
  range: (a, b) => `${a} to ${b}`,

  lead: (b) => `${n0(b.instruments)} ${b.market === 'us' ? s(b.instruments, 'stock', 'stocks') : s(b.instruments, 'coin', 'coins')} × ${b.rules.length} ${s(b.rules.length, 'rule', 'rules')} = ${n0(b.entries)} ${s(b.entries, 'entry', 'entries')}. ${b.from} to ${b.to}, about ${num(b.years)} ${s(b.years, 'year', 'years')}${b.market === 'crypto' ? ', a day being a UTC day' : ''}. `,
  leftOut: (codes) => `${codes.join(', ')} ${s(codes.length, 'has', 'have')} no full history over this stretch (mostly listed too late) and ${s(codes.length, 'is', 'are')} left out.`,
  money: (b) => `The sums are the back-test page’s: a signal read from a close is traded at the next ${b.market === 'us' ? 'trading day’s' : 'day’s'} close, with a fee of ${num(b.fee_pct[0])}% each way; ${b.market === 'us' ? 'dividends are reinvested and ' : ''}${b.cash_rule === 'tbill' ? 'idle cash earns the T-bill rate' : 'idle cash earns nothing'}.`,
  noFutures: 'Futures are left out: the continuous contracts are not adjusted where one contract hands over to the next, so a back-test would book every such gap as a profit or a loss.',
  asOf: (b) => `Prices to ${b.as_of}; board built on ${b.built.slice(0, 10)}.`,

  onTitle: 'What is on the board',
  luckTitle: 'What the luck yardstick is',
  luckOne: 'Every instrument keeps each day’s move exactly as it was; only the order of the days is shuffled, and the same rules are run again on the shuffled market. A day changes place as a whole, so instruments still rise and fall together on it; the days of the first half and those of the second half are shuffled among themselves, so what each instrument made in each half is unchanged too. Buying and holding makes exactly what it really made. What is gone is whatever the order of the days held: rises that follow rises, or rebounds after falls.',
  luckBoards: (b) => `A whole board made this way is a “luck board”, and there are ${n0(b.boards)} of them. An entry’s “timing” is the share of the luck boards on which the same entry (same rule, same instrument) made less than it really did. “The luck boards’ range” below is the range nine in ten of them fall in.`,

  topTitle: 'How much of the top is luck',
  top: (t) => `${t.n === 1 ? 'The top entry made' : `The top ${t.n} entries averaged`} ${ret(t.real)} a year. On the luck boards the top ${t.n === 1 ? 'entry made' : `${t.n} averaged`} ${ret(t.luck.median)} (range ${ret(t.luck.lo)} to ${ret(t.luck.hi)}). `,
  topWhere: {
    within: 'The real board is inside that range: a top like this one turns up on luck boards too.',
    above: 'The real board is above that range: its top is better than luck boards usually show.',
    below: 'The real board is below that range: its top is worse than luck boards usually show.',
    unknown: '',
  },
  best: (t) => `The first entry made ${ret(t.best.real)} a year; the first on a luck board made ${ret(t.best.luck.median)} (range ${ret(t.best.luck.lo)} to ${ret(t.best.luck.hi)}).`,
  beat: (x, m) => `Of ${n0(x.defined)} ${s(x.defined, 'entry', 'entries')}, ${n0(x.real)} ${s(x.real, 'has', 'have')} a timing of ${num(m.level)} or more: the real result beat the same entry on ${num(m.level)}% of the luck boards. If the order of the days held nothing there would still be about ${num(100 - m.level)}%, some ${n0(x.expected)}; the luck boards show ${n0(x.luck.lo)} to ${n0(x.luck.hi)}. `,
  beatWhere: {
    within: 'The count is within what luck gives.',
    above: 'The count is above the luck boards’ range.',
    below: 'The count is below the luck boards’ range.',
    unknown: '',
  },

  boardTitle: 'The board',
  sortLabel: 'Order',
  sort: { cagr: 'By yearly return', lead: 'By lead over holding', timing: 'By timing' },
  ruleLabel: 'Rule',
  allRules: 'All rules',
  find: 'Find an instrument',
  findPh: { us: 'Ticker, e.g. AAPL', crypto: 'Ticker or name, e.g. BTC' },
  groups: { rule: 'Following the rule', hold: 'Buying and holding', luck: 'Luck yardstick' },
  cols: {
    rank: 'Rank', rule: 'Rule', code: 'Instrument', cagr: 'Return a year', dd: 'Worst drop', time: 'Time invested', trades: 'Trades', won: 'Won',
    holdCagr: 'Return a year', holdDd: 'Worst drop', luckCagr: 'Return a year', pct: 'Timing',
  },
  openChart: (code) => `Open the chart of ${code}`,
  count: (shown, total) => `${n0(shown)} of ${n0(total)} shown`,
  more: (n) => `Show ${n} more`,
  none: 'No entry matches.',
  tableNotes: (m) => [
    'The rank is the place on the whole board by yearly return; another order or a filter does not change it. Trades are the ones already sold; “won” is the share of them sold for more than was paid, fees included.',
    `The luck yardstick’s yearly return is the middle result of the same rule on the same instrument over all the luck boards. Timing is the share of the luck boards on which the entry made less than it really did, 0 to 100, and about 50 when the order of the days was of no use to the rule; ${num(m.level)} or more counts as “beat ${num(m.level)}% of the luck boards”. An entry that makes the same on every luck board (one that was in the market from start to end, say) has no timing and shows a dash.`,
  ],

  rulesTitle: (k) => `The timing of the ${k} ${s(k, 'rule', 'rules')}, beside luck`,
  rulesSub: 'Each rule’s timing over all its instruments: the middle one.',
  rulesCols: (m) => ['Rule', 'Timing', 'Luck boards’ range', '', `Timing of ${num(m.level)} or more`, 'In the top 100', 'Return a year', 'Time invested'],
  rulesKey: { band: 'Grey band: the luck boards’ range', dot: 'Dot: the real board', mid: 'Line: 50' },
  rulesNote: 'Timing, yearly return and time invested are those of the rule’s middle instrument. “In the top 100” counts the rule’s entries among the first 100 of the whole board by yearly return.',
  nine: (k) => `${k} rules are ${k} chances for one of them to stand out by accident, so no verdict is given rule by rule: only the highest and the lowest are judged.`,
  nineBest: (x, name) => `Highest timing: ${name}, ${one(x.real)}. The highest rule on a luck board shows ${one(x.luck.median)} (range ${one(x.luck.lo)} to ${one(x.luck.hi)}). `,
  nineWorst: (x, name) => `Lowest: ${name}, ${one(x.real)}. The lowest rule on a luck board shows ${one(x.luck.median)} (range ${one(x.luck.lo)} to ${one(x.luck.hi)}). `,
  nineBestWhere: { within: 'It is inside that range.', above: 'It is above that range: the real order of the days favoured this rule by more than chance does.', below: 'It is below that range.', unknown: '' },
  nineWorstWhere: { within: 'It is inside that range.', above: 'It is above that range.', below: 'It is below that range: the real order of the days went against this rule by more than chance does.', unknown: '' },

  memTitle: 'Does the board remember',
  memLead: (h) => `The stretch is cut in the middle: ${h[0].from} to ${h[0].to}, and ${h[1].from} to ${h[1].to}. If the rules had skill, the entries ahead in the first half would be ahead in the second too.`,
  memCols: ['', 'Real board', 'Luck boards (the middle one)', 'Luck boards’ range', 'Compared'],
  memRows: {
    ret: 'Rank correlation of the two halves’ returns',
    timing: 'Rank correlation of the two halves’ timing',
    stay: (n) => `Of the first half’s best tenth (${n0(n)} ${s(n, 'entry', 'entries')}), the share still in the best tenth of the second half`,
  },
  where: { within: 'Inside the range', above: 'Above the range', below: 'Below the range', unknown: DASH },
  memNote: 'A correlation lies between −1 and 1: 1 means the two halves rank the entries alike, 0 that they have nothing in common. The luck boards keep what each instrument made in each half, so their correlation of returns is usually not 0: on an instrument that rose in both halves any rule looks good in both, which is the instrument’s doing and not the rule’s. What matters is whether the real board is outside the luck boards’ range. Picked at random, 10% of a best tenth would stay.',
  memSay: (k) => (k === 0 ? 'All three are inside the luck boards’ range: beyond the instrument itself, the first half’s ranking says nothing more about the second.' : `${k === 1 ? 'One of the three is' : `${k} of the three are`} outside the luck boards’ range: see the table.`),
  decTitle: 'Ten groups by the first half’s return, and their second half',
  decCols: ['Group', 'Entries', 'First half, a year', 'Second half, a year', 'Second half’s place'],
  group: (g, total) => (g === 1 ? '1 (best first half)' : g === total ? `${g} (worst first half)` : String(g)),
  decNote: 'Returns and places are those of each group’s middle entry. A place runs from 0 to 100: 100 is the best second half, 0 the worst. Groups that all sit near 50 mean the first half’s ranking said nothing about the second. A first group above 50 is no proof of skill: an instrument that keeps rising does the same, so read it beside the luck boards’ figures in the table above.',

  methodTitle: 'Method and the fixed numbers',
  method: (b, m) => [
    `Rules: the ${m.rules} of the report card of classic rules, with the textbook settings, fixed on ${m.fixed}.`,
    b.market === 'us'
      ? `Instruments and dates: the large US stocks with prices all through the price store. The stretch is the store’s whole history less its first ${m.run_in} trading days, which the indicators need to start.`
      : `Instruments and dates: the coins of the desk’s charts, Binance spot against USDT. The stretch is the last ${n0(m.crypto_days)} days, with the ${m.run_in} days before them for the indicators to start; a coin with no price at the start, or with more than 5 days missing, is left out.`,
    b.market === 'us'
      ? `Money: signals are read from closes not adjusted for dividends (as a chart shows them) and traded at the next trading day’s close; gains and losses are counted on prices with dividends reinvested. ${num(b.fee_pct[0])}% each way. ${b.cash_rule === 'tbill' ? 'Idle cash earns the three-month T-bill rate.' : 'Idle cash earns nothing.'}`
      : `Money: signals are read from closes and traded at the next day’s close. ${num(b.fee_pct[0])}% each way, Binance’s standard spot fee. Idle cash earns nothing.`,
    `Luck boards: the day-to-day moves of the stretch (all instruments’ moves of a day together, with that day’s interest on cash) are put in another order, the first half’s among themselves and the second half’s among themselves; the days before the stretch, which the indicators need to start, keep their order. The rules are run again on the shuffled market and the money is counted the same way. ${n0(m.boards)} boards; the orders come from a fixed random seed (${m.seed}), so a rebuild on the same prices gives the same figures.`,
    'Timing: the share of the luck boards on which the same entry made less than it really did, a tie counting for half. Every entry of a luck board is measured the same way (against the real board and the other luck boards), so both are read on one scale.',
    `Comparing: a figure of the real board between the luck boards’ 5th and 95th percentiles is “inside the range”. If the order of the days held nothing, the real board would be one more luck board, and each comparison would fall outside the range about one time in ten. Of the ${m.rules} rules only the highest and the lowest timing are judged, against the highest and the lowest on each luck board.`,
    'Memory: the stretch is cut in the middle, returns and timing are worked out in each half, and the two rankings are compared.',
    CHECK.en,
  ],
  limitsTitle: 'What this board cannot tell',
  limits: (b) => [
    b.market === 'us'
      ? `${sampleSays.en(b)} ${survivorsSay.en} Among survivors a fall was more often followed by a recovery, since the ones that kept falling are gone, so rules that buy after a fall are flattered here. One market, about ${num(b.years)} years.`
      : `Only ${n0(b.instruments)} ${s(b.instruments, 'coin', 'coins')} and ${num(b.years)} years, and they are today’s large coins: coins that went to nothing or were delisted are not here, so the set leans towards survivors, and rules that buy after a fall are flattered here.`,
    'Even if the order of the days held nothing, each comparison would fall outside the luck boards’ range one time in ten, and the two markets together make over a dozen comparisons, so one or two “outside” are nothing unusual: they mean “worth a second look”, not proof.',
    'An entry near the top is there mostly because its instrument went up, not because the rule picked the right dates: read “following the rule” beside “buying and holding” and the luck yardstick.',
    'The board is there to make that visible. It is not for choosing a rule and says nothing about what comes next.',
  ],
  fixed: (m) => `The rules and these numbers were fixed on ${m.fixed} and are not changed to make a result look better. The luck yardstick was changed once before that: the first one moved each entry’s pattern of days as a whole to other dates, and on made-up markets with nothing to find it leaned towards one kind of rule, so it gave way to the shuffled days used now. The ground was that check on made-up markets, not a result of the board; the board on the server had not been built yet, only trial runs on a few local prices. The board does not update by itself: it is built again by hand when prices are newer, and the method stays. It is for looking at only: it is not a candidate trading rule, nothing is chosen from it, and it is not counted among the trials of the research record.`,
}

export const boardText = (zh) => (zh ? ZH : EN)
