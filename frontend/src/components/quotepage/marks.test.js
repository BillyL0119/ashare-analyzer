// Run with:  node --test frontend/src/components/quotepage/marks.test.js
import test from 'node:test'
import assert from 'node:assert/strict'
import { RULES, parseRule, ruleUrl, tradeMarks } from './marks.js'

test('rules: three crossovers of averages the chart draws, and the three indicators', () => {
  assert.deepEqual(RULES, ['ma:5:20', 'ma:10:50', 'ma:50:200', 'rsi', 'macd', 'boll'])
  assert.deepEqual(parseRule('ma:50:200'), { strategy: 'ma', fast: 50, slow: 200 })
  assert.deepEqual(parseRule('rsi'), { strategy: 'rsi' })
  for (const bad of [null, '', 'ma', 'ma:20:60', 'kdj', 'ma:5:20;drop']) assert.equal(parseRule(bad), null)
})

test('ruleUrl: ten years of the US back-test, windows only for a crossover', () => {
  assert.equal(ruleUrl('AAPL', 'ma:5:20'), '/api/stock/backtest/AAPL?strategy=ma&period=10y&market=us&fast=5&slow=20')
  assert.equal(ruleUrl('BRK.B', 'boll'), '/api/stock/backtest/BRK.B?strategy=boll&period=10y&market=us')
  assert.equal(ruleUrl('AAPL', null), null)
  assert.equal(ruleUrl('', 'rsi'), null)
  assert.equal(ruleUrl('AAPL', 'nope'), null)
})

const ROWS = [
  ['2026-11-30', 10, 11, 9, 10.5, 100], ['2026-12-01', 10.5, 12, 10, 11.5, 200],
  ['2026-12-02', 11.5, 13, 11, 12.5, 150], ['2026-12-03', 12.5, 12.8, 11.9, 12, 90],
]

test('tradeMarks: a buy under the low of its day, a sell over the high of its day', () => {
  const result = {
    trades: [{ side: 'long', buy_date: '2026-11-30', buy_price: 99, sell_date: '2026-12-02', sell_price: 120 }],
    open_trade: { side: 'long', buy_date: '2026-12-03', buy_price: 118 },
  }
  assert.deepEqual(tradeMarks(result, ROWS), { buys: [['2026-11-30', 9], ['2026-12-03', 11.9]], sells: [['2026-12-02', 13]] })
})

test('tradeMarks: prices come from the chart, never from the back-test (its prices include dividends)', () => {
  const m = tradeMarks({ trades: [{ buy_date: '2026-12-01', buy_price: 3.21, sell_date: '2026-12-03', sell_price: 4.56 }] }, ROWS)
  assert.deepEqual(m, { buys: [['2026-12-01', 10]], sells: [['2026-12-03', 12.8]] })
})

test('tradeMarks: nothing is invented', () => {
  assert.deepEqual(tradeMarks(null, ROWS), { buys: [], sells: [] })
  assert.deepEqual(tradeMarks({ trades: [] }, ROWS), { buys: [], sells: [] })
  assert.deepEqual(tradeMarks({ trades: [{ buy_date: '2016-01-04', sell_date: '2016-02-01' }] }, ROWS), { buys: [], sells: [] })   // days the chart has no candle for
  assert.deepEqual(tradeMarks({ trades: [{ side: 'short', buy_date: '2026-12-01', sell_date: '2026-12-02' }] }, ROWS), { buys: [], sells: [] })
  assert.deepEqual(tradeMarks({ trades: [], open_trade: null }, []), { buys: [], sells: [] })
})
