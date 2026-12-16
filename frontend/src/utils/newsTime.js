// When a stock news item was published, in the reader's language and time zone: "3 小时前" / "3 hours ago" within the
// last day (Nasdaq itself only says "3 hours ago", so a clock time would claim minutes nobody knows), otherwise the
// date with the time ("12月15日 22:03", "Dec 15, 10:03 PM").
// The feeds send two shapes: RFC 822 with a zone ("Tue, 15 Dec 2026 14:03:00 +0000": Nasdaq, Yahoo) and Beijing
// wall-clock time without one ("2026-12-15 10:23:45": Eastmoney, CLS). Midnight UTC exactly is how the server
// marks an item whose feed gave only the day ("3 days ago", a date): that one is shown without a time of day
// rather than with a made-up one.

const LOCALE = { zh: 'zh-CN', en: 'en-US', ja: 'ja-JP', ko: 'ko-KR', fr: 'fr-FR' }

/** { at: Date, dayOnly } or null when the text is not a date the feeds use. */
export function parseNewsTime(raw) {
  const s = String(raw || '').trim()
  const bj = s.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?$/)
  if (bj) {
    const [, y, mo, d, h, mi, se] = bj.map(Number)
    return { at: new Date(Date.UTC(y, mo - 1, d, h - 8, mi, se || 0)), dayOnly: false }
  }
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return { at: new Date(`${s}T00:00:00Z`), dayOnly: true }
  const t = Date.parse(s)
  if (!s || Number.isNaN(t)) return null
  return { at: new Date(t), dayOnly: /\b00:00(:00)? (\+0000|GMT|UTC|Z)$/.test(s) }
}

/**
 * The item's time for the news list. `now` and `timeZone` are for tests; the page uses the reader's clock and zone.
 * Text the parser does not know is shown as it came (cut to 16 characters, as before).
 */
export function newsTime(raw, lang, { now = new Date(), timeZone } = {}) {
  const p = parseNewsTime(raw)
  if (!p || p.at.getUTCFullYear() < 2000) return raw ? String(raw).slice(0, 16) : ''
  const ago = (now.getTime() - p.at.getTime()) / 60000
  if (!p.dayOnly && ago >= -5 && ago < 24 * 60) {
    const rel = new Intl.RelativeTimeFormat(LOCALE[lang] || 'en-US', { numeric: 'auto' })
    return ago < 60 ? rel.format(-Math.max(1, Math.floor(ago)), 'minute') : rel.format(-Math.floor(ago / 60), 'hour')
  }
  const zone = p.dayOnly ? 'UTC' : timeZone
  const opts = { month: 'short', day: 'numeric', ...(zone ? { timeZone: zone } : {}) }
  const year = (d) => new Intl.DateTimeFormat('en-US', { year: 'numeric', ...(zone ? { timeZone: zone } : {}) }).format(d)
  if (year(p.at) !== year(now)) opts.year = 'numeric'
  if (!p.dayOnly) Object.assign(opts, { hour: '2-digit', minute: '2-digit' })
  return new Intl.DateTimeFormat(LOCALE[lang] || 'en-US', opts).format(p.at)
}
