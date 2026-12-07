import { THEME, riseColor, fallColor } from '../../utils/chartHelpers'   // also installs the page-scroll wheel guard
import { chartFont, maLineColors } from '../../utils/chartTheme'
import { fmtCompact, fmtPrice } from '../quotepage/format'
import { dateLabelRule, textWidth } from '../quotepage/klineLook'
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

export function buildOption({ rows, interval, lang, theme, hasVolume, overlays, panes, chartId }) {
  const light = theme === 'light'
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
      type: 'category', gridIndex: i, data: dates, boundaryGap: true, axisLine, axisTick: { show: false },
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
        axisLabel: { color: THEME.text, fontSize: 11, formatter: (v) => fmtPrice(v, lang, axisDigits(v)) },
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
      },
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
