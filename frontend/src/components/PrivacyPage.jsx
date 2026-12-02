import { useEffect } from 'react'
import { BrowserRouter, useInRouterContext } from 'react-router-dom'
import useLangStore from '../store/langStore'
import DocPage from './site/DocPage'
import { PRIVACY } from './site/privacyText'

// /privacy: a standalone page (the App Store links to it), so it has its own small header instead of the site's.
// Rewritten 2026-12-01 to cover the website and the app and to match what they actually collect.

const UPDATED = { zh: '更新日期：2026 年 12 月 1 日', en: 'Last updated: 1 December 2026' }

function Page() {
  const lang = useLangStore((s) => s.lang)
  const part = lang === 'zh' ? 'zh' : 'en'
  const setLang = useLangStore((s) => s.setLang)
  useEffect(() => { document.title = part === 'zh' ? '隐私政策 | BestFriendStock' : 'Privacy policy | Best Friend Stock' }, [part])
  return (
    <div style={{ minHeight: '100vh', background: 'var(--bg-primary)', padding: '0 20px' }}>
      <div style={{ maxWidth: 760, margin: '0 auto', paddingTop: 20, display: 'flex', justifyContent: 'space-between', gap: 12, fontSize: 13 }}>
        <a href="/" style={{ color: 'var(--accent-blue)', textDecoration: 'none' }}>Best Friend Stock</a>
        <button type="button" onClick={() => setLang?.(part === 'zh' ? 'en' : 'zh')}
          style={{ background: 'none', border: 'none', color: 'var(--accent-blue)', cursor: 'pointer', font: 'inherit', padding: 0 }}>
          {part === 'zh' ? 'English' : '中文'}
        </button>
      </div>
      <DocPage doc={PRIVACY[part]} updated={UPDATED[part]} contents />
    </div>
  )
}

export default function PrivacyPage() {
  return useInRouterContext() ? <Page /> : <BrowserRouter><Page /></BrowserRouter>
}
