import { lazy, Suspense, useEffect, useRef } from 'react'
import { useLocation, useNavigationType } from 'react-router-dom'
import { lazyRetry } from './utils/lazyRetry'
import { freshLoad } from './utils/chunkReload'
import SwitchToMobile from './components/SwitchToMobile'
import { currentUI } from './utils/device'
import { applyHead, applyShellDescription, asksEnglish, headFor } from './utils/pageHead'

// Phones and in-app browsers (Instagram, TikTok, ...) get the app-style UI; everything else the full site.
// Each UI is its own chunk, so phones never download the desktop app (and its chart library) up front.
// Both download files first and with retries (utils/lazyRetry.js): a lost file must not leave a blank page.
const MobileApp = lazyRetry(() => import('./mobile/MobileApp.jsx'))
const App = lazyRetry(() => import('./App.jsx'))
const NotFoundPage = lazy(() => import('./components/site/NotFoundPage.jsx'))
// The web server answered 404 for this address and sent dist/_404.html, which carries this marker
// (tools/route_pages.mjs). Neither app is loaded then: the visitor sees "page not found", not the home page.
const notFound = document.querySelector('meta[name="bfs-status"]')?.content === '404'
const ui = currentUI()
document.documentElement.dataset.ui = ui

// A case page arrives with the case already in #root (backend/services/case_pages.py): keep it on
// screen while the app's chunk loads, instead of a blank page
const prerendered = document.getElementById('root')?.innerHTML.trim()
const fallback = prerendered ? <div dangerouslySetInnerHTML={{ __html: prerendered }} /> : null

export default function Root() {
  // The UI is chosen when the page loads. A phone that opened a page only the full site has (news, the screener)
  // and goes on from there, inside the full site, to a page the phone UI has (the home page, a stock) gets the
  // phone UI for it: what that address gives when opened directly. The phone UI does the same the other way round
  // (MobileApp.jsx, Elsewhere), so Back and Forward work whichever way the browser files the two addresses.
  // A visitor who chose the full site keeps it (currentUI() reads that choice).
  const { pathname } = useLocation()
  const toPhone = !notFound && ui === 'desktop' && currentUI() === 'mobile'
  // Canonical, og:url, hreflang and robots of the page on show, in both UIs (utils/pageHead.js). The English version is
  // the address with ?lang=en. The app rewrites an address in place now and then (a stock page drops the query, the
  // study centre moves to a course): a rewrite keeps the page's language version, a new page takes its own address's.
  const navType = useNavigationType()
  const english = useRef(null)
  useEffect(() => {
    if (notFound) return                  // the 404 page keeps its noindex and has no canonical
    const first = english.current === null
    english.current = asksEnglish(window.location.search) || (navType === 'REPLACE' && english.current === true)
    applyHead(document, headFor(pathname, english.current))
    if (first) applyShellDescription(document, english.current)
  }, [pathname, navType])
  useEffect(() => {
    if (!toPhone) return undefined
    freshLoad()
    // a browser that kept this document for Back/Forward shows it again as it was left (empty): load again
    const shown = (e) => { if (e.persisted) freshLoad() }
    window.addEventListener('pageshow', shown)
    return () => window.removeEventListener('pageshow', shown)
  }, [toPhone, pathname])
  if (notFound) return <Suspense fallback={null}><NotFoundPage /></Suspense>
  if (toPhone) return null
  return ui === 'mobile'
    ? <Suspense fallback={fallback}><MobileApp /></Suspense>
    : <><Suspense fallback={fallback}><App /></Suspense><SwitchToMobile /></>
}
