// Run: node --test src/utils/stockName.test.js
// A stock opened from its address (/stock/cn/600519) is named from its quote, so the factor and financial tabs
// stop reading "600519 (600519)"; a name that came from search is kept.
import test from 'node:test'
import assert from 'node:assert/strict'
import useCompareStore from '../store/compareStore.js'
import { nameFromQuote, quoteName } from './stockName.js'

const open = (market, code) => useCompareStore.getState().switchMarketAndAddSymbol(market, { code, name: code, fromAddress: true })
const shown = () => useCompareStore.getState().selectedSymbols
const answer = (body, ok = true) => async (url) => { answer.asked.push(url); return { ok, json: async () => body } }
answer.asked = []

test('the quote names a stock opened from its address', async () => {
  open('cn', '600519')
  globalThis.fetch = answer({ code: '600519', name: '贵州茅台', price: 1514.02 })
  await nameFromQuote('cn', '600519', 'en')
  assert.deepEqual(shown(), [{ code: '600519', name: '贵州茅台', fromAddress: true }])
  assert.equal(answer.asked.at(-1), '/api/stocks/600519/realtime')

  open('us', 'BRK.B')
  globalThis.fetch = answer({ symbol: 'BRK.B', name: 'Berkshire Hathaway Inc.' })
  await nameFromQuote('us', 'BRK.B', 'zh')
  assert.equal(shown()[0].name, 'Berkshire Hathaway Inc.')
  assert.equal(answer.asked.at(-1), '/api/us/stock/BRK.B/realtime')
})

test('an unknown code keeps its code, and a name from search is never replaced', async () => {
  open('cn', '999999')
  globalThis.fetch = answer({ detail: 'No realtime data for 999999' }, false)
  await nameFromQuote('cn', '999999', 'en')
  assert.equal(shown()[0].name, '999999')

  globalThis.fetch = async () => { throw new Error('offline') }
  await nameFromQuote('cn', '999999', 'en')                     // no unhandled rejection
  assert.equal(shown()[0].name, '999999')

  useCompareStore.getState().switchMarketAndAddSymbol('cn', { code: '600519', name: '贵州茅台' })
  useCompareStore.getState().nameSymbol('600519', 'Kweichow Moutai')
  assert.equal(shown()[0].name, '贵州茅台')
  const before = shown()
  useCompareStore.getState().nameSymbol('000001', '平安银行')     // not on show: nothing changes
  assert.equal(shown(), before)                                    // the same list, so no panel re-renders or refetches
  assert.deepEqual(shown(), [{ code: '600519', name: '贵州茅台' }])
})

test('Hong Kong and Japan quotes give the name in the reader\'s language', () => {
  const hk = { name: '腾讯控股', name_zh: '腾讯控股', name_en: 'TENCENT' }
  assert.equal(quoteName(hk, 'hk', 'zh'), '腾讯控股')
  assert.equal(quoteName(hk, 'hk', 'en'), 'TENCENT')
  const jp = { name: 'TOYOTA MOTOR CORPORATION', name_en: 'TOYOTA MOTOR CORPORATION', name_local: 'トヨタ自動車', name_zh: '丰田汽车' }
  assert.equal(quoteName(jp, 'jp', 'ja'), 'トヨタ自動車')
  assert.equal(quoteName(jp, 'jp', 'zh'), '丰田汽车')
  assert.equal(quoteName(jp, 'jp', 'fr'), 'TOYOTA MOTOR CORPORATION')
  assert.equal(quoteName({ name: '贵州茅台' }, 'cn', 'en'), '贵州茅台')
  assert.equal(quoteName(null, 'cn', 'en'), '')
})
