import useCompareStore from '../store/compareStore'

// Chart colours without the chart library: components that only need the palette (header search,
// watchlist, site stats) import from here, so loading them does not pull in ECharts.

// A-shares are red-up / green-down; US, Hong Kong and Japan use green-up / red-down.
// On the light theme both are a shade darker so the numbers stay readable on white (AA contrast).
const isLight = () => typeof document !== 'undefined' && document.documentElement.getAttribute('data-theme') === 'light'
const red = () => (isLight() ? '#dc2626' : '#e5484d')
const green = () => (isLight() ? '#15803d' : '#3fb67a')
export const riseColor = (market) => (market !== 'cn' ? green() : red())
export const fallColor = (market) => (market !== 'cn' ? red() : green())

// Moving-average lines on K-line charts: one hue per period, the same hue family in both themes.
// Picked with the dataviz palette validator against the card colour of each theme: every pair is at least 15
// apart for full colour vision and at least 7 for red-green colour blindness (OKLab distance x 100), each line
// has 3:1 contrast on the card, and none of them is the green or red of the candles. The 50- and 200-bar
// lines, the pair people watch for crossings, are the two furthest apart (blue and gold).
export const maLineColors = () => (isLight()
  ? { 5: '#a864fd', 10: '#0994b9', 20: '#94045d', 50: '#0c3dc9', 200: '#be791f' }
  : { 5: '#a282f1', 10: '#1a9ac0', 20: '#ef53bd', 50: '#2674ff', 200: '#d28710' })

// The page's own typeface for the text drawn inside charts. With no family named, the chart library measures
// text on a canvas outside the page, which a Chinese page resolves to a different "sans-serif" than the one it
// then draws with: boxes around labels (the date under the crosshair) came out one character too narrow.
export const chartFont = () => (typeof document === 'undefined' ? 'sans-serif'
  : getComputedStyle(document.documentElement).getPropertyValue('--sans').trim() || 'sans-serif')

// ── Theme-reactive palette ────────────────────────────────────────────────────
export function getChartTheme() {
  const market = useCompareStore.getState().market
  const ma = maLineColors()
  const isLight =
    typeof document !== 'undefined' &&
    document.documentElement.getAttribute('data-theme') === 'light'
  return {
    bg:         isLight ? '#ffffff'              : '#0e1625',
    gridBg:     isLight ? '#f6f9fd'              : '#141e31',
    text:       isLight ? '#3a4f76'              : '#aebbd1',
    border:     isLight ? '#d9e2f0'              : '#223049',
    tooltipBg:  isLight ? 'rgba(255,255,255,0.97)' : 'rgba(10,17,29,0.96)',
    tooltipText:isLight ? '#0a1f44'              : '#e6eefb',
    up:      riseColor(market),
    down:    fallColor(market),
    // the older K-line view (StockCard) draws 5 / 10 / 20 / 60: same colours as the quote page, 60 takes the 50-bar blue
    ma5:     ma[5],
    ma10:    ma[10],
    ma20:    ma[20],
    ma60:    ma[50],
    dif:        isLight ? '#1f3a66'              : '#e8eef9',
    dea:     '#ff9800',
    macdUp:  riseColor(market),
    macdDown:fallColor(market),
    rsi6:    '#6c9cff',
    rsi12:   '#ff9800',
    rsi24:   '#a99ad6',
    volume:  '#6c9cff',
  }
}

// Live proxy — every THEME.xxx read returns the current theme value.
// Components still need to subscribe to useThemeStore to trigger re-renders.
export const THEME = new Proxy({}, {
  get(_, prop) { return getChartTheme()[prop] },
})
