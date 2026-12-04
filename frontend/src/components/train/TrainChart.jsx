import { useEffect, useMemo, useRef, useState } from 'react'
import ReactECharts from '../../lib/echarts'
import { THEME, riseColor, fallColor } from '../../utils/chartHelpers'   // also installs the page-scroll wheel guard
import { chartFont } from '../../utils/chartTheme'
import { fmtPrice } from '../quotepage/format'
import { LINE_WIDTH } from '../quotepage/klineLook'

// The chart of one training round: the candles shown, the same five averages and volume pane as the K-line view
// of a stock page, and to the right an empty stretch as wide as the sessions being judged. After the answer the
// candles that followed are drawn into that stretch one by one. The scale is fixed by the page before they
// arrive, so the picture holds still while they do.
//
// A row is [open, high, low, close, volume] with the last candle shown closing at 100.

// Layout from the bottom up (px): axis labels, volume pane, gap, candle pane
const VOLUME = { bottom: 26, height: 64 }
const PRICE_BOTTOM = VOLUME.bottom + VOLUME.height + 14
const LEFT = 4
const RIGHT = 56
const LABEL_SIZE = 11
export const VOLUME_LABEL_BOTTOM = VOLUME.bottom + VOLUME.height - 12

// How wide a label will be drawn, to decide what fits
let ruler = null
function textWidth(text) {
  if (typeof document !== 'undefined' && !ruler) ruler = document.createElement('canvas').getContext('2d')
  if (!ruler) return String(text).length * 7
  ruler.font = `${LABEL_SIZE}px ${chartFont()}`
  return ruler.measureText(String(text)).width
}

function buildOption({ rows, total, visible, lines, hidden, range, volMax, dates, nowLabel, areaLabel, lang, theme, width }) {
  const light = theme === 'light'
  const up = riseColor('us')
  const down = fallColor('us')
  const slots = Array.from({ length: total }, (_, i) => String(i))
  const pad = (data, empty) => [...data, ...new Array(Math.max(0, total - data.length)).fill(empty)]
  const axisLine = { lineStyle: { color: THEME.border } }
  const pointerLabel = {
    backgroundColor: light ? '#0a1f44' : '#dde3ee', color: light ? '#ffffff' : '#0e1625',
    fontSize: 11, padding: [3, 5], borderRadius: 3,
  }
  const now = visible - 1
  const ahead = total - visible                                 // sessions being judged
  const slot = Math.max(0, width - LEFT - RIGHT) / total        // px for one session; 0 until the box is measured
  const relative = (i) => (i === now ? nowLabel : i > now ? `+${i - now}` : `−${now - i}`)
  // A label every 20 sessions counted from "now", and one at the end of the stretch being judged. Dates are
  // longer than "+20": where twenty sessions are too narrow for a whole date the year is left out (it is in the
  // row above the chart and in the text below), and where the end sits too close to "now" the end keeps its label.
  const wholeDates = 20 * slot >= textWidth('2020-00-00') + 10
  const dateText = (i) => (wholeDates ? dates[i] : String(dates[i] || '').slice(5))
  const crowded = Boolean(dates) && ahead < 20 && ahead * slot < textWidth(dateText(total - 1)) + 8
  const isTick = (i) => i === total - 1 || ((i - now) % 20 === 0 && !(crowded && i === now))
  const tickText = (i) => (dates ? dateText(i) : relative(i))
  // The words inside the stretch being judged, only where they fit in it
  const areaFits = !dates && slot > 0 && ahead * slot >= textWidth(areaLabel) + 12
  return {
    animation: false,
    textStyle: { fontFamily: chartFont() },
    axisPointer: { link: [{ xAxisIndex: 'all' }], label: pointerLabel },
    tooltip: {
      trigger: 'axis', showContent: false,
      axisPointer: { type: 'cross', lineStyle: { color: THEME.text, opacity: 0.55, type: 'dashed' }, crossStyle: { color: THEME.text, opacity: 0.55 } },
    },
    grid: [
      { left: LEFT, right: RIGHT, top: 8, bottom: PRICE_BOTTOM },
      { left: LEFT, right: RIGHT, height: VOLUME.height, bottom: VOLUME.bottom },
    ],
    xAxis: [
      {
        type: 'category', gridIndex: 0, data: slots, boundaryGap: true,
        axisLine, axisTick: { show: false }, axisLabel: { show: false }, axisPointer: { label: { show: false } },
      },
      {
        type: 'category', gridIndex: 1, data: slots, boundaryGap: true,
        axisLine, axisTick: { show: false },
        axisLabel: {
          color: THEME.text, fontSize: LABEL_SIZE, hideOverlap: true,
          interval: (i) => isTick(i), formatter: (v) => tickText(Number(v)),
        },
        axisPointer: { label: { formatter: ({ value }) => (dates ? dates[Number(value)] || '' : relative(Number(value))) } },
      },
    ],
    yAxis: [
      {
        type: 'value', gridIndex: 0, position: 'right', min: range[0], max: range[1], splitNumber: 5,
        axisLine: { show: false }, axisTick: { show: false },
        splitLine: { lineStyle: { color: THEME.border, opacity: 0.6 } },
        axisLabel: { color: THEME.text, fontSize: 11, formatter: (v) => fmtPrice(v, lang, v % 1 === 0 ? 0 : 1) },
        axisPointer: { label: { formatter: ({ value }) => fmtPrice(value, lang, 2) } },
      },
      {
        type: 'value', gridIndex: 1, position: 'right', min: 0, max: volMax || 1, splitNumber: 1,
        axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false },
        axisPointer: { show: false },
      },
    ],
    series: [
      {
        id: 'k', type: 'candlestick', xAxisIndex: 0, yAxisIndex: 0,
        data: pad(rows.map((r) => [r[0], r[3], r[2], r[1]]), '-'),             // open, close, low, high
        itemStyle: { color: up, color0: down, borderColor: up, borderColor0: down },
        barMaxWidth: 18, emphasis: { disabled: true },
        // The stretch being judged, and the level it is judged against
        markArea: {
          silent: true,
          itemStyle: { color: light ? 'rgba(20, 58, 128, 0.06)' : 'rgba(138, 183, 255, 0.07)' },
          label: { show: areaFits, position: 'insideTop', distance: 8, color: THEME.text, fontSize: LABEL_SIZE, formatter: areaLabel },
          data: [[{ xAxis: visible }, { xAxis: total - 1 }]],
        },
        markLine: {
          silent: true, symbol: 'none', label: { show: false },
          lineStyle: { color: THEME.text, type: 'dashed', width: 1, opacity: 0.8 },
          data: [[{ coord: [now, 100] }, { coord: [total - 1, 100] }]],
        },
      },
      ...lines.map(({ n, values, color }) => ({
        id: `ma${n}`, name: `MA${n}`, type: 'line', xAxisIndex: 0, yAxisIndex: 0,
        data: hidden.has(n) ? [] : pad(values.slice(0, rows.length), null),
        showSymbol: false, symbol: 'none', smooth: false, connectNulls: false, silent: true, z: 3,
        lineStyle: { width: LINE_WIDTH[n] || 1.25, color }, itemStyle: { color }, emphasis: { disabled: true },
      })),
      {
        id: 'vol', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, silent: true, barMaxWidth: 18,
        data: pad(rows.map((r) => ({ value: r[4], itemStyle: { color: r[3] >= r[0] ? up : down, opacity: 0.55 } })), null),
        emphasis: { disabled: true },
      },
    ],
  }
}

