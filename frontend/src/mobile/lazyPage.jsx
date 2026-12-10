import { Component, Fragment, lazy, Suspense, useState, useSyncExternalStore } from 'react'
import { freshLoad } from '../utils/chunkReload'
import { filesHere, importRetry, isPageLoadError } from '../utils/lazyRetry'
import { ErrorBox, PageSkeleton } from './ui'

// A page of the phone site that downloads on demand (utils/lazyRetry.js: files first, with retries).
//
// While it downloads, its place shows an outline of a page. If the files do not arrive, its place shows "failed,
// retry" and the rest of the app (the tab bar, the page behind) keeps working; the retry downloads only what is
// still missing. Any other error is not this component's business and goes on to the app's error boundary.
class LoadGuard extends Component {
  constructor(props) { super(props); this.state = { error: null } }
  static getDerivedStateFromError(error) { return { error } }
  render() {
    const { error } = this.state
    if (!error) return this.props.children
    if (!isPageLoadError(error)) throw error
    const Frame = this.props.frame || Fragment
    // 'gone': a new version of the site is live and the tab is already reloading onto it (lazyRetry); the button
    // is for the rare case where that reload was held back
    return <Frame><ErrorBox onRetry={error.kind === 'gone' ? freshLoad : this.props.onRetry} /></Frame>
  }
}

/**
 * `lazyPage(() => import('./tabs/Paper'))`: the build adds the page's key as the second argument (vite.config.js).
 * The component takes the page's own props and two of its own:
 *   waiting   what its place shows while the files download (default: the outline of a page)
 *   frame     a component put around the "failed, retry" box (the stock page keeps its back button that way)
 */
export function lazyPage(load, key) {
  // React keeps a failed lazy component failed, so a retry makes a new one. One retry serves every place the page
  // is shown at that moment (the stock page has two charts): they all watch `version`.
  const fresh = () => lazy(() => importRetry(load, key))
  let Inner = fresh()
  let version = 0
  const watchers = new Set()
  const watch = (fn) => { watchers.add(fn); return () => watchers.delete(fn) }
  const retry = () => { Inner = fresh(); version += 1; watchers.forEach((fn) => fn()) }

  function Body({ waiting, frame, ...props }) {
    // Moving between pages is a transition (react-router 7): React keeps the page that is on screen until the next
    // one can be shown, unless the next one brings its own waiting state. With the files already here that is right:
    // the import takes a moment and no outline flashes by. With files still to download the outline must show at
    // once, or a tap seems to do nothing for as long as the download takes. Decided once, when the page is opened.
    const [download] = useState(() => !filesHere(key))
    const page = <LoadGuard onRetry={retry} frame={frame}><Inner {...props} /></LoadGuard>
    return download ? <Suspense fallback={waiting ?? <PageSkeleton />}>{page}</Suspense> : page
  }
  function LazyPage(props) {
    const v = useSyncExternalStore(watch, () => version)
    return <Body key={v} {...props} />
  }
  return LazyPage
}
