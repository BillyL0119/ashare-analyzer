import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import { readChoice, writeChoice, themeFor, defaultChoice, THEME_KEY, OLD_KEY } from './themeChoice.js'

const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 27_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/27.2 Mobile/15E148 Safari/604.1'
const ANDROID = 'Mozilla/5.0 (Linux; Android 16; Pixel 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Mobile Safari/537.36'
const INSTAGRAM = IPHONE.replace('Safari/604.1', 'Instagram 410.0.0.0.0 (iPhone18,1; iOS 27_2; en_US; en; scale=3.00; 1206x2622)')
const ANDROID_TABLET = 'Mozilla/5.0 (Linux; Android 16; SM-X910) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36'
const IPAD = 'Mozilla/5.0 (iPad; CPU OS 27_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/27.2 Mobile/15E148 Safari/604.1'
const MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36'
const WINDOWS = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36'
const PHONES = [IPHONE, ANDROID, INSTAGRAM]
const OTHERS = [MAC, WINDOWS, IPAD, ANDROID_TABLET, '']

const store = (init = {}) => {
  const m = new Map(Object.entries(init))
  return { getItem: (k) => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: (k) => m.delete(k), has: (k) => m.has(k) }
}
const blocked = { getItem() { throw new Error('denied') }, setItem() { throw new Error('denied') }, removeItem() { throw new Error('denied') } }

test('a phone whose reader never chose follows the device; a computer or tablet starts dark', () => {
  for (const ua of PHONES) {
    assert.equal(defaultChoice(ua), 'system')
    assert.equal(themeFor(readChoice(store(), ua), true), 'light')
    assert.equal(themeFor(readChoice(store(), ua), false), 'dark')
  }
  for (const ua of OTHERS) {
    assert.equal(defaultChoice(ua), 'dark')
    assert.equal(themeFor(readChoice(store(), ua), true), 'dark')
    assert.equal(themeFor(readChoice(store(), ua), false), 'dark')
  }
})

test('a saved choice wins on every device, both ways', () => {
  for (const ua of [...PHONES, ...OTHERS]) {
    assert.equal(themeFor(readChoice(store({ [THEME_KEY]: 'dark' }), ua), true), 'dark')
    assert.equal(themeFor(readChoice(store({ [THEME_KEY]: 'light' }), ua), false), 'light')
    // "follow this device" can be chosen on a computer too
    assert.equal(themeFor(readChoice(store({ [THEME_KEY]: 'system' }), ua), true), 'light')
    assert.equal(themeFor(readChoice(store({ [THEME_KEY]: 'system' }), ua), false), 'dark')
  }
})

test("the old key: its 'dark' was written on every visit and is not a choice; its 'light' was picked and is", () => {
  for (const ua of PHONES) {
    assert.equal(readChoice(store({ [OLD_KEY]: 'dark' }), ua), 'system')
    assert.equal(themeFor(readChoice(store({ [OLD_KEY]: 'dark' }), ua), true), 'light')
  }
  for (const ua of OTHERS) assert.equal(readChoice(store({ [OLD_KEY]: 'dark' }), ua), 'dark')
  for (const ua of [...PHONES, ...OTHERS]) {
    assert.equal(readChoice(store({ [OLD_KEY]: 'light' }), ua), 'light')
    // a choice under the new key wins over anything under the old one
    assert.equal(readChoice(store({ [OLD_KEY]: 'light', [THEME_KEY]: 'dark' }), ua), 'dark')
    assert.equal(readChoice(store({ [OLD_KEY]: 'light', [THEME_KEY]: 'system' }), ua), 'system')
  }
})

test('anything else in storage is not a choice', () => {
  for (const v of ['', 'auto', 'Dark', 'null', 'undefined']) {
    assert.equal(readChoice(store({ [THEME_KEY]: v }), IPHONE), 'system')
    assert.equal(readChoice(store({ [THEME_KEY]: v }), MAC), 'dark')
  }
})

test('nothing is saved until the reader chooses; a choice is kept as given', () => {
  const s = store()
  readChoice(s, IPHONE); readChoice(s, MAC)
  assert.equal(s.has(THEME_KEY), false)
  for (const c of ['light', 'dark', 'system']) {
    assert.equal(writeChoice(s, c), c)
    assert.equal(s.getItem(THEME_KEY), c)
    assert.equal(readChoice(s, MAC), c)
  }
  assert.equal(writeChoice(s, 'purple'), 'system')
})

test('blocked storage: the default for the device, and nothing throws', () => {
  assert.equal(readChoice(blocked, IPHONE), 'system')
  assert.equal(readChoice(blocked, MAC), 'dark')
  assert.equal(writeChoice(blocked, 'light'), 'light')
})

// index.html decides the theme before the first paint with its own copy of the rule: it must stay the same rule.
test('the boot script in index.html applies the same rule', () => {
  const html = fs.readFileSync(new URL('../../index.html', import.meta.url), 'utf8')
  const copy = html.split('// theme:start')[1]?.split('// theme:end')[0]
  assert.ok(copy && copy.includes("setAttribute('data-theme'"), 'the boot script sets data-theme between its two markers')
  const boot = new Function('doc', 'localStorage', 'window', 'navigator', copy)
  const run = (kept, deviceIsLight, ua) => {
    let shown = null
    const doc = { setAttribute: (k, v) => { if (k === 'data-theme') shown = v } }
    const window = { matchMedia: (q) => ({ matches: /prefers-color-scheme:\s*light/.test(q) ? deviceIsLight : false }) }
    boot(doc, kept === blocked ? blocked : store(kept), window, { userAgent: ua })
    return shown
  }
  const values = [null, 'dark', 'light', 'system', '', 'auto']
  for (const ua of [...PHONES, ...OTHERS]) {
    for (const now of values) {
      for (const old of values) {
        const kept = { ...(now === null ? {} : { [THEME_KEY]: now }), ...(old === null ? {} : { [OLD_KEY]: old }) }
        for (const deviceIsLight of [true, false]) {
          const want = themeFor(readChoice(store(kept), ua), deviceIsLight)
          assert.equal(run(kept, deviceIsLight, ua), want, `new=${now} old=${old} light device=${deviceIsLight} ua=${ua.slice(13, 40)}`)
        }
      }
    }
    assert.equal(run(blocked, true, ua), themeFor(readChoice(blocked, ua), true), 'storage blocked')
  }
  // a browser without matchMedia keeps the site's first look
  let shown = null
  boot({ setAttribute: (k, v) => { shown = v } }, store(), {}, { userAgent: IPHONE })
  assert.equal(shown, 'dark')
})
