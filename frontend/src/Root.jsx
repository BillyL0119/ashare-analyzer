import { lazy, Suspense } from 'react'
import { lazyRetry } from './utils/lazyRetry'
import SwitchToMobile from './components/SwitchToMobile'
import { currentUI } from './utils/device'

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
  if (notFound) return <Suspense fallback={null}><NotFoundPage /></Suspense>
  return ui === 'mobile'
    ? <Suspense fallback={fallback}><MobileApp /></Suspense>
    : <><Suspense fallback={fallback}><App /></Suspense><SwitchToMobile /></>
}
