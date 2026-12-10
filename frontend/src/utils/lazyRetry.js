import { lazy } from 'react'
import { reloadOnce } from './chunkReload.js'   // with the extension: the tests run this file in Node as it is

// Loading a page of the site on a poor connection.
//
// Each page is a file of its own plus the shared files it needs. On a phone one of them sometimes does not arrive
// (seen 2026-12-08: a download stalled for 24 seconds, then the connection was reset). What the browser does
// next was measured in iOS 27.2 Safari:
//   - it remembers the failed file for as long as the tab lives. Importing it again fails at once, with no new
//     request, and so does every page that needs it. Only reloading the tab clears it;
//   - a plain download (fetch) of the same file can be repeated as often as needed, and once it has succeeded the
//     import is served from the browser's cache without touching the network.
// So a page's files are downloaded first, with retries, and the page is imported only when all of them are here.
// A failure then costs nothing: the visitor gets "could not load, retry" in the page's place and the retry works.
//
// This depends on the import finding the downloaded copy in the cache. The server must therefore send the files
// in /assets as it does today (Cache-Control: public, max-age=..., immutable) and must NOT answer them with
// "Vary: Origin": Safari sends an Origin header with module requests and none with fetch, so the copy would not
// match and every file would be downloaded twice (Vite's preview server does exactly that; tools/uptime_check.py
// watches production for it).
//
// The file names come from the build (vite.config.js, bfs-chunk-map): it writes them into index.html and adds
// each page's key to the calls below. In development there is no such table and pages are imported directly.

const STALL_MS = 10_000        // no byte for this long: give up on this attempt and ask again
const TRIES = 3
const WAIT_MS = 800            // before the second attempt; twice that before the third

const have = new Set()          // files downloaded in full during this visit
const going = new Map()         // file -> { job, tries }: its download in progress (pages that share a file wait for one download)
const pause = (ms) => new Promise((r) => setTimeout(r, ms))

let table
/** The files of a lazily loaded page that are not on the page yet, by the page's source path. */
export function filesOf(key) {
  if (table === undefined) {
    try { table = JSON.parse(document.getElementById('bfs-chunks')?.textContent || 'null') } catch { table = null }
  }
  return (key && table?.[key]) || []
}
/** True when every file of the page has been downloaded during this visit (or the page has no file list). */
export const filesHere = (key) => filesOf(key).every((url) => have.has(url))
/** For tests: the table the build would have written (also forgets every download). */
export function setFileTable(value) { table = value; have.clear(); going.clear() }

/**
 * A page's files did not arrive. `kind`:
 *   'gone'     the server no longer has the file: the site was deployed while this tab was open;
 *   'network'  the download failed or stalled on every attempt.
 */
export class PageLoadError extends Error {
  constructor(kind, url, cause) {
    super(kind === 'gone' ? `A page file is no longer on the server: ${url}` : `A page file could not be downloaded: ${url}`)
    this.name = 'PageLoadError'
    this.kind = kind
    this.url = url
    if (cause) this.cause = cause
  }
}
export const isPageLoadError = (err, kind) => err?.name === 'PageLoadError' && (!kind || err.kind === kind)

/** One attempt: the whole file, read to its last byte. Rejects on a bad status or when the bytes stop coming. */
async function download(url, { stall = STALL_MS, fetchImpl = fetch, low = false } = {}) {
  const ctrl = new AbortController()
  let timer
  const arm = () => { clearTimeout(timer); timer = setTimeout(() => ctrl.abort(), stall) }
  arm()
  try {
    const res = await fetchImpl(url, { signal: ctrl.signal, credentials: 'same-origin', ...(low ? { priority: 'low' } : {}) })
    // An address of this site that does not exist answers 404 (with a page of HTML). Asset names change with
    // every build, so for one of them this can only mean that a newer build has replaced it.
    if (res.status === 404 || res.status === 410 || /text\/html/i.test(res.headers?.get?.('content-type') || '')) {
      throw new PageLoadError('gone', url)
    }
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    const reader = res.body?.getReader?.()
    if (!reader) { await res.arrayBuffer(); return }
    for (;;) {
      arm()
      const { done } = await reader.read()
      if (done) return
    }
  } finally {
    clearTimeout(timer)
  }
}

function fetchFile(url, { tries = TRIES, wait = WAIT_MS, sleep = pause, ...opts } = {}) {
  if (have.has(url)) return Promise.resolve()
  const running = going.get(url)
  if (running) {
    // Someone is downloading it already: wait for that. If it is a quieter download with fewer attempts (warming
    // makes a single one) and it fails, this caller still gets its own attempts.
    if (running.tries >= tries) return running.job
    return running.job.catch((err) => {
      if (isPageLoadError(err, 'gone')) throw err
      return fetchFile(url, { tries, wait, sleep, ...opts })
    })
  }
  const job = (async () => {
    let last
    for (let n = 1; n <= tries; n++) {
      try {
        await download(url, opts)
        have.add(url)
        return
      } catch (err) {
        if (isPageLoadError(err)) throw err          // gone: asking again cannot help
        last = err
        if (n < tries) await sleep(wait * n)
      }
    }
    throw new PageLoadError('network', url, last)
  })().finally(() => going.delete(url))
  going.set(url, { job, tries })
  return job
}

/** Download every file of a page (those not here yet). Resolves when all are in the browser's cache. */
export function fetchFiles(key, opts) {
  return Promise.all(filesOf(key).map((url) => fetchFile(url, opts)))
}

/**
 * Import a page: its files first (repeatable), then the import itself, which by then reads from the cache.
 * `key` is added by the build. A file that is gone means a new build is live: the tab is reloaded onto it.
 */
export async function importRetry(load, key, { reload = reloadOnce, ...opts } = {}) {
  try {
    await fetchFiles(key, opts)
  } catch (err) {
    if (isPageLoadError(err, 'gone')) reload()
    throw err
  }
  return load()
}

/** React.lazy over importRetry. */
export const lazyRetry = (load, key) => lazy(() => importRetry(load, key))

/**
 * Download a page's files ahead of time, quietly and one attempt only: nothing is imported and nothing can
 * break (opening the page later downloads whatever is still missing). `load` is only there for the build to
 * read the page's path from; it is not called. Resolves to true when every file is here.
 */
export function warm(load, key) {
  return fetchFiles(key, { low: true, tries: 1 }).then(() => true, () => false)
}
