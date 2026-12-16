// Signed figures, percentages and New York clock times written the reader's way. No imports, so `node --test`
// loads it (localNumbers.test.js); the pages import these through format.js and session.js.

export const LOCALE = { zh: 'zh-CN', en: 'en-US', ja: 'ja-JP', ko: 'ko-KR', fr: 'fr-FR' }
export const DASH = '—'
export const isNum = (v) => typeof v === 'number' && Number.isFinite(v)
export const loc = (lang) => LOCALE[lang] || 'en-US'

// Percentages and signed figures are written like the prices next to them: digit groups and the decimal mark of
// the reader's language (−9,360.76 beside 833,035.02; −1,30 % in French, not −1.30%). They take (v, lang, digits)
// like fmtPrice; the older (v, digits) still works and then writes the English form.
const signOf = (v) => (v > 0 ? '+' : v < 0 ? '−' : '')
const langDigits = (a, b) => (typeof a === 'string'
  ? [a, isNum(b) ? b : 2]
  : [typeof b === 'string' ? b : undefined, isNum(a) ? a : 2])
const formats = new Map()
function numberFormat(lang, digits, style) {
  const key = `${loc(lang)}|${digits}|${style}`
  if (!formats.has(key)) formats.set(key, new Intl.NumberFormat(loc(lang), { style, minimumFractionDigits: digits, maximumFractionDigits: digits }))
  return formats.get(key)
}

const percent = (v, lang, digits) => numberFormat(lang, digits, 'percent').format(v / 100)

/** 12.34% from a percent number (12.34, not 0.1234); 12,34 % in French */
export function fmtPct(v, a, b) {
  if (!isNum(v)) return DASH
  const [lang, digits] = langDigits(a, b)
  return percent(v, lang, digits)
}

/** +12.34% / −3.10% (true minus sign) */
export function fmtSignedPct(v, a, b) {
  if (!isNum(v)) return DASH
  const [lang, digits] = langDigits(a, b)
  return `${signOf(v)}${percent(Math.abs(v), lang, digits)}`
}

/** +1.23 / −9,360.76 */
export function fmtSigned(v, a, b) {
  if (!isNum(v)) return DASH
  const [lang, digits] = langDigits(a, b)
  return `${signOf(v)}${numberFormat(lang, digits, 'decimal').format(Math.abs(v))}`
}

/** Nasdaq's New York clock ("4:00 PM", also inside "4:00 PM ET") written the reader's way: 16:00 in Chinese,
 * Japanese and French, 오후 4:00 in Korean; English keeps Nasdaq's own text. It stays New York time. */
export function localClock(text, lang) {
  if (!text || !LOCALE[lang] || lang === 'en') return text
  return String(text).replace(/\b(\d{1,2}):(\d{2}) ?([AP])M\b/i, (whole, h, m, ap) => {
    const hour = (Number(h) % 12) + (ap.toUpperCase() === 'P' ? 12 : 0)
    const at = new Date(Date.UTC(2000, 0, 3, hour, Number(m)))
    return Number.isNaN(at.getTime()) ? whole : at.toLocaleTimeString(LOCALE[lang], { timeStyle: 'short', timeZone: 'UTC' })
  })
}
