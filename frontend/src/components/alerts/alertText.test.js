// Run: node --test src/components/alerts/alertText.test.js
// The site words a notification itself (noteText) and the server words the browser notification
// (services/alerts.py message()). The expected strings here are the ones backend/tests/test_alerts.py asserts.
import test from 'node:test'
import assert from 'node:assert/strict'
import { alertLabel, alertState, money, moneyApart, noteText } from './alertText.js'

const MA = { kind: 'ma', dir: 'down', market: 'us', code: 'NVDA', name: 'NVIDIA', value: 200, price: 131.2, ma: 133.4567, day: '2026-12-01' }
const CROSS = { kind: 'cross', dir: 'golden', market: 'us', code: 'NVDA', name: 'NVIDIA', value: null, price: 131.2, ma50: 120.5, ma200: 120.1, day: '2026-12-01' }

test('a close crossing its average is worded as the server words it', () => {
  assert.deepEqual(noteText(MA, 'en'), {
    title: 'NVDA closed below its 200-day average',
    body: 'Close $131.20, 200-day average $133.46. Your alert: the close crosses the 200-day average.',
    url: '/stock/us/NVDA?chart=k',
  })
  assert.equal(noteText({ ...MA, dir: 'up' }, 'zh').title, 'NVDA 收盘站上 200 日均线')
  assert.equal(noteText({ kind: 'ma', dir: 'up', market: 'us', code: 'AAPL', value: 50, price: 101, ma: 100 }, 'zh').body,
    '收盘 $101.00，50 日均线 $100.00。你设的提醒：收盘价穿过 50 日均线。')
})

test('golden and death cross', () => {
  assert.deepEqual(noteText(CROSS, 'zh'), {
    title: 'NVDA 出现金叉', body: '50 日均线（$120.50）升到了 200 日均线（$120.10）上方。收盘 $131.20。', url: '/stock/us/NVDA?chart=k',
  })
  assert.deepEqual(noteText({ ...CROSS, dir: 'death' }, 'en'), {
    title: 'NVDA: death cross', body: 'The 50-day average ($120.50) fell below the 200-day average ($120.10). Close $131.20.',
    url: '/stock/us/NVDA?chart=k',
  })
})

test('two amounts a fraction of a cent apart read differently', () => {
  const near = { kind: 'ma', dir: 'up', market: 'us', code: 'SIRI', value: 50, price: 5.02, ma: 5.0166 }
  assert.ok(noteText(near, 'en').body.startsWith('Close $5.020, 50-day average $5.017.'))
  assert.ok(noteText({ ...near, ma: 5.01996 }, 'zh').body.startsWith('收盘 $5.0200，50 日均线 $5.0200。'))
  assert.ok(noteText({ ...CROSS, ma50: 20.1234, ma200: 20.1229 }, 'zh').body.includes('（$20.1234）升到了 200 日均线（$20.1229）上方'))
  assert.deepEqual(moneyApart('us', 131.2, 133.4567), ['$131.20', '$133.46'])
  assert.deepEqual(moneyApart('us', null, 5), ['—', '$5.00'])
  assert.deepEqual(moneyApart('us', null, null), ['—', '—'])
  assert.equal(money('us', 1234.5, 3), '$1,234.500')
})

test('the older kinds are untouched', () => {
  const move = { kind: 'move', market: 'cn', code: '600519', name: '贵州茅台', value: 5.0, price: 1688.5, pct: -5.32 }
  assert.equal(noteText(move, 'zh').title, '贵州茅台 (600519) 今天下跌 5.3%')
  assert.equal(noteText(move, 'en').body, 'Now ¥1,688.50. Your alert: a move of 5% or more in a day.')
  assert.equal(noteText({ kind: 'below', market: 'jp', code: '7203', name: 'Toyota', value: 2800, price: 2795, pct: null }, 'en').title, 'Toyota (7203) fell to ¥2,795')
  assert.equal(noteText(move, 'en').url, '/stock/cn/600519')
})

test('labels and states in the list of alerts', () => {
  assert.equal(alertLabel({ kind: 'ma', market: 'us', value: 50 }, 'zh'), '收盘价穿过 50 日均线')
  assert.equal(alertLabel({ kind: 'ma', market: 'us', value: 200 }, 'en'), 'Close crosses 200-day average')
  assert.equal(alertLabel({ kind: 'cross', market: 'us', value: null }, 'en'), 'Golden or death cross')
  assert.equal(alertLabel({ kind: 'cross', market: 'us', value: null }, 'zh'), '金叉或死叉')
  assert.equal(alertLabel({ kind: 'move', market: 'us', value: 5 }, 'zh'), '单日涨跌 5% 以上')
  assert.equal(alertLabel({ kind: 'above', market: 'us', value: 250 }, 'en'), 'Rises to $250.00')
  assert.equal(alertState({ active: true }, 'zh'), '等待中')
  assert.equal(alertState({ active: true, fired: '2026-12-03T21:12:00Z' }, 'en'), 'Last notified Dec 3')
  assert.equal(alertState({ active: false, fired: '2026-12-03T21:12:00Z' }, 'en'), 'Triggered Dec 3')
})
