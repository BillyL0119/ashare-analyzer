// Tells our server when a page breaks in a visitor's browser (backend/routers/client_errors.py), so it is fixed
// without waiting for someone to write in. Sent: the error's message and stack, the page's path (no query string),
// which UI and which build. Nothing about the visitor. At most 5 reports per page load, each distinct error once.
import { isChunkError } from './chunkReload'
import { currentUI } from './device'

const MAX_PER_LOAD = 5
const seen = new Set()
let sent = 0

// Not our bugs: a lost connection, a request the page itself cancelled, browser extensions, cross-origin scripts
// (the browser hides their details), and an old tab after a deploy (handled by reloading, see chunkReload.js).
const NOISE = /^Script error\.?$|ResizeObserver loop|Failed to fetch|Load failed|NetworkError|network error|AbortError|The operation was aborted|cancell?ed|chrome-extension:|moz-extension:|safari-web-extension:/i

function build() {
  const src = document.querySelector('script[src*="/assets/index-"]')?.getAttribute('src') || ''
  return (src.match(/index-([\w-]+)\.js/) || [])[1] || 'dev'
}

export function reportError(kind, error, extraStack = '') {
  try {
    const message = String(error?.message || error || '').slice(0, 300)
    const stack = `${String(error?.stack || '')}\n${extraStack}`.trim().slice(0, 1500)
    if (!message || NOISE.test(message) || NOISE.test(stack) || isChunkError(error)) return
    if (import.meta.env.DEV) return                       // a developer's own machine
    const key = `${kind}|${message}`
    if (seen.has(key) || sent >= MAX_PER_LOAD) return
    seen.add(key)
    sent += 1
    fetch('/api/client-errors', {
      method: 'POST', keepalive: true, headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ kind, message, stack, path: window.location.pathname, ui: currentUI(), build: build() }),
    }).catch(() => {})
  } catch { /* reporting must never break the page */ }
}

export function installErrorReporting() {
  window.addEventListener('error', (e) => { if (e.error || e.message) reportError('error', e.error || e.message) })
  window.addEventListener('unhandledrejection', (e) => reportError('rejection', e.reason))
}
