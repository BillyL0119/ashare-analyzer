// Maths of the K-line view of the summary chart. No React and no chart library, so it runs under
// `node --test` (kline.test.js) as well as in the page.
//
// A row is what /api/us/quote/{symbol}/kline sends, oldest first:
//   [date, open, high, low, close, volume]                 daily
//   [date, open, high, low, close, volume, last session]   weekly and monthly

// Which averages are drawn, and why these five. 5, 10 and 20 bars are the short lines every Chinese trading
// app shows (a week, two weeks, a month of sessions). 50 and 200 are the two that US sites, charts and news
// refer to ("the 50-day", "the 200-day", golden and death crosses), and the Statistics tab already quotes them.
export const MA_PERIODS = [5, 10, 20, 50, 200]

const isNum = (v) => typeof v === 'number' && Number.isFinite(v)

/** Simple moving average of the last n closes for every bar; null until n bars exist. */
export function sma(closes, n) {
  const out = new Array(closes.length).fill(null)
  let sum = 0
  for (let i = 0; i < closes.length; i++) {
    sum += closes[i]
    if (i >= n) sum -= closes[i - n]
    if (i >= n - 1) out[i] = sum / n
  }
  return out
}

/**
 * A line's values with each lone value (no value on either side) turned into a point that carries its own dot.
 * A line drawn without dots shows nothing for a single value (MA5 on the fifth weekly candle of a new listing),
 * while the figure above the chart already gives it; the dot makes the chart agree. Use with a series that has
 * `showSymbol: true, showAllSymbol: true, symbol: 'none'`, so only these points get a dot.
 */
export function dotLonePoints(values, size = 5) {
  return values.map((v, i) => (v !== null && v !== undefined && values[i - 1] == null && values[i + 1] == null
    ? { value: v, symbol: 'circle', symbolSize: size }
    : v))
}

/** The week (its Monday) or the month an ISO day belongs to: the same rule as the server's bars. */
export function periodKey(iso, interval) {
  if (interval !== '1wk') return `${iso.slice(0, 7)}-01`
  const d = new Date(`${iso}T12:00:00Z`)
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7))
  return d.toISOString().slice(0, 10)
}

/**
 * The rows with the session in progress added, from the live quote the page already shows.
 *
 * The server's rows are completed sessions only (today's arrives hours after the close). The live quote carries
 * `session_bar` (open, high, low and volume of the day, one snapshot) and `price`; the candle closes on that
 * price, so it always ends where the header says the stock is. Nothing is added unless the snapshot and the
 * quote name the same day, that day is after the last row, and open, high, low and price are all there: a
 * candle is not drawn from a guess. On weekly and monthly charts the day is folded into the bar of its week or
 * month, or starts a new one.
 *
 * Returns { rows, live }: `live` is true when the last row holds the session in progress.
 */
export function withLiveBar(rows, quote, interval = '1d') {
  if (!rows?.length) return { rows: rows || [], live: false }
  const bar = quote?.session_bar
  const price = quote?.price
  const last = rows[rows.length - 1]
  const usable = bar && isNum(price) && price > 0 && bar.date && bar.date === quote.trade_date
    && [bar.open, bar.high, bar.low].every((v) => isNum(v) && v > 0)
    && bar.date > (last[6] || last[0])
  if (!usable) return { rows, live: false }

  const high = Math.max(bar.high, price)       // the price is seconds newer than the snapshot
  const low = Math.min(bar.low, price)
  const vol = isNum(bar.volume) ? bar.volume : null
  if (interval === '1d') return { rows: [...rows, [bar.date, bar.open, high, low, price, vol]], live: true }
  if (periodKey(bar.date, interval) === periodKey(last[0], interval)) {
    const sum = vol === null ? last[5] : (isNum(last[5]) ? last[5] : 0) + vol
    const merged = [last[0], last[1], Math.max(last[2], high), Math.min(last[3], low), price, sum, bar.date]
    return { rows: [...rows.slice(0, -1), merged], live: true }
  }
  return { rows: [...rows, [bar.date, bar.open, high, low, price, vol, bar.date]], live: true }
}

/**
 * Which bars the chart shows: [first index, last index].
 * `zoom` is what the reader last chose ({ from, to, len }) or null for the opening view of `span` bars.
 * When a bar has been added since (today's session began) and the reader was at the right edge, the window
 * moves with it; elsewhere it stays on the same bars.
 * `lowest` is the first slot of the axis: below 0 when a short history leaves room before its first bar
 * (klineLook.js firstSlot); the opening view then starts there, so the bars keep their ordinary width.
 */
export function visibleWindow(len, zoom, span, lowest = 0) {
  if (len <= 0) return [0, 0]
  const clamp = (i) => Math.max(Math.min(0, lowest), Math.min(len - 1, i))
  if (!zoom) return [clamp(len - span), len - 1]
  let { from, to } = zoom
  if (zoom.len !== len && zoom.to >= zoom.len - 1) {
    from += len - zoom.len
    to += len - zoom.len
  }
  return [clamp(from), clamp(Math.max(to, from))]
}

