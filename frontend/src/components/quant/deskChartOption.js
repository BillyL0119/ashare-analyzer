import { THEME, riseColor, fallColor } from '../../utils/chartHelpers'   // also installs the page-scroll wheel guard
import { chartFont, maLineColors } from '../../utils/chartTheme'
import { fmtCompact, fmtPrice } from '../quotepage/format'
import { dateLabelRule, pixelOf, roomBefore, textWidth } from '../quotepage/klineLook'
import { MIN_SPAN, SIZE, axisDigits, layout, overlayStroke, paneExtent, paneLevels, pointerDigits, shortNumber } from './deskChartLayout'

// The desk's chart as an ECharts option: candles with the picked overlays, volume when the series has it, and
// one pane per pane indicator. Drawn the way the stock page's K-line view is (quotepage/KLineView.jsx): the
// figures under the pointer are written above the chart, not in a floating box.

// One colour per overlay slot: the five line colours validated for the K-line view (colour-blind safe against
// each other and against the candles). The first two are the furthest apart.
export const slotColors = () => {
  const ma = maLineColors()
  return [ma[50], ma[200], ma[5], ma[10], ma[20]]
}
// Lines inside a pane: ink, then gold, then teal. Never the candles' green and red.
export const paneColors = () => {
  const ma = maLineColors()
  return [THEME.dif, ma[200], ma[10]]
}

// Which of the pane's line colours a line takes: its place among the lines that are not bars
export const inkIndex = (spec, i) => spec.lines.slice(0, i).filter((l) => l.style !== 'bars').length

const lineSeries = (id, at, data, color, stroke, z = 3) => ({
  id, type: 'line', xAxisIndex: at, yAxisIndex: at, data,
  showSymbol: false, symbol: 'none', smooth: false, connectNulls: false, silent: true, z,
  lineStyle: { color, ...stroke }, itemStyle: { color }, emphasis: { disabled: true },
})

// Support and resistance on the candles (services/levels.py): a line per level with its zone as a faint band, and
// the control line (dotted) between the two nearest. Neutral ink, never the candles' green and red. Each line's
// price is written as a tag in the axis column, where no candle is: words inside the plot would sit on the latest
// candles, which are by definition near the nearest levels. What the lines are is said under the chart.
const TAG_ROOM = 16         // px between the middles of two tags, or of a tag and an axis label, that do not touch
function levelMarks(levels, lang, light, chartId) {
  if (!levels) return { lines: [], bands: [], reach: [null, null], covers: () => false }
  const ink = light ? '#0a1f44' : '#dde3ee'
  const y = (v) => pixelOf(chartId, { yAxisIndex: 0 }, v)
  // The tagged prices, the ones that matter most first: the nearest level of each side, the control line, then
  // the further levels. Zoomed far out the lines crowd together: a tag that would sit on one written before it
  // is left out, and so is an axis label under a tag.
  const far = levels.lines.filter((v) => !v.near).map((v) => v.price)
  const order = [...levels.lines.filter((v) => v.near).map((v) => v.price), ...(levels.control !== null ? [levels.control] : []), ...far]
  const written = () => {
    const at = []
    for (const price of order) {
      const px = y(price)
      if (px !== null && at.every((q) => Math.abs(q - px) >= TAG_ROOM)) at.push(px)
      else if (px === null) at.push(NaN)      // not placed yet (the first drawing): written, and never in the way
    }
    return at
  }
  const tagOf = (price) => {
    const px = y(price)
    if (px === null) return true
    const at = []
    for (const p of order) {
      const q = y(p)
      const free = q !== null && at.every((r) => Math.abs(r - q) >= TAG_ROOM)
      if (p === price) return free
      if (free) at.push(q)
    }
    return true
  }
  // The box belongs to the text (a rich-text part), not to the label: a tag that is left out leaves no empty box
  const tag = (v, near, dotted) => ({
    show: true, position: 'end', distance: 4, opacity: 1,                 // not the line's opacity
    formatter: () => (tagOf(v) ? `{t|${fmtPrice(v, lang, pointerDigits(v))}}` : ''),
    rich: { t: {
      color: near ? ink : THEME.text, fontSize: 10.5, padding: [2, 4], borderRadius: 3,
      backgroundColor: light ? '#ffffff' : '#141e31',
      borderColor: light ? `rgba(10, 31, 68, ${near ? 0.55 : 0.28})` : `rgba(221, 227, 238, ${near ? 0.55 : 0.28})`,
      borderWidth: 1, borderType: dotted ? [2, 2] : 'solid',
    } },
  })
  const lines = levels.lines.map((v) => ({
    yAxis: v.price,
    lineStyle: { type: 'solid', color: ink, width: v.near ? 1.25 : 1, opacity: v.near ? 0.7 : 0.35 },
    label: tag(v.price, v.near, false),
  }))
  if (levels.control !== null) {
    lines.push({
      yAxis: levels.control,
      lineStyle: { type: [2, 4], color: ink, width: 1, opacity: 0.6 },
      label: tag(levels.control, false, true),
    })
  }
  const bands = levels.lines.filter((v) => v.hi > v.lo).map((v) => [{ yAxis: v.lo }, { yAxis: v.hi }])
  // How far the price axis has to reach so that the nearest level of each side and its zone are in view while
  // the last candle is
  const r = levels.lines.find((v) => v.near && v.side === 'resistance')
  const sp = levels.lines.find((v) => v.near && v.side === 'support')
  // an axis label that a tag would sit on
  const covers = (value) => {
    const px = y(value)
    return px !== null && written().some((q) => Math.abs(q - px) < TAG_ROOM)
  }
  return { lines, bands, ink, reach: [r ? r.hi : null, sp ? sp.lo : null], covers }
}

