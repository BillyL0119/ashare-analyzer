import test from 'node:test'
import assert from 'node:assert/strict'
import { axisMoney, missingLines, prevCandle, priceDigits, volumeText } from './format.js'
import { boll, ma, macd, rsi } from './indicators.js'

test('prices under 1 get four decimals outside A-shares', () => {
  assert.deepEqual([0.0399, 0.5, -0.2, 1, 3346, 0].map((p) => priceDigits(p, 'us')), [4, 4, 4, 2, 2, 2])
  assert.equal(priceDigits(0.045, 'hk'), 4)
  assert.equal(priceDigits(0.88, 'cn'), 2)          // A-shares trade in steps of 0.01 yuan
  assert.equal(priceDigits(null, 'us'), 2)
  assert.equal(priceDigits(undefined, 'us'), 2)
})

test('A-share volume arrives in shares and reads in lots of 100', () => {
  // /api/stocks/600519/realtime, 2026-12-15: volume 3688700 at 1525 yuan beside a turnover of 5.67 billion
  const zh = { wan: '万', yi: '亿', unit: '手' }
  const en = { wan: '', yi: 'B', unit: ' lots' }
  assert.equal(volumeText(3688700, 'cn', true, zh), '3.7万手')
  assert.equal(volumeText(3688700, 'cn', false, en), '36.9K lots')
  assert.equal(volumeText(2_500_000_000, 'cn', true, zh), '2500.0万手')
  assert.equal(volumeText(25_000_000_000, 'cn', true, zh), '2.50亿手')
  // Hong Kong and Japan stay in shares: 7,384,611 shares of Tencent
  assert.equal(volumeText(7384611, 'hk', true, { wan: '万', yi: '億', unit: '株' }), '738.5万株')
  assert.equal(volumeText(7384611, 'hk', false, { wan: '', yi: 'B', unit: '' }), '7.38M')
  assert.equal(volumeText(0, 'cn', true, zh), '--')
  assert.equal(volumeText(null, 'hk', false, en), '--')
})

test('money on an axis is scaled to its size and keeps its sign', () => {
  // Etsy's quarterly bars: about $0.6B to $1.0B of revenue, -$47M to $854M of net income
  assert.deepEqual([0, 250e6, 500e6, 750e6, 1e9, -250e6].map((v) => axisMoney(v)), ['$0', '$250M', '$500M', '$750M', '$1B', '-$250M'])
  assert.equal(axisMoney(1.5e9), '$1.5B')
  assert.equal(axisMoney(2.25e12), '$2.25T')
  assert.equal(axisMoney(12.5e9), '$12.5B')
  assert.equal(axisMoney(40e3), '$40K')
  assert.equal(axisMoney(0.1 + 0.2), '$0.3')
  assert.equal(axisMoney(3e9, 'HK$'), 'HK$3B')
  assert.equal(axisMoney(NaN), '')
})

test('the first candle on the screen takes its change from the day before it', () => {
  const all = [{ close: 338.05 }, { close: 331.63 }, { close: 335 }, { close: 336 }]
  const shown = 3                       // the last three candles are on the screen
  assert.equal(prevCandle(all, shown, 0).close, 338.05)
  assert.equal(prevCandle(all, shown, 2).close, 335)
  assert.equal(prevCandle(all, all.length, 0), null)   // the history starts on the screen: no day before
})

test('each indicator needs the closes that missingLines says, no more and no fewer', () => {
  const closes = (n) => Array.from({ length: n }, (_, i) => 100 + Math.sin(i) * 5)
  const drawn = (arr) => arr.some((v) => v != null)
  const lines = {
    MA5: (c) => ma(c, 5), MA10: (c) => ma(c, 10), MA20: (c) => ma(c, 20),
    BOLL: (c) => boll(c).mid, RSI: (c) => rsi(c), MACD: (c) => macd(c).hist,
  }
  for (const ind of ['ma', 'boll', 'rsi', 'macd']) {
    for (const [name, need] of missingLines(ind, 0)) {
      assert.equal(drawn(lines[name](closes(need - 1))), false, `${name} with ${need - 1} closes`)
      assert.equal(drawn(lines[name](closes(need))), true, `${name} with ${need} closes`)
      assert.ok(missingLines(ind, need - 1).some(([n]) => n === name))
      assert.ok(!missingLines(ind, need).some(([n]) => n === name))
    }
  }
  // ANT, listed 2026-11-19, had 18 daily candles on 2026-12-15
  assert.deepEqual(missingLines('ma', 18), [['MA20', 20]])
  assert.deepEqual(missingLines('macd', 18), [['MACD', 26]])
  assert.deepEqual(missingLines('rsi', 18), [])
  assert.deepEqual(missingLines('boll', 250), [])
})
