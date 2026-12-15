import test from 'node:test'
import assert from 'node:assert/strict'
import { dateFits, dateLabelRule, dateStep, firstSlot, forgetChart, priceDigits, rememberChart, roomBefore, textWidth } from './klineLook.js'

test('a short history keeps room before its first candle', () => {
  assert.equal(firstSlot(5, 104), -99)       // five weekly candles of a new listing on a chart with room for 104
  assert.equal(firstSlot(2516, 120), 0)      // a long history fills the chart
  assert.equal(firstSlot(120, 120), 0)
  assert.deepEqual(roomBefore(13, 40), { min: -27 })
  assert.deepEqual(roomBefore(400, 40), {})
})

test('decimals of a price by its size', () => {
  assert.deepEqual([24186.78, 1000, 778.5, 5, 4.99, 0.5, 0].map(priceDigits), [0, 0, 2, 2, 3, 3, 2])
})

test('the step between two dates leaves room for a date and a gap', () => {
  assert.equal(dateStep(8, 62), 15)          // 82 px needed, 8 px a candle: 10.25 candles, the next step up is 15
  assert.equal(dateStep(4.7, 62), 20)
  assert.equal(dateStep(48, 62), 2)
  assert.equal(dateStep(100, 62), 1)
  assert.equal(dateStep(0.3, 62), 300)
  assert.equal(dateStep(0.1, 62), 1000)      // past the list: whole five-hundreds
  assert.equal(dateStep(0, 62), 500)
  assert.equal(dateStep(NaN, 62), 500)
  for (const band of [0.2, 1, 3.3, 7, 12, 40]) assert.ok(dateStep(band, 62) * band >= 82, `band ${band}`)
})

test('a date is written on the step and only when it is whole', () => {
  assert.equal(dateFits(40, 20, 300, 62, 1000), true)
  assert.equal(dateFits(41, 20, 300, 62, 1000), false)           // off the step
  assert.equal(dateFits(40, 20, 20, 62, 1000), false)            // would be cut at the left edge
  assert.equal(dateFits(40, 20, 32, 62, 1000), true)             // just inside
  assert.equal(dateFits(40, 20, 31.5, 62, 1000), false)
  assert.equal(dateFits(40, 20, 980, 62, 1000), false)           // would be cut at the right edge
  assert.equal(dateFits(40, 20, 968, 62, 1000), true)
})

test('text width without a browser is a rough figure', () => {
  assert.equal(textWidth('2026-12-04', '11px sans-serif'), 65)
})

// A stand-in chart: candles `band` px apart, the first one in view at index `from`, plot starting at x = 4
const chart = (from, band, width = 1030) => ({
  getWidth: () => width,
  convertToPixel: (_finder, k) => 4 + (k - from + 0.5) * band,
})

test('the rule: dates on the same candles while the chart is dragged, none cut at the left edge', () => {
  const shown = (rule, from, count = 120) => {
    const out = []
    for (let i = from; i < from + count; i += 1) if (rule(i)) out.push(i)
    return out
  }
  let from = 2400
  rememberChart('a', { getWidth: () => 1030, convertToPixel: (_f, k) => 4 + (k - from + 0.5) * 8 })
  const rule = dateLabelRule('a', 62)
  // 8 px a candle: every 15th candle. Candle 2400 is the first in view: its date would start left of the canvas
  assert.deepEqual(shown(rule, 2400), [2415, 2430, 2445, 2460, 2475, 2490, 2505])
  // dragged by one candle: the same candles keep their dates
  from = 2399
  assert.deepEqual(shown(rule, 2399), [2415, 2430, 2445, 2460, 2475, 2490, 2505])
  // candle 2400 four candles in: its date fits now (centre at 4 + 4.5 × 8 = 40 px, half a date is 31 px)
  from = 2396
  assert.deepEqual(shown(rule, 2396).slice(0, 2), [2400, 2415])
  // three candles in: 4 + 3.5 × 8 = 32 px, still whole; two candles in: 24 px, cut, so left out
  from = 2397
  assert.equal(shown(rule, 2397)[0], 2400)
  from = 2398
  assert.equal(shown(rule, 2398)[0], 2415)
  forgetChart('a')
})

test('the rule works the step out again at the start of each drawing', () => {
  let from = 0
  let band = 0.4                              // the whole history in view: 2,500 candles in 1,000 px
  rememberChart('b', { getWidth: () => 1030, convertToPixel: (_f, k) => 4 + (k - from + 0.5) * band })
  const rule = dateLabelRule('b', 62)
  const pass = (a, b) => { const out = []; for (let i = a; i <= b; i += 1) if (rule(i)) out.push(i); return out }
  // (candle 2500 sits 1,004 px in: its date would run past the 1,030 px canvas, so it is left out)
  assert.deepEqual(pass(0, 2512), [250, 500, 750, 1000, 1250, 1500, 1750, 2000, 2250])
  // the window is set right after, in the same turn of the event loop: 120 candles, 8 px each
  from = 2393
  band = 8
  assert.deepEqual(pass(2393, 2512), [2400, 2415, 2430, 2445, 2460, 2475, 2490, 2505])
  // zoomed in on the same stretch: 30 candles, 32 px each, a date every third candle
  from = 2400
  band = 32
  assert.deepEqual(pass(2400, 2429), [2400, 2403, 2406, 2409, 2412, 2415, 2418, 2421, 2424, 2427].filter((i) => 4 + (i - 2400 + 0.5) * 32 >= 32))
})

test('the rule writes nothing without a chart, on a chart that is gone, or when a candle cannot be placed', () => {
  assert.equal(dateLabelRule('nobody', 62)(0), false)
  rememberChart('c', chart(0, 8))
  const rule = dateLabelRule('c', 62)
  assert.equal(rule(15), true)
  forgetChart('c')
  assert.equal(rule(30), false)
  rememberChart('d', { ...chart(0, 8), isDisposed: () => true })
  assert.equal(dateLabelRule('d', 62)(15), false)
  rememberChart('e', { getWidth: () => { throw new Error('gone') }, convertToPixel: () => 100 })
  assert.equal(dateLabelRule('e', 62)(0), false)
  rememberChart('f', { getWidth: () => 1000, convertToPixel: () => undefined })
  assert.equal(dateLabelRule('f', 62)(0), false)
  for (const id of ['d', 'e', 'f']) forgetChart(id)
})

test('the empty room before a short history gets no dates', () => {
  // five candles on a chart with room for 104: the axis starts at -99, 8 px a candle
  rememberChart('e', { getWidth: () => 1030, convertToPixel: (_f, k) => 4 + (k + 99 + 0.5) * 8 })
  const rule = dateLabelRule('e', 62)
  const out = []
  for (let i = -99; i <= 4; i += 1) if (rule(i)) out.push(i)
  assert.deepEqual(out, [0])
  forgetChart('e')
})
