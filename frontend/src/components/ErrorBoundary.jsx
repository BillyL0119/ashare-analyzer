import { Component } from 'react'
import { freshLoad, isChunkError, isNetworkLoadError, reloadOnce } from '../utils/chunkReload'
import { reportError } from '../utils/errorReport'

// Catches render errors in any child so one broken panel shows a fallback
// instead of blanking the whole page.
export default class ErrorBoundary extends Component {
  constructor(props) {
    super(props)
    this.state = { error: null, reloading: false }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error('UI error:', error, info?.componentStack)
    reportError('boundary', error, info?.componentStack)
    // a page of the previous build that no longer exists on the server: load the new build instead.
    // Not when the files are there and the connection failed: a reload would only fail the same way.
    if (isChunkError(error) && !isNetworkLoadError(error)) this.setState({ reloading: reloadOnce() })
  }

  render() {
    if (!this.state.error) return this.props.children
    if (this.props.fallback !== undefined) return this.props.fallback
    const error = this.state.error
    // Three cases, and the words say which: the connection, a file that did not load (a poor connection or a
    // new version of the site: the browser gives one message for both), or a fault of the page itself.
    const [zh, en] = isNetworkLoadError(error)
      ? ['这一页没能下载完，可能是网络不稳定。', 'This page could not finish downloading. Your connection may be unstable.']
      : isChunkError(error)
        ? this.state.reloading
          ? ['页面文件没能加载：网络不稳定，或网站刚更新过。正在重新载入…', 'A page file did not load: an unstable connection, or the site was just updated. Reloading…']
          : ['页面文件没能加载：网络不稳定，或网站刚更新过。请重新加载。', 'A page file did not load: an unstable connection, or the site was just updated. Please reload.']
        : ['这一页出错了。', 'Something went wrong on this page.']
    return (
      <div role="alert" style={{
        boxSizing: 'border-box', maxWidth: 520, margin: '12px auto', padding: '18px 20px', borderRadius: 12,
        background: 'var(--bg-secondary)', border: '1px solid var(--border-primary)',
        color: 'var(--text-secondary)', fontSize: 14, lineHeight: 1.55,
      }}>
        <div style={{ marginBottom: 4, color: 'var(--text-primary)' }}>{zh}</div>
        <div style={{ marginBottom: 10 }}>{en}</div>
        {!isChunkError(error) && (
          <div style={{ marginBottom: 10, fontSize: 12, opacity: 0.7, wordBreak: 'break-word' }}>
            {String(error?.message || error).slice(0, 160)}
          </div>
        )}
        <button
          onClick={freshLoad}
          style={{
            minHeight: 40, padding: '8px 18px', borderRadius: 8, cursor: 'pointer', fontSize: 14,
            border: '1px solid var(--border-primary)', background: 'transparent', color: 'var(--text-primary)',
          }}
        >
          重新加载 / Reload
        </button>
      </div>
    )
  }
}
