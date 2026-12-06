// "Build your own" rules for the back-test: the conditions a reader can pick, in words. No React (ruleKinds.test.js).
//
// A rule is data: { buy: { all, when: [condition] }, sell: { all, when: [condition] } }, each condition one of
// KINDS with numbers inside bounds. The server holds the same list (backend/services/rules.py) and checks every
// rule again; it runs its own code for each condition and never anything a visitor typed.

export const MAX_CONDS = 4

// kind -> parameters: [lowest, highest] for a number, a list of words for a choice. Mirrors rules.KINDS on the
// server (backend/tests/test_rule_lab.py reads this block and compares).
export const KINDS = {
  ma_cross: { fast: [1, 200], slow: [2, 250], dir: ['up', 'down'] },
  ma_side: { fast: [1, 200], slow: [2, 250], dir: ['above', 'below'] },
  rsi_cross: { level: [1, 99], dir: ['up', 'down'] },
  rsi_side: { level: [1, 99], dir: ['above', 'below'] },
  macd_cross: { dir: ['up', 'down'] },
  macd_side: { dir: ['above', 'below'] },
  macd_zero: { dir: ['above', 'below'] },
  boll: { band: ['lower', 'upper'] },
  breakout: { n: [2, 260], dir: ['high', 'low'] },
  change: { n: [1, 260], pct: [0.5, 90], dir: ['up', 'down'] },
  streak: { n: [2, 10], dir: ['up', 'down'] },
  stop_loss: { pct: [0.5, 90] },
  take_profit: { pct: [0.5, 500] },
  trail_stop: { pct: [0.5, 90] },
  held_days: { n: [1, 500] },
}
export const POSITION = ['stop_loss', 'take_profit', 'trail_stop', 'held_days']     // sell side only
const DECIMAL = ['pct']                                                              // one decimal allowed; the rest whole

