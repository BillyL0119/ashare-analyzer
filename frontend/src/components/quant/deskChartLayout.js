// Where the panes of the desk's chart sit, and how the lines of an indicator are told apart. No imports, so it
// can be tested without a browser (deskChartLayout.test.js).

// px, from the top down: candles, volume when the series has it, one pane per pane indicator, then the dates
// and the zoom slider. `gap` holds the name of the pane below it.
export const SIZE = { right: 64, top: 8, price: 340, volume: 60, pane: 96, gap: 18, foot: 48 }
// Candles the chart opens with: about eight months of days, three years of weeks, ten years of months
export const OPENING = { '1d': 160, '1wk': 156, '1mo': 120 }
export const MIN_SPAN = 20

export function layout(hasVolume, paneCount) {
  let y = SIZE.top
  const price = { top: y, height: SIZE.price }
  y += SIZE.price
  let volume = null
  if (hasVolume) {
    y += SIZE.gap
    volume = { top: y, height: SIZE.volume }
    y += SIZE.volume
  }
  const panes = []
  for (let i = 0; i < paneCount; i += 1) {
    y += SIZE.gap
    panes.push({ top: y, height: SIZE.pane })
    y += SIZE.pane
  }
  return { price, volume, panes, height: y + SIZE.foot }
}

// The stretch of bars to show: the one the reader had (moved along when bars were added at the right edge),
// else the latest `span` bars. `lowest` is the axis's first slot, below 0 when a short history leaves room before
// its first bar (quotepage/klineLook.js firstSlot): the opening view then starts there.
export function windowFor(len, zoom, span, lowest = 0) {
  if (len <= 0) return [0, 0]
  const clamp = (i) => Math.max(Math.min(0, lowest), Math.min(len - 1, i))
  if (!zoom) return [clamp(len - span), len - 1]
  let { from, to } = zoom
  if (zoom.len !== len && zoom.to >= zoom.len - 1) {
    from += len - zoom.len
    to += len - zoom.len
  }
  return [clamp(from), clamp(Math.max(to, from))]
}

// All the lines of one overlay share its colour; they differ by stroke. Bands: a solid middle between two dashed
// edges. Anything else: solid, dashed, dotted, dash-dot, then a thin faint line.
const BY_ORDER = [
  { width: 1.5 },
  { width: 1.5, type: [6, 3] },
  { width: 1.25, type: [2, 3] },
  { width: 1.25, type: [8, 3, 2, 3] },
  { width: 1, opacity: 0.6 },
]
export function overlayStroke(spec, i) {
  if (spec.lines.length === 1) return { width: 1.5 }
  const key = spec.lines[i].key
  if (key === 'up' || key === 'lo') return { width: 1, type: [5, 4] }
  if (key === 'mid') return { width: 1.25 }
  return BY_ORDER[i] || { width: 1 }
}

// The values a pane's axis must hold besides its own lines: the guide levels, and zero when bars stand on it
export function paneLevels(spec) {
  const levels = [...(spec.guides || [])]
  if (spec.lines.some((l) => l.style === 'bars') && !levels.includes(0)) levels.push(0)
  return levels
}

// Axis ends for a pane: the fixed range when the indicator has one, else its own values and levels with a
// little room, so a line never runs along the edge of its pane.
export function paneExtent(spec, min, max) {
  if (spec.range) return [spec.range[0], spec.range[1]]
  const levels = paneLevels(spec)
  const lo = Math.min(min, ...levels)
  const hi = Math.max(max, ...levels)
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [0, 1]
  const pad = hi > lo ? (hi - lo) * 0.08 : Math.abs(hi) * 0.08 || 1
  return [lo - pad, hi + pad]
}

// Decimals a price of this instrument is written with: as many as its recent prices use (silver moves in steps
// of 0.005, copper in 0.0005, a small coin in 0.00001), at least two and at most six.
export function priceDecimals(rows, look = 60) {
  let d = 2
  for (const r of rows.slice(-look)) {
    for (let k = 1; k <= 4; k += 1) {
      const v = r[k]
      if (typeof v !== 'number' || !Number.isFinite(v)) continue
      while (d < 6 && Math.abs(v - Number(v.toFixed(d))) > 1e-9 * Math.max(1, Math.abs(v))) d += 1
    }
  }
  return d
}

// Decimals of a label on the price axis, by the size of the price: 90,000 / 778.50 / 3.250 / 0.1250 / 0.01250
export function axisDigits(v) {
  const a = Math.abs(v)
  return a >= 1000 ? 0 : a >= 5 || a === 0 ? 2 : a >= 1 ? 3 : a >= 0.1 ? 4 : a >= 0.01 ? 5 : 6
}

// Decimals of the price beside the crosshair, which has the width of the axis: 89,123 / 2,650.3 / 778.78
export function pointerDigits(v) {
  const a = Math.abs(v)
  return a >= 10000 ? 0 : a >= 1000 ? 1 : Math.max(2, axisDigits(v))
}

// A figure of any size in a few characters: 1.23B, 45.6M, 12,345, 87.31, 0.846, 0.0512
export function shortNumber(v, compact) {
  if (typeof v !== 'number' || !Number.isFinite(v)) return '—'
  if (v === 0) return '0'
  const a = Math.abs(v)
  if (a >= 1e5) return compact(v)
  const digits = a >= 1000 ? 0 : a >= 100 ? 1 : a >= 1 ? 2 : a >= 0.1 ? 3 : a >= 0.01 ? 4 : 6
  const s = a.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })
  return (v < 0 ? '−' : '') + s
}
