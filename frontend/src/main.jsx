import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import './index.css'
import Root from './Root.jsx'
import ErrorBoundary from './components/ErrorBoundary'
import { reloadOnce } from './utils/chunkReload'
import { getAuth, urlHasAuthResult } from './lib/supabase'
import { installErrorReporting } from './utils/errorReport'

installErrorReporting()   // page errors in visitors' browsers are reported to /api/client-errors (no personal data)

// A file of the old build failed to load after a deploy: switch this tab to the new build.
// The event is NOT cancelled. Cancelling makes the build tool hand the page an empty module, and in the moment
// before the reload lands React trips over it ("Cannot read properties of undefined (reading 'default')"): the
// visitor sees the generic error box and it is reported as a bug (seen 2026-12-02 during a deploy). Left alone,
// the import fails with its real message, which the error boundary shows as "the site was just updated" and the
// error report ignores (utils/chunkReload.js isChunkError).
window.addEventListener('vite:preloadError', () => { reloadOnce() })

// Web fonts: added from script so a slow or blocked fonts.googleapis.com (common in mainland China)
// cannot hold up the first paint; the page shows in the fallback fonts and swaps when they arrive.
// The URL is the one preloaded in index.html. An inline onload handler is not an option (CSP).
const fontsHref = document.querySelector('link[rel="preload"][as="style"]')?.href
if (fontsHref) {
  const fonts = document.createElement('link')
  fonts.rel = 'stylesheet'
  fonts.href = fontsHref
  document.head.appendChild(fonts)
}

// index.html starts this script once its files are in and the page has been read; should the root element still be
// missing (a page that starts the script some other way), wait for the page instead of failing with React error #299
const render = () => {
  const root = document.getElementById('root')
  if (!root) { document.addEventListener('DOMContentLoaded', render, { once: true }); return }
  createRoot(root).render(
    <StrictMode>
      <ErrorBoundary>
        <BrowserRouter>
          <Root />
        </BrowserRouter>
      </ErrorBoundary>
    </StrictMode>,
  )
}

// Normally the sign-in client loads after the first paint; a sign-in redirect waits for it so the URL is read first.
if (urlHasAuthResult()) getAuth().then(render, render)
else render()
