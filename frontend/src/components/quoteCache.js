// Today's quote kept in the browser, so that every visit after the first draws the quote band at once instead of
// after a round trip to the server (and the memorial photograph with it: Billy, 2026-12-16, "刷新网站，巴菲特的图片
// 有很严重的刷新延迟"). It is kept for one Beijing day, because the quote changes at midnight there
// (backend routers/quotes.py), and a memorial is never drawn after its last day. The band still asks the server on
// every visit and takes its answer. No imports, so it can be tested without a browser (quoteCache.test.js).

const KEY = 'bfs_quote_today'

// The Beijing date of a moment, as YYYY-MM-DD
export function beijingDay(now = new Date()) {
  const parts = new Intl.DateTimeFormat('en-US', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit' })
    .formatToParts(now)
  const get = (type) => parts.find((p) => p.type === type)?.value
  return `${get('year')}-${get('month')}-${get('day')}`
}

function browserStore() {
  try { return typeof localStorage === 'undefined' ? null : localStorage } catch { return null }
}

// The quote kept today, or null (none, another day's, unreadable, or a memorial past its last day)
export function readQuote(now = new Date(), store = browserStore()) {
  if (!store) return null
  try {
    const kept = JSON.parse(store.getItem(KEY) || 'null')
    const day = beijingDay(now)
    const q = kept && kept.day === day ? kept.quote : null
    if (!q || typeof q !== 'object' || !(q.quote_en || q.quote_cn)) return null
    if (q.memorial && !(typeof q.memorial.until === 'string' && q.memorial.until >= day)) return null
    return q
  } catch {
    return null
  }
}

// Keeps the server's answer to a request made on Beijing day `day`; nothing when midnight passed in between
// (the answer may then be the day before's quote)
export function saveQuote(quote, day, now = new Date(), store = browserStore()) {
  if (!store || !quote || beijingDay(now) !== day) return
  try {
    store.setItem(KEY, JSON.stringify({ day, quote }))
  } catch {
    // storage full or blocked: the band then waits for the server, as before
  }
}
