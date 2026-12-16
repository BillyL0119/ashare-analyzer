// Run: node --test src/components/chartRangeText.test.js
import test from 'node:test'
import assert from 'node:assert/strict'
import chartRangeText from './chartRangeText.js'

const LANGS = ['zh', 'en', 'ja', 'ko', 'fr']
const HAN = /[一-鿿]/

test('every language words every case, with the dates and the code in it', () => {
  const keys = Object.keys(chartRangeText('en')).sort()
  for (const lang of LANGS) {
    const s = chartRangeText(lang)
    assert.deepEqual(Object.keys(s).sort(), keys, lang)
    assert.match(s.noTrades('2026-12-13', '2026-12-13'), /2026-12-13/)
    const range = s.noTrades('2026-12-05', '2026-12-10')
    assert.ok(range.includes('2026-12-05') && range.includes('2026-12-10'), `${lang}: ${range}`)
    const span = s.span('2001-08-27', '2026-12-15')
    assert.ok(span.includes('2001-08-27') && span.includes('2026-12-15'), `${lang}: ${span}`)
    const last = s.lastTrade('2025-12-16', '2026-12-16', '2014-06-20')
    assert.ok(['2025-12-16', '2026-12-16', '2014-06-20'].every((d) => last.includes(d)), `${lang}: ${last}`)
    assert.ok(s.order.length > 5)
    assert.match(s.notFound('999999'), /999999/)
    assert.ok(!/!|！/.test(Object.values(s).map((v) => (typeof v === 'function' ? v('a', 'b', 'c') : v)).join(' ')), `${lang}: no exclamation marks`)
  }
})

test('only Chinese readers get Chinese; an unknown language reads English', () => {
  for (const lang of ['en', 'ko', 'fr']) assert.ok(!HAN.test(chartRangeText(lang).notFound('999999')), lang)
  assert.ok(HAN.test(chartRangeText('zh').notFound('999999')))
  assert.notEqual(chartRangeText('ja').notFound('999999'), chartRangeText('zh').notFound('999999'))
  assert.equal(chartRangeText('de'), chartRangeText('en'))
})
