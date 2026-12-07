import test from 'node:test'
import assert from 'node:assert/strict'
import {
  DEFAULT_PICKS, MAX_OVERLAYS, MAX_PANES, addPick, changeParams, cleanInst, cleanParams, freeSlot, fullFor, keyOf,
  nextParams, overlaysOf, panesOf, pickKey, pickLabel, removePick, requestOf, sanitize,
} from './deskPicks.js'

const P = (key, def, min, max, int = true) => ({ key, default: def, min, max, int })
const SMA = { id: 'sma', pane: 'price', short_zh: 'SMA', short_en: 'SMA', params: [P('n', 20, 1, 400)] }
const BOLL = { id: 'boll', pane: 'price', short_zh: '布林带', short_en: 'BOLL', params: [P('n', 20, 2, 400), P('k', 2.0, 0.1, 10, false)] }
const RSI = { id: 'rsi', pane: 'sub', short_zh: 'RSI', short_en: 'RSI', params: [P('n', 14, 2, 200)] }
const MACD = { id: 'macd', pane: 'sub', short_zh: 'MACD', short_en: 'MACD', params: [P('fast', 12, 2, 100), P('slow', 26, 3, 300), P('signal', 9, 1, 100)] }
const OBV = { id: 'obv', pane: 'sub', short_zh: 'OBV', short_en: 'OBV', params: [] }
const PSAR = { id: 'psar', pane: 'price', short_zh: 'SAR', short_en: 'SAR', params: [P('step', 0.02, 0.001, 0.2, false), P('max', 0.2, 0.01, 1, false)] }
const BY = { sma: SMA, boll: BOLL, rsi: RSI, macd: MACD, obv: OBV, psar: PSAR }

test('an indicator is spelled the way the server spells it', () => {
  assert.equal(keyOf('macd', [12, 26, 9]), 'macd:12,26,9')
  assert.equal(keyOf('boll', [20, 2.0]), 'boll:20,2')
  assert.equal(keyOf('psar', [0.02, 0.2]), 'psar:0.02,0.2')
  assert.equal(keyOf('obv', []), 'obv')
  assert.equal(requestOf(DEFAULT_PICKS), 'sma:50;sma:200;rsi:14')
})

test('typed parameters are brought inside their bounds', () => {
  assert.deepEqual(cleanParams(BOLL, ['30', '2.5']), [30, 2.5])
  assert.deepEqual(cleanParams(BOLL, [9999, -3]), [400, 0.1])
  assert.deepEqual(cleanParams(BOLL, ['', 'x']), [20, 2])
  assert.deepEqual(cleanParams(BOLL, [14.6]), [15, 2])
  assert.deepEqual(cleanParams(PSAR, ['0.0251234', null]), [0.0251, 0.2])
  assert.deepEqual(cleanParams(OBV, [5]), [])
  assert.deepEqual(cleanParams(SMA), [20])
})

test('adding: one colour slot per overlay, panes have none', () => {
  let { picks, key } = addPick([], SMA, [50])
  assert.equal(key, 'sma:50')
  assert.deepEqual(picks, [{ id: 'sma', params: [50], slot: 0 }]);
  ({ picks } = addPick(picks, RSI))
  assert.deepEqual(picks[1], { id: 'rsi', params: [14] });
  ({ picks } = addPick(picks, BOLL, [20, 2]))
  assert.equal(picks[2].slot, 1)
  const same = addPick(picks, SMA, ['50'])
  assert.equal(same.error, 'same')
  assert.equal(same.picks, picks)
  assert.equal(same.key, 'sma:50')
  assert.deepEqual(overlaysOf(picks).map(pickKey), ['sma:50', 'boll:20,2'])
  assert.deepEqual(panesOf(picks).map(pickKey), ['rsi:14'])
})

test('a removed overlay frees its colour and the others keep theirs', () => {
  let picks = []
  for (const n of [5, 10, 20, 50, 200]) ({ picks } = addPick(picks, SMA, [n]))
  assert.deepEqual(picks.map((p) => p.slot), [0, 1, 2, 3, 4])
  assert.equal(freeSlot(picks), -1)
  assert.equal(fullFor(picks, SMA), 'overlays')
  assert.equal(fullFor(picks, RSI), null)
  assert.equal(addPick(picks, BOLL).error, 'overlays')
  picks = removePick(picks, 'sma:10')
  assert.deepEqual(picks.map((p) => p.slot), [0, 2, 3, 4])
  ;({ picks } = addPick(picks, BOLL))
  assert.equal(picks[picks.length - 1].slot, 1)
  assert.equal(picks.length, MAX_OVERLAYS)
})