/**
 * rows     the candles drawn so far (the ones shown, then those revealed)
 * total    slots on the time axis: candles shown + sessions judged
 * visible  candles shown before the answer
 * lines    [{ n, values, color }]: an average for every candle of the round, revealed or not
 * dates    the days of all slots once the round is revealed, else null
 * nowLabel, areaLabel  the words for the last candle shown and for the stretch being judged
 */
export default function TrainChart({ rows, total, visible, lines, hidden, range, volMax, dates, nowLabel, areaLabel, lang, theme, onHover }) {
  // The width of the chart decides which labels fit
  const box = useRef(null)
  const [width, setWidth] = useState(0)
  useEffect(() => {
    const el = box.current
    if (!el || typeof ResizeObserver === 'undefined') return undefined
    const watch = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)))
    watch.observe(el)
    return () => watch.disconnect()
  }, [])
  const option = useMemo(
    () => buildOption({ rows, total, visible, lines, hidden, range, volMax, dates, nowLabel, areaLabel, lang, theme, width }),
    [rows, total, visible, lines, hidden, range, volMax, dates, nowLabel, areaLabel, lang, theme, width],
  )
  const onEvents = useMemo(() => ({
    updateAxisPointer: (e) => {
      const i = e.axesInfo?.find((a) => a.axisDim === 'x')?.value
      onHover(typeof i === 'number' && Number.isFinite(i) ? i : null)
    },
    globalout: () => onHover(null),
  }), [onHover])
  return (
    <div ref={box} style={{ height: '100%', width: '100%' }}>
      <ReactECharts option={option} style={{ height: '100%', width: '100%' }} opts={{ renderer: 'canvas' }} onEvents={onEvents} />
    </div>
  )
}
