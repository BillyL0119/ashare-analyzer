import test from 'node:test'
import assert from 'node:assert/strict'
import { isShortHistory, shortHistoryText } from './shortHistory.js'

// The server's answer body: its usual detail text plus the code and the counts
const ANT = { detail: 'Insufficient price data for backtest', code: 'short_history', days: 18, need: 30 }
const WINDOW = { detail: 'Insufficient data for factor analysis', code: 'short_window', days: 21, need: 30, period: 'daily' }

test('the server answer for too few prices is recognised, other errors are not', () => {
  assert.equal(isShortHistory(ANT), true)
  assert.equal(isShortHistory(WINDOW), true)
  assert.equal(isShortHistory({ detail: 'Insufficient price data for backtest' }), false)     // an older server
  assert.equal(isShortHistory('Insufficient price data for backtest'), false)
  assert.equal(isShortHistory({ code: 'too_many', where: 'buy 3' }), false)
  assert.equal(isShortHistory(null), false)
})

test('a new listing: the counts in each language, with no English left in the other four', () => {
  assert.equal(shortHistoryText(ANT, 'zh'), '这只股票目前只有 18 个交易日的价格数据，这项测试至少需要 30 个交易日。')
  assert.equal(shortHistoryText(ANT, 'en'), 'This stock has only 18 trading days of prices so far; this test needs at least 30 trading days.')
  assert.equal(shortHistoryText(ANT, 'fr'), 'Ce titre ne compte encore que 18 jours de cotation ; ce test en demande au moins 30.')
  for (const lang of ['zh', 'ja', 'ko']) {
    const s = shortHistoryText(ANT, lang)
    assert.match(s, /18/)
    assert.match(s, /30/)
    assert.doesNotMatch(s, /[A-Za-z]/, `${lang}: ${s}`)
  }
  assert.equal(shortHistoryText(ANT, 'de'), shortHistoryText(ANT, 'en'))           // unknown language: English
  assert.doesNotMatch(shortHistoryText(ANT, 'en'), /try again|earlier/i)            // nothing the reader can do
})

test('the factor view says analysis, and a short choice of dates says to start earlier', () => {
  assert.equal(shortHistoryText(ANT, 'zh', 'analysis'), '这只股票目前只有 18 个交易日的价格数据，这项分析至少需要 30 个交易日。')
  assert.equal(shortHistoryText(WINDOW, 'en', 'analysis'),
    'The chosen dates hold only 21 trading days of prices; this analysis needs at least 30 trading days. Choose an earlier start date.')
  assert.equal(shortHistoryText(WINDOW, 'zh', 'analysis'), '所选日期内只有 21 个交易日的价格数据，这项分析至少需要 30 个交易日。请选择更早的开始日期。')
  assert.match(shortHistoryText(WINDOW, 'ja', 'analysis'), /^選んだ期間の株価データは21営業日分しかありません。この分析には少なくとも30営業日分が必要です。/)
  assert.match(shortHistoryText(WINDOW, 'fr', 'analysis'), /^Les dates choisies ne couvrent que 21 jours de cotation ; cette analyse en demande au moins 30\. Choisissez/)
})

test('weeks and months for the factor view, one day in the singular, no prices at all', () => {
  assert.equal(shortHistoryText({ ...ANT, period: 'weekly', days: 12 }, 'zh'), '这只股票目前只有 12 周的价格数据，这项测试至少需要 30 周。')
  assert.match(shortHistoryText({ ...ANT, period: 'monthly', days: 5 }, 'en'), /only 5 months of prices.*at least 30 months\.$/)
  assert.match(shortHistoryText({ ...ANT, days: 1 }, 'en'), /only 1 trading day of prices/)
  assert.equal(shortHistoryText({ ...ANT, days: 0 }, 'en'), 'This stock has no prices yet; this test needs at least 30 trading days.')
  // Korean: the particle never follows the unit itself (주가 / 거래일이 differ), so every unit reads right
  for (const period of ['daily', 'weekly', 'monthly']) {
    assert.match(shortHistoryText({ ...ANT, period }, 'ko'), /치 데이터가 필요합니다\.$/)
  }
  assert.equal(shortHistoryText({ ...ANT, period: 'weekly', days: 12 }, 'ko'), '이 종목의 가격 데이터는 아직 12주치뿐입니다. 이 테스트에는 최소 30주치 데이터가 필요합니다.')
})
