import { getInstanceByDom } from 'echarts/core'
import useCompareStore from '../store/compareStore'

// ECharts 6 inside-zoom swallows every wheel event over the chart, even when
// zoomOnMouseWheel is 'ctrl'. For those charts, stop plain wheel events in the
// capture phase so the page scrolls; ctrl+wheel / trackpad pinch still zooms.
if (typeof window !== 'undefined' && !window.__bfsWheelGuard) {
  window.__bfsWheelGuard = true
  window.addEventListener('wheel', (e) => {
    if (e.ctrlKey || e.metaKey) return
    const host = e.target?.closest?.('[_echarts_instance_]')
    if (!host) return
    const zooms = getInstanceByDom(host)?.getOption()?.dataZoom || []
    if (zooms.some((z) => z.type === 'inside' && z.zoomOnMouseWheel === 'ctrl')) e.stopPropagation()
  }, { capture: true })
}

import { riseColor, fallColor, getChartTheme, THEME } from './chartTheme'
import { firstSlot, roomBefore } from '../components/quotepage/klineLook'
import { T as WORDS } from '../i18n/translations'
export { riseColor, fallColor, getChartTheme, THEME }

// ── The window the older stock chart opens on ─────────────────────────────────
// The latest 40% of the loaded range, at least MIN_SLOTS candles and at most a year of days. A range with
// fewer candles than MIN_SLOTS (a new listing, or the monthly chart of the default one-year range: 13 candles)
// keeps room for MIN_SLOTS, its candles at the right and the room before them empty (klineLook.js firstSlot),
// instead of five or six fat candles across the whole width. The K-line, volume, MACD and RSI charts are given
// the same number of days, so the same rule keeps them under one another.
const MIN_SLOTS = 40
const MAX_OPEN = 250
function openingWindow(n) {
  const want = Math.min(MAX_OPEN, Math.max(MIN_SLOTS, Math.round(n * 0.4)))
  return { startValue: Math.max(firstSlot(n, MIN_SLOTS), n - want), endValue: Math.max(0, n - 1) }
}
const dateRoom = (n) => roomBefore(n, MIN_SLOTS)

// ── The four panes of a stock card share one window ───────────────────────────
// The K-line, volume, MACD and RSI charts of a stock card are four charts. They used to carry their opening
// window in every option, so each new quote (every 5 s on A-shares) rebuilt the options and put the reader's
// zoom back; and echarts-for-react passes `group` to the <div>, not to the chart, so echarts.connect never
// linked them: a zoom of the candles left the panes below on other dates. Now the options carry no window: a
// pane takes its group's window when it is drawn (the opening window for a new history), and a zoom or drag of
// any pane moves the others. Only the window is shared; each pane keeps its own tooltip.
const paneGroups = new Map()      // group id -> { charts: Set, win }
const live = (chart) => chart && !(chart.isDisposed && chart.isDisposed())

/** Call when a pane's chart is ready. `group` names the history on screen (stock, period, dates), `n` its candles. */
export function joinPanes(group, chart, n) {
  for (const [id, g] of paneGroups) {          // forget charts that have left the page, and groups left empty
    for (const c of g.charts) if (!live(c)) g.charts.delete(c)
    if (!g.charts.size && id !== group) paneGroups.delete(id)
  }
  let g = paneGroups.get(group)
  // a history drawn anew (no pane of it on screen) opens on the opening window, else on what the others show
  if (!g || !g.charts.size) { g = { charts: new Set(), win: openingWindow(n) }; paneGroups.set(group, g) }
  g.charts.add(chart)
  chart.dispatchAction({ type: 'dataZoom', ...g.win }, { silent: true })
}

/** Call with a pane's `datazoom` event: the other panes of the group move to the same window. */
export function movePanes(group, chart, e) {
  const g = paneGroups.get(group)
  const p = e?.batch ? e.batch[0] : e
  if (!g || !p) return
  const win = p.startValue != null && p.endValue != null ? { startValue: p.startValue, endValue: p.endValue }
    : p.start != null && p.end != null ? { start: p.start, end: p.end } : null
  if (!win) return
  g.win = win
  for (const c of g.charts) if (c !== chart && live(c)) c.dispatchAction({ type: 'dataZoom', ...win }, { silent: true })
}

