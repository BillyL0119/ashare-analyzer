// Scores of the K-line training page. No React and no browser objects, so it runs under `node --test`
// (trainStats.test.js) as well as in the page.
//
// An answered round is kept as { t, s, d, h, g, u, r }:
//   t  when it was answered (ms)          s  ticker             d  last day shown (ISO)
//   h  sessions ahead that were judged    g  the answer: 'u' higher, 'd' lower
//   u  1 if the close did end higher, else 0                    r  what the close did, in %

export const KEEP = 500          // answers kept in the browser
export const MIN_FOR_LUCK = 10   // answers before anything is said about luck

const isNum = (v) => typeof v === 'number' && Number.isFinite(v)

/** The stored value with everything that is not a well-formed round dropped (the storage is the reader's to edit). */
export function cleanRounds(value) {
  if (!Array.isArray(value)) return []
  return value.filter((r) => r && typeof r === 'object'
    && isNum(r.t) && typeof r.s === 'string' && /^[A-Z][A-Z0-9.-]{0,9}$/.test(r.s)
    && typeof r.d === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(r.d)
    && [5, 20, 60].includes(r.h) && (r.g === 'u' || r.g === 'd') && (r.u === 0 || r.u === 1) && isNum(r.r),
  ).slice(-KEEP)
}

function logFactorials(n) {
  const f = new Float64Array(n + 1)
  for (let i = 1; i <= n; i++) f[i] = f[i - 1] + Math.log(i)
  return f
}
const logChoose = (f, n, k) => f[n] - f[k] - f[n - k]

/**
 * How easily luck gives a score at least this good.
 *
 * Out of `n` stretches, `ups` ended higher. The reader said "higher" `guessUps` times and was right about
 * `bothUp` of those. If the answers had nothing to do with the outcomes, the "higher" answers would be a random
 * handful of the n stretches, and the number of them that ended higher would follow the hypergeometric
 * distribution. The result is the chance of `bothUp` or more (Fisher's exact test, one side).
 *
 * Counting right answers gives the same order: with the totals fixed, right = 2 x bothUp + n - guessUps - ups.
 * Because the totals are fixed, a reader who leans towards "higher" gets no credit for stocks mostly rising.
 *
 * null when nothing can be said: every answer the same, or every stretch ending the same way.
 */
export function matchLuck(n, ups, guessUps, bothUp) {
  if (!(n > 0) || guessUps <= 0 || guessUps >= n || ups <= 0 || ups >= n) return null
  const f = logFactorials(n)
  const lowest = Math.max(0, guessUps + ups - n)
  const highest = Math.min(guessUps, ups)
  const all = logChoose(f, n, guessUps)
  let p = 0
  for (let x = Math.max(bothUp, lowest); x <= highest; x++) {
    p += Math.exp(logChoose(f, ups, x) + logChoose(f, n - ups, guessUps - x) - all)
  }
  return Math.min(1, p)
}

/**
 * Everything the score card shows.
 *   n          answers                      right       how many were right
 *   ups        stretches that ended higher (what "always higher" would have scored)
 *   guessUps / bothUp      said higher / of those, did end higher
 *   guessDowns / bothDown  said lower  / of those, did end lower
 *   luck       matchLuck of the above once there are MIN_FOR_LUCK answers, else undefined
 */
export function summarize(rounds) {
  let n = 0, right = 0, ups = 0, guessUps = 0, bothUp = 0
  for (const r of rounds) {
    const up = r.u === 1
    const saidUp = r.g === 'u'
    n += 1
    if (up) ups += 1
    if (saidUp) guessUps += 1
    if (up && saidUp) bothUp += 1
    if (up === saidUp) right += 1
  }
  const out = { n, right, ups, guessUps, bothUp, guessDowns: n - guessUps, bothDown: right - bothUp }
  if (n >= MIN_FOR_LUCK) out.luck = matchLuck(n, ups, guessUps, bothUp)
  return out
}

/** Share as a whole percentage, or null for 0 of 0. */
export const share = (k, n) => (n > 0 ? Math.round((k / n) * 100) : null)

/** A probability for a sentence: "under 1%", "about 12%", "over 99%". Returns { kind: 'under' | 'about' | 'over', pct }. */
export function roundLuck(p) {
  if (p < 0.01) return { kind: 'under', pct: 1 }
  if (p > 0.99) return { kind: 'over', pct: 99 }
  return { kind: 'about', pct: Math.round(p * 100) }
}

/** Simple moving averages of the closes for the chart: `lead` closes come before the first candle. */
export function leadAverages(lead, closes, periods) {
  const all = [...lead, ...closes]
  const skip = lead.length
  const out = {}
  for (const n of periods) {
    const line = new Array(closes.length).fill(null)
    let sum = 0
    for (let i = 0; i < all.length; i++) {
      sum += all[i]
      if (i >= n) sum -= all[i - n]
      if (i >= n - 1 && i >= skip) line[i - skip] = sum / n
    }
    out[n] = line
  }
  return out
}

/** Round axis ends for a set of values: [min, max] widened to a tidy step so the scale holds still while candles are added. */
export function axisRange(values, ticks = 5) {
  let lo = Infinity, hi = -Infinity
  for (const v of values) {
    if (!isNum(v)) continue
    if (v < lo) lo = v
    if (v > hi) hi = v
  }
  if (lo === Infinity) return [0, 1]
  if (hi === lo) { hi += 1; lo -= 1 }
  const raw = (hi - lo) / ticks
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw
  const fix = (v) => Number(v.toFixed(6))
  return [fix(Math.floor(lo / step) * step), fix(Math.ceil(hi / step) * step)]
}