// What the menu offers: a kind with its direction fixed, so every entry reads as one sentence. `set` is fixed,
// `ask` are the numbers the reader fills in (with the value a new condition starts from). In a sentence {x} is
// the place of number x. An average of 1 day is the close itself: those entries say "the close".
export const CHOICES = [
  { id: 'ma_up', group: 'ma', k: 'ma_cross', set: { dir: 'up' }, ask: { fast: 5, slow: 20 },
    zh: '{fast} 日均线上穿 {slow} 日均线', en: 'the {fast}-day average crosses above the {slow}-day average' },
  { id: 'ma_down', group: 'ma', k: 'ma_cross', set: { dir: 'down' }, ask: { fast: 5, slow: 20 },
    zh: '{fast} 日均线下穿 {slow} 日均线', en: 'the {fast}-day average crosses below the {slow}-day average' },
  { id: 'ma_above', group: 'ma', k: 'ma_side', set: { dir: 'above' }, ask: { fast: 50, slow: 200 },
    zh: '{fast} 日均线在 {slow} 日均线上方', en: 'the {fast}-day average is above the {slow}-day average' },
  { id: 'ma_below', group: 'ma', k: 'ma_side', set: { dir: 'below' }, ask: { fast: 50, slow: 200 },
    zh: '{fast} 日均线在 {slow} 日均线下方', en: 'the {fast}-day average is below the {slow}-day average' },
  { id: 'px_up', group: 'ma', k: 'ma_cross', set: { fast: 1, dir: 'up' }, ask: { slow: 20 },
    zh: '收盘价上穿 {slow} 日均线', en: 'the close crosses above the {slow}-day average' },
  { id: 'px_down', group: 'ma', k: 'ma_cross', set: { fast: 1, dir: 'down' }, ask: { slow: 20 },
    zh: '收盘价跌破 {slow} 日均线', en: 'the close crosses below the {slow}-day average' },
  { id: 'px_above', group: 'ma', k: 'ma_side', set: { fast: 1, dir: 'above' }, ask: { slow: 200 },
    zh: '收盘价在 {slow} 日均线上方', en: 'the close is above the {slow}-day average' },
  { id: 'px_below', group: 'ma', k: 'ma_side', set: { fast: 1, dir: 'below' }, ask: { slow: 200 },
    zh: '收盘价在 {slow} 日均线下方', en: 'the close is below the {slow}-day average' },

  { id: 'rsi_below', group: 'rsi', k: 'rsi_side', set: { dir: 'below' }, ask: { level: 30 },
    zh: 'RSI 低于 {level}', en: 'RSI is below {level}' },
  { id: 'rsi_above', group: 'rsi', k: 'rsi_side', set: { dir: 'above' }, ask: { level: 70 },
    zh: 'RSI 高于 {level}', en: 'RSI is above {level}' },
  { id: 'rsi_down', group: 'rsi', k: 'rsi_cross', set: { dir: 'down' }, ask: { level: 30 },
    zh: 'RSI 当天跌破 {level}', en: 'RSI falls under {level} that day' },
  { id: 'rsi_up', group: 'rsi', k: 'rsi_cross', set: { dir: 'up' }, ask: { level: 70 },
    zh: 'RSI 当天升破 {level}', en: 'RSI rises over {level} that day' },

  { id: 'macd_up', group: 'macd', k: 'macd_cross', set: { dir: 'up' }, ask: {},
    zh: 'MACD 线上穿信号线', en: 'the MACD line crosses above its signal line' },
  { id: 'macd_down', group: 'macd', k: 'macd_cross', set: { dir: 'down' }, ask: {},
    zh: 'MACD 线下穿信号线', en: 'the MACD line crosses below its signal line' },
  { id: 'macd_above', group: 'macd', k: 'macd_side', set: { dir: 'above' }, ask: {},
    zh: 'MACD 线在信号线上方', en: 'the MACD line is above its signal line' },
  { id: 'macd_below', group: 'macd', k: 'macd_side', set: { dir: 'below' }, ask: {},
    zh: 'MACD 线在信号线下方', en: 'the MACD line is below its signal line' },
  { id: 'macd_pos', group: 'macd', k: 'macd_zero', set: { dir: 'above' }, ask: {},
    zh: 'MACD 线在零轴上方', en: 'the MACD line is above zero' },
  { id: 'macd_neg', group: 'macd', k: 'macd_zero', set: { dir: 'below' }, ask: {},
    zh: 'MACD 线在零轴下方', en: 'the MACD line is below zero' },

  { id: 'boll_lower', group: 'boll', k: 'boll', set: { band: 'lower' }, ask: {},
    zh: '收盘价碰到或跌破布林带下轨', en: 'the close is at or under the lower Bollinger band' },
  { id: 'boll_upper', group: 'boll', k: 'boll', set: { band: 'upper' }, ask: {},
    zh: '收盘价碰到或升破布林带上轨', en: 'the close is at or over the upper Bollinger band' },

  { id: 'high', group: 'price', k: 'breakout', set: { dir: 'high' }, ask: { n: 20 },
    zh: '收盘价创 {n} 日新高', en: 'the close is a new {n}-day high' },
  { id: 'low', group: 'price', k: 'breakout', set: { dir: 'low' }, ask: { n: 20 },
    zh: '收盘价创 {n} 日新低', en: 'the close is a new {n}-day low' },
  { id: 'fell', group: 'price', k: 'change', set: { dir: 'down' }, ask: { n: 5, pct: 10 },
    zh: '{n} 个交易日里跌了 {pct}% 或更多', en: 'the close is {pct}% or more below the close {n} days before' },
  { id: 'rose', group: 'price', k: 'change', set: { dir: 'up' }, ask: { n: 5, pct: 10 },
    zh: '{n} 个交易日里涨了 {pct}% 或更多', en: 'the close is {pct}% or more above the close {n} days before' },
  { id: 'down_days', group: 'price', k: 'streak', set: { dir: 'down' }, ask: { n: 3 },
    zh: '连续 {n} 天收跌', en: '{n} lower closes in a row' },
  { id: 'up_days', group: 'price', k: 'streak', set: { dir: 'up' }, ask: { n: 3 },
    zh: '连续 {n} 天收涨', en: '{n} higher closes in a row' },

  { id: 'stop', group: 'held', k: 'stop_loss', set: {}, ask: { pct: 8 },
    zh: '收盘价比买入价低 {pct}% 或更多（止损）', en: 'the close is {pct}% or more under the price paid (stop)' },
  { id: 'target', group: 'held', k: 'take_profit', set: {}, ask: { pct: 20 },
    zh: '收盘价比买入价高 {pct}% 或更多（止盈）', en: 'the close is {pct}% or more over the price paid (target)' },
  { id: 'trail', group: 'held', k: 'trail_stop', set: {}, ask: { pct: 10 },
    zh: '收盘价从买入后的最高点回落 {pct}% 或更多', en: 'the close is {pct}% or more under its highest since buying' },
  { id: 'days', group: 'held', k: 'held_days', set: {}, ask: { n: 20 },
    zh: '买入后满 {n} 个交易日', en: '{n} trading days have passed since buying' },
]