// ECharts' own rounding of an axis step: 1, 2, 3, 5 or 10 times a power of ten
function niceStep(raw) {
  const exp = Math.floor(Math.log10(raw))
  const f = raw / 10 ** exp
  return (f < 1.5 ? 1 : f < 2.5 ? 2 : f < 4 ? 3 : f < 7 ? 5 : 10) * 10 ** exp
}

/**
 * The price scale for the candles from index `from` to `to` (an index outside the history is skipped): their
 * lowest to their highest price, rounded out to the steps an axis of `splits` intervals labels, as ECharts rounds
 * them. The moving averages and Bollinger bands are left out on purpose and may run past the pane: after a long
 * fall or a reverse split a 200-bar average can stand far above every candle in view (CDT: candles up to 3,449.5,
 * average 10,282.87), and fitting it pressed the candles into a flat line at the bottom.
 * `candles` holds ECharts candlestick values, [open, close, low, high]. Returns { min, max, interval } (interval:
 * the step between labels, which ECharts would otherwise work out again from the rounded range), or null.
 */
export function candleScale(candles, from, to, splits = 5) {
  let lo = Infinity
  let hi = -Infinity
  const last = Math.min((candles?.length || 0) - 1, Math.floor(to))
  for (let i = Math.max(0, Math.ceil(from)); i <= last; i++) {
    for (const v of candles[i] || []) {
      if (isNum(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v) }
    }
  }
  if (lo > hi) return null
  if (lo === hi) {
    const pad = Math.abs(lo) * 0.01 || 1
    lo -= pad
    hi += pad
  }
  const clean = (v) => Number(v.toPrecision(12))      // 0.33 / 0.005 is 66.00000000000001, not 66
  const step = niceStep(clean((hi - lo) / splits))
  const round = (v) => Number(v.toFixed(Math.min(20, Math.max(0, -Math.floor(Math.log10(step))))))
  return { min: round(Math.floor(clean(lo / step)) * step), max: round(Math.ceil(clean(hi / step)) * step), interval: round(step) }
}

// ── Indicators ───────────────────────────────────────────────────────────────
// The textbook definitions, the same ones the back-test trades on (backend/services/backtest_engine.py), so a
// buy or sell mark on the chart sits where the lines drawn here say it should.

/** Exponential average, started on the first value (the back-test's rule): no nulls. */
export function ema(values, n) {
  const k = 2 / (n + 1)
  const out = new Array(values.length)
  for (let i = 0; i < values.length; i++) out[i] = i === 0 ? values[0] : values[i] * k + out[i - 1] * (1 - k)
  return out
}

/**
 * MACD (12, 26, 9): `dif` is the 12-bar exponential average of the close minus the 26-bar one, `dea` the 9-bar
 * exponential average of dif (the signal line), `hist` their difference. (Chinese software draws the bars at
 * twice that height; the shape is the same.) Values are null until the slow average has its 26 bars, and the
 * signal line until it has 9 more.
 */
export function macd(closes, fast = 12, slow = 26, signal = 9) {
  const n = closes.length
  const ef = ema(closes, fast)
  const es = ema(closes, slow)
  const raw = closes.map((_, i) => ef[i] - es[i])
  const sig = ema(raw, signal)
  const dif = new Array(n).fill(null)
  const dea = new Array(n).fill(null)
  const hist = new Array(n).fill(null)
  for (let i = slow - 1; i < n; i++) {
    dif[i] = raw[i]
    if (i >= slow + signal - 2) { dea[i] = sig[i]; hist[i] = raw[i] - sig[i] }
  }
  return { dif, dea, hist }
}

/** RSI as Wilder defined it: average gain against average loss over n bars, each smoothed by (n - 1) / n. 0 to 100. */
export function rsi(closes, n = 14) {
  const out = new Array(closes.length).fill(null)
  if (closes.length <= n) return out
  let gain = 0
  let loss = 0
  for (let i = 1; i <= n; i++) {
    const d = closes[i] - closes[i - 1]
    gain += Math.max(d, 0); loss += Math.max(-d, 0)
  }
  gain /= n; loss /= n
  const value = () => (loss === 0 ? (gain === 0 ? 50 : 100) : 100 - 100 / (1 + gain / loss))
  out[n] = value()
  for (let i = n + 1; i < closes.length; i++) {
    const d = closes[i] - closes[i - 1]
    gain = (gain * (n - 1) + Math.max(d, 0)) / n
    loss = (loss * (n - 1) + Math.max(-d, 0)) / n
    out[i] = value()
  }
  return out
}

/** Bollinger bands (20, 2): the n-bar average and k standard deviations of those n closes on either side. */
export function boll(closes, n = 20, k = 2) {
  const len = closes.length
  const mid = sma(closes, n)
  const up = new Array(len).fill(null)
  const lo = new Array(len).fill(null)
  let sum = 0
  let squares = 0
  for (let i = 0; i < len; i++) {
    sum += closes[i]; squares += closes[i] * closes[i]
    if (i >= n) { sum -= closes[i - n]; squares -= closes[i - n] * closes[i - n] }
    if (i >= n - 1) {
      const mean = sum / n
      const sd = Math.sqrt(Math.max(0, squares / n - mean * mean))
      up[i] = mean + k * sd; lo[i] = mean - k * sd
    }
  }
  return { up, mid, lo }
}