// ── Shared data zoom (built per call so colours are reactive) ─────────────────
// The K-line has the visible slider; the panes under it (volume, MACD, RSI) only the inside zoom, and move with
// it (joinPanes / movePanes above). n: the candles on the chart (room before a short history hides the slider's
// outline). No window here: the stock card's panes get theirs when they are drawn, so a new price or a theme
// switch keeps the one the reader chose; the overlay, drawn anew with each option, opens on its whole range.
function makeDataZoom(T, withSlider = true, n = null) {
  const inside = {
    type: 'inside',
    xAxisIndex: [0],
    // Plain wheel scrolls the page; ctrl+wheel (or trackpad pinch) zooms, drag pans.
    zoomOnMouseWheel: 'ctrl',
    moveOnMouseWheel: false,
  }
  if (!withSlider) return [inside]
  return [
    inside,
    {
      type: 'slider',
      xAxisIndex: [0],
      // its outline of the closes would not sit under the candles of a short history (room before them)
      ...(n !== null && firstSlot(n, MIN_SLOTS) < 0 ? { showDataShadow: false } : {}),
      height: 20,
      bottom: 0,
      borderColor: T.border,
      textStyle: { color: T.text },
      fillerColor: 'rgba(100,181,246,0.1)',
      handleStyle: { color: T.text },
    },
  ]
}

// Category date axis: short MM-DD labels, thinned by echarts so they never overlap.
function dateAxisLabel(T) {
  return { color: T.text, fontSize: 10, hideOverlap: true, margin: 8, formatter: (v) => String(v).slice(5) }
}

// Volume in the reader's units: 万/亿 for Chinese, K/M/B for everything else.
function formatVolume(v, lang) {
  if (lang === 'zh') return v >= 1e8 ? `${(v / 1e8).toFixed(1)}亿` : `${(v / 1e4).toFixed(0)}万`
  if (v >= 1e9) return `${(v / 1e9).toFixed(2)}B`
  if (v >= 1e6) return `${(v / 1e6).toFixed(1)}M`
  if (v >= 1e3) return `${(v / 1e3).toFixed(0)}K`
  return String(v)
}

export function buildKLineOption(candles, maData, lang = 'zh', upColor, downColor) {
  const T = getChartTheme()
  upColor   = upColor   ?? T.up
  downColor = downColor ?? T.down

  const dates = candles.map((c) => c.date.slice(0, 10))
  const ohlc  = candles.map((c) => [c.open, c.close, c.low, c.high])

  // Legend and tooltip words from the site's own table, in the reader's language (they were Chinese for every
  // language but English)
  const W = WORDS[lang] || WORDS.en
  const labels = { open: W.open, close: W.close, high: W.high, low: W.low, change: W.change, kline: W.kline }
  // The legend lists the lines that are drawn: a new listing has no 20- or 60-day average yet, and one value
  // alone draws no line
  const legend = [labels.kline]

  const series = [
    {
      name: labels.kline,
      type: 'candlestick',
      data: ohlc,
      itemStyle: {
        color: upColor,
        color0: downColor,
        borderColor: upColor,
        borderColor0: downColor,
      },
      barMaxWidth: 18,
    },
  ]

  if (maData) {
    const maLines = [
      { key: 'ma5',  color: T.ma5,  label: 'MA5'  },
      { key: 'ma10', color: T.ma10, label: 'MA10' },
      { key: 'ma20', color: T.ma20, label: 'MA20' },
      { key: 'ma60', color: T.ma60, label: 'MA60' },
    ]
    for (const { key, color, label } of maLines) {
      const data = maData.map((m) => m[key])
      if (data.filter((v) => v != null).length >= 2) legend.push(label)
      series.push({
        name: label,
        type: 'line',
        data,
        smooth: false,
        showSymbol: false,
        lineStyle: { width: 1.5, color },
        itemStyle: { color },
      })
    }
  }

  return {
    backgroundColor: T.gridBg,
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'cross' },
      backgroundColor: T.tooltipBg,
      borderColor: T.border,
      textStyle: { color: T.tooltipText, fontSize: 12 },
      formatter: (params) => {
        const kline = params.find((p) => p.seriesName === labels.kline)
        if (!kline) return ''
        // Read from the source candle: kline.data may carry the category index first.
        const cd = candles[kline.dataIndex] || {}
        const f = (v) => (v == null ? '--' : Number(v).toFixed(2))
        const o = f(cd.open), c = f(cd.close), l = f(cd.low), h = f(cd.high)
        const date  = kline.axisValue
        const pct   = cd.pct_change ?? 0
        const color = cd.close >= cd.open ? upColor : downColor
        let html = `<div style="font-weight:600;margin-bottom:4px">${date}</div>`
        html += `<div>${labels.open}: <span style="color:${color}">${o}</span></div>`
        html += `<div>${labels.close}: <span style="color:${color}">${c}</span></div>`
        html += `<div>${labels.high}: ${h} ${labels.low}: ${l}</div>`
        html += `<div>${labels.change}: <span style="color:${color}">${pct.toFixed(2)}%</span></div>`
        params.filter((p) => p.seriesName !== labels.kline).forEach((p) => {
          if (p.data != null)
            html += `<div>${p.seriesName}: <span style="color:${p.color}">${Number(p.data).toFixed(2)}</span></div>`
        })
        return html
      },
    },
    legend: {
      top: 4, left: 8,
      data: legend,
      textStyle: { color: T.text, fontSize: 11 },
      itemWidth: 16, itemHeight: 8,
    },
    grid: { top: 36, bottom: 52, left: 64, right: 12, containLabel: false },
    xAxis: {
      type: 'category',
      data: dates,
      ...dateRoom(dates.length),
      axisLabel: dateAxisLabel(T),
      axisLine: { lineStyle: { color: T.border } },
      splitLine: { show: false },
      axisTick: { show: false },
    },
    yAxis: {
      scale: true,
      splitLine: { lineStyle: { color: T.border, type: 'dashed' } },
      axisLabel: { color: T.text, fontSize: 10 },
    },
    dataZoom: makeDataZoom(T, true, dates.length),
    series,
  }
}

