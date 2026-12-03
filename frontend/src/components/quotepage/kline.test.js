// Run with:  node --test frontend/src/components/quotepage/kline.test.js
import test from 'node:test'
import assert from 'node:assert/strict'
import { MA_PERIODS, sma, periodKey, withLiveBar, visibleWindow } from './kline.js'

const near = (a, b) => assert.ok(Math.abs(a - b) < 1e-9, `${a} is not ${b}`)

test('the five averages', () => {
  assert.deepEqual(MA_PERIODS, [5, 10, 20, 50, 200])
})

test('sma: null until n bars exist, then the mean of the last n closes', () => {
  const out = sma([1, 2, 3, 4, 5, 6], 3)
  assert.deepEqual(out.slice(0, 2), [null, null])
  near(out[2], 2); near(out[3], 3); near(out[4], 4); near(out[5], 5)
  assert.deepEqual(sma([1, 2], 5), [null, null])
  assert.deepEqual(sma([], 5), [])
})

test('sma matches a plain recomputation over a long series', () => {
  const closes = Array.from({ length: 2600 }, (_, i) => 100 + 30 * Math.sin(i / 17) + (i % 7) * 0.13)
  for (const n of MA_PERIODS) {
    const out = sma(closes, n)
    for (const i of [n - 1, n, 777, 2599]) {
      const mean = closes.slice(i - n + 1, i + 1).reduce((a, b) => a + b, 0) / n
      assert.ok(Math.abs(out[i] - mean) < 1e-8)
    }
    assert.equal(out[n - 2], null)
  }
})

test('periodKey: Monday of the week, first of the month', () => {
  assert.equal(periodKey('2026-12-02', '1wk'), '2026-11-30')      // a Wednesday
  assert.equal(periodKey('2026-11-30', '1wk'), '2026-11-30')      // a Monday
  assert.equal(periodKey('2026-12-06', '1wk'), '2026-11-30')      // a Sunday belongs to the week before it
  assert.equal(periodKey('2026-01-02', '1wk'), '2025-12-29')      // across New Year
  assert.equal(periodKey('2026-12-02', '1mo'), '2026-12-01')
})

const DAILY = [['2026-11-30', 10, 11, 9, 10.5, 100], ['2026-12-01', 10.5, 12, 10, 11.5, 200]]
const quote = (over = {}) => ({
  price: 12.2, trade_date: '2026-12-02',
  session_bar: { date: '2026-12-02', open: 11.6, high: 12.1, low: 11.4, volume: 50 }, ...over,
})

test('withLiveBar: today is added after the last completed session and closes on the page price', () => {
  const { rows, live } = withLiveBar(DAILY, quote())
  assert.equal(live, true)
  assert.equal(rows.length, 3)
  assert.deepEqual(rows[2], ['2026-12-02', 11.6, 12.2, 11.4, 12.2, 50])      // high widened to the newer price
  assert.equal(DAILY.length, 2)                                               // the input is not changed
  assert.deepEqual(withLiveBar(DAILY, quote({ price: 11.0 })).rows[2], ['2026-12-02', 11.6, 12.1, 11.0, 11.0, 50])
})

test('withLiveBar: nothing is added without a complete, matching snapshot', () => {
  const same = (q) => { const r = withLiveBar(DAILY, q); assert.equal(r.live, false); assert.equal(r.rows, DAILY) }
  same(null)
  same(quote({ session_bar: null }))
  same(quote({ price: null }))
  same(quote({ trade_date: '2026-12-01' }))                                   // quote and snapshot disagree on the day
  same(quote({ trade_date: '2026-12-01', session_bar: { date: '2026-12-01', open: 1, high: 2, low: 1, volume: 5 } }))   // already a row
  same(quote({ session_bar: { date: '2026-12-02', open: null, high: 12.1, low: 11.4, volume: 50 } }))
  same(quote({ session_bar: { date: '2026-12-02', open: 11.6, high: 0, low: 11.4, volume: 50 } }))
  assert.deepEqual(withLiveBar([], quote()), { rows: [], live: false })
  assert.deepEqual(withLiveBar(null, quote()), { rows: [], live: false })
})

test('withLiveBar: a missing volume leaves the bar without one', () => {
  const { rows } = withLiveBar(DAILY, quote({ session_bar: { date: '2026-12-02', open: 11.6, high: 12.1, low: 11.4, volume: null } }))
  assert.equal(rows[2][5], null)
})

test('withLiveBar: weekly and monthly bars take the day in, or start a new bar', () => {
  const WEEKLY = [['2026-11-23', 8, 9, 7, 8.5, 900, '2026-11-27'], ['2026-11-30', 10, 12, 9, 11.5, 300, '2026-12-01']]
  const wk = withLiveBar(WEEKLY, quote(), '1wk')
  assert.equal(wk.rows.length, 2)
  assert.deepEqual(wk.rows[1], ['2026-11-30', 10, 12.2, 9, 12.2, 350, '2026-12-02'])
  assert.deepEqual(WEEKLY[1], ['2026-11-30', 10, 12, 9, 11.5, 300, '2026-12-01'])

  const monday = quote({ trade_date: '2026-12-07', session_bar: { date: '2026-12-07', open: 12, high: 12.4, low: 11.9, volume: 40 } })
  const next = withLiveBar(WEEKLY, monday, '1wk')
  assert.equal(next.rows.length, 3)
  assert.deepEqual(next.rows[2], ['2026-12-07', 12, 12.4, 11.9, 12.2, 40, '2026-12-07'])

  const MONTHLY = [['2026-11-02', 8, 12, 7, 10.5, 5000, '2026-11-30'], ['2026-12-01', 10.5, 12, 10, 11.5, 200, '2026-12-01']]
  assert.deepEqual(withLiveBar(MONTHLY, quote(), '1mo').rows[1], ['2026-12-01', 10.5, 12.2, 10, 12.2, 250, '2026-12-02'])
  const firstOfMonth = withLiveBar([MONTHLY[0]], quote({ trade_date: '2026-12-01', session_bar: { date: '2026-12-01', open: 10.5, high: 12, low: 10, volume: 200 } }), '1mo')
  assert.equal(firstOfMonth.rows.length, 2)
})

test('visibleWindow: opening view, the reader\'s own window, and following a new bar at the right edge', () => {
  assert.deepEqual(visibleWindow(2516, null, 120), [2396, 2515])
  assert.deepEqual(visibleWindow(80, null, 120), [0, 79])
  assert.deepEqual(visibleWindow(2516, { from: 100, to: 300, len: 2516 }, 120), [100, 300])
  assert.deepEqual(visibleWindow(2517, { from: 2396, to: 2515, len: 2516 }, 120), [2397, 2516])   // was at the edge: moves on
  assert.deepEqual(visibleWindow(2517, { from: 100, to: 300, len: 2516 }, 120), [100, 300])       // was looking at the past: stays
  assert.deepEqual(visibleWindow(50, { from: 100, to: 300, len: 2516 }, 120), [49, 49])
  assert.deepEqual(visibleWindow(0, null, 120), [0, 0])
})
