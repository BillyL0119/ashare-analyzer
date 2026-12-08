import { test } from 'node:test'
import assert from 'node:assert/strict'
import { boardText, drop, one, outside, ret, rho, score, whole, wonShare } from './boardText.js'

const ZH = boardText(true)
const EN = boardText(false)
const M = { version: 1, fixed: '2026-12-07', boards: 400, seed: 20261207, top: 10, level: 95.0, crypto_days: 1826, run_in: 205, rules: 9 }
const luck = (median, lo, hi) => ({ median, lo, hi })
const US = {
  market: 'us', instruments: 680, entries: 6120, rules: Array.from({ length: 9 }, (_, i) => ({ id: `r${i}` })),
  from: '2017-09-29', to: '2026-12-04', years: 9.2, as_of: '2026-12-04', built: '2026-12-07T21:48:02+00:00',
  boards: 400, fee_pct: [0.1, 0.1], cash_rule: 'tbill', left_out: [], sample: { members: 480, past: 20, others: 180 },
}
const COINS = { ...US, market: 'crypto', instruments: 19, entries: 171, from: '2021-12-07', to: '2026-12-06', years: 5.0, cash_rule: 'none', left_out: ['SUI'], sample: null }
const TOP = { n: 10, real: 41.9, luck: luck(36.5, 31.9, 50.1), best: { real: 51.5, luck: luck(46.7, 37.2, 64.0) }, where: 'within' }
const BEAT = { defined: 423, real: 14, expected: 21.0, luck: luck(17.0, 7.0, 41.0), where: 'within' }
const NINE = { id: 'rsi', real: 57.8, luck: luck(64.1, 55.3, 90.2), where: 'within' }
const HALVES = [{ from: '2017-09-29', to: '2022-04-29' }, { from: '2022-04-29', to: '2026-12-04' }]

// every sentence of one language, written with the figures above
const all = (T, name) => [
  T.view, T.sub, T.title, T.cardSub, T.marketLabel, T.market.us, T.market.crypto, T.loading, T.failed, T.retry, T.notBuilt,
  T.notBuiltHere.us, T.notBuiltHere.crypto, T.range('30.5', '69.3'), T.lead(US), T.lead(COINS), T.leftOut(['SUI']), T.leftOut(['SUI', 'TON']),
  T.money(US), T.money(COINS), T.money({ ...US, cash_rule: 'none' }), T.noFutures, T.asOf(US), T.onTitle, T.luckTitle, T.luckOne, T.luckBoards(US),
  T.topTitle, T.top(TOP), ...Object.values(T.topWhere), T.best(TOP), T.beat(BEAT, M), ...Object.values(T.beatWhere),
  T.boardTitle, T.sortLabel, ...Object.values(T.sort), T.ruleLabel, T.allRules, T.find, T.findPh.us, T.findPh.crypto,
  ...Object.values(T.groups), ...Object.values(T.cols), T.openChart('NVDA'), T.count(50, 423), T.more(50), T.none, ...T.tableNotes(M),
  T.rulesTitle(9), T.rulesSub, ...T.rulesCols(M), ...Object.values(T.rulesKey), T.rulesNote, T.nine(9),
  T.nineBest(NINE, name), T.nineWorst(NINE, name), ...Object.values(T.nineBestWhere), ...Object.values(T.nineWorstWhere),
  T.memTitle, T.memLead(HALVES), ...T.memCols, T.memRows.ret, T.memRows.timing, T.memRows.stay(43), ...Object.values(T.where), T.memNote,
  T.memSay(0), T.memSay(1), T.memSay(2), T.decTitle, ...T.decCols, T.group(1, 10), T.group(5, 10), T.group(10, 10), T.decNote,
  T.methodTitle, ...T.method(US, M), ...T.method(COINS, M), T.limitsTitle, ...T.limits(US), ...T.limits(COINS), T.fixed(M),
]

test('both languages have the same entries, of the same kind, and lists of the same length', () => {
  const shape = (o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, typeof v === 'object' ? shape(v) : typeof v]))
  assert.deepEqual(shape(EN), shape(ZH))
  assert.equal(all(EN, 'RSI 30 / 70').length, all(ZH, 'RSI 30 / 70').length)
  for (const f of [(T) => T.rulesCols(M), (T) => T.memCols, (T) => T.decCols, (T) => T.method(US, M), (T) => T.method(COINS, M),
    (T) => T.limits(US), (T) => T.limits(COINS), (T) => T.tableNotes(M)]) assert.equal(f(EN).length, f(ZH).length)
  assert.equal(EN.rulesCols(M).length, 8)
  assert.equal(EN.memCols.length, 5)
  assert.equal(EN.method(US, M).length, 8)
  assert.equal(EN.decCols.length, 5)
})

test('figures are written the same way everywhere', () => {
  assert.deepEqual([ret(51.5), ret(-7.1), ret(0), ret(-0), ret(null)], ['+51.5%', '−7.1%', '0.0%', '0.0%', '—'])
  assert.deepEqual([drop(51.9), drop(0.2), drop(undefined)], ['−52%', '0%', '—'])
  assert.deepEqual([whole(55.6), score(92.4), score(null), one(57.8), one(NaN)], ['56%', '92', '—', '57.8', '—'])
  assert.deepEqual([rho(0.18), rho(-0.02), rho(0), rho(null)], ['+0.18', '−0.02', '0.00', '—'])
  assert.equal(wonShare({ closed: 17, won: 9 }), '53%')
  assert.equal(wonShare({ closed: 0, won: 0 }), '—')
})