export function buildVolumeOption(candles, lang = 'zh', upColor, downColor) {
  const T = getChartTheme()
  upColor   = upColor   ?? T.up
  downColor = downColor ?? T.down

  const dates    = candles.map((c) => c.date.slice(0, 10))
  const volLabel = (WORDS[lang] || WORDS.en).volume
  const volumes  = candles.map((c) => ({
    value: c.volume,
    itemStyle: { color: c.close >= c.open ? upColor : downColor, opacity: 0.8 },
  }))

  return {
    backgroundColor: T.gridBg,
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      backgroundColor: T.tooltipBg,
      borderColor: T.border,
      textStyle: { color: T.tooltipText, fontSize: 12 },
      formatter: (params) => {
        const p = params[0]
        return `${p.axisValue}<br/>${volLabel}: ${formatVolume(p.value, lang)}`
      },
    },
    grid: { top: 8, bottom: 8, left: 64, right: 12 },
    xAxis: {
      type: 'category',
      data: dates,
      ...dateRoom(dates.length),
      axisLabel: { show: false },
      axisLine: { lineStyle: { color: T.border } },
      axisTick: { show: false },
    },
    yAxis: {
      min: 0,  // bars must start at zero or volume differences look exaggerated
      splitLine: { lineStyle: { color: T.border, type: 'dashed' } },
      axisLabel: {
        color: T.text, fontSize: 9,
        formatter: (v) => formatVolume(v, lang),
      },
    },
    dataZoom: makeDataZoom(T, false, dates.length),
    series: [{ name: volLabel, type: 'bar', data: volumes, barMaxWidth: 8 }],
  }
}

export function buildMACDOption(macdData) {
  const T = getChartTheme()
  const us = useCompareStore.getState().market === 'us'

  const dates    = macdData.map((d) => d.date.slice(0, 10))
  const difData  = macdData.map((d) => d.dif)
  const deaData  = macdData.map((d) => d.dea)
  const histData = macdData.map((d) => ({
    value: d.macd,
    itemStyle: { color: (d.macd ?? 0) >= 0 ? T.macdUp : T.macdDown },
  }))

  return {
    backgroundColor: T.gridBg,
    tooltip: {
      trigger: 'axis',
      backgroundColor: T.tooltipBg,
      borderColor: T.border,
      textStyle: { color: T.tooltipText, fontSize: 11 },
      formatter: (params) => {
        let html = `<div>${params[0]?.axisValue}</div>`
        params.forEach((p) => {
          const val = p.data?.value ?? p.data
          if (val != null)
            html += `<div style="color:${p.color}">${p.seriesName}: ${Number(val).toFixed(4)}</div>`
        })
        return html
      },
    },
    legend: {
      top: 2, left: 8,
      textStyle: { color: T.text, fontSize: 10 },
      itemWidth: 14, itemHeight: 6,
    },
    grid: { top: 24, bottom: 8, left: 64, right: 12 },
    xAxis: {
      type: 'category',
      data: dates,
      ...dateRoom(dates.length),
      axisLabel: { show: false },
      axisLine: { lineStyle: { color: T.border } },
      axisTick: { show: false },
    },
    yAxis: {
      scale: true,
      splitLine: { lineStyle: { color: T.border, type: 'dashed' } },
      axisLabel: { color: T.text, fontSize: 9 },
    },
    dataZoom: makeDataZoom(T, false, dates.length),
    series: [
      // US convention: MACD line / Signal / Histogram; A-shares: DIF / DEA / MACD
      { name: us ? 'Hist' : 'MACD', type: 'bar',  data: histData, barMaxWidth: 6 },
      { name: us ? 'MACD' : 'DIF',  type: 'line', data: difData,  showSymbol: false, lineStyle: { width: 1.5, color: T.dif  }, itemStyle: { color: T.dif  } },
      { name: us ? 'Signal' : 'DEA', type: 'line', data: deaData,  showSymbol: false, lineStyle: { width: 1.5, color: T.dea  }, itemStyle: { color: T.dea  } },
    ],
  }
}

