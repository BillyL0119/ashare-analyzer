import test from 'node:test'
import assert from 'node:assert/strict'
import {
  CHOICES, GROUPS, KINDS, MAX_CONDS, POSITION, STARTERS, canonical, choiceOf, choicesFor, clamp, defaultRule, describe,
  describeRule, errorText, fromChoice, hasPositionExit, parts, problem, ruleKey, ruleProblem,
} from './ruleKinds.js'

test('every menu entry is a whole condition of a known kind, in both languages', () => {
  const ids = new Set()
  for (const c of CHOICES) {
    assert.ok(!ids.has(c.id), c.id)
    ids.add(c.id)
    assert.ok(KINDS[c.k], c.id)
    assert.ok(GROUPS.some((g) => g.id === c.group), c.id)
    assert.deepEqual([...Object.keys(c.set), ...Object.keys(c.ask)].sort(), Object.keys(KINDS[c.k]).sort(), c.id)
    for (const [name, v] of Object.entries(c.set)) {
      const range = KINDS[c.k][name]
      assert.ok(typeof range[0] === 'string' ? range.includes(v) : v >= range[0] && v <= range[1], `${c.id} ${name}`)
    }
    for (const text of [c.zh, c.en]) {
      const slots = (text.match(/\{\w+\}/g) || []).map((s) => s.slice(1, -1)).sort()
      assert.deepEqual(slots, Object.keys(c.ask).sort(), `${c.id}: ${text}`)
    }
    const cond = fromChoice(c.id)
    assert.equal(problem(cond, 'sell'), null, c.id)
    assert.equal(choiceOf(cond).id, c.id)
    assert.deepEqual(Object.keys(cond), ['k', ...Object.keys(KINDS[c.k])], c.id)
  }
  for (const kind of Object.keys(KINDS)) assert.ok(CHOICES.some((c) => c.k === kind), kind)
})

test('the position entries are offered on the sell side only', () => {
  assert.ok(choicesFor('buy').every((c) => !POSITION.includes(c.k)))
  assert.equal(choicesFor('sell').length, CHOICES.length)
  assert.equal(problem(fromChoice('stop'), 'buy'), 'sell_only')
  assert.equal(hasPositionExit(STARTERS.find((s) => s.id === 'dip').rule), true)
  assert.equal(hasPositionExit(STARTERS[0].rule), false)
})

test('changing the entry keeps the numbers the two share, and a close is never a 1-day average by accident', () => {
  assert.deepEqual(fromChoice('ma_down', { k: 'ma_cross', fast: 10, slow: 50, dir: 'up' }), { k: 'ma_cross', fast: 10, slow: 50, dir: 'down' })
  assert.deepEqual(fromChoice('px_up', { k: 'ma_cross', fast: 10, slow: 50, dir: 'up' }), { k: 'ma_cross', fast: 1, slow: 50, dir: 'up' })
  assert.deepEqual(fromChoice('ma_above', { k: 'ma_cross', fast: 1, slow: 60, dir: 'up' }), { k: 'ma_side', fast: 50, slow: 60, dir: 'above' })
  assert.deepEqual(fromChoice('rsi_below', { k: 'breakout', n: 250, dir: 'high' }), { k: 'rsi_side', level: 30, dir: 'below' })
  assert.deepEqual(fromChoice('down_days', { k: 'breakout', n: 250, dir: 'high' }), { k: 'streak', n: 10, dir: 'down' })
  assert.equal(fromChoice('nope'), null)
  assert.equal(choiceOf({ k: 'ma_side', fast: 1, slow: 200, dir: 'above' }).id, 'px_above')
  assert.equal(choiceOf({ k: 'ma_side', fast: 2, slow: 200, dir: 'above' }).id, 'ma_above')
  assert.equal(choiceOf({ k: 'moon' }), null)
})

test('numbers are kept inside their bounds', () => {
  assert.equal(clamp('ma_cross', 'slow', 9999), 250)
  assert.equal(clamp('ma_cross', 'fast', -3), 1)
  assert.equal(clamp('ma_cross', 'fast', 7.6), 8)
  assert.equal(clamp('stop_loss', 'pct', 8.44), 8.4)
  assert.equal(clamp('stop_loss', 'pct', 'abc'), 0.5)
  assert.equal(clamp('rsi_side', 'level', '45'), 45)
})

