import { test } from 'node:test'
import assert from 'node:assert/strict'
import { fmtPct, fmtSigned, fmtSignedPct, localClock } from './localNumbers.js'

// The French forms use no-break spaces (narrow or not, depending on the ICU version): compare with plain spaces
const plain = (s) => s.replace(/[\u00a0\u202f]/g, ' ')

test('signed figures are grouped like the prices beside them', () => {
  assert.equal(fmtSigned(-9360.755, 'en', 2), '−9,360.76')
  assert.equal(fmtSigned(25000, 'en'), '+25,000.00')
  assert.equal(fmtSigned(-0.4512, 'zh', 3), '−0.451')
  assert.equal(plain(fmtSigned(-5.04, 'fr')), '−5,04')
  assert.equal(plain(fmtSigned(-25000, 'fr')), '−25 000,00')
  assert.equal(fmtSigned(0, 'en'), '0.00')
  assert.equal(fmtSigned(null, 'en'), '—')
})

test('percentages follow the language: a decimal comma and a space before % in French', () => {
  assert.equal(fmtSignedPct(-1.3, 'en'), '−1.30%')
  assert.equal(plain(fmtSignedPct(-1.3, 'fr')), '−1,30 %')
  assert.equal(plain(fmtSignedPct(0.16, 'fr')), '+0,16 %')
  assert.equal(fmtSignedPct(12.345, 'ja', 1), '+12.3%')
  assert.equal(fmtSignedPct(1234.5, 'en', 1), '+1,234.5%')
  assert.equal(plain(fmtPct(5.1, 'fr', 1)), '5,1 %')
  assert.equal(fmtPct(5.1, 'ko', 1), '5.1%')
  assert.equal(fmtPct(undefined, 'en'), '—')
})

test('the older (v, digits) calls keep working, in the English form', () => {
  assert.equal(fmtSignedPct(-3.1), '−3.10%')
  assert.equal(fmtSignedPct(-3.14159, 1), '−3.1%')
  assert.equal(fmtPct(12.5, 1), '12.5%')
  assert.equal(fmtSigned(1.234, 3), '+1.234')
  // and the digits may come last, after the language
  assert.equal(plain(fmtSigned(-1.5, 1, 'fr')), '−1,5')
})

test("Nasdaq's New York clock is written the reader's way", () => {
  assert.equal(localClock('4:00 PM ET', 'en'), '4:00 PM ET')
  assert.equal(localClock('4:00 PM ET', 'fr'), '16:00 ET')
  assert.equal(localClock('4:00 PM ET', 'zh'), '16:00 ET')
  assert.equal(localClock('9:30 AM ET', 'ja'), '9:30 ET')
  assert.equal(localClock('9:30 AM ET', 'fr'), '09:30 ET')
  assert.equal(localClock('12:05 AM', 'fr'), '00:05')
  assert.equal(localClock('12:30 PM', 'fr'), '12:30')
  assert.match(localClock('5:34 PM', 'ko'), /오후\s?5:34/)
  assert.equal(localClock('5:34 PM', 'xx'), '5:34 PM')
  assert.equal(localClock(null, 'fr'), null)
  assert.equal(localClock('Dec 8', 'fr'), 'Dec 8')
})
