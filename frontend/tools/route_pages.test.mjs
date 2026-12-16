import test from 'node:test'
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { copyFileSync, mkdtempSync, readFileSync, readdirSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, relative } from 'node:path'
import { fileURLToPath } from 'node:url'

// tools/route_pages.mjs run on the source index.html (the build runs it on the built one: same head tags and body)
const frontend = join(dirname(fileURLToPath(import.meta.url)), '..')
const out = mkdtempSync(join(tmpdir(), 'route-pages-'))
copyFileSync(join(frontend, 'index.html'), join(out, 'index.html'))
execFileSync(process.execPath, [join(frontend, 'tools', 'route_pages.mjs')], { env: { ...process.env, BFS_OUT: relative(frontend, out) }, stdio: 'pipe' })

const read = (file) => readFileSync(join(out, file), 'utf8')
const SITE = 'https://bestfriendstock.com'
const CJK = /[぀-ヿ一-鿿가-힯]/
const one = (html, re) => html.match(re)?.[1] ?? null
const head = (html) => ({
  lang: one(html, /<html lang="([^"]*)"/),
  title: one(html, /<title>([\s\S]*?)<\/title>/),
  desc: one(html, /<meta name="description" content="([^"]*)"/),
  descEn: one(html, /<meta name="description" content="[^"]*" data-en="([^"]*)"/),
  canonical: one(html, /<link rel="canonical" href="([^"]*)"/),
  ogUrl: one(html, /<meta property="og:url" content="([^"]*)"/),
  robots: one(html, /<meta name="robots" content="([^"]*)"/),
  hreflang: [...html.matchAll(/<link rel="alternate" hreflang="([^"]*)" href="([^"]*)"/g)].map((m) => `${m[1]}=${m[2]}`),
  noscript: one(html, /<noscript>([\s\S]*?)<\/noscript>/) ?? '',
})
const template = read('index.html')
const HOME = head(template)
const SHELLS = readdirSync(join(out, '_routes'), { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name)
const shell = (seg) => read(`_routes/${seg}/index.html`)
const scripts = (html) => [...html.matchAll(/<script(?![^>]*\bsrc=)[^>]*>([\s\S]*?)<\/script>/g)].map((m) => m[1])

test('every written page keeps the app: one #root, the same inline scripts (their hashes are the CSP)', () => {
  const pages = [...readdirSync(out).filter((f) => f.endsWith('.html') && f !== 'index.html'), ...SHELLS.map((s) => `_routes/${s}/index.html`)]
  assert.ok(pages.length > 60, pages.length)
  for (const file of pages) {
    const html = read(file)
    assert.equal(html.split('<div id="root"></div>').length, 2, file)
    assert.deepEqual(scripts(html), scripts(template), file)
  }
})

test('no copy of the app shell carries the home page\'s canonical, address or description', () => {
  assert.ok(SHELLS.includes('stock') && SHELLS.includes('study') && SHELLS.includes('alerts'), SHELLS.join())
  for (const seg of SHELLS) {
    const h = head(shell(seg))
    assert.notEqual(h.canonical, `${SITE}/`, seg)
    assert.notEqual(h.ogUrl, `${SITE}/`, seg)
    assert.notEqual(h.desc, HOME.desc, seg)
    assert.notEqual(h.title, HOME.title, seg)
  }
})

test('a segment of many pages (stocks, courses, class invites): own texts, no address, English in data-en', () => {
  for (const seg of ['stock', 'study', 'class', 'cases', 'alerts']) {
    const h = head(shell(seg))
    assert.equal(h.canonical, null, seg)            // the app writes the address's own (src/utils/pageHead.js)
    assert.equal(h.ogUrl, null, seg)
    assert.deepEqual(h.hreflang, [], seg)
    assert.equal(h.lang, 'zh-CN', seg)
    assert.ok(CJK.test(h.desc) && h.descEn && !CJK.test(h.descEn), seg)
    assert.ok(h.noscript.includes(`<h1>${h.title.replace(/ \| BestFriendStock$/, '')}</h1>`), seg)
  }
  assert.match(head(shell('stock')).title, /A股、港股、日股/)
  assert.equal(head(shell('admin')).desc, null)     // no description at all rather than someone else's
})

test('alerts, the admin pages and class invites are noindex for crawlers without scripts; the class page is not', () => {
  for (const seg of ['alerts', 'admin', 'class']) assert.equal(head(shell(seg)).robots, 'noindex, nofollow', seg)
  for (const seg of ['stock', 'study', 'cases', 'heatmap']) assert.match(head(shell(seg)).robots, /^index, follow/, seg)
  assert.match(head(read('class.html')).robots, /^index, follow/)
})

test('a segment that is one page answers its trailing-slash address with that page, canonical without the slash', () => {
  const h = head(shell('heatmap'))
  assert.equal(h.canonical, `${SITE}/heatmap`)
  assert.equal(h.ogUrl, `${SITE}/heatmap`)
  assert.deepEqual(h.hreflang, [`zh=${SITE}/heatmap`, `en=${SITE}/heatmap?lang=en`, `x-default=${SITE}/heatmap?lang=en`])
  assert.equal(h.desc, head(read('heatmap.html')).desc)
  assert.equal(h.descEn, head(read('heatmap.en.html')).desc)
  assert.equal(head(shell('about')).canonical, `${SITE}/about`)
})

test('English pages have an English text for readers without scripts, with their own heading', () => {
  const en = head(read('news.en.html'))
  assert.equal(en.lang, 'en')
  assert.ok(!CJK.test(en.noscript), en.noscript)
  assert.ok(en.noscript.includes('<h1>Daily Market News</h1>'))
  assert.ok(en.noscript.includes('<a href="/screener?lang=en">Stock screener</a>'))
  const zh = head(read('news.html'))
  assert.ok(zh.noscript.includes('<h1>每日大事件 - 市场重大新闻</h1>') && zh.noscript.includes('<a href="/screener">选股器</a>'))
  assert.ok(!CJK.test(head(read('_home.en.html')).noscript))
  assert.equal(head(read('_home.html')).noscript, HOME.noscript)   // the home page keeps the site's own block
  for (const file of readdirSync(out).filter((f) => f.endsWith('.en.html'))) {
    assert.ok(!CJK.test(head(read(file)).noscript), file)
  }
})

test('the 404 page has its own title and description, no address, and stays out of search results', () => {
  const html = read('_404.html')
  const h = head(html)
  assert.equal(h.title, 'Page not found | Best Friend Stock')
  assert.equal(h.desc, 'This address does not exist. The link may be mistyped, or the page may have moved.')
  assert.equal(h.canonical, null)
  assert.equal(h.ogUrl, null)
  assert.equal(h.robots, 'noindex')
  assert.equal(h.lang, 'en')
  assert.ok(html.includes('<meta name="bfs-status" content="404" />'))
  assert.ok(!CJK.test(h.noscript) && h.noscript.includes('<h1>Page not found</h1>'))
})
