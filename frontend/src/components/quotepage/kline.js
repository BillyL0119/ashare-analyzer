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
 */
export function visibleWindow(len, zoom, span) {
  if (len <= 0) return [0, 0]
  const clamp = (i) => Math.max(0, Math.min(len - 1, i))
  if (!zoom) return [clamp(len - span), len - 1]
  let { from, to } = zoom
  if (zoom.len !== len && zoom.to >= zoom.len - 1) {
    from += len - zoom.len
    to += len - zoom.len
  }
  return [clamp(from), clamp(Math.max(to, from))]
}