test('no more panes than the chart has room for', () => {
  let picks = []
  for (const spec of [RSI, MACD, OBV]) ({ picks } = addPick(picks, spec))
  assert.equal(panesOf(picks).length, MAX_PANES)
  assert.equal(fullFor(picks, RSI), 'panes')
  const more = addPick(picks, RSI, [7])
  assert.equal(more.error, 'panes')
  assert.equal(more.picks, picks)
  assert.equal(fullFor(picks, SMA), null)
})

test('new parameters keep the place and the colour', () => {
  const picks = [{ id: 'sma', params: [50], slot: 3 }, { id: 'sma', params: [200], slot: 1 }, { id: 'rsi', params: [14] }]
  const a = changeParams(picks, 'sma:50', SMA, ['60'])
  assert.equal(a.key, 'sma:60')
  assert.deepEqual(a.picks[0], { id: 'sma', params: [60], slot: 3 })
  assert.equal(a.picks[1], picks[1])
  const same = changeParams(picks, 'sma:50', SMA, [200])
  assert.equal(same.error, 'same')
  assert.equal(same.picks, picks)
  assert.equal(changeParams(picks, 'sma:50', SMA, [50]).picks, picks)
  assert.equal(changeParams(picks, 'rsi:14', RSI, [5000]).key, 'rsi:200')
})

test('what the browser saved is made valid again', () => {
  const saved = [
    { id: 'sma', params: [50], slot: 4 }, { id: 'gone', params: [1] }, { id: 'sma', params: ['9999'], slot: 4 },
    { id: 'sma', params: [50] }, { id: 'rsi', params: [], slot: 2 }, null, 'x', { id: 'boll', slot: 99 },
    { id: 'macd' }, { id: 'obv' }, { id: 'rsi', params: [7] },
  ]
  const picks = sanitize(saved, BY)
  assert.deepEqual(picks, [
    { id: 'sma', params: [50], slot: 4 }, { id: 'sma', params: [400], slot: 0 }, { id: 'rsi', params: [14] },
    { id: 'boll', params: [20, 2], slot: 1 }, { id: 'macd', params: [12, 26, 9] }, { id: 'obv', params: [] },
  ])
  assert.deepEqual(sanitize(null, BY), [])
  assert.deepEqual(sanitize('junk', BY), [])
  assert.deepEqual(sanitize(DEFAULT_PICKS, BY), DEFAULT_PICKS)
})

test('labels', () => {
  assert.equal(pickLabel({ id: 'sma', params: [50], slot: 0 }, SMA, true), 'SMA (50)')
  assert.equal(pickLabel({ id: 'boll', params: [20, 2], slot: 0 }, BOLL, true), '布林带 (20, 2)')
  assert.equal(pickLabel({ id: 'boll', params: [20, 2.5], slot: 0 }, BOLL, false), 'BOLL (20, 2.5)')
  assert.equal(pickLabel({ id: 'obv', params: [] }, OBV, false), 'OBV')
  assert.equal(pickLabel({ id: 'zzz', params: [3] }, undefined, true), 'ZZZ (3)')
})

test('an instrument name is checked for shape', () => {
  assert.equal(cleanInst('us:aapl'), 'us:AAPL')
  assert.equal(cleanInst(' fut:gc '), 'fut:GC')
  assert.equal(cleanInst('crypto:btc'), 'crypto:BTC')
  assert.equal(cleanInst('us:brk-b'), 'us:BRK.B')
  for (const bad of ['', null, 'aapl', 'cn:600519', 'us:', 'us:../x', 'fut:GC;drop', 'us:TOOLONGTICKER']) assert.equal(cleanInst(bad), null)
})

test('a second copy from the library comes with another length', () => {
  assert.deepEqual(nextParams([], SMA), [20])
  let picks = [{ id: 'sma', params: [20], slot: 0 }]
  assert.deepEqual(nextParams(picks, SMA), [50])
  picks = [...picks, { id: 'sma', params: [50], slot: 1 }]
  assert.deepEqual(nextParams(picks, SMA), [200])
  assert.deepEqual(nextParams([{ id: 'boll', params: [20, 2], slot: 0 }], BOLL), [50, 2])
  assert.deepEqual(nextParams([{ id: 'macd', params: [12, 26, 9] }], MACD), [50, 26, 9])
  assert.equal(nextParams([{ id: 'obv', params: [] }], OBV), null)
  assert.deepEqual(nextParams([], OBV), [])
  assert.equal(nextParams([{ id: 'psar', params: [0.02, 0.2], slot: 0 }], PSAR), null)      // no whole-number setting to vary
  const NARROW = { id: 'x', pane: 'sub', params: [P('n', 3, 2, 4)] }
  assert.deepEqual(nextParams([{ id: 'x', params: [3] }], NARROW), [4])                     // the ladder is brought inside the bounds
  assert.equal(nextParams([{ id: 'x', params: [3] }, { id: 'x', params: [4] }], NARROW), null)
})
