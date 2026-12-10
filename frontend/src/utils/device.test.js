import test from 'node:test'
import assert from 'node:assert/strict'
import { chooseUI, mobileSupports } from './device.js'

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1'
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15'

test('a phone gets the phone UI, a computer the full site, whatever the window width', () => {
  assert.equal(chooseUI({ ua: IPHONE, width: 402 }), 'mobile')
  assert.equal(chooseUI({ ua: MAC, width: 402 }), 'desktop')
  assert.equal(chooseUI({ ua: MAC, width: 1440 }), 'desktop')
})

test('?ui= chooses a UI and ?ui=auto gives the choice back', () => {
  const kept = new Map()
  const storage = { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, v), removeItem: (k) => kept.delete(k) }
  assert.equal(chooseUI({ ua: IPHONE, search: '?ui=desktop', storage }), 'desktop')
  assert.equal(chooseUI({ ua: IPHONE, storage }), 'desktop')            // remembered for the session
  assert.equal(chooseUI({ ua: IPHONE, search: '?ui=auto', storage }), 'mobile')
  assert.equal(chooseUI({ ua: IPHONE, storage }), 'mobile')
})

test('the pages the phone UI has', () => {
  for (const p of ['/', '/stock/us/AAPL', '/stock/hk/00700', '/stock/jp/7203/', '/paper', '/paper/', '/ai-teacher', '/time-machine', '/governor',
    '/cases', '/cases/2026-11-03-fed_cut', '/diagrams', '/class', '/class/AB12CD', '/admin/quant', '/admin/journal', '/alerts']) {
    assert.equal(mobileSupports(p), true, p)
  }
  for (const p of ['/news', '/news/', '/screener', '/heatmap', '/macro', '/factors', '/kline-training', '/universities', '/bank_views', '/career',
    '/about', '/terms', '/methodology', '/contact', '/privacy', '/admin', '/admin/errors', '/stock/kr/005930', '/stock/us', '/class/ab', '/nothing']) {
    assert.equal(mobileSupports(p), false, p)
  }
})

test('study addresses: the list, an exam and a lesson are phone pages; chart reading and big events are not', () => {
  // /study/ib and /study/ib?topic=ib_6 are how the full site writes them; the phone UI forwards them (mobile/tabs/Learning.jsx)
  for (const p of ['/study', '/study/', '/study/ib', '/study/ib/', '/study/stocks', '/study/ib/ib_6', '/study/ai_teacher', '/study/klines', '/study/kline/intro']) {
    assert.equal(mobileSupports(p), true, p)
  }
  for (const p of ['/study/kline', '/study/kline/', '/study/events', '/study/events/', '/studyx', '/study-guide']) {
    assert.equal(mobileSupports(p), false, p)
  }
})
