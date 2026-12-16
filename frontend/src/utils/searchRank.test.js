import test from 'node:test'
import assert from 'node:assert/strict'
import { exactFirst, isExactCode } from './searchRank.js'

const row = (code, _market, name = '') => ({ code, _market, name })
const codes = (rows) => rows.map((r) => `${r._market}:${r.code}`)

test('"0700" puts Tencent first, ahead of the A-shares and Japanese codes the browsed market listed first', () => {
  // the header's order on 2026-12-16 with the market set to US: A-shares, then Hong Kong, then Japan
  const rows = [row('000700', 'cn'), row('300700', 'cn'), row('600700', 'cn'), row('00700', 'hk', 'Tencent'),
    row('7003', 'jp'), row('7004', 'jp')]
  assert.deepEqual(codes(exactFirst(rows, '0700')),
    ['hk:00700', 'cn:000700', 'cn:300700', 'cn:600700', 'jp:7003', 'jp:7004'])
  assert.equal(exactFirst(rows, '700')[0].code, '00700')
  assert.equal(exactFirst(rows, ' 00700 ')[0].code, '00700')
})

test('"AAPL" puts Apple first when another market is browsed', () => {
  const rows = [row('301413', 'cn', '安培龙'), row('AAPL', 'us', 'Apple Inc.'), row('AAPU', 'us')]
  assert.deepEqual(codes(exactFirst(rows, 'aapl')), ['us:AAPL', 'cn:301413', 'us:AAPU'])
})

test('class shares, exchange prefixes and Japanese codes', () => {
  assert.ok(isExactCode(row('BRK.B', 'us'), 'brk-b'))
  assert.ok(isExactCode(row('BRK.B', 'us'), 'BRK/B'))
  assert.ok(isExactCode(row('600519', 'cn'), 'sh600519'))
  assert.ok(isExactCode(row('7203', 'jp'), '7203'))
  assert.ok(isExactCode(row('130A', 'jp'), '130a'))
  assert.ok(!isExactCode(row('000700', 'cn'), '0700'))           // A-share codes are always typed in full
  assert.ok(!isExactCode(row('7003', 'jp'), '700'))
  assert.ok(!isExactCode(row('00700', 'hk'), '100700'))
  assert.ok(!isExactCode(row('', 'us'), ''))
})

test('nothing exact: the order is left as it was', () => {
  const rows = [row('600519', 'cn'), row('TSLA', 'us')]
  assert.equal(exactFirst(rows, 'mao'), rows)
  assert.deepEqual(exactFirst([], 'AAPL'), [])
})

test('several exact matches keep their market order', () => {
  const rows = [row('72030', 'hk'), row('7203', 'jp', 'Toyota'), row('07203', 'hk')]
  assert.deepEqual(codes(exactFirst(rows, '7203')), ['jp:7203', 'hk:07203', 'hk:72030'])
})
