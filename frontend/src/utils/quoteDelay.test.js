import test from 'node:test'
import assert from 'node:assert/strict'
import { delayNote, fromDailyNote, noPricesNote } from './quoteDelay.js'

test('only Japanese quotes carry the delay note', () => {
  assert.match(delayNote('jp', 'en'), /20 minutes/)
  assert.equal(delayNote('hk', 'en'), null)
})

test('a price taken from the daily candles says so, with the day in the reader language', () => {
  assert.equal(fromDailyNote('2026-12-16', 'en'), 'No live quote: price from the daily data (Dec 16)')
  assert.equal(fromDailyNote('2026-12-16', 'zh'), '暂无实时报价：价格取自日线数据（12月16日）')
  assert.match(fromDailyNote('2026-12-16', 'ja'), /12月16日/)
  assert.match(fromDailyNote('2026-12-16', 'fr'), /16 déc/)
})

test('no prices at all: a plain sentence in each language, never a retry', () => {
  for (const lang of ['zh', 'en', 'ja', 'ko', 'fr']) assert.doesNotMatch(noPricesNote(lang), /try again|重试|再試行|다시 시도|Réessayez/i)
  assert.equal(noPricesNote('de'), noPricesNote('en'))
})
