// After a deploy the old build's files are gone (each build has new file names), so a tab opened before the deploy
// fails the first time it loads a page it has not loaded yet. Such failures are fixed by loading the new build:
// reload once, but never twice within 10 seconds (a real outage must not become a reload loop).
const KEY = 'bfs_chunk_reload_at'

/** A page's file did not load: a failed import, or files that could not be downloaded first (utils/lazyRetry.js). */
export function isChunkError(err) {
  if (err?.name === 'PageLoadError') return true
  const msg = String(err?.message || err || '')
  return /Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module|Unable to preload CSS|is not a valid JavaScript MIME type|ChunkLoadError|Loading chunk [\w-]+ failed/i.test(msg)
}

/** The files could not be downloaded although they are on the server: the connection, not a new build. Reloading
 * at once would only repeat the attempt, so this one waits for the visitor. */
export const isNetworkLoadError = (err) => err?.name === 'PageLoadError' && err.kind === 'network'

/**
 * Open the current page again as a new visit rather than as a "reload". After location.reload() Safari takes every
 * file from the network for as long as the page is loading, whatever its cache holds. The app downloads a page's
 * files first and imports them afterwards (lazyRetry.js), so each file would be downloaded twice (measured in
 * iOS 27.2 Safari, 2026-12-08). Going to the same address uses the cache, and index.html itself is never cached,
 * so a new build is still picked up. With a #fragment the same address would only scroll: then it is a reload.
 * The inline script in index.html has its own copy of this.
 */
export function freshLoad() {
  if (window.location.hash) window.location.reload()
  else window.location.replace(window.location.href)
}

export function reloadOnce() {
  let last = 0
  try { last = Number(sessionStorage.getItem(KEY) || 0) } catch { /* storage blocked */ }
  if (Date.now() - last < 10_000) return false
  try { sessionStorage.setItem(KEY, String(Date.now())) } catch { /* storage blocked */ }
  freshLoad()
  return true
}
