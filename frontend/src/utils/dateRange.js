// The chart's From / To date boxes (ComparePanel). A typed range is applied only when both dates are whole and
// From is not after To. Before, any pair was applied: From after To, or a year half typed (Chrome reports 0002, 0020,
// 0202 on the way to 2026), sent the chart off to load a stock's whole history since 1990.

/** A whole day as a date box reports it: YYYY-MM-DD with a four-digit year from 1900 on */
const WHOLE_DAY = /^(19|20)\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])$/

/** 'ok' (apply it), 'reversed' (From is after To: say so) or 'partial' (still being typed, or cleared: wait) */
export function checkRange(from, to) {
  if (!WHOLE_DAY.test(from || '') || !WHOLE_DAY.test(to || '')) return 'partial'
  return from <= to ? 'ok' : 'reversed'
}

/** '20261213' (the store's form) -> '2026-12-13' (the date box's form) */
export const boxDay = (d) => `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}`

/** '2026-12-13' -> '20261213' */
export const storeDay = (d) => d.replace(/-/g, '')
