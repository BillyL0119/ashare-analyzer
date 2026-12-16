// Report dates are the market's own days: New York's for US companies (a reader in Asia is already on the next day
// during the US evening, when the after-the-close reports come), Beijing's for A-shares.
const MARKET_TZ = { us: 'America/New_York', cn: 'Asia/Shanghai' }

export function marketToday(market, now = new Date()) {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: MARKET_TZ[market] || MARKET_TZ.us, year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(now)
}

// whole days from `today` to `dateStr`, both 'YYYY-MM-DD'
export function daysFrom(today, dateStr) {
  return Math.round((Date.parse(`${dateStr}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`)) / 86400000)
}
