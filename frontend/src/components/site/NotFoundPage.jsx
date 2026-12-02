import useLangStore from '../../store/langStore'
import '../../store/themeStore'          // applies the saved light or dark theme
import './site.css'

// Shown when the web server answered 404 (Root.jsx reads the marker tools/route_pages.mjs puts in dist/_404.html).
// The links are plain <a> tags on purpose: a full page load fetches a fresh page without the 404 marker.

const TEXT = {
  zh: {
    title: '找不到这个页面', lead: '这个地址不存在。可能是链接打错了，也可能是页面已经搬走。', asked: '你打开的地址',
    home: '回到首页', more: '或者去这里看看', links: [['/screener', '美股选股器'], ['/study', '学习中心'], ['/paper', '模拟炒股'], ['/contact', '告诉我们这个链接坏了']],
  },
  en: {
    title: 'Page not found', lead: 'This address does not exist. The link may be mistyped, or the page may have moved.', asked: 'The address you opened',
    home: 'Back to the home page', more: 'Or try one of these', links: [['/screener', 'Stock screener'], ['/study', 'Study center'], ['/paper', 'Paper trading'], ['/contact', 'Tell us the link is broken']],
  },
}

export default function NotFoundPage() {
  const lang = useLangStore((s) => s.lang)
  const L = TEXT[lang === 'zh' ? 'zh' : 'en']
  const en = lang === 'zh' ? '' : '?lang=en'
  return (
    <main className="nf">
      <a className="nf-brand" href={`/${en}`}><img src="/logo-header.png" alt="" width="40" height="40" /><span>Best Friend Stock</span></a>
      <p className="nf-code">404</p>
      <h1>{L.title}</h1>
      <p className="nf-lead">{L.lead}</p>
      <p className="nf-path"><span>{L.asked}</span><code>{window.location.pathname}</code></p>
      <a className="nf-home" href={`/${en}`}>{L.home}</a>
      <p className="nf-more">{L.more}</p>
      <ul className="nf-links">{L.links.map(([href, label]) => <li key={href}><a href={href + en}>{label}</a></li>)}</ul>
    </main>
  )
}