export function buildRSIOption(rsiData) {
  const T = getChartTheme()

  const dates = rsiData.map((d) => d.date.slice(0, 10))

  return {
    backgroundColor: T.gridBg,
    tooltip: {
      trigger: 'axis',
      backgroundColor: T.tooltipBg,
      borderColor: T.border,
      textStyle: { color: T.tooltipText, fontSize: 11 },
    },
    legend: {
      top: 2, left: 8,
      textStyle: { color: T.text, fontSize: 10 },
      itemWidth: 14, itemHeight: 6,
    },
    grid: { top: 24, bottom: 8, left: 64, right: 12 },
    xAxis: {
      type: 'category',
      data: dates,
      ...dateRoom(dates.length),
      axisLabel: { color: T.text, fontSize: 10 },
      axisLine: { lineStyle: { color: T.border } },
      axisTick: { show: false },
    },
    yAxis: {
      min: 0, max: 100,
      splitLine: { lineStyle: { color: T.border, type: 'dashed' } },
      axisLabel: { color: T.text, fontSize: 9 },
    },
    dataZoom: makeDataZoom(T, false, dates.length),
    series: [
      {
        name: 'RSI6', type: 'line', data: rsiData.map((d) => d.rsi6),
        showSymbol: false,
        lineStyle: { width: 1.5, color: T.rsi6 }, itemStyle: { color: T.rsi6 },
        markLine: {
          silent: true, symbol: 'none',
          lineStyle: { color: 'rgba(229,72,77,0.4)', type: 'dashed' },
          data: [{ yAxis: 70 }, { yAxis: 30 }],
          // inside the pane, over the line's end: past the end they were cut by the chart's edge ('7(', '3('),
          // and a wider right margin on this pane alone would move it off the dates of the panes above
          label: { color: T.text, fontSize: 9, position: 'insideEndTop' },
        },
      },
      {
        name: 'RSI12', type: 'line', data: rsiData.map((d) => d.rsi12),
        showSymbol: false,
        lineStyle: { width: 1.5, color: T.rsi12 }, itemStyle: { color: T.rsi12 },
      },
      {
        name: 'RSI24', type: 'line', data: rsiData.map((d) => d.rsi24),
        showSymbol: false,
        lineStyle: { width: 1.5, color: T.rsi24 }, itemStyle: { color: T.rsi24 },
      },
    ],
  }
}

export function buildOverlayOption(symbolsData) {
  const T      = getChartTheme()
  const colors = ['#64b5f6', '#b388ff', '#ffb74d', '#90a4ae']
  const allDates = [...new Set(
    symbolsData.flatMap((s) => s.candles.map((c) => c.date.slice(0, 10)))
  )].sort()

  const series = symbolsData.map((s, i) => {
    const candleMap = new Map(s.candles.map((c) => [c.date.slice(0, 10), c.close]))
    const firstDate = s.candles[0]?.date.slice(0, 10)
    const base = candleMap.get(firstDate) || 1
    return {
      // a US stock's name is its ticker: 'ANT', not 'ANT ANT'
      name: s.name && s.name !== s.symbol ? `${s.symbol} ${s.name}` : s.symbol,
      type: 'line',
      data: allDates.map((d) => {
        const price = candleMap.get(d)
        return price != null ? ((price / base) * 100).toFixed(2) : null
      }),
      showSymbol: false,
      connectNulls: false,
      lineStyle: { width: 2, color: colors[i % colors.length] },
      itemStyle: { color: colors[i % colors.length] },
    }
  })

  return {
    backgroundColor: T.gridBg,
    tooltip: {
      trigger: 'axis',
      backgroundColor: T.tooltipBg,
      borderColor: T.border,
      textStyle: { color: T.tooltipText },
      formatter: (params) => {
        let html = `<div style="font-weight:600">${params[0]?.axisValue}</div>`
        params.forEach((p) => {
          if (p.data != null)
            html += `<div style="color:${p.color}">${p.seriesName}: ${p.data}%</div>`
        })
        return html
      },
    },
    legend: { top: 8, textStyle: { color: T.text } },
    grid: { top: 48, bottom: 52, left: 64, right: 12 },
    xAxis: {
      type: 'category',
      data: allDates,
      axisLabel: dateAxisLabel(T),
      axisLine: { lineStyle: { color: T.border } },
    },
    yAxis: {
      scale: true,
      splitLine: { lineStyle: { color: T.border, type: 'dashed' } },
      axisLabel: { color: T.text, formatter: (v) => `${v}%` },
    },
    // Opens on the whole range the reader chose (the slider zooms in). It used to open on the latest 40%: a new
    // listing showed a few of its days stretched over the width, and every line started somewhere above or below
    // the 100 of the title, its base day out of sight. Lines need no candle width, so nothing is held back.
    dataZoom: makeDataZoom(T),
    series,
  }
}
