// Words and small sums of the report card of classic rules (ClassicReport.jsx; data: GET /api/evidence/classic,
// backend/services/strategy_evidence.build_classic). No sentence here states a result by itself: each one is
// put together from the figures of the day, so it stays true after every weekly rebuild.

import { sampleSays, survivorsSay } from './sampleText.js'

const sign = (v) => (v > 0 ? '+' : v < 0 ? '−' : '')
export const pct = (v) => (v == null ? '—' : `${sign(Math.round(v))}${Math.abs(Math.round(v))}%`)
export const share = (v) => (v == null ? '—' : `${Math.round(v)}%`)
export const drop = (v) => (v == null ? '—' : `−${Math.round(v)}%`)
export const points = (v) => (v == null ? '—' : `${sign(v)}${Math.abs(v).toFixed(1)}`)

/** More than half of the stocks, judged on the whole number the table shows (49.6% is printed as 50%: not a win). */
export const mostStocks = (v) => Math.round(v) > 50
export const fewStocks = (v) => Math.round(v) < 50

/** The line of the card that belongs to the strategy on screen. */
export const lineOf = (strategy, ma) => (strategy === 'ma' ? `ma_${ma[0]}_${ma[1]}` : strategy)

const windowsOf = (id) => id.match(/^ma_(\d+)_(\d+)$/)

/** What the two tables say when counted: on how many of the k rules each yardstick was beaten, and the worst drops. */
export function tally(d) {
  const ids = d.rules.map((r) => r.id)
  const count = (w, key) => ids.filter((id) => mostStocks(d.windows[w].rows[id][key])).length
  const lines = ['5y', 'all'].flatMap((w) => ids.map((id) => d.windows[w].rows[id].median_dd))
  return {
    k: ids.length,
    hold: { five: count('5y', 'beat'), all: count('all', 'beat') },
    steady: { five: count('5y', 'beat_steady'), all: count('all', 'beat_steady') },
    lines: lines.length,
    shallowerThanHold: lines.filter(([rule, , hold]) => rule < hold).length,
    shallowerThanSteady: lines.filter(([rule, steady]) => rule < steady).length,
  }
}

/** The years in which most of the rules were ahead of holding; whether those are exactly the years stocks fell on
 *  average; and whether most of the rules were behind in every other year. */
export function goodYears(d) {
  const ids = d.rules.map((r) => r.id)
  const most = (y, test) => ids.filter((id) => test(y.gap[id])).length * 2 > ids.length
  const ahead = (y) => most(y, (g) => g > 0)
  const good = d.years.filter(ahead)
  const rest = d.years.filter((y) => !ahead(y))
  return {
    good,
    whenFalling: good.length > 0 && good.every((y) => y.hold < 0) && rest.every((y) => y.hold >= 0),
    restBehind: rest.length > 0 && rest.every((y) => most(y, (g) => g < 0)),
  }
}

const zhSome = (n, tail) => (n === 0 ? `没有一条${tail}` : `有 ${n} 条${tail}了`)
const zhAlso = (n) => (n === 0 ? '一条也没有' : `有 ${n} 条`)
const enSome = (n, k) => (n === 0 ? `none of the ${k} rules` : n === k ? `all ${k} rules` : n === 1 ? `one of the ${k} rules` : `${n} of the ${k} rules`)
const enAlso = (n, k) => (n === 0 ? 'none did' : n === k ? 'all of them did' : n === 1 ? 'one did' : `${n} did`)

