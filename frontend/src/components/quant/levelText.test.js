import { test } from 'node:test'
import assert from 'node:assert/strict'
import { levelText } from './levelText.js'

const ZH = levelText(true)
const EN = levelText(false)
const M = { version: 1, span: 5, look: 250, atr: 14, width: 1.0, min_points: 2, move: 1.0, horizon: 20, start: 300, min_decided: 30, z_bar: 1.96 }

test('both languages have the same entries, of the same kind', () => {
  const shape = (o) => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, typeof v === 'object' ? shape(v) : typeof v]))
  assert.deepEqual(shape(EN), shape(ZH))
  assert.equal(EN.cols.length, ZH.cols.length)
  assert.equal(EN.histCols.length, ZH.histCols.length)
  assert.equal(EN.yearCols.length, ZH.yearCols.length)
  assert.equal(EN.method(M).length, ZH.method(M).length)
})

test('English reads right with a count of one', () => {
  assert.equal(EN.turns({ points: 2, highs: 1, lows: 1 }), '2: 1 swing high, 1 swing low')
  assert.equal(EN.turns({ points: 3, highs: 3, lows: 0 }), '3: 3 swing highs')
  assert.equal(EN.more(1, 'resistance'), '1 more level further above is not listed.')
  assert.equal(EN.more(4, 'support'), '4 more levels further below are not listed.')
  assert.match(EN.poolSample({ members: 480, past: 20, others: 1 }), /and 1 is another stock on/)
  assert.match(EN.poolSample({ members: 480, past: 20, others: 30 }), /and 30 are other stocks on/)
})

test('Chinese leaves out the kind of swing point a level does not have', () => {
  assert.equal(ZH.turns({ points: 4, highs: 0, lows: 4 }), '4 次：4 个波段低点')
  assert.equal(ZH.turns({ points: 8, highs: 4, lows: 4 }), '8 次：4 个波段高点，4 个波段低点')
})

test('the fixed numbers are written from the method, as whole numbers where they are whole', () => {
  for (const T of [ZH, EN]) {
    const text = [T.sub(M), T.histLead({ from: '2018-02-15', to: '2026-11-05', bars: 2193 }, M), ...T.method(M), T.zNote(M), T.tooShort(M),
      T.controlNear(M), T.verdict.few(M)].join('\n')
    assert.ok(!/1\.0\b/.test(text), 'a whole number is not written as 1.0')
    for (const n of ['250', '20', '300', '30', '1.96', '320', '2,193']) assert.ok(text.includes(n), `${n} is in the text`)
  }
})

test('a gap is written with its z only when there is one', () => {
  assert.equal(ZH.gap('+2.7', '+0.5'), '合计相差 +2.7 个百分点（z +0.5）。')
  assert.equal(ZH.gap('0.0', null), '合计相差 0.0 个百分点。')
  assert.equal(EN.gap('+2.7', '+0.5'), 'The two differ by +2.7 percentage points (z +0.5). ')
  assert.equal(EN.gap('0.0', null), 'The two differ by 0.0 percentage points. ')
})