test('what is wrong with a rule is found before it is sent', () => {
  assert.equal(ruleProblem(defaultRule()), null)
  for (const s of STARTERS) assert.equal(ruleProblem(s.rule), null, s.id)
  const r = defaultRule()
  assert.deepEqual(ruleProblem({ ...r, sell: { all: false, when: [] } }), { code: 'no_conditions', side: 'sell', at: -1 })
  assert.deepEqual(ruleProblem({ ...r, buy: { all: true, when: Array(MAX_CONDS + 1).fill(r.buy.when[0]) } }), { code: 'too_many', side: 'buy', at: -1 })
  const crossed = { ...r, sell: { all: false, when: [r.sell.when[0], { k: 'ma_cross', fast: 30, slow: 20, dir: 'down' }] } }
  assert.deepEqual(ruleProblem(crossed), { code: 'fast_not_under_slow', side: 'sell', at: 1 })
  assert.equal(problem({ k: 'rsi_side', level: 30.5, dir: 'below' }, 'buy'), 'out_of_range')
  assert.equal(problem({ k: 'rsi_side', level: 130, dir: 'below' }, 'buy'), 'out_of_range')
  assert.equal(problem({ k: 'rsi_side', level: 30, dir: 'sideways' }, 'buy'), 'bad_choice')
  assert.equal(problem({ k: 'stop_loss', pct: 7.5 }, 'sell'), null)
  assert.equal(problem({ k: 'eval' }, 'buy'), 'unknown_condition')
})

test('two rules that mean the same have one key', () => {
  const a = { buy: { all: false, when: [{ dir: 'up', slow: 20, fast: 5, k: 'ma_cross', note: 'x' }] },
    sell: { all: true, when: [{ k: 'stop_loss', pct: 8 }, { pct: 8, k: 'stop_loss' }] } }
  assert.deepEqual(canonical(a), { v: 1, buy: { all: true, when: [{ k: 'ma_cross', fast: 5, slow: 20, dir: 'up' }] },
    sell: { all: false, when: [{ k: 'stop_loss', pct: 8 }] } })
  assert.equal(ruleKey(a), ruleKey(canonical(a)))
  const two = { ...a, sell: { all: true, when: [{ k: 'stop_loss', pct: 8 }, { k: 'held_days', n: 5 }] } }
  assert.equal(canonical(two).sell.all, true)
  assert.notEqual(ruleKey(two), ruleKey({ ...two, sell: { ...two.sell, all: false } }))
})

test('a rule is read back in plain words', () => {
  assert.equal(describe({ k: 'ma_cross', fast: 5, slow: 20, dir: 'up' }, 'zh'), '5 日均线上穿 20 日均线')
  assert.equal(describe({ k: 'ma_cross', fast: 1, slow: 20, dir: 'down' }, 'en'), 'the close crosses below the 20-day average')
  assert.equal(describe({ k: 'stop_loss', pct: 7.5 }, 'zh'), '收盘价比买入价低 7.5% 或更多（止损）')
  assert.deepEqual(parts({ k: 'breakout', n: 20, dir: 'high' }, 'en'), ['the close is a new ', { name: 'n', value: 20 }, '-day high'])
  assert.deepEqual(parts({ k: 'moon' }, 'en'), [])
  const dip = STARTERS.find((s) => s.id === 'dip').rule
  assert.deepEqual(describeRule(dip, 'zh'), {
    buy: '没有持仓时：某天收盘时如果收盘价在 200 日均线上方，并且 RSI 低于 30，就在第二天收盘买入。',
    sell: '持仓时：某天收盘时如果 RSI 高于 55，或者收盘价比买入价低 8% 或更多（止损），就在第二天收盘卖出。' })
  assert.deepEqual(describeRule(dip, 'en'), {
    buy: 'Not holding: if at a day’s close the close is above the 200-day average, and RSI is below 30, buy at the next close.',
    sell: 'Holding: if at a day’s close RSI is above 55, or the close is 8% or more under the price paid (stop), sell at the next close.' })
  assert.equal(describeRule(STARTERS[0].rule, 'zh').buy, '没有持仓时：某天收盘时如果 5 日均线在 20 日均线上方，就在第二天收盘买入。')
})

test('errors are sentences, from the page or from the server', () => {
  assert.equal(errorText({ code: 'no_conditions', side: 'sell', at: -1 }, 'zh'), '卖出这边还没有条件：一条只买不卖的规则就是一直拿着。')
  assert.equal(errorText({ code: 'fast_not_under_slow', side: 'sell', at: 1 }, 'zh'), '卖出：第 2 个条件：快线的天数要比慢线少。')
  assert.equal(errorText({ code: 'out_of_range', where: 'buy 3', detail: 'slow: 2 to 250' }, 'en'), 'Buy: A number in condition 3 is out of range.')
  assert.equal(errorText({ code: 'too_many', where: 'buy' }, 'en'), 'A side takes at most 4 conditions.')
  assert.equal(errorText({ code: 'something_new' }, 'en'), 'This is not a rule that can be tested.')
})