export const TEXT = {
  zh: {
    title: (k, n) => `经典策略成绩单：${k} 条规则，${n} 只美股大公司股票`,
    sub: '每条规则都用书上最常见的参数，是先定好再看结果的，没有按结果调过。算法和上面的回测一样：信号读图上的收盘价，第二天收盘成交，盈亏含分红，空仓时现金按国库券利率计息。',
    caption: { '5y': '最近五年', all: '全部历史' },
    span: (name, w, hold, dd) => `${name}（${w.from} 到 ${w.to}，${w.n} 只股票）。一直拿着：中间那只股票 ${hold}，最大回撤 ${dd}。`,
    cols: { rule: '规则', says: '做法', time: '持仓时间', ret: '收益（中间那只股票）', won: '规则赢的股票比例', dd: '最大回撤（中间那只股票）',
      self: '规则', steady: '同样仓位', vsHold: '比一直拿着', vsSteady: '比同样仓位' },
    family: { trend: '顺势：涨起来才买', reversal: '逆势：跌下去才买' },
    name: (id) => {
      const m = windowsOf(id)
      return m ? `均线 ${m[1]} / ${m[2]} 日` : { above_200: '站上 200 日线', macd: 'MACD 金叉死叉', breakout: '突破 20 / 10 日', rsi: 'RSI 30 / 70', boll: '布林带' }[id] || id
    },
    says: (id) => (windowsOf(id) ? '快线在慢线上方时持有'
      : { above_200: '收盘价在 200 日线上方时持有', macd: 'MACD 线上穿信号线买，下穿卖', breakout: '创 20 日新高买，创 10 日新低卖',
        rsi: 'RSI 跌破 30 买，升破 70 卖', boll: '跌到下轨买，涨到上轨卖' }[id] || ''),
    onScreen: '（正在看）',
    steadyNote: '同样仓位：不看任何信号，每只股票都一直保持这条规则的平均持仓比例（“持仓时间”那一列），其余拿现金。如果每天随机决定拿不拿股票，拿的机会就是这个比例，平均下来正好是这个结果（不算手续费）。规则赢不过它，说明买卖的时机没有帮上忙。',
    yearsTitle: '逐年看：规则比“一直拿着”多赚或少赚多少个百分点',
    yearsSub: '全部历史这一段，每只股票都照规则做，取平均。第一行是那一年“一直拿着”的平均收益。',
    yearsHold: '一直拿着（平均收益）',
    partial: (y) => `${y.year} 年只算到 ${y.to}。`,
    gap: '',
    mine: (sym, name, c, hold, n) => `${sym} 自己（${name}，最近五年）：规则 ${pct(c.rule)}，同样仓位 ${pct(c.steady)}，一直拿着 ${pct(hold)}。按“规则比拿着多赚多少”在这 ${n} 只股票里排，它超过了 ${c.percentile}% 的股票。`,
    read: '怎么读',
    vsHold: (t) => `和“一直拿着”比：最近五年，${t.k} 条规则里${zhSome(t.hold.five, '在一半以上的股票上赢')}；看全部历史，${zhAlso(t.hold.all)}。`,
    vsSteady: (t) => `和“同样仓位”比，也就是看买卖时机本身有没有用：最近五年${zhSome(t.steady.five, '在一半以上的股票上赢')}，全部历史${zhAlso(t.steady.all)}。${t.steady.five < t.k || t.steady.all < t.k ? '输给它的那些规则，照信号进进出出，还不如不看信号、一直拿同样多的仓位。' : ''}`,
    drops: (t) => (t.shallowerThanHold === t.lines && t.shallowerThanSteady === 0
      ? '最大回撤：每条规则都比“一直拿着”浅，但都比“同样仓位”深。不看信号、一直只拿一部分仓位，回撤比照信号进出还要浅；所以回撤变浅说明不了规则躲开了下跌，少拿股票本身就能做到。'
      : `最大回撤（中间那只股票）：两张表共 ${t.lines} 行，${t.shallowerThanHold} 行比“一直拿着”浅，${t.shallowerThanSteady} 行比“同样仓位”浅。`),
    years: (g) => {
      if (!g.good.length) return '逐年看，没有哪一年是多数规则赢过“一直拿着”的。'
      const list = g.good.map((y, i) => `${y.year} 年（${i ? '' : '股票平均 '}${pct(y.hold)}）`).join('、')
      const falling = g.whenFalling ? (g.good.length === 1 ? '这正是股票平均在跌的那一年' : '这些正是股票平均在跌的年份') : ''
      const rest = g.restBehind ? '其余年份，多数规则都落在后面' : ''
      return `逐年看，多数规则赢过“一直拿着”的年份是 ${list}。${falling && rest ? `${falling}；${rest}。` : falling || rest ? `${falling || rest}。` : ''}`
    },
    chance: (k) => `${k} 条规则放在一起比，总会有一两条看起来不错，这可能只是碰巧。这里的参数是事先定好的；如果自己换参数直到结果好看，就更不能当真。`,
    caveat: (u) => `${sampleSays.zh(u, '（最近五年那张表）')}${survivorsSay.zh}这会抬高“一直拿着”的收益，也会抬高“跌了就买”这类规则（上面的逆势规则）的收益。数据截至 ${u.as_of}，每周更新。`,
    more: '“站上 200 日线”和“突破”不在上面的策略按钮里，可以在“自己搭规则”里搭出来。配对交易是两只股票的规则，它的成绩单在“配对交易”那一页。',
    notReady: '经典策略成绩单还在准备中。',
  },
  en: {
    title: (k, n) => `Report card for the classic rules: ${k} rules, ${n} large US-listed stocks`,
    sub: 'Each rule uses the numbers the textbooks give, fixed before any result was looked at and not tuned since. The method is that of the back-test above: signals read from quoted closes, traded at the next close, returns with dividends, idle cash earning the Treasury-bill rate.',
    caption: { '5y': 'Last five years', all: 'Whole history' },
    span: (name, w, hold, dd) => `${name} (${w.from} to ${w.to}, ${w.n} stocks). Buying and holding: the middle stock made ${hold}, with a worst drop of ${dd}.`,
    cols: { rule: 'Rule', says: 'What it does', time: 'Time invested', ret: 'Return (middle stock)', won: 'Share of stocks the rule did better on', dd: 'Worst drop (middle stock)',
      self: 'Rule', steady: 'Same share', vsHold: 'Than holding', vsSteady: 'Than the same share' },
    family: { trend: 'Trend rules: buy after a rise', reversal: 'Reversal rules: buy after a fall' },
    name: (id) => {
      const m = windowsOf(id)
      return m ? `MA crossover ${m[1]} / ${m[2]}` : { above_200: 'Above the 200-day line', macd: 'MACD cross', breakout: 'Breakout 20 / 10', rsi: 'RSI 30 / 70', boll: 'Bollinger bands' }[id] || id
    },
    says: (id) => (windowsOf(id) ? 'Held while the fast average is above the slow one'
      : { above_200: 'Held while the close is above its 200-day average', macd: 'Buy when MACD crosses above its signal line, sell when below',
        breakout: 'Buy a 20-day high, sell a 10-day low', rsi: 'Buy when RSI falls below 30, sell when it rises above 70',
        boll: 'Buy at the lower band, sell at the upper band' }[id] || ''),
    onScreen: ' (on screen)',
    steadyNote: 'Same share: no signals at all. Each stock is kept at the rule’s average share of time invested (the “Time invested” column) all along, the rest in cash. Deciding at random each day whether to hold the stock, with that same chance of holding it, comes to exactly this on average, before fees. A rule that cannot beat it gained nothing from its timing.',
    yearsTitle: 'Year by year: how far each rule was ahead of or behind buying and holding, in percentage points',
    yearsSub: 'The whole-history window, every stock following the rule, averaged. The first row is what buying and holding made on average that year.',
    yearsHold: 'Buy and hold (average return)',
    partial: (y) => `${y.year} is counted to ${y.to} only.`,
    gap: ' ',
    mine: (sym, name, c, hold, n) => `${sym} itself (${name}, last five years): the rule ${pct(c.rule)}, the same share ${pct(c.steady)}, buy and hold ${pct(hold)}. Ranked by how much the rule made over holding, it sits above ${c.percentile}% of these ${n} stocks.`,
    read: 'How to read it',
    vsHold: (t) => `Against buying and holding: over the last five years, ${enSome(t.hold.five, t.k)} did better on more than half of the stocks; over the whole history, ${enAlso(t.hold.all, t.k)}.`,
    vsSteady: (t) => `Against the same share, which tests the timing itself: over the last five years, ${enSome(t.steady.five, t.k)} did better on more than half of the stocks; over the whole history, ${enAlso(t.steady.all, t.k)}.${t.steady.five < t.k || t.steady.all < t.k ? ' For the rules that lost to it, going in and out on the signals did worse than ignoring them and keeping the same share all along.' : ''}`,
    drops: (t) => (t.shallowerThanHold === t.lines && t.shallowerThanSteady === 0
      ? 'Worst drops: every rule fell less than buying and holding, and every rule fell more than the same share. Holding a part of the position all along, with no signals, cut the worst drop by more than the signals did; so a shallower drop is no proof that a rule stepped aside before the falls: holding less stock does that by itself.'
      : `Worst drops (middle stock): of the ${t.lines} lines in the two tables, ${t.shallowerThanHold} are shallower than buying and holding and ${t.shallowerThanSteady} are shallower than the same share.`),
    years: (g) => {
      if (!g.good.length) return 'Year by year, there was no year in which most of the rules were ahead of buying and holding.'
      const items = g.good.map((y, i) => `${y.year} (${i ? '' : 'stocks averaged '}${pct(y.hold)})`)
      const list = items.length > 1 ? `${items.slice(0, -1).join(', ')} and ${items[items.length - 1]}` : items[0]
      const falling = g.whenFalling ? (g.good.length === 1 ? 'That is exactly the year in which stocks fell on average' : 'Those are exactly the years in which stocks fell on average') : ''
      const rest = g.restBehind ? 'n every other year most of the rules were behind' : ''
      return `Year by year, most of the rules were ahead of buying and holding in ${list}.${falling && rest ? ` ${falling}; i${rest}.` : falling ? ` ${falling}.` : rest ? ` I${rest}.` : ''}`
    },
    chance: (k) => `Put ${k} rules side by side and one or two will look good; that may be chance. The numbers here were fixed in advance. Changing them until the result looks good makes the result worth even less.`,
    caveat: (u) => `${sampleSays.en(u, ' (the five-year table)')} ${survivorsSay.en} That flatters buying and holding, and it also flatters rules that buy after a fall (the reversal rules above). Data to ${u.as_of}, rebuilt weekly.`,
    more: '“Above the 200-day line” and “Breakout” are not among the strategy buttons above; both can be put together under “Build your own”. Pairs trading is a rule for two stocks: its report card is on the Pairs trading page.',
    notReady: 'The report card for the classic rules is still being prepared.',
  },
}
