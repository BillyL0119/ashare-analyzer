import test from 'node:test'
import assert from 'node:assert/strict'
import { indexName, localName } from './markets.js'
import { LANG_ORDER, STR } from '../mobile/strings.js'

// Shapes of /api/hk/overview, /api/jp/overview and /api/{hk,jp}/stock/{code}/realtime (2026-12-15)
const TENCENT = { symbol: '00700', name: '腾讯控股', name_en: 'Tencent', name_zh: '腾讯控股', name_local: '騰訊控股' }
const TOYOTA = { symbol: '7203', name: 'トヨタ自動車', name_en: 'TOYOTA MOTOR CORPORATION', name_zh: '丰田汽车', name_local: 'トヨタ自動車' }
const N225 = { symbol: 'N225', name_zh: '日经225', name_en: 'Nikkei 225' }
const HSI = { symbol: 'HSI', name_zh: '恒生指数', name_en: 'Hang Seng Index' }
const HSTECH = { symbol: 'HSTECH', name_zh: '恒生科技指数', name_en: 'Hang Seng TECH' }

// what the phone's t() finds for a Japanese reader (mobile/i18n.js), or nothing
const jaName = (zh) => STR[zh]?.[LANG_ORDER.indexOf('ja')] || null

test('Hong Kong names are Chinese for Chinese readers only', () => {
  assert.equal(localName(TENCENT, 'zh', 'hk'), '腾讯控股')
  for (const lang of ['ja', 'ko', 'fr', 'en']) assert.equal(localName(TENCENT, lang, 'hk'), 'Tencent', lang)
  // no English name in the answer: what the API calls the stock, then its code
  assert.equal(localName({ symbol: '01234', name: 'X', name_zh: '某公司', code: '01234' }, 'ja', 'hk'), 'X')
})

test('Japanese names for Japanese readers, Chinese ones for Chinese readers', () => {
  assert.equal(localName(TOYOTA, 'ja', 'jp'), 'トヨタ自動車')
  assert.equal(localName(TOYOTA, 'zh', 'jp'), '丰田汽车')
  assert.equal(localName(TOYOTA, 'en', 'jp'), 'TOYOTA MOTOR CORPORATION')
})

test('index tiles: no simplified Chinese in Japanese', () => {
  assert.equal(indexName(N225, 'zh', jaName), '日经225')
  assert.equal(indexName(N225, 'ja', jaName), '日経平均')
  assert.equal(indexName(N225, 'en', jaName), 'Nikkei 225')
  assert.equal(indexName(HSI, 'zh', jaName), '恒生指数')
  assert.equal(indexName(HSI, 'ja', jaName), 'ハンセン指数')
  assert.equal(indexName(HSI, 'ko', jaName), 'Hang Seng Index')
  // no Japanese name in the strings: English, not the Chinese one
  assert.equal(indexName(HSTECH, 'ja', jaName), 'Hang Seng TECH')
  assert.equal(indexName(N225, 'ja'), 'Nikkei 225')
  assert.equal(indexName({ symbol: 'HSCEI', name_zh: '国企指数' }, 'fr', jaName), 'HSCEI')
})
