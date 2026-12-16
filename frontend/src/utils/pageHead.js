// The tags that tell search engines which address a page is and which language versions it has: canonical, og:url,
// the zh / en / x-default hreflang links and robots. Root.jsx applies them whenever the app moves to another page, in
// both UIs (the phone UI is what Google's smartphone crawler renders).
//
// Where the static tags come from: tools/route_pages.mjs writes each main page in Chinese (the plain address) and
// English (?lang=en); the backend writes the US stock pages (services/seo_stock.py) and the case pages. Every other
// address (a China, Hong Kong or Japan stock, a course of the study centre, a class invite, /alerts, /admin, an
// address with a trailing slash) gets the copy of the app shell for its first path segment (dist/_routes/<segment>/),
// which carries no canonical of its own: the values below fill it in. For the pages that have static tags they come
// out the same as those, so applying them again changes nothing.

export const SITE = 'https://bestfriendstock.com'
export const ROBOTS_INDEX = 'index, follow, max-snippet:-1, max-image-preview:large'
export const ROBOTS_NOINDEX = 'noindex, nofollow'

/** '/heatmap/' -> '/heatmap'. A canonical never ends in a slash, except the home page's own '/'. */
export function cleanPath(pathname) {
  return String(pathname || '/').replace(/\/+$/, '') || '/'
}

/**
 * The address a stock's page is known by, as the full site rewrites it (App.jsx) and the server writes a US page's
 * canonical (backend/services/seo_stock.py): /stock/hk/700 -> /stock/hk/00700, /stock/us/aapl -> /stock/us/AAPL.
 * The phone UI keeps the address as it was typed, and must not declare that spelling a page of its own.
 */
export function stockPath(path) {
  const m = path.match(/^\/stock\/(us|cn|hk|jp)\/([^/]+)$/)
  if (!m) return path
  const code = m[1] === 'hk' && /^\d{1,5}$/.test(m[2]) ? m[2].padStart(5, '0') : m[2].toUpperCase()
  return `/stock/${m[1]}/${code}`
}

/** Pages that should stay out of search results: alerts, the admin pages, class invite links (they carry the code). */
export function isNoindex(path) {
  return /^\/(alerts|admin)(\/|$)/.test(path) || /^\/class\/./.test(path)
}

/** Whether an address asks for the English version (?lang=en). */
export function asksEnglish(search) {
  return /[?&]lang=en(&|$)/.test(search || '')
}

/**
 * The tags for one page. `english`: the English version (?lang=en) is shown. A case's own page (/cases/<id>) exists
 * in one language, its source's (services/case_pages.py): its canonical is always the plain address, with no hreflang.
 */
export function headFor(pathname, english) {
  const path = stockPath(cleanPath(pathname))
  const zh = SITE + path
  const en = `${zh}?lang=en`
  const noindex = isNoindex(path)
  const oneLanguage = /^\/cases\/[^/]+$/.test(path)
  return {
    canonical: english && !oneLanguage ? en : zh,
    alternates: noindex || oneLanguage ? null : { zh, en, 'x-default': en },
    robots: noindex ? ROBOTS_NOINDEX : ROBOTS_INDEX,
  }
}

function tag(doc, name, attrs) {
  const el = doc.createElement(name)
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v)
  return doc.head.appendChild(el)
}

/** Writes headFor()'s tags into the document, adding the ones the page does not have yet. */
export function applyHead(doc, { canonical, alternates, robots }) {
  const link = doc.querySelector('link[rel="canonical"]') || tag(doc, 'link', { rel: 'canonical' })
  link.setAttribute('href', canonical)
  const og = doc.querySelector('meta[property="og:url"]') || tag(doc, 'meta', { property: 'og:url' })
  og.setAttribute('content', canonical)
  const meta = doc.querySelector('meta[name="robots"]') || tag(doc, 'meta', { name: 'robots' })
  meta.setAttribute('content', robots)
  const old = [...doc.querySelectorAll('link[rel="alternate"][hreflang]')]
  if (!alternates) { old.forEach((el) => el.remove()); return }
  for (const [lang, href] of Object.entries(alternates)) {
    const el = old.find((x) => x.getAttribute('hreflang') === lang) || tag(doc, 'link', { rel: 'alternate', hreflang: lang })
    el.setAttribute('href', href)
  }
}

/**
 * A copy of the app shell serves an address in both languages, and its description is written in Chinese; the English
 * text waits in data-en (tools/route_pages.mjs). Used once, for the address the page was opened with.
 */
export function applyShellDescription(doc, english) {
  const desc = doc.querySelector('meta[name="description"][data-en]')
  if (!desc) return
  if (english) desc.setAttribute('content', desc.getAttribute('data-en'))
  desc.removeAttribute('data-en')
}