test('the rules carry the names of the report card', () => {
  assert.equal(ZH.rule('ma_5_20'), '均线 5 / 20 日')
  assert.equal(EN.rule('above_200'), 'Above the 200-day line')
  assert.ok(ZH.says('rsi').length > 0 && EN.says('boll').length > 0)
})

test('English reads right with a count of one', () => {
  assert.match(EN.lead({ ...US, instruments: 1, entries: 1, rules: [{ id: 'rsi' }], years: 1 }), /^1 stock × 1 rule = 1 entry\. .*about 1 year\. $/)
  assert.match(EN.lead(COINS), /^19 coins × 9 rules = 171 entries\. 2021-12-07 to 2026-12-06, about 5 years, a day being a UTC day\. $/)
  assert.equal(EN.leftOut(['SUI']), 'SUI has no full history over this stretch (mostly listed too late) and is left out.')
  assert.equal(EN.leftOut(['SUI', 'TON']), 'SUI, TON have no full history over this stretch (mostly listed too late) and are left out.')
  assert.match(EN.top({ ...TOP, n: 1 }), /^The top entry made \+41\.9% a year\. On the luck boards the top entry made \+36\.5%/)
  assert.match(EN.top(TOP), /^The top 10 entries averaged \+41\.9% a year\. On the luck boards the top 10 averaged \+36\.5% \(range \+31\.9% to \+50\.1%\)\. $/)
  assert.match(EN.beat({ ...BEAT, defined: 1, real: 1 }, M), /^Of 1 entry, 1 has a timing of 95 or more: /)
  assert.match(EN.beat(BEAT, M), /^Of 423 entries, 14 have a timing of 95 or more: the real result beat the same entry on 95% of the luck boards\. If the order of the days held nothing there would still be about 5%, some 21; the luck boards show 7 to 41\. $/)
  assert.match(EN.memSay(1), /^One of the three is outside/)
  assert.match(EN.memSay(2), /^2 of the three are outside/)
  assert.match(EN.memSay(0), /^All three are inside/)
  assert.match(EN.memRows.stay(1), /\(1 entry\)/)
  assert.match(EN.memRows.stay(43), /\(43 entries\)/)
  assert.equal(EN.rulesTitle(1), 'The timing of the 1 rule, beside luck')
  assert.equal(EN.count(50, 6120), '50 of 6,120 shown')
})

test('the fixed numbers come from the method, whole ones written whole', () => {
  for (const T of [ZH, EN]) {
    const text = [T.luckOne, T.luckBoards(US), T.beat(BEAT, M), ...T.tableNotes(M), ...T.rulesCols(M), ...T.method(US, M), ...T.method(COINS, M), T.fixed(M)].join('\n')
    assert.ok(!/95\.0|5\.0%/.test(text), 'a whole number is not written as 95.0')
    for (const n of ['95%', '400', '205', '1,826', '20261207', '2026-12-07', '0.1%']) assert.ok(text.includes(n), `${n} is in the text`)
  }
  assert.match(ZH.beat(BEAT, M), /^423 个策略里，择时不低于 95 的有 14 个，也就是真实的成绩超过了自己在 95% 的运气榜上的成绩。日子的顺序里就算什么都没有，也会有 5% 左右，约 21 个；运气榜上是 7 到 41 个。$/)
})

test('money rules are told as the market has them', () => {
  assert.match(ZH.money(US), /盈亏含分红，空仓时现金按国库券利率计息。$/)
  assert.match(ZH.money(COINS), /各收 0\.1% 手续费，空仓时现金不计息。$/)
  assert.ok(!ZH.money(COINS).includes('分红'))
  assert.match(EN.money(US), /each way; dividends are reinvested and idle cash earns the T-bill rate\.$/)
  assert.match(EN.money(COINS), /each way; idle cash earns nothing\.$/)
  assert.match(ZH.limits(US)[0], /^样本：今天的标普 500 成分股 480 只.*偏向活下来的公司。活下来的公司里.*占便宜。只有一个市场、9\.2 年左右的数据。$/)
  assert.match(ZH.limits(COINS)[0], /^只有 19 个币、5 年的数据/)
})

test('Chinese keeps a space between Chinese characters and Latin letters or digits', () => {
  for (const name of ['RSI 30 / 70', '均线 5 / 20 日', 'MACD 金叉死叉']) {
    for (const t of all(ZH, name)) {
      assert.ok(!/[一-鿿][A-Za-z0-9+−]/.test(t), `no space before a Latin letter or digit: ${t}`)
      assert.ok(!/[A-Za-z0-9%][一-鿿]/.test(t), `no space after a Latin letter or digit: ${t}`)
    }
  }
})

test('no sentence shouts, and none appends an arrow', () => {
  for (const T of [ZH, EN]) for (const t of all(T, 'RSI 30 / 70')) assert.ok(!/[!！→]/.test(t), t)
})

test('how many of the halves\' three figures are outside the luck boards\' range', () => {
  const m = (a, b, c) => ({ ret: { where: a }, timing: { where: b }, stay: { where: c } })
  assert.equal(outside(m('within', 'within', 'within')), 0)
  assert.equal(outside(m('above', 'within', 'below')), 2)
  assert.equal(outside(m('above', 'unknown', 'within')), null)
})
