import test from 'node:test'
import assert from 'node:assert/strict'
import { applyHead, applyShellDescription, asksEnglish, cleanPath, headFor, isNoindex, ROBOTS_INDEX, ROBOTS_NOINDEX, SITE, stockPath } from './pageHead.js'

// Just enough of a document for applyHead: elements with attributes, querySelector(All) on [attr="value"] selectors
function fakeDoc(tags = []) {
  const nodes = []
  const make = (name, attrs = {}) => {
    const a = new Map(Object.entries(attrs))
    const el = {
      name, getAttribute: (k) => (a.has(k) ? a.get(k) : null), setAttribute: (k, v) => a.set(k, String(v)),
      removeAttribute: (k) => a.delete(k), remove: () => nodes.splice(nodes.indexOf(el), 1),
    }
    return el
  }
  const matches = (el, sel) => {
    const [, name, rest] = sel.match(/^(\w+)(.*)$/)
    if (el.name !== name) return false
    for (const [, k, , v] of rest.matchAll(/\[([\w:-]+)(="([^"]*)")?\]/g)) {
      if (el.getAttribute(k) === null || (v !== undefined && el.getAttribute(k) !== v)) return false
    }
    return true
  }
  for (const [name, attrs] of tags) nodes.push(make(name, attrs))
  return {
    nodes,
    createElement: (name) => make(name),
    head: { appendChild: (el) => { nodes.push(el); return el } },
    querySelector: (sel) => nodes.find((el) => matches(el, sel)) || null,
    querySelectorAll: (sel) => nodes.filter((el) => matches(el, sel)),
  }
}
const attr = (doc, sel, k) => doc.querySelector(sel)?.getAttribute(k)
const langs = (doc) => Object.fromEntries(doc.querySelectorAll('link[rel="alternate"][hreflang]').map((el) => [el.getAttribute('hreflang'), el.getAttribute('href')]))

test('a canonical never ends in a slash, except the home page', () => {
  assert.equal(cleanPath('/heatmap/'), '/heatmap')
  assert.equal(cleanPath('/about//'), '/about')
  assert.equal(cleanPath('/'), '/')
  assert.equal(cleanPath(''), '/')
  assert.equal(headFor('/heatmap/', false).canonical, `${SITE}/heatmap`)
  assert.equal(headFor('/', false).canonical, `${SITE}/`)
  assert.equal(headFor('/', true).canonical, `${SITE}/?lang=en`)
})

test('each language version is its own canonical, with zh / en / x-default alternates', () => {
  for (const path of ['/stock/cn/600519', '/stock/hk/00700', '/stock/jp/7203', '/study/alevel', '/news', '/stock/us/AAPL']) {
    const zh = headFor(path, false), en = headFor(path, true)
    assert.equal(zh.canonical, SITE + path)
    assert.equal(en.canonical, `${SITE}${path}?lang=en`)
    assert.deepEqual(zh.alternates, { zh: SITE + path, en: `${SITE}${path}?lang=en`, 'x-default': `${SITE}${path}?lang=en` })
    assert.deepEqual(en.alternates, zh.alternates)
    assert.equal(zh.robots, ROBOTS_INDEX)
  }
})

test('a stock page is known by one spelling of its address in both UIs', () => {
  // the full site rewrites these addresses (App.jsx); the phone UI keeps them as typed
  assert.equal(headFor('/stock/hk/700', false).canonical, `${SITE}/stock/hk/00700`)
  assert.equal(headFor('/stock/hk/700/', true).canonical, `${SITE}/stock/hk/00700?lang=en`)
  assert.equal(headFor('/stock/us/aapl', false).canonical, `${SITE}/stock/us/AAPL`)   // as services/seo_stock.py writes it
  assert.equal(headFor('/stock/us/brk.b', false).alternates.zh, `${SITE}/stock/us/BRK.B`)
  assert.equal(headFor('/stock/jp/130a', false).canonical, `${SITE}/stock/jp/130A`)
  assert.equal(stockPath('/stock/cn/600519'), '/stock/cn/600519')
  assert.equal(stockPath('/stock/hk/00700'), '/stock/hk/00700')
  assert.equal(stockPath('/stock/hk/HSBC'), '/stock/hk/HSBC')
  assert.equal(stockPath('/stock/xx/abc'), '/stock/xx/abc')                         // not a market: left alone
  assert.equal(stockPath('/study/alevel'), '/study/alevel')
})

test('alerts, admin pages and class invites stay out of search results; the class page itself does not', () => {
  for (const path of ['/alerts', '/alerts/', '/admin', '/admin/quant', '/admin/journal', '/class/ABCDEF']) {
    assert.ok(isNoindex(cleanPath(path)), path)
    assert.equal(headFor(path, false).robots, ROBOTS_NOINDEX)
    assert.equal(headFor(path, false).alternates, null)
  }
  for (const path of ['/class', '/class/', '/', '/administration', '/alertsx', '/stock/us/ALRT']) {
    assert.ok(!isNoindex(cleanPath(path)), path)
  }
})

test('a case page has one language: plain canonical, no alternates', () => {
  assert.equal(headFor('/cases/abc123', true).canonical, `${SITE}/cases/abc123`)
  assert.equal(headFor('/cases/abc123', false).alternates, null)
  assert.ok(headFor('/cases', false).alternates)                    // the library itself has both versions
})

test('?lang=en is recognised only as a whole value', () => {
  assert.ok(asksEnglish('?lang=en'))
  assert.ok(asksEnglish('?view=chart&lang=en'))
  assert.ok(asksEnglish('?lang=en&view=chart'))
  assert.ok(!asksEnglish('?lang=eng'))
  assert.ok(!asksEnglish('?lang=zh'))
  assert.ok(!asksEnglish(''))
})

test('applyHead fills in a shell (no canonical, no og:url, no hreflang) and corrects a static page', () => {
  const shell = fakeDoc([['meta', { name: 'robots', content: ROBOTS_INDEX }], ['meta', { name: 'description', content: 'x' }]])
  applyHead(shell, headFor('/stock/hk/00700', true))
  assert.equal(attr(shell, 'link[rel="canonical"]', 'href'), `${SITE}/stock/hk/00700?lang=en`)
  assert.equal(attr(shell, 'meta[property="og:url"]', 'content'), `${SITE}/stock/hk/00700?lang=en`)
  assert.deepEqual(langs(shell), { zh: `${SITE}/stock/hk/00700`, en: `${SITE}/stock/hk/00700?lang=en`, 'x-default': `${SITE}/stock/hk/00700?lang=en` })
  assert.equal(shell.querySelectorAll('link[rel="canonical"]').length, 1)

  // moving on to a page without alternates removes them; the canonical element is reused, not added again
  applyHead(shell, headFor('/alerts', false))
  assert.deepEqual(langs(shell), {})
  assert.equal(attr(shell, 'meta[name="robots"]', 'content'), ROBOTS_NOINDEX)
  assert.equal(shell.querySelectorAll('link[rel="canonical"]').length, 1)
  assert.equal(shell.querySelectorAll('meta[property="og:url"]').length, 1)

  // a page written by tools/route_pages.mjs: the same values again change nothing
  const news = fakeDoc([
    ['link', { rel: 'canonical', href: `${SITE}/news?lang=en` }],
    ['meta', { property: 'og:url', content: `${SITE}/news?lang=en` }],
    ['link', { rel: 'alternate', hreflang: 'zh', href: `${SITE}/news` }],
    ['link', { rel: 'alternate', hreflang: 'en', href: `${SITE}/news?lang=en` }],
    ['link', { rel: 'alternate', hreflang: 'x-default', href: `${SITE}/news?lang=en` }],
    ['meta', { name: 'robots', content: ROBOTS_INDEX }],
  ])
  const before = JSON.stringify(news.nodes.map((n) => [n.name, n.getAttribute('href'), n.getAttribute('content')]))
  applyHead(news, headFor('/news', true))
  assert.equal(JSON.stringify(news.nodes.map((n) => [n.name, n.getAttribute('href'), n.getAttribute('content')])), before)
})

test('a shell description switches to English once, for the address the page was opened with', () => {
  const en = fakeDoc([['meta', { name: 'description', content: '中文', 'data-en': 'English' }]])
  applyShellDescription(en, true)
  assert.equal(attr(en, 'meta[name="description"]', 'content'), 'English')
  assert.equal(attr(en, 'meta[name="description"]', 'data-en'), null)
  const zh = fakeDoc([['meta', { name: 'description', content: '中文', 'data-en': 'English' }]])
  applyShellDescription(zh, false)
  applyShellDescription(zh, true)                                   // a later page in English: no longer this page's text
  assert.equal(attr(zh, 'meta[name="description"]', 'content'), '中文')
})
