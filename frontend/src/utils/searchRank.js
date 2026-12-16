// The header search lists each market's matches, the browsed market first. A result whose ticker or code is exactly
// what was typed goes to the top whatever its market: "AAPL" is Apple before an A-share whose pinyin starts with A,
// "0700" is Tencent's 00700 before the A-shares 000700 and 600700. Hong Kong codes are five digits with leading zeros
// (so "700" and "0700" are 00700), A-share codes may be typed with their exchange ("sh600519"), and US tickers with a
// dash or a slash for the class ("BRK-B", "BRK/B").

const norm = (s) => String(s ?? '').trim().toUpperCase().replace(/[-/]/g, '.')

export function isExactCode(row, query) {
  const q = norm(query)
  const code = norm(row?.code)
  if (!q || !code) return false
  if (code === q) return true
  if (row._market === 'hk' && /^\d{1,5}$/.test(q)) return code === q.padStart(5, '0')
  if (row._market === 'cn' && /^(SH|SZ|BJ)\d{6}$/.test(q)) return code === q.slice(2)
  return false
}

/** The rows with exact code matches first; otherwise the order is kept. */
export function exactFirst(rows, query) {
  const exact = []
  const rest = []
  for (const r of rows) (isExactCode(r, query) ? exact : rest).push(r)
  return exact.length ? [...exact, ...rest] : rows
}