export const GROUPS = [
  { id: 'ma', zh: '均线', en: 'Moving averages' },
  { id: 'rsi', zh: 'RSI（14 日）', en: 'RSI (14 days)' },
  { id: 'macd', zh: 'MACD（12/26/9）', en: 'MACD (12/26/9)' },
  { id: 'boll', zh: '布林带（20 日，2 倍标准差）', en: 'Bollinger bands (20 days, 2 standard deviations)' },
  { id: 'price', zh: '价格', en: 'Price' },
  { id: 'held', zh: '持仓（只用于卖出）', en: 'The position (sell side only)' },
]

const BY_ID = Object.fromEntries(CHOICES.map((c) => [c.id, c]))

/** The menu entry a condition belongs to, or null when it is not one the menu knows. */
export function choiceOf(cond) {
  if (!cond || !KINDS[cond.k]) return null
  const price = (cond.k === 'ma_cross' || cond.k === 'ma_side') && cond.fast === 1
  return CHOICES.find((c) => c.k === cond.k && ('fast' in c.set) === price
    && Object.entries(c.set).every(([name, v]) => cond[name] === v)) || null
}

/** The menu entries of one side: the position entries exist on the sell side only. */
export function choicesFor(side) {
  return CHOICES.filter((c) => side === 'sell' || !POSITION.includes(c.k))
}

/** A new condition for a menu entry. Numbers the old condition shares with it are kept. */
export function fromChoice(id, old) {
  const c = BY_ID[id]
  if (!c) return null
  const out = { k: c.k, ...c.set }
  for (const [name, start] of Object.entries(c.ask)) {
    const kept = old && typeof old[name] === 'number' && !(name in c.set) ? old[name] : start
    out[name] = clamp(c.k, name, name === 'fast' && kept === 1 ? start : kept)
  }
  return ordered(out)
}

/** A number brought inside the bounds of its parameter (whole, or one decimal for a percentage). */
export function clamp(kind, name, value) {
  const [lo, hi] = KINDS[kind][name]
  const n = Number(value)
  if (!Number.isFinite(n)) return lo
  const tidy = DECIMAL.includes(name) ? Math.round(n * 10) / 10 : Math.round(n)
  return Math.min(hi, Math.max(lo, tidy))
}

function ordered(cond) {
  const out = { k: cond.k }
  for (const name of Object.keys(KINDS[cond.k])) out[name] = cond[name]
  return out
}

