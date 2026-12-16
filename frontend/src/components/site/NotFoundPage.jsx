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
  ja: {
    title: 'ページが見つかりません', lead: 'このアドレスは存在しません。リンクが間違っているか、ページが移動した可能性があります。', asked: '開いたアドレス',
    home: 'ホームページに戻る', more: 'こちらもどうぞ', links: [['/screener', '米国株スクリーナー'], ['/study', '学習センター'], ['/paper', '模擬取引'], ['/contact', 'リンク切れを知らせる']],
  },
  ko: {
    title: '페이지를 찾을 수 없습니다', lead: '이 주소는 존재하지 않습니다. 링크가 잘못되었거나 페이지가 옮겨졌을 수 있습니다.', asked: '연 주소',
    home: '홈페이지로 돌아가기', more: '다음 페이지도 있습니다', links: [['/screener', '미국 주식 스크리너'], ['/study', '학습 센터'], ['/paper', '모의 투자'], ['/contact', '깨진 링크 알리기']],
  },
  fr: {
    title: 'Page introuvable', lead: "Cette adresse n'existe pas. Le lien est peut-être mal saisi, ou la page a été déplacée.", asked: "L'adresse que vous avez ouverte",
    home: "Retour à l'accueil", more: 'Ou essayez une de ces pages', links: [['/screener', "Filtre d'actions américaines"], ['/study', "Centre d'apprentissage"], ['/paper', 'Trading fictif'], ['/contact', 'Signaler ce lien cassé']],
  },
}

export default function NotFoundPage() {
  const lang = useLangStore((s) => s.lang)
  const L = TEXT[lang] || TEXT.en
  // The next page opens in the reader's language as it is (their saved choice). Only English readers get ?lang=en, which
  // makes the server send the English version of the page; for zh, ja, ko and fr it would switch the reader to English.
  const q = lang === 'en' ? '?lang=en' : ''
  return (
    <main className="nf">
      <a className="nf-brand" href={`/${q}`}><img src="/logo-header.png" alt="" width="40" height="40" /><span>Best Friend Stock</span></a>
      <p className="nf-code">404</p>
      <h1>{L.title}</h1>
      <p className="nf-lead">{L.lead}</p>
      <p className="nf-path"><span>{L.asked}</span><code>{window.location.pathname}</code></p>
      <a className="nf-home" href={`/${q}`}>{L.home}</a>
      <p className="nf-more">{L.more}</p>
      <ul className="nf-links">{L.links.map(([href, label]) => <li key={href}><a href={href + q}>{label}</a></li>)}</ul>
    </main>
  )
}
