// Run: node --test src/utils/dateRange.test.js
import test from 'node:test'
import assert from 'node:assert/strict'
import { checkRange, boxDay, storeDay } from './dateRange.js'

test('a whole range with From on or before To is applied', () => {
  assert.equal(checkRange('2026-12-05', '2026-12-10'), 'ok')
  assert.equal(checkRange('2026-12-13', '2026-12-13'), 'ok')        // one day (a Sunday: the chart then says so)
  assert.equal(checkRange('1990-12-19', '2026-12-16'), 'ok')
})

test('From after To is refused', () => {
  assert.equal(checkRange('2026-12-10', '2026-12-05'), 'reversed')
  assert.equal(checkRange('2026-12-20', '2026-12-10'), 'reversed')
})

test('a cleared box or a year still being typed waits', () => {
  assert.equal(checkRange('', '2026-12-10'), 'partial')
  assert.equal(checkRange('2026-12-01', ''), 'partial')
  // Chrome reports each keystroke of the year: 0002, 0020, 0202, then 2026
  for (const y of ['0002', '0020', '0202']) assert.equal(checkRange('2025-12-16', `${y}-12-05`), 'partial')
  assert.equal(checkRange('2025-12-16', '2026-12-05'), 'ok')
  assert.equal(checkRange(undefined, '2026-12-05'), 'partial')
})

test('store and box forms convert both ways', () => {
  assert.equal(boxDay('20261213'), '2026-12-13')
  assert.equal(storeDay('2026-12-13'), '20261213')
  assert.equal(storeDay(boxDay('20251216')), '20251216')
})
