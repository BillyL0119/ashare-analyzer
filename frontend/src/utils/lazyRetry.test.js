// node --test src/utils/lazyRetry.test.js
import test from 'node:test'
import assert from 'node:assert/strict'
import { fetchFiles, filesHere, filesOf, importRetry, isPageLoadError, setFileTable, warm } from './lazyRetry.js'

const TABLE = {
  'mobile/tabs/StockDetail.jsx': ['/assets/StockDetail-a1.js', '/assets/glossary-b2.js', '/assets/StockDetail-c3.css'],
  'mobile/tabs/Paper.jsx': ['/assets/Paper-d4.js', '/assets/glossary-b2.js'],
  'lib/echarts.jsx': ['/assets/vendor-echarts-e5.js'],
}
const quick = { wait: 1, sleep: () => Promise.resolve() }

const answer = (status = 200, type = 'text/javascript', chunks = 2) => ({
  status, ok: status >= 200 && status < 300,
  headers: { get: (name) => (name.toLowerCase() === 'content-type' ? type : null) },
  body: { getReader: () => { let left = chunks; return { read: async () => (left-- > 0 ? { done: false, value: new Uint8Array(10) } : { done: true }) } } },
})

/** A server: `plan[url]` is a list of outcomes, one per request ('ok', 'drop', 404, 503, 'html', 'stall'); 'ok' after it runs out. */
function server(plan = {}) {
  const asked = []
  const fetchImpl = async (url, init) => {
    asked.push(url)
    const step = (plan[url] || []).shift() ?? 'ok'
    if (step === 'drop') throw new TypeError('Load failed')
    if (step === 'html') return answer(200, 'text/html; charset=utf-8')
    if (step === 'stall') {
      return { ...answer(), body: { getReader: () => ({ read: () => new Promise((_, reject) => { init.signal.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError'))) }) }) } }
    }
    return typeof step === 'number' ? answer(step, step === 404 ? 'text/html' : 'text/plain') : answer()
  }
  return { asked, fetchImpl, count: (url) => asked.filter((u) => u === url).length }
}

test('the build table: files by page, nothing for an unknown page or without a table', () => {
  setFileTable(TABLE)
  assert.deepEqual(filesOf('lib/echarts.jsx'), ['/assets/vendor-echarts-e5.js'])
  assert.deepEqual(filesOf('mobile/tabs/Nope.jsx'), [])
  assert.deepEqual(filesOf(undefined), [])
  setFileTable(null)
  assert.deepEqual(filesOf('lib/echarts.jsx'), [])
})

test('a file that fails twice is asked for again, and the page is imported once all files are here', async () => {
  setFileTable(TABLE)
  const s = server({ '/assets/StockDetail-a1.js': ['drop', 503], '/assets/StockDetail-c3.css': ['drop'] })
  const order = []
  const page = await importRetry(async () => { order.push([...s.asked]); return { default: 'page' } }, 'mobile/tabs/StockDetail.jsx', { fetchImpl: s.fetchImpl, ...quick })
  assert.equal(page.default, 'page')
  assert.equal(s.count('/assets/StockDetail-a1.js'), 3)
  assert.equal(s.count('/assets/glossary-b2.js'), 1)
  assert.equal(s.count('/assets/StockDetail-c3.css'), 2)
  assert.equal(order.length, 1)
  assert.equal(order[0].length, 6)                     // the import ran after every request had been made
})

test('when every attempt fails the page is not imported, and trying again later works', async () => {
  setFileTable(TABLE)
  const s = server({ '/assets/vendor-echarts-e5.js': ['drop', 'drop', 'drop'] })
  let imports = 0
  const load = async () => { imports += 1; return { default: 'chart' } }
  const err = await importRetry(load, 'lib/echarts.jsx', { fetchImpl: s.fetchImpl, ...quick }).catch((e) => e)
  assert.ok(isPageLoadError(err, 'network') && !isPageLoadError(err, 'gone'))
  assert.equal(err.url, '/assets/vendor-echarts-e5.js')
  assert.equal(err.cause.message, 'Load failed')
  assert.equal(imports, 0)                             // never imported: nothing for the browser to remember as failed
  assert.equal(s.count('/assets/vendor-echarts-e5.js'), 3)
  const page = await importRetry(load, 'lib/echarts.jsx', { fetchImpl: s.fetchImpl, ...quick })
  assert.equal(page.default, 'chart')
  assert.equal(imports, 1)
  assert.equal(s.count('/assets/vendor-echarts-e5.js'), 4)
})

test('a file the server no longer has means a new build: reload at once, no second request', async () => {
  for (const step of [404, 'html']) {
    setFileTable(TABLE)
    const s = server({ '/assets/Paper-d4.js': [step] })
    let reloads = 0, imports = 0
    const err = await importRetry(async () => { imports += 1 }, 'mobile/tabs/Paper.jsx', { fetchImpl: s.fetchImpl, reload: () => { reloads += 1 }, ...quick }).catch((e) => e)
    assert.ok(isPageLoadError(err, 'gone'), String(step))
    assert.deepEqual([reloads, imports, s.count('/assets/Paper-d4.js')], [1, 0, 1], String(step))
  }
})

test('a download that stops sending is given up and asked for again', async () => {
  setFileTable(TABLE)
  const s = server({ '/assets/vendor-echarts-e5.js': ['stall'] })
  const page = await importRetry(async () => ({ default: 'chart' }), 'lib/echarts.jsx', { fetchImpl: s.fetchImpl, stall: 20, ...quick })
  assert.equal(page.default, 'chart')
  assert.equal(s.count('/assets/vendor-echarts-e5.js'), 2)
})

test('two pages that share a file download it once, and a file already here is not asked for again', async () => {
  setFileTable(TABLE)
  const s = server()
  await Promise.all([fetchFiles('mobile/tabs/StockDetail.jsx', { fetchImpl: s.fetchImpl }), fetchFiles('mobile/tabs/Paper.jsx', { fetchImpl: s.fetchImpl })])
  assert.equal(s.count('/assets/glossary-b2.js'), 1)
  assert.equal(s.asked.length, 4)
  await fetchFiles('mobile/tabs/Paper.jsx', { fetchImpl: s.fetchImpl })
  assert.equal(s.asked.length, 4)
})

test('without the build table (development) the page is imported directly', async () => {
  setFileTable(null)
  const s = server()
  const page = await importRetry(async () => ({ default: 'page' }), 'mobile/tabs/Paper.jsx', { fetchImpl: s.fetchImpl })
  assert.equal(page.default, 'page')
  assert.equal(s.asked.length, 0)
  assert.equal((await importRetry(async () => ({ default: 'x' }))).default, 'x')      // a call the build did not key
})

test('warming never imports, asks once, and says whether everything arrived', async () => {
  setFileTable(TABLE)
  const real = globalThis.fetch
  try {
    const bad = server({ '/assets/Paper-d4.js': ['drop'] })
    globalThis.fetch = bad.fetchImpl
    let called = 0
    assert.equal(await warm(() => { called += 1 }, 'mobile/tabs/Paper.jsx'), false)
    assert.equal(bad.count('/assets/Paper-d4.js'), 1)
    assert.equal(await warm(() => { called += 1 }, 'mobile/tabs/Paper.jsx'), true)      // the missing file only
    assert.deepEqual([bad.count('/assets/Paper-d4.js'), bad.count('/assets/glossary-b2.js'), called], [2, 1, 0])
  } finally {
    globalThis.fetch = real
  }
})

test('a page knows whether its files are here: not before the download, not after a lost file, yes once all arrived', async () => {
  setFileTable(TABLE)
  const real = globalThis.fetch
  try {
    const s = server({ '/assets/Paper-d4.js': ['drop'] })
    globalThis.fetch = s.fetchImpl
    assert.equal(filesHere('mobile/tabs/Paper.jsx'), false)
    assert.equal(await warm(() => {}, 'mobile/tabs/Paper.jsx'), false)      // one of its two files was lost
    assert.equal(filesHere('mobile/tabs/Paper.jsx'), false)
    await fetchFiles('mobile/tabs/Paper.jsx', quick)
    assert.equal(filesHere('mobile/tabs/Paper.jsx'), true)
    assert.equal(filesHere('mobile/tabs/StockDetail.jsx'), false)           // shares one file with it, has two more
  } finally {
    globalThis.fetch = real
  }
  assert.equal(filesHere('mobile/tabs/Nope.jsx'), true)                     // no list (development): nothing to wait for
  assert.equal(filesHere(undefined), true)
})

test('a page opened while it is being warmed waits for that download, and makes its own attempts if it fails', async () => {
  setFileTable(TABLE)
  const url = '/assets/vendor-echarts-e5.js'
  const s = server({ [url]: ['drop'] })               // after the warming attempt: one more is lost, then the file arrives
  let failWarm
  const real = globalThis.fetch
  globalThis.fetch = () => { s.asked.push(url); return new Promise((_, reject) => { failWarm = () => reject(new TypeError('Load failed')) }) }
  try {
    const warmed = warm(() => {}, 'lib/echarts.jsx')                       // its single attempt hangs
    let imported = 0
    const opened = importRetry(async () => { imported += 1; return 'chart' }, 'lib/echarts.jsx', { ...quick, fetchImpl: s.fetchImpl, reload: () => {} })
    await Promise.resolve()
    assert.equal(s.count(url), 1)                                          // the page waits for the download in progress
    failWarm()
    assert.equal(await warmed, false)
    assert.equal(await opened, 'chart')
    assert.deepEqual([s.count(url), imported], [3, 1])                     // one warming attempt, two of the page's own
  } finally {
    globalThis.fetch = real
  }
})
