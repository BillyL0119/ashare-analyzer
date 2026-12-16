import test from 'node:test'
import assert from 'node:assert/strict'
import { newsTime, parseNewsTime } from './newsTime.js'

const NOW = new Date('2026-12-18T03:00:00Z')
const SH = { now: NOW, timeZone: 'Asia/Shanghai' }
const NY = { now: NOW, timeZone: 'America/New_York' }

test('RFC dates from Nasdaq are shown in the reader language and time zone, with the time of day', () => {
  const raw = 'Tue, 15 Dec 2026 14:03:00 +0000'
  assert.equal(newsTime(raw, 'zh', SH), '12月15日 22:03')
  assert.equal(newsTime(raw, 'ja', SH), '12月15日 22:03')
  assert.match(newsTime(raw, 'en', NY), /^Dec 15, 09:03\s?AM$/)
  assert.match(newsTime(raw, 'ko', SH), /12월 15일/)
  assert.match(newsTime(raw, 'fr', SH), /^15 déc\.?,? 22:03$/)
  for (const lang of ['zh', 'ja', 'ko', 'fr']) assert.doesNotMatch(newsTime(raw, lang, SH), /Tue|Dec\b/)
})

test('Beijing wall-clock times from Eastmoney are read as Beijing time', () => {
  assert.equal(newsTime('2026-12-11 18:07:57', 'zh', SH), '12月11日 18:07')
  assert.match(newsTime('2026-12-11 18:07:57', 'en', NY), /^Dec 11, 05:07\s?AM$/)
  assert.equal(parseNewsTime('2026-12-11 18:07').at.toISOString(), '2026-12-11T10:07:00.000Z')
})

test('a feed that gave only the day shows the day, the same day in every time zone, and no made-up time', () => {
  const raw = 'Sun, 13 Dec 2026 00:00:00 +0000'
  assert.equal(parseNewsTime(raw).dayOnly, true)
  assert.equal(newsTime(raw, 'zh', SH), '12月13日')
  assert.equal(newsTime(raw, 'en', NY), 'Dec 13')
})

test('another year is named; unknown text is kept as it came', () => {
  assert.equal(newsTime('Wed, 22 Apr 2026 17:51:25 +0000', 'zh', { now: new Date('2027-01-05T00:00:00Z'), timeZone: 'Asia/Shanghai' }), '2026年4月23日 01:51')
  assert.equal(newsTime('刚刚', 'zh', SH), '刚刚')
  assert.equal(newsTime('', 'zh', SH), '')
  assert.equal(newsTime(null, 'en', SH), '')
})

test('within the last day the age is said, in the reader language, not a clock time', () => {
  const now = new Date('2026-12-16T03:00:00Z')
  const raw = 'Wed, 16 Dec 2026 00:00:00 +0000'                        // midnight UTC: a day only, never relative
  assert.equal(newsTime(raw, 'en', { now, timeZone: 'Asia/Shanghai' }), 'Dec 16')
  const three = 'Wed, 16 Dec 2026 00:02:41 +0000'
  assert.equal(newsTime(three, 'en', { now }), '2 hours ago')
  assert.equal(newsTime(three, 'zh', { now }), '2小时前')
  assert.equal(newsTime(three, 'ja', { now }), '2 時間前')
  assert.equal(newsTime('Wed, 16 Dec 2026 02:50:00 +0000', 'fr', { now }), 'il y a 10 minutes')
  assert.equal(newsTime('2026-12-16 10:59:30', 'ko', { now }), '1분 전')       // Beijing 10:59:30 = 02:59:30 UTC
})
