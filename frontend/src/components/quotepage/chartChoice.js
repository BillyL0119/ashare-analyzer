import { create } from 'zustand'

// What the reader picked on the summary chart, kept in memory for the visit: the next ticker opens the same way.
// Nothing is saved, so a reload or a new visit starts on the line again (the line is the default on purpose).
const useChartChoice = create((set) => ({
  mode: 'line',        // 'line' | 'k'
  interval: '1d',      // length of one candle on the K-line: '1d' | '1wk' | '1mo'
  hiddenMa: [],        // moving averages the reader switched off, e.g. [200]
  boll: false,         // Bollinger bands drawn over the candles
  pane: null,          // the extra pane under the volume: null | 'macd' | 'rsi' (one at a time)
  setMode: (mode) => set({ mode }),
  // A link that asks for the K-line ("/stock/us/AAPL?chart=k", from a moving-average alert): daily candles, where
  // the 50-day and 200-day averages are drawn. App.jsx calls it when such an address is opened.
  openK: () => set({ mode: 'k', interval: '1d' }),
  setInterval: (interval) => set({ interval }),
  toggleMa: (n) => set((s) => ({ hiddenMa: s.hiddenMa.includes(n) ? s.hiddenMa.filter((x) => x !== n) : [...s.hiddenMa, n] })),
  toggleBoll: () => set((s) => ({ boll: !s.boll })),
  togglePane: (pane) => set((s) => ({ pane: s.pane === pane ? null : pane })),
}))

export default useChartChoice
