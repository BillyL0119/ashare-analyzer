import test from 'node:test'
import assert from 'node:assert/strict'
import { SIZE, axisDigits, layout, overlayStroke, paneExtent, paneLevels, pointerDigits, priceDecimals, shortNumber, windowFor } from './deskChartLayout.js'

test('panes stack from the top with a gap for each name', () => {
  const plain = layout(false, 0)
  assert.deepEqual(plain.price, { top: SIZE.top, height: SIZE.price })
  assert.equal(plain.volume, null)
  assert.deepEqual(plain.panes, [])
  assert.equal(plain.height, SIZE.top + SIZE.price + SIZE.foot)

  const full = layout(true, 3)
  assert.equal(full.volume.top, SIZE.top + SIZE.price + SIZE.gap)
  assert.equal(full.panes.length, 3)
  assert.equal(full.panes[0].top, full.volume.top + SIZE.volume + SIZE.gap)
  assert.equal(full.panes[2].top - full.panes[1].top, SIZE.pane + SIZE.gap)
  assert.equal(full.height, full.panes[2].top + SIZE.pane + SIZE.foot)
  assert.equal(layout(false, 1).panes[0].top, SIZE.top + SIZE.price + SIZE.gap)
})

test('the window on show', () => {
  assert.deepEqual(windowFor(0, null, 160), [0, 0])
  assert.deepEqual(windowFor(1000, null, 160), [840, 999])
  assert.deepEqual(windowFor(50, null, 160), [0, 49])
  assert.deepEqual(windowFor(1000, { from: 100, to: 300, len: 1000 }, 160), [100, 300])
  assert.deepEqual(windowFor(1001, { from: 840, to: 999, len: 1000 }, 160), [841, 1000])     // at the right edge: moves on
  assert.deepEqual(windowFor(1001, { from: 100, to: 300, len: 1000 }, 160), [100, 300])      // looking back: stays
  assert.deepEqual(windowFor(200, { from: 500, to: 900, len: 1000 }, 160), [199, 199])
  assert.deepEqual(windowFor(50, null, 160, -110), [-110, 49])                                    // room before a short history
})

test('lines of one overlay differ by stroke', () => {
  const band = { lines: [{ key: 'up' }, { key: 'mid' }, { key: 'lo' }] }
  assert.deepEqual(overlayStroke(band, 0), overlayStroke(band, 2))
  assert.ok(overlayStroke(band, 0).type)
  assert.equal(overlayStroke(band, 1).type, undefined)
  assert.deepEqual(overlayStroke({ lines: [{ key: 'v' }] }, 0), { width: 1.5 })
  const five = { lines: ['tenkan', 'kijun', 'a', 'b', 'chikou'].map((key) => ({ key })) }
  const strokes = five.lines.map((_, i) => JSON.stringify(overlayStroke(five, i)))
  assert.equal(new Set(strokes).size, 5)
})

test('a pane holds its guide levels, and zero under bars', () => {
  const rsi = { lines: [{ style: 'line' }], guides: [70, 30], range: [0, 100] }
  const macd = { lines: [{ style: 'line' }, { style: 'line' }, { style: 'bars' }], guides: [0], range: null }
  const rvol = { lines: [{ style: 'bars' }], guides: [1], range: null }
  const obv = { lines: [{ style: 'line' }], guides: [], range: null }
  assert.deepEqual(paneLevels(rsi), [70, 30])
  assert.deepEqual(paneLevels(macd), [0])
  assert.deepEqual(paneLevels(rvol), [1, 0])
  assert.deepEqual(paneLevels(obv), [])
  assert.deepEqual(paneExtent(rsi, 45, 60), [0, 100])
  const [lo, hi] = paneExtent(macd, 2, 10)
  assert.ok(lo < 0 && hi > 10)
  const [a, b] = paneExtent(obv, 1e7, 1.2e7)
  assert.ok(a > 0.9e7 && a < 1e7 && b > 1.2e7)                 // not stretched down to zero
  assert.deepEqual(paneExtent(obv, Infinity, -Infinity), [0, 1])
  const [c, d] = paneExtent(obv, 5, 5)
  assert.ok(c < 5 && d > 5)
})

test('figures of any size stay short', () => {
  const compact = (v) => `${(v / 1e6).toFixed(1)}M`
  assert.equal(shortNumber(13606400, compact), '13.6M')
  assert.equal(shortNumber(59750, compact), '59,750')
  assert.equal(shortNumber(3794.9, compact), '3,795')
  assert.equal(shortNumber(471.25, compact), '471.3')
  assert.equal(shortNumber(47.4825, compact), '47.48')
  assert.equal(shortNumber(-0.587291, compact), '−0.587')
  assert.equal(shortNumber(0.0512, compact), '0.0512')
  assert.equal(shortNumber(0.000123457, compact), '0.000123')
  assert.equal(shortNumber(0, compact), '0')
  assert.equal(shortNumber(null, compact), '—')
  assert.equal(shortNumber(NaN, compact), '—')
})

test('a price is written with the decimals its own recent prices use', () => {
  const rows = (prices) => prices.map((p, i) => [`2026-01-${String(i + 1).padStart(2, '0')}`, p, p, p, p, 0])
  assert.equal(priceDecimals(rows([778.78, 779.4, 780])), 2)                // cents
  assert.equal(priceDecimals(rows([30.12, 30.125, 30.13])), 3)              // silver: steps of 0.005
  assert.equal(priceDecimals(rows([4.5235, 4.524])), 4)                     // copper: steps of 0.0005
  assert.equal(priceDecimals(rows([0.12345, 0.1235])), 5)                   // a small coin
  assert.equal(priceDecimals(rows([0.00001234567])), 6)                     // never more than six
  assert.equal(priceDecimals(rows([26000, 26105])), 2)                      // whole numbers still get two
  assert.equal(priceDecimals([]), 2)
  // only the recent bars count: an old price with many decimals does not widen today's read-out
  assert.equal(priceDecimals([...rows([12.3456]), ...rows(new Array(60).fill(140.12))]), 2)
  assert.equal(priceDecimals([['2026-01-01', null, undefined, NaN, 'x', 0]]), 2)
  // 0.1 + 0.2 is not exactly 0.3 in a computer; that must not count as more decimals
  assert.equal(priceDecimals(rows([0.1 + 0.2, 1.1 * 3])), 2)
})

test('decimals on the price axis and beside the crosshair follow the size of the price', () => {
  assert.deepEqual([90000, 1000, 999.5, 5, 4.99, 1, 0.5, 0.1, 0.05, 0.01, 0.005, 0].map(axisDigits), [0, 0, 2, 2, 3, 3, 4, 4, 5, 5, 6, 2])
  assert.equal(axisDigits(-37.63), 2)
  assert.deepEqual([89123.45, 10000, 2650.3, 778.78, 3.512, 0.1234].map(pointerDigits), [0, 0, 1, 2, 3, 4])
})
