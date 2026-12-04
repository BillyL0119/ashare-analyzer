// Every address the site answers, in one place.
//   App.jsx maps its tabs to these paths; the phone shell (mobile/MobileApp.jsx) uses a subset of them.
//   tools/route_pages.mjs writes one marker per first path segment into dist/_routes/ at build time, and nginx answers
//   a real 404 (with the "page not found" screen) for any address whose first segment has no marker.
// So a new top-level page only needs a line here: the next build tells the web server about it.
export const TAB_PATHS = {
  analysis:     '/',
  screener:     '/screener',
  heatmap:      '/heatmap',
  news:         '/news',
  macro:        '/macro',
  factors:      '/factors',
  paper:        '/paper',
  time_machine: '/time-machine',
  kline_training: '/kline-training',
  cases:        '/cases',
  diagrams:     '/diagrams',
  governor:     '/governor',
  class:        '/class',
  study:        '/study',
  universities: '/universities',
  bank_views:   '/bank_views',
  career:       '/career',
  ai_teacher:   '/ai-teacher',
  admin:        '/admin',
  quant:        '/admin/quant',
  journal:      '/admin/journal',
  messages:     '/admin/messages',
  errors:       '/admin/errors',
  about:        '/about',
  terms:        '/terms',
  methodology:  '/methodology',
  contact:      '/contact',
  alerts:       '/alerts',
}

// Addresses that are not a tab: a stock's page (/stock/<market>/<code>) and the standalone privacy page
const OTHER_ROOTS = ['stock', 'privacy']

// The first path segment of every address above: 'stock', 'cases', 'admin', ...
export const ROUTE_ROOTS = [...new Set([...Object.values(TAB_PATHS).map((p) => p.split('/')[1]), ...OTHER_ROOTS])].filter(Boolean).sort()
