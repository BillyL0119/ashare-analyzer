import { fmtShortDate } from './format'
import { localClock } from './localNumbers'
import { fill } from './summaryStrings'

// Pre-market, regular and after-hours prices all move (04:00-20:00 ET, weekdays): poll fast then, slowly otherwise.
export function extendedSessionNow() {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York', weekday: 'short', hour: 'numeric', minute: 'numeric', hour12: false,
  }).formatToParts(new Date()).map((x) => [x.type, x.value]))
  const mins = (Number(p.hour) % 24) * 60 + Number(p.minute)
  return !['Sat', 'Sun'].includes(p.weekday) && mins >= 4 * 60 && mins < 20 * 60
}

/** "As of 11:52 AM ET. Market open." / "At close Dec 8, 4:00 PM ET." for one live quote (S = summaryStrings).
 * clock: write the time the reader's way (localClock); without it the time stays as Nasdaq writes it. */
export function statusLine(d, lang, S, clock = false) {
  const time = clock ? localClock(d.trade_time, lang) : d.trade_time
  if (d.market_status === 'open' && time) return fill(S.statusOpen, { time })
  if (d.trade_date && time) return fill(S.statusClosed, { date: fmtShortDate(d.trade_date, lang), time })
  if (d.trade_date) return fill(S.statusDateOnly, { date: fmtShortDate(d.trade_date, lang) })
  return d.as_of_text || ''
}

/** Pre-market / After hours / Overnight: the name of the line under the price. A session this build does not
 * know reads as after hours, which is what it was called before it had a name. */
export const extendedLabel = (session, S) => (session === 'pre' ? S.extPre : session === 'overnight' ? S.extNight : S.extPost)

/** "9:26 PM" out of "Dec 8, 2026 9:26 PM ET" (null for a stamp with the date alone); with lang, written the
 * reader's way (21:26 in French). */
export const extendedTime = (ext, lang) => {
  const time = ext?.as_of_text?.match(/\d{1,2}:\d{2} [AP]M/)?.[0] || null
  return time && lang ? localClock(time, lang) : time
}
