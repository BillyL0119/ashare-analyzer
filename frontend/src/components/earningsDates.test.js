// node --test src/components/earningsDates.test.js
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { daysFrom, marketToday } from './earningsDates.js'

test("US reports go by New York's day, A-shares by Beijing's", () => {
  // 18:40 in New York on Dec 15 is 07:40 on Dec 16 in Beijing: the evening's US reports are still "today"
  const evening = new Date('2026-12-15T23:40:00Z')
  assert.equal(marketToday('us', evening), '2026-12-15')
  assert.equal(marketToday('cn', evening), '2026-12-16')
  // 11:30 in New York: Beijing has just passed midnight
  const noon = new Date('2026-12-15T16:30:00Z')
  assert.equal(marketToday('us', noon), '2026-12-15')
  assert.equal(marketToday('cn', noon), '2026-12-16')
})

test('day counts do not depend on the reader\'s clock zone', () => {
  assert.equal(daysFrom('2026-12-15', '2026-12-15'), 0)
  assert.equal(daysFrom('2026-12-15', '2026-12-16'), 1)
  assert.equal(daysFrom('2026-12-30', '2027-01-04'), 5)
  assert.equal(daysFrom('2026-03-07', '2026-03-09'), 2)        // across the US clock change
})