/** What is wrong with one condition, as a code the page has a sentence for, or null. */
export function problem(cond, side) {
  const spec = cond && KINDS[cond.k]
  if (!spec) return 'unknown_condition'
  if (side === 'buy' && POSITION.includes(cond.k)) return 'sell_only'
  for (const [name, range] of Object.entries(spec)) {
    const v = cond[name]
    if (typeof range[0] === 'string') {
      if (!range.includes(v)) return 'bad_choice'
    } else if (typeof v !== 'number' || !Number.isFinite(v) || v < range[0] || v > range[1]
      || (!DECIMAL.includes(name) && !Number.isInteger(v))) return 'out_of_range'
  }
  if ((cond.k === 'ma_cross' || cond.k === 'ma_side') && cond.fast >= cond.slow) return 'fast_not_under_slow'
  return null
}

/** The first thing wrong with a rule: { code, side, at } or null. `at` counts conditions from 0. */
export function ruleProblem(rule) {
  for (const side of ['buy', 'sell']) {
    const when = rule?.[side]?.when
    if (!Array.isArray(when) || !when.length) return { code: 'no_conditions', side, at: -1 }
    if (when.length > MAX_CONDS) return { code: 'too_many', side, at: -1 }
    for (let i = 0; i < when.length; i += 1) {
      const code = problem(when[i], side)
      if (code) return { code, side, at: i }
    }
  }
  return null
}

/** The rule as the server wants it: known keys in a fixed order. Two rules that mean the same give the same text. */
export function canonical(rule) {
  const side = (name, everyByDefault) => {
    const when = []
    for (const c of rule[name].when.map(ordered)) if (!when.some((x) => JSON.stringify(x) === JSON.stringify(c))) when.push(c)
    return { all: when.length > 1 ? Boolean(rule[name].all) : everyByDefault, when }
  }
  return { v: 1, buy: side('buy', true), sell: side('sell', false) }
}

export const ruleKey = (rule) => JSON.stringify(canonical(rule))

/** A sentence cut at its numbers: ['the ', { name: 'fast', value: 5 }, '-day average ...']. */
export function parts(cond, lang) {
  const c = choiceOf(cond)
  if (!c) return []
  return (lang === 'zh' ? c.zh : c.en).split(/(\{\w+\})/).filter(Boolean)
    .map((piece) => (piece[0] === '{' ? { name: piece.slice(1, -1), value: cond[piece.slice(1, -1)] } : piece))
}

export const describe = (cond, lang) => parts(cond, lang).map((p) => (typeof p === 'string' ? p : String(p.value))).join('')

/** The whole rule in two sentences, the way the page reads it back to the reader. */
export function describeRule(rule, lang) {
  const zh = lang === 'zh'
  // Chinese text keeps a space before a Latin letter or a digit ("并且 RSI 低于 30")
  const after = (word, text) => (/^[A-Za-z0-9]/.test(text) ? `${word} ${text}` : `${word}${text}`)
  const side = (name) => {
    const { all, when } = rule[name]
    const list = when.map((c) => describe(c, lang))
    if (!zh) return list.join(all ? ', and ' : ', or ')
    return list.map((text, i) => (i ? after(all ? '，并且' : '，或者', text) : text)).join('')
  }
  return zh
    ? { buy: `没有持仓时：某天收盘时${after('如果', side('buy'))}，就在第二天收盘买入。`,
        sell: `持仓时：某天收盘时${after('如果', side('sell'))}，就在第二天收盘卖出。` }
    : { buy: `Not holding: if at a day’s close ${side('buy')}, buy at the next close.`,
        sell: `Holding: if at a day’s close ${side('sell')}, sell at the next close.` }
}

/** True when the rule has a condition about the position (a stop, a target, a number of days). */
export const hasPositionExit = (rule) => (rule?.sell?.when || []).some((c) => POSITION.includes(c.k))

const cond = (id, numbers) => ({ ...fromChoice(id), ...numbers })
const rule = (buy, sell, extra = {}) => ({ buy: { all: true, when: buy, ...extra.buy }, sell: { all: false, when: sell, ...extra.sell } })

