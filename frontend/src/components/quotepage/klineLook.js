// How candle charts are drawn, shared by the K-line view of a stock page (KLineView.jsx) and the K-line
// training page (train/TrainChart.jsx), so the two charts read the same.

// The long averages are the ones a reader follows across the whole chart, so they are drawn a little heavier.
export const LINE_WIDTH = { 5: 1.25, 10: 1.25, 20: 1.25, 50: 1.5, 200: 1.75 }

// Decimals for a price on an axis or in a readout: none from 1,000 up, three under 5.
export const priceDigits = (v) => (Math.abs(v) >= 1000 ? 0 : Math.abs(v) >= 5 || v === 0 ? 2 : 3)

// ── A short history ─────────────────────────────────────────────────────────────────────────────────────────
// A chart with few candles (a new listing; a monthly chart of a few months) keeps the candle width of an ordinary
// chart instead of spreading its candles over the whole width (Billy, 2026-12-16: five weekly candles of a new
// listing stood 270px apart). The chart keeps room for `slots` candles, the newest sits next to the price scale,
// and the room before the first candle stays empty. ECharts takes a negative minimum on a category axis for that
// room (xAxis.min), so every candle keeps its index: series, readouts and marks are unchanged, and only an index
// read back from the chart (the pointer, the zoom window) can be below 0, in the empty room.
// The first slot of the axis: 0 when the candles fill the chart, negative when there is room before them.
export const firstSlot = (count, slots) => Math.min(0, Math.floor(count) - Math.floor(slots))
// The part of a category axis option that leaves that room (nothing when the candles fill the chart)
export const roomBefore = (count, slots) => {
  const min = firstSlot(count, slots)
  return min < 0 ? { min } : {}
}

// ── Dates under a candle chart ──────────────────────────────────────────────────────────────────────────────
// Each date is centred on its candle. Left to itself ECharts 6 makes room for a date near the left edge by
// narrowing the pane that carries the dates, which moves that pane's bars away from the candles above it; with
// that switched off (grid.outerBoundsMode 'none') the date is cut by the edge of the canvas instead. So the dates
// are chosen here: every `step`-th candle counted from the start of the history (they stay on the same candles
// while the chart is dragged), leaving out one that would not fit inside the canvas.

const STEPS = [1, 2, 3, 5, 10, 15, 20, 30, 40, 50, 60, 80, 100, 150, 200, 250, 300, 400, 500]

// Candles from one date to the next, for candles `band` px apart and dates `labelWidth` px wide
export function dateStep(band, labelWidth, gap = 20) {
  if (!(band > 0)) return STEPS[STEPS.length - 1]
  const need = (labelWidth + gap) / band
  return STEPS.find((n) => n >= need) || Math.ceil(need / 500) * 500
}

// Whether candle i gets its date: it is on the step, and the date, centred at x, lies inside the canvas
export const dateFits = (i, step, x, labelWidth, canvasWidth) => (
  i % step === 0 && x - labelWidth / 2 >= 1 && x + labelWidth / 2 <= canvasWidth - 1
)

// How wide a text is drawn (px). Without a browser: a rough figure.
let ruler = null
export function textWidth(text, font) {
  if (typeof document !== 'undefined' && !ruler) ruler = document.createElement('canvas').getContext('2d')
  if (!ruler) return String(text).length * 6.5
  ruler.font = font
  return ruler.measureText(String(text)).width
}

// The charts on the page that use the rule, by the id their component gave them (React's useId). The component
// puts its chart here when ECharts reports it ready and takes it out when it leaves the page.
const charts = new Map()
export const rememberChart = (id, chart) => { charts.set(id, chart) }
export const forgetChart = (id) => { charts.delete(id) }

// The axisLabel.interval of the date axis of chart `id`; `labelWidth` is the width of one date. While the chart
// is not known yet (its very first drawing) no dates are written. ECharts asks about the candles in view one
// after another, first to last, each time it draws; a candle that does not follow the one asked before is the
// start of a new drawing, and the step is worked out again there (the reader may have zoomed).
// The pixel at which the chart registered under `id` draws a value of one of its axes (finder: { yAxisIndex: 0 }),
// or null when there is no such chart yet or the value cannot be placed
export function pixelOf(id, finder, value) {
  try {
    const chart = charts.get(id)
    if (!chart || (chart.isDisposed && chart.isDisposed())) return null
    const px = chart.convertToPixel(finder, value)
    return Number.isFinite(px) ? px : null
  } catch {
    return null
  }
}

export function dateLabelRule(id, labelWidth) {
  let step = 1
  let last = null
  return (i) => {
    if (i < 0) return false             // the empty room before a short history has no dates
    try {
      const chart = charts.get(id)
      if (!chart || (chart.isDisposed && chart.isDisposed())) return false
      const x = (k) => chart.convertToPixel({ xAxisIndex: 0 }, k)
      if (last === null || i !== last + 1) step = dateStep(Math.abs(x(i + 1) - x(i)), labelWidth)
      last = i
      return i % step === 0 && dateFits(i, step, x(i), labelWidth, chart.getWidth())
    } catch {
      return false
    }
  }
}
