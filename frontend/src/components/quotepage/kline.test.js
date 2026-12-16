// Run with:  node --test frontend/src/components/quotepage/kline.test.js
import test from 'node:test'
import assert from 'node:assert/strict'
import { MA_PERIODS, sma, periodKey, withLiveBar, visibleWindow, ema, macd, rsi, boll, dotLonePoints, candleScale } from './kline.js'

test('dotLonePoints: only a value with no neighbour gets a dot', () => {
  assert.deepEqual(dotLonePoints([null, null, 3]), [null, null, { value: 3, symbol: 'circle', symbolSize: 5 }])
  assert.deepEqual(dotLonePoints([null, 2, 3]), [null, 2, 3])
  assert.deepEqual(dotLonePoints([1]), [{ value: 1, symbol: 'circle', symbolSize: 5 }])
  assert.deepEqual(dotLonePoints([]), [])
})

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
  // A short history keeps room before its first bar (lowest = firstSlot): the opening view starts in that room
  assert.deepEqual(visibleWindow(5, null, 104, -99), [-99, 4])
  assert.deepEqual(visibleWindow(6, { from: -99, to: 4, len: 5 }, 104, -98), [-98, 5])             // a new bar at the edge
  assert.deepEqual(visibleWindow(5, { from: -200, to: 4, len: 5 }, 104, -99), [-99, 4])            // never before the room
})

// ── Indicators ──

const WAVE = Array.from({ length: 400 }, (_, i) => 100 + 25 * Math.sin(i / 11) + 9 * Math.cos(i / 3.7) + i * 0.05)

test('ema: starts on the first value and weights the newest by 2 / (n + 1)', () => {
  const out = ema([10, 11, 12], 3)
  near(out[0], 10); near(out[1], 10.5); near(out[2], 11.25)
  assert.deepEqual(ema([], 5), [])
  assert.ok(ema(new Array(50).fill(7), 12).every((v) => Math.abs(v - 7) < 1e-12))       // a flat price stays flat
})

test('macd: the difference of two exponential averages, its signal line, and the gap between them', () => {
  const { dif, dea, hist } = macd(WAVE)
  const e12 = ema(WAVE, 12); const e26 = ema(WAVE, 26)
  assert.equal(dif[24], null); assert.notEqual(dif[25], null)                              // 26 bars for the slow average
  assert.equal(dea[32], null); assert.notEqual(dea[33], null)                              // 9 more for the signal line
  for (const i of [25, 60, 399]) near(dif[i], e12[i] - e26[i])
  const sig = ema(WAVE.map((_, i) => e12[i] - e26[i]), 9)
  for (const i of [33, 200, 399]) { near(dea[i], sig[i]); near(hist[i], dif[i] - dea[i]) }
  const flat = macd(new Array(60).fill(50))
  near(flat.dif[59], 0); near(flat.hist[59], 0)
  assert.deepEqual(macd([1, 2, 3]).dif, [null, null, null])
})

test('rsi: Wilder smoothing, 100 with no losses, 0 with no gains, 50 on a flat price', () => {
  // The closes of a worked example many RSI tutorials use; 70.46, 66.25 and 66.48 are what Wilder's smoothing gives for them
  const closes = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00, 46.03, 46.41, 46.22, 45.64]
  const out = rsi(closes)
  assert.equal(out[13], null)
  assert.ok(Math.abs(out[14] - 70.46) < 0.01, String(out[14]))
  const d = closes.slice(1, 15).map((c, i) => c - closes[i])                                // the first value, straight from the definition
  const up = d.filter((x) => x > 0).reduce((a, b) => a + b, 0) / 14
  const dn = -d.filter((x) => x < 0).reduce((a, b) => a + b, 0) / 14
  near(out[14], 100 - 100 / (1 + up / dn))
  assert.ok(Math.abs(out[15] - 66.25) < 0.01, String(out[15]))
  assert.ok(Math.abs(out[16] - 66.48) < 0.01, String(out[16]))
  near(rsi(Array.from({ length: 30 }, (_, i) => 10 + i))[29], 100)
  near(rsi(Array.from({ length: 30 }, (_, i) => 100 - i))[29], 0)
  near(rsi(new Array(30).fill(5))[29], 50)
  assert.deepEqual(rsi([1, 2, 3]), [null, null, null])
  assert.ok(rsi(WAVE).slice(14).every((v) => v >= 0 && v <= 100))
})

test('boll: the 20-bar average and two standard deviations of those 20 closes each way', () => {
  const { up, mid, lo } = boll(WAVE)
  assert.equal(up[18], null); assert.notEqual(up[19], null)
  for (const i of [19, 123, 399]) {
    const w = WAVE.slice(i - 19, i + 1)
    const mean = w.reduce((a, b) => a + b, 0) / 20
    const sd = Math.sqrt(w.reduce((a, b) => a + (b - mean) ** 2, 0) / 20)
    assert.ok(Math.abs(mid[i] - mean) < 1e-9)
    assert.ok(Math.abs(up[i] - (mean + 2 * sd)) < 1e-7); assert.ok(Math.abs(lo[i] - (mean - 2 * sd)) < 1e-7)
  }
  const flat = boll(new Array(40).fill(12.5))
  near(flat.up[39], 12.5); near(flat.lo[39], 12.5)                                         // no movement, no width
})

test('candleScale: the price scale fits the candles in view, rounded out like an ECharts axis', () => {
  // BRK.A: candles 729,578 to 894,950 -> 720,000 to 900,000 (what ECharts shows for them by itself)
  assert.deepEqual(candleScale([[730000, 760000, 729578, 761000], [880000, 890000, 870000, 894950]], 0, 1), { min: 720000, max: 900000, interval: 30000 })
  // CDT after a 99.99% fall: only the candles count, whatever the averages above them; the axis starts at 0
  const cdt = [[3400, 3300, 3200, 3449.5], [2, 1.5, 1.2, 2.1], [0.05, 0.04, 0.037, 0.06]]
  assert.deepEqual(candleScale(cdt, 0, 2), { min: 0, max: 3500, interval: 500 })
  // the window: only candles from..to, the empty room before a short history (index < 0) and past the end skipped
  assert.deepEqual(candleScale(cdt, 1, 2), { min: 0, max: 2.5, interval: 0.5 })
  assert.deepEqual(candleScale(cdt, -30, 0), { min: 3200, max: 3450, interval: 50 })
  assert.deepEqual(candleScale(cdt, 2, 9), { min: 0.035, max: 0.06, interval: 0.005 })
  // small prices keep their decimals without float noise (0.33 / 0.005 is 66.00000000000001 in floating point)
  assert.deepEqual(candleScale([[0.31, 0.32, 0.3, 0.33]], 0, 0), { min: 0.3, max: 0.33, interval: 0.005 })
  assert.deepEqual(candleScale([[12.5, 13.1, 12.43, 13.27]], 0, 0), { min: 12.4, max: 13.4, interval: 0.2 })   // steps of 0.2
  // one flat price still gets a scale around it; missing values are skipped; nothing in view: null
  assert.deepEqual(candleScale([[10, 10, 10, 10]], 0, 0), { min: 9.9, max: 10.1, interval: 0.05 })
  assert.deepEqual(candleScale([[null, 5, 4, 6]], 0, 0), { min: 4, max: 6, interval: 0.5 })
  assert.equal(candleScale(cdt, 5, 9), null)
  assert.equal(candleScale([], 0, 0), null)
})