// Rules to start from. The first four are the page's built-in strategies written as conditions (they give the
// same trades); the last two show a filter and a stop.
export const STARTERS = [
  { id: 'ma', zh: '均线：快线在慢线上方就持有', en: 'Averages: hold while the fast one is above',
    rule: rule([cond('ma_above', { fast: 5, slow: 20 })], [cond('ma_below', { fast: 5, slow: 20 })]) },
  { id: 'rsi', zh: 'RSI：跌破 30 买，升破 70 卖', en: 'RSI: buy under 30, sell over 70',
    rule: rule([cond('rsi_down', { level: 30 })], [cond('rsi_up', { level: 70 })]) },
  { id: 'macd', zh: 'MACD：金叉买，死叉卖', en: 'MACD: buy the cross up, sell the cross down',
    rule: rule([cond('macd_up')], [cond('macd_down')]) },
  { id: 'boll', zh: '布林带：下轨买，上轨卖', en: 'Bands: buy the lower, sell the upper',
    rule: rule([cond('boll_lower')], [cond('boll_upper')]) },
  { id: 'breakout', zh: '突破：20 日新高买，10 日新低卖', en: 'Breakout: buy a 20-day high, sell a 10-day low',
    rule: rule([cond('high', { n: 20 })], [cond('low', { n: 10 })]) },
  { id: 'dip', zh: '回调：长期向上时买超卖，带止损', en: 'Dip: buy oversold in an uptrend, with a stop',
    rule: rule([cond('px_above', { slow: 200 }), cond('rsi_below', { level: 30 })], [cond('rsi_above', { level: 55 }), cond('stop', { pct: 8 })]) },
]

export const defaultRule = () => JSON.parse(JSON.stringify(STARTERS[0].rule))

// What the server (or problem() above) says is wrong, in the reader's words. {n} is the place of the condition.
export const ERRORS = {
  zh: {
    no_conditions: { buy: '买入这边还没有条件。', sell: '卖出这边还没有条件：一条只买不卖的规则就是一直拿着。' },
    too_many: `每一边最多 ${MAX_CONDS} 个条件。`,
    out_of_range: '第 {n} 个条件里有数字超出了范围。',
    fast_not_under_slow: '第 {n} 个条件：快线的天数要比慢线少。',
    sell_only: '第 {n} 个条件说的是持仓，只能放在卖出这边。',
    unknown_condition: '第 {n} 个条件不在列表里。',
    bad_choice: '第 {n} 个条件不完整。',
    not_a_rule: '这不是一条能回测的规则。',
    side: { buy: '买入', sell: '卖出' },
  },
  en: {
    no_conditions: { buy: 'The buy side has no condition yet.', sell: 'The sell side has no condition yet: a rule that only buys is buying and holding.' },
    too_many: `A side takes at most ${MAX_CONDS} conditions.`,
    out_of_range: 'A number in condition {n} is out of range.',
    fast_not_under_slow: 'Condition {n}: the fast average needs fewer days than the slow one.',
    sell_only: 'Condition {n} is about the position held and belongs on the sell side.',
    unknown_condition: 'Condition {n} is not on the list.',
    bad_choice: 'Condition {n} is incomplete.',
    not_a_rule: 'This is not a rule that can be tested.',
    side: { buy: 'Buy', sell: 'Sell' },
  },
}

/** { code, side, at } (ruleProblem) or the server's { code, where } as one sentence. */
export function errorText(p, lang) {
  const L = ERRORS[lang === 'zh' ? 'zh' : 'en']
  let { side, at } = p
  if (p.where) {                                              // the server's "sell 2": the side and the place from 1
    const [s, n] = String(p.where).split(' ')
    side = s
    at = n ? Number(n) - 1 : -1
  }
  const text = L[p.code] || L.not_a_rule
  if (typeof text === 'object') return text[side] || L.not_a_rule
  const line = text.replace('{n}', String((at ?? 0) + 1))
  return L.side[side] && text.includes('{n}') ? `${L.side[side]}${lang === 'zh' ? '：' : ': '}${line}` : line
}
