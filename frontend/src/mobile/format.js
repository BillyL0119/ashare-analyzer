// Figures on the phone stock page, as plain functions (no React) so node --test can check them (format.test.js).

/**
 * Decimals for a stock's prices: four below 1 (a $0.0399 stock moves in ten-thousandths of a dollar), else two:
 * the desktop quote header's rule. A-shares keep two: they trade in steps of 0.01 yuan, so a third and fourth
 * decimal would always be 0. Pass the stock's price, so the open, high, low and close of one stock share a format.
 */
export function priceDigits(price, market) {
  return market !== 'cn' && Number.isFinite(price) && price !== 0 && Math.abs(price) < 1 ? 4 : 2
}

/**
 * A day's volume as the stock page shows it. Every quote and history API sends shares (the A-share feed's lots are
 * multiplied by 100 on the server); A-shares are read in lots (手) of 100 shares, so they are divided back here:
 * 3,688,700 shares of Moutai read 3.7万手 or 36.9K lots. `w` holds the reader's words for 万, 亿 and the unit.
 */
export function volumeText(shares, market, myriad, w) {
  if (!(shares > 0)) return '--'
  const v = market === 'cn' ? shares / 100 : shares
  const n = myriad
    ? (v >= 1e8 ? (v / 1e8).toFixed(2) + w.yi : v >= 1e4 ? (v / 1e4).toFixed(1) + w.wan : v.toFixed(0))
    : (v >= 1e9 ? (v / 1e9).toFixed(2) + 'B' : v >= 1e6 ? (v / 1e6).toFixed(2) + 'M' : v >= 1e3 ? (v / 1e3).toFixed(1) + 'K' : v.toFixed(0))
  return n + (w.unit || '')
}

/**
 * An axis label for an amount of money, scaled to its size: $0, $250M, $1.5B, $2.1T, -$47M. Axis ticks are round
 * numbers, so two decimals at most are kept and trailing zeros dropped ($1B, not $1.00B).
 */
export function axisMoney(v, cur = '$') {
  if (!Number.isFinite(v)) return ''
  if (v === 0) return `${cur}0`
  const a = Math.abs(v)
  const [n, unit] = a >= 1e12 ? [a / 1e12, 'T'] : a >= 1e9 ? [a / 1e9, 'B'] : a >= 1e6 ? [a / 1e6, 'M'] : a >= 1e3 ? [a / 1e3, 'K'] : [a, '']
  return `${v < 0 ? '-' : ''}${cur}${+n.toFixed(2)}${unit}`
}

/**
 * The trading day before a candle of the visible window, taken from the whole history: the first candle on the
 * screen has a day before it too, unless the stock's history starts there (then null).
 * `all` is the whole history, `shown` the number of candles on the screen (its last ones), `idx` the place on screen.
 */
export function prevCandle(all, shown, idx) {
  return all[all.length - shown + idx - 1] ?? null
}

// How many daily closes each indicator of the phone K-line needs before its first value (mobile/indicators.js):
// a moving average of n days n, Bollinger bands 20 (their middle line is the 20-day average), RSI 15 (14 changes),
// MACD 26 (its slow average). The test checks these numbers against the indicator code.
const NEEDS = {
  ma: [['MA5', 5], ['MA10', 10], ['MA20', 20]],
  boll: [['BOLL', 20]],
  rsi: [['RSI', 15]],
  macd: [['MACD', 26]],
}

/** The lines of `indicator` that `count` daily closes cannot draw at all, as [name, closes needed]. */
export function missingLines(indicator, count) {
  return (NEEDS[indicator] || []).filter(([, need]) => count < need)
}
