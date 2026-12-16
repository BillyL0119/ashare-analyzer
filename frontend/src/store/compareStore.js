import { create } from 'zustand'

const today = new Date().toISOString().slice(0, 10).replace(/-/g, '')
const oneYearAgo = new Date(Date.now() - 365 * 24 * 60 * 60 * 1000)
  .toISOString()
  .slice(0, 10)
  .replace(/-/g, '')

// Tabs that only US stocks have (Nasdaq data). Other markets open on the chart.
export const US_VIEWS = new Set(['summary', 'statistics', 'history', 'holders', 'analysts'])
// Every view a URL may name (/stock/us/AAPL?view=statistics)
export const VIEW_KEYS = new Set([
  'summary', 'statistics', 'fundamentals', 'history', 'holders', 'analysts',
  'sideBySide', 'overlay', 'pairs', 'analysis', 'monteCarlo', 'backtest', 'moves', 'score', 'radar', 'similar',
  'factor', 'financial', 'news', 'global_news', 'earnings', 'calendar', 'sectors', 'comments',
])
/** The tab a stock opens on: the Yahoo-style summary for US stocks, the chart elsewhere */
export const defaultView = (market) => (market === 'us' ? 'summary' : 'sideBySide')

// The tabs each market offers (ComparePanel draws them in this grouping). Hong Kong and Japan have price history
// only; factor, financial and the events calendar read A-share sources; the quote tabs are US only.
export function viewsFor(market) {
  const hkjp = market === 'hk' || market === 'jp'
  const v = ['sideBySide', 'overlay', 'pairs', 'monteCarlo', 'backtest', 'global_news', 'earnings', 'sectors', 'comments']
  if (market === 'us') v.push(...US_VIEWS, 'fundamentals')
  if (!hkjp) v.push('analysis', 'moves', 'score', 'radar', 'similar', 'news')
  if (market === 'cn') v.push('factor', 'financial', 'calendar')
  return new Set(v)
}

const useCompareStore = create((set, get) => ({
  selectedSymbols: [],
  viewMode: defaultView('us'), // see VIEW_KEYS
  period: 'daily',
  startDate: oneYearAgo,
  endDate: today,
  adjust: 'qfq',
  market: 'us', // 'cn' | 'us'

  addSymbol: (stock) => {
    const { selectedSymbols } = get()
    if (selectedSymbols.length >= 4) return
    if (selectedSymbols.find((s) => s.code === stock.code)) return
    set({ selectedSymbols: [...selectedSymbols, stock] })
  },

  removeSymbol: (code) =>
    set((state) => ({
      selectedSymbols: state.selectedSymbols.filter((s) => s.code !== code),
    })),

  setViewMode: (viewMode) => set({ viewMode }),
  setPeriod: (period) => set({ period }),
  setDateRange: (startDate, endDate) => set({ startDate, endDate }),
  setAdjust: (adjust) => set({ adjust }),
  setMarket: (market) => set({ market, selectedSymbols: [], viewMode: defaultView(market) }),

  // Switch market AND add a stock atomically (used by cross-market search)
  switchMarketAndAddSymbol: (newMarket, stock) =>
    set({ market: newMarket, selectedSymbols: [stock], viewMode: defaultView(newMarket) }),

  // A stock opened from its address arrives with only its code as its name; its quote then names it (App.jsx).
  // A name already there (from search or a list) is kept.
  nameSymbol: (code, name) =>
    set((state) => {
      const i = state.selectedSymbols.findIndex((s) => s.code === code && (!s.name || s.name === s.code))
      if (i < 0) return state                        // nothing to name: no new list, so nothing re-renders
      const selectedSymbols = [...state.selectedSymbols]
      selectedSymbols[i] = { ...selectedSymbols[i], name }
      return { selectedSymbols }
    }),
}))

export default useCompareStore
