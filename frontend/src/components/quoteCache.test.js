import test from 'node:test'
import assert from 'node:assert/strict'
import { beijingDay, readQuote, saveQuote } from './quoteCache.js'

const memory = () => {
  const m = new Map()
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), raw: m }
}
const QUOTE = { id: 92, quote_en: 'Price is what you pay.', quote_cn: '价格是你付出的。', author: 'Warren Buffett' }
const MEMORIAL = { ...QUOTE, memorial: { born: 1930, died: 2026, photo: 'buffett', until: '2026-12-16' } }

test('the Beijing date turns at midnight there, not at the reader\'s', () => {
  assert.equal(beijingDay(new Date('2026-12-15T15:59:59Z')), '2026-12-15')   // 23:59:59 in Beijing
  assert.equal(beijingDay(new Date('2026-12-15T16:00:00Z')), '2026-12-16')   // midnight in Beijing, 11 am in New York
})

test('a quote kept today is drawn at once; another day\'s is not', () => {
  const s = memory()
  const morning = new Date('2026-12-16T01:00:00Z')
  saveQuote(QUOTE, '2026-12-16', morning, s)
  assert.deepEqual(readQuote(morning, s), QUOTE)
  assert.deepEqual(readQuote(new Date('2026-12-16T15:59:00Z'), s), QUOTE)     // the same Beijing day, late evening
  assert.equal(readQuote(new Date('2026-12-16T16:00:00Z'), s), null)          // the next Beijing day
})

test('a memorial is never drawn from the browser after its last day', () => {
  const s = memory()
  s.setItem('bfs_quote_today', JSON.stringify({ day: '2026-12-16', quote: MEMORIAL }))
  assert.deepEqual(readQuote(new Date('2026-12-16T03:00:00Z'), s), MEMORIAL)
  s.setItem('bfs_quote_today', JSON.stringify({ day: '2026-12-17', quote: MEMORIAL }))   // kept on a day past `until`
  assert.equal(readQuote(new Date('2026-12-17T03:00:00Z'), s), null)
  s.setItem('bfs_quote_today', JSON.stringify({ day: '2026-12-16', quote: { ...MEMORIAL, memorial: { photo: 'buffett' } } }))
  assert.equal(readQuote(new Date('2026-12-16T03:00:00Z'), s), null)          // no last day given: not drawn from the browser
})

test('an answer that crossed midnight is not kept, and nothing breaks on bad or missing storage', () => {
  const s = memory()
  saveQuote(QUOTE, '2026-12-15', new Date('2026-12-15T16:00:01Z'), s)            // asked on the 15th, answered on the 16th
  assert.equal(s.raw.size, 0)
  s.setItem('bfs_quote_today', '{not json')
  assert.equal(readQuote(new Date('2026-12-16T03:00:00Z'), s), null)
  s.setItem('bfs_quote_today', JSON.stringify({ day: '2026-12-16', quote: { id: 1 } }))  // no text
  assert.equal(readQuote(new Date('2026-12-16T03:00:00Z'), s), null)
  assert.equal(readQuote(new Date(), null), null)
  const full = { getItem: () => null, setItem: () => { throw new Error('QuotaExceededError') } }
  assert.doesNotThrow(() => saveQuote(QUOTE, beijingDay(), new Date(), full))
})
