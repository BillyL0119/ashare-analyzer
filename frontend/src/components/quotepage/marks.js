// Back-test marks on the K-line view: which rules can be marked, where their answer comes from, and where the
// marks go. No React and no chart library (marks.test.js).
//
// The trades are the back-test's own (GET /api/stock/backtest/{symbol}: backend/services/backtest_engine.py), the
// same ones the back-test tab lists. That simulation reads its rule from the quoted closes this chart draws, with
// the same indicator maths as kline.js, so a mark sits one candle after the crossing it belongs to.

// 'ma:<fast>:<slow>' for a crossover of two averages this chart draws; the other three name their indicator.
export const RULES = ['ma:5:20', 'ma:10:50', 'ma:50:200', 'rsi', 'macd', 'boll']

/** 'ma:50:200' -> { strategy: 'ma', fast: 50, slow: 200 }; 'rsi' -> { strategy: 'rsi' }; anything else -> null */
export function parseRule(rule) {
  if (!RULES.includes(rule)) return null
  const [strategy, fast, slow] = rule.split(':')
  return strategy === 'ma' ? { strategy, fast: Number(fast), slow: Number(slow) } : { strategy }
}

/** Where the ten-year back-test of a rule is asked for; null without a ticker or a known rule. */
export function ruleUrl(code, rule) {
  const r = parseRule(rule)
  if (!code || !r) return null
  const windows = r.strategy === 'ma' ? `&fast=${r.fast}&slow=${r.slow}` : ''
  return `/api/stock/backtest/${encodeURIComponent(code)}?strategy=${r.strategy}&period=10y&market=us${windows}`
}

/**
 * The marks of a back-test answer on the chart's rows: { buys: [[date, low]], sells: [[date, high]] }.
 * A buy sits under its candle and a sell over it, on the day the trade was made. The position still held has a
 * buy and no sell. A trade on a day the chart has no candle for is left out rather than moved to a neighbour.
 */
export function tradeMarks(result, rows) {
  const at = new Map((rows || []).map((r) => [r[0], r]))
  const buys = []
  const sells = []
  const add = (list, date, column) => {
    const row = at.get(date)
    if (row && typeof row[column] === 'number') list.push([date, row[column]])
  }
  for (const t of result?.trades || []) {
    if (t.side && t.side !== 'long') continue                 // the chart marks the long side only
    add(buys, t.buy_date, 3)
    add(sells, t.sell_date, 2)
  }
  const open = result?.open_trade
  if (open && open.side === 'long') add(buys, open.buy_date, 3)
  return { buys, sells }
}