export function buildOption({ rows, interval, lang, theme, hasVolume, overlays, panes, chartId, levels = null, openSlots = 0 }) {
  const light = theme === 'light'
  const room = roomBefore(rows.length, openSlots)       // a short history keeps the room of an ordinary chart (klineLook.js)
  const up = riseColor('us')
  const down = fallColor('us')
  const dates = rows.map((r) => r[0])
  const L = layout(hasVolume, panes.length)
  // ECharts 6 narrows a grid by itself when one of its axis labels would leave the canvas. Only the lowest pane
  // writes dates, so only that one would be narrowed and its bars would no longer sit under the candles: off.
  const box = (g) => ({ left: 4, right: SIZE.right, top: g.top, height: g.height, outerBoundsMode: 'none' })
  const grids = [box(L.price), ...(L.volume ? [box(L.volume)] : []), ...L.panes.map(box)]
  const lowest = grids.length - 1
  const firstPane = L.volume ? 2 : 1
  const axisLine = { lineStyle: { color: THEME.border } }
  const hidden = { axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false }, axisPointer: { show: false } }
  const pointerLabel = {
    backgroundColor: light ? '#0a1f44' : '#dde3ee', color: light ? '#ffffff' : '#0e1625',
    fontSize: 11, padding: [3, 5], borderRadius: 3,
  }
  const zoomOn = { xAxisIndex: grids.map((_, i) => i), minValueSpan: MIN_SPAN }
  const slots = slotColors()
  const inks = paneColors()
  const guideInk = light ? 'rgba(58, 79, 118, 0.6)' : 'rgba(174, 187, 209, 0.6)'
  const compact = (v) => fmtCompact(v, lang)
  const marks = levelMarks(levels, lang, light, chartId)
  // Carries one price at the last candle and draws nothing: the price axis then holds that price whenever the
  // last candle is in view, and takes no notice of it in a window further back.
  const reach = (id, price) => ({
    id, type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: price === null ? [] : [[rows.length - 1, price]],
    symbol: 'none', showSymbol: false, silent: true, z: 0, lineStyle: { width: 0, opacity: 0 }, emphasis: { disabled: true },
  })

  const overlaySeries = overlays.flatMap(({ key, spec, slot, lines }) => spec.lines.map((line, i) => {
    const id = `ov:${key}:${line.key}`
    const color = slots[slot] || slots[0]
    if (line.style === 'dots') {
      return {
        id, type: 'scatter', xAxisIndex: 0, yAxisIndex: 0, data: lines[line.key] || [], symbol: 'circle', symbolSize: 3,
        silent: true, z: 3, itemStyle: { color, opacity: 0.95 }, emphasis: { disabled: true },
      }
    }
    return lineSeries(id, 0, lines[line.key] || [], color, overlayStroke(spec, i))
  }))

  const paneAxes = panes.map(({ spec }, n) => {
    const levels = paneLevels(spec)
    const guided = spec.guides.length > 0
    return {
      type: 'value', gridIndex: firstPane + n, position: 'right', scale: true,
      min: ({ min, max }) => paneExtent(spec, min, max)[0],
      max: ({ min, max }) => paneExtent(spec, min, max)[1],
      axisLine: { show: false }, axisTick: { show: false }, axisPointer: { show: false },
      splitNumber: 2, splitLine: { show: false },
      // With guide levels their values are written at the right; without, the axis writes its own
      axisLabel: guided || levels.length ? { show: false }
        : { show: true, showMinLabel: false, showMaxLabel: false, color: THEME.text, fontSize: 10.5, formatter: (v) => shortNumber(v, compact) },
    }
  })

  const paneSeries = panes.flatMap(({ key, spec, lines }, n) => {
    const at = firstPane + n
    const guides = spec.guides.length ? {
      silent: true, symbol: 'none', animation: false,
      label: { show: true, position: 'end', distance: 6, color: THEME.text, fontSize: 11, formatter: ({ value }) => String(value) },
      data: spec.guides.map((v) => ({
        yAxis: v,
        lineStyle: v === 0 ? { type: 'solid', color: THEME.border, width: 1 } : { type: 'dashed', color: guideInk, width: 1 },
      })),
    } : null
    return spec.lines.map((line, i) => {
      const id = `pn:${key}:${line.key}`
      const data = lines[line.key] || []
      const made = line.style === 'bars'
        ? { id, type: 'bar', xAxisIndex: at, yAxisIndex: at, data, barMaxWidth: 18, silent: true, z: 2,
          itemStyle: { color: THEME.text, opacity: 0.5 }, emphasis: { disabled: true } }
        : lineSeries(id, at, data, inks[inkIndex(spec, i) % inks.length], { width: 1.25 })
      // The guide levels hang on the pane's first series
      return i === 0 && guides ? { ...made, markLine: guides } : made
    })
  })

  return {
    animation: false,
    textStyle: { fontFamily: chartFont() },
    axisPointer: { link: [{ xAxisIndex: 'all' }], label: pointerLabel },
    tooltip: {
      trigger: 'axis', showContent: false,
      axisPointer: { type: 'cross', lineStyle: { color: THEME.text, opacity: 0.55, type: 'dashed' }, crossStyle: { color: THEME.text, opacity: 0.55 } },
    },
    grid: grids,
    // One date axis per pane; only the lowest writes the dates and the date under the pointer
    xAxis: grids.map((_, i) => ({
      type: 'category', gridIndex: i, data: dates, boundaryGap: true, axisLine, axisTick: { show: false }, ...room,
      ...(i === lowest
        // Which candles get their date: klineLook.js dateLabelRule (a date that would be cut by the canvas is left out)
        ? { axisLabel: {
          color: THEME.text, fontSize: 11, hideOverlap: true, formatter: (v) => (interval === '1mo' ? String(v).slice(0, 7) : v),
          interval: dateLabelRule(chartId, textWidth(interval === '1mo' ? '2020-00' : '2020-00-00', `11px ${chartFont()}`)),
        } }
        : { axisLabel: { show: false }, axisPointer: { label: { show: false } } }),
    })),
    yAxis: [
      {
        type: 'value', gridIndex: 0, position: 'right', scale: true, splitNumber: 5,
        axisLine: { show: false }, axisTick: { show: false },
        splitLine: { lineStyle: { color: THEME.border, opacity: 0.6 } },
        axisLabel: { color: THEME.text, fontSize: 11, formatter: (v) => (marks.covers(v) ? '' : fmtPrice(v, lang, axisDigits(v))) },
        axisPointer: { label: { formatter: ({ value }) => fmtPrice(value, lang, pointerDigits(value)) } },
      },
      ...(L.volume ? [{ type: 'value', gridIndex: 1, position: 'right', min: 0, splitNumber: 1, ...hidden }] : []),
      ...paneAxes,
    ],
    // No start or end here on purpose: the window is set when the chart is ready, and every later update (an
    // indicator's lines arriving, the theme) then keeps the window the reader has chosen.
    dataZoom: [
      // Plain wheel scrolls the page (the wheel guard in chartHelpers); Ctrl + wheel or a pinch zooms, a drag moves
      { type: 'inside', ...zoomOn, zoomOnMouseWheel: 'ctrl', moveOnMouseWheel: false },
      {
        type: 'slider', ...zoomOn, bottom: 4, height: 18, left: 8, right: SIZE.right + 4,
        showDataShadow: !room.min,       // its outline would not sit under the candles of a short history
        borderColor: 'transparent', backgroundColor: 'transparent',
        fillerColor: light ? 'rgba(20, 58, 128, 0.10)' : 'rgba(138, 183, 255, 0.14)',
        dataBackground: { lineStyle: { color: THEME.border, width: 1 }, areaStyle: { color: THEME.border, opacity: 0.7 } },
        selectedDataBackground: { lineStyle: { color: THEME.text, width: 1, opacity: 0.7 }, areaStyle: { color: THEME.text, opacity: 0.18 } },
        handleSize: '120%', handleStyle: { color: light ? '#ffffff' : '#141e31', borderColor: THEME.text },
        moveHandleSize: 0, showDetail: false, brushSelect: false,
        emphasis: { handleStyle: { borderColor: light ? '#0a1f44' : '#dde3ee' } },
      },
    ],
    series: [
      {
        id: 'k', type: 'candlestick', xAxisIndex: 0, yAxisIndex: 0,
        data: rows.map((r) => [r[1], r[4], r[3], r[2]]),              // open, close, low, high
        itemStyle: { color: up, color0: down, borderColor: up, borderColor0: down },
        barMaxWidth: 18, emphasis: { disabled: true },
        // always here, empty when the levels are off: an update then takes the lines away again
        markLine: { silent: true, symbol: 'none', animation: false, data: marks.lines },
        markArea: { silent: true, animation: false, itemStyle: { color: marks.ink || 'transparent', opacity: 0.06 }, data: marks.bands },
      },
      reach('lv:r', marks.reach[0]),
      reach('lv:s', marks.reach[1]),
      ...overlaySeries,
      ...(L.volume ? [{
        id: 'vol', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, silent: true, barMaxWidth: 18,
        data: rows.map((r) => ({ value: r[5], itemStyle: { color: r[4] >= r[1] ? up : down, opacity: 0.55 } })),
        emphasis: { disabled: true },
      }] : []),
      ...paneSeries,
    ],
  }
}
