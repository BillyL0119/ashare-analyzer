import { useEffect, useMemo, useRef, useState } from 'react'
import ReactECharts from '../../lib/echarts'
import useThemeStore from '../../store/themeStore'
import { THEME, riseColor, fallColor } from '../../utils/chartHelpers'   // also installs the page-scroll wheel guard
import { chartFont, maLineColors } from '../../utils/chartTheme'
import useChartChoice from './chartChoice'
import useQuoteApi from './useQuoteApi'
import { DASH, fmtCompact, fmtDate, fmtPrice, fmtShortDate, fmtSigned, fmtSignedPct, isNum, changeColor } from './format'
import { MA_PERIODS, sma, visibleWindow, withLiveBar } from './kline'
import summaryStrings from './summaryStrings'

// The K-line (candlestick) view of the summary chart: candles, five moving averages, volume underneath.
// The figures of the candle under the pointer are written in a row above the chart instead of a floating box,
// which would cover the candles being read; with no pointer on the chart the row shows the latest candle.

// How many candles the chart opens with: about six months of days, two years of weeks, ten years of months,
// and fewer on a narrow chart so that a candle keeps a readable width (about 6px).
const OPENING_SPAN = { '1d': 120, '1wk': 104, '1mo': 120 }
const MIN_SPAN = 20
const openingSpan = (interval, width) => Math.min(OPENING_SPAN[interval] || 120, Math.max(40, Math.floor((width - 60) / 6)))
// The long averages are the ones a reader follows across the whole chart, so they are drawn a little heavier.
const LINE_WIDTH = { 5: 1.25, 10: 1.25, 20: 1.25, 50: 1.5, 200: 1.75 }
// Layout from the bottom up (px), so the same numbers work at every chart height:
// zoom slider, date labels, volume pane, gap, candle pane.
const SLIDER = { bottom: 4, height: 18 }
const VOLUME = { bottom: 48, height: 64 }
const PRICE_BOTTOM = VOLUME.bottom + VOLUME.height + 14
const RIGHT = 56

const priceDigits = (v) => (Math.abs(v) >= 1000 ? 0 : Math.abs(v) >= 5 || v === 0 ? 2 : 3)

function buildOption({ rows, lines, hidden, lang, interval, theme }) {
  const light = theme === 'light'
  const up = riseColor('us')
  const down = fallColor('us')
  const dates = rows.map((r) => r[0])
  const axisLine = { lineStyle: { color: THEME.border } }
  const pointerLabel = {
    backgroundColor: light ? '#0a1f44' : '#dde3ee', color: light ? '#ffffff' : '#0e1625',
    fontSize: 11, padding: [3, 5], borderRadius: 3,
  }
  const zoomOn = { xAxisIndex: [0, 1], minValueSpan: MIN_SPAN }
  return {
    animation: false,
    textStyle: { fontFamily: chartFont() },
    axisPointer: { link: [{ xAxisIndex: 'all' }], label: pointerLabel },
    tooltip: {
      trigger: 'axis', showContent: false,
      axisPointer: { type: 'cross', lineStyle: { color: THEME.text, opacity: 0.55, type: 'dashed' }, crossStyle: { color: THEME.text, opacity: 0.55 } },
    },
    grid: [
      { left: 4, right: RIGHT, top: 8, bottom: PRICE_BOTTOM },
      { left: 4, right: RIGHT, height: VOLUME.height, bottom: VOLUME.bottom },
    ],
    xAxis: [
      {
        type: 'category', gridIndex: 0, data: dates, boundaryGap: true,
        axisLine, axisTick: { show: false }, axisLabel: { show: false }, axisPointer: { label: { show: false } },
      },
      {
        type: 'category', gridIndex: 1, data: dates, boundaryGap: true,
        axisLine, axisTick: { show: false },
        // ISO dates: short, the same in every language, and never ambiguous about the year when the reader scrolls back
        axisLabel: { color: THEME.text, fontSize: 11, hideOverlap: true, formatter: (v) => (interval === '1mo' ? String(v).slice(0, 7) : v) },
      },
    ],
    yAxis: [
      {
        type: 'value', gridIndex: 0, position: 'right', scale: true, splitNumber: 5,
        axisLine: { show: false }, axisTick: { show: false },
        splitLine: { lineStyle: { color: THEME.border, opacity: 0.6 } },
        axisLabel: { color: THEME.text, fontSize: 11, formatter: (v) => fmtPrice(v, lang, priceDigits(v)) },
        axisPointer: { label: { formatter: ({ value }) => fmtPrice(value, lang, Math.max(2, priceDigits(value))) } },
      },
      {
        type: 'value', gridIndex: 1, position: 'right', min: 0, splitNumber: 1,
        axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false },
        axisPointer: { show: false },
      },
    ],
    // No start or end here on purpose: the opening window is set once when the chart is ready, and every later
    // update (a new price, a line switched off, the theme) then keeps the window the reader has chosen.
    dataZoom: [
      // Plain wheel scrolls the page (see the wheel guard in chartHelpers); Ctrl + wheel or a pinch zooms, a drag moves.
      { type: 'inside', ...zoomOn, zoomOnMouseWheel: 'ctrl', moveOnMouseWheel: false },
      {
        type: 'slider', ...zoomOn, ...SLIDER, left: 8, right: RIGHT + 4,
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
      ...lines.map(({ n, values, color }) => ({
        id: `ma${n}`, name: `MA${n}`, type: 'line', xAxisIndex: 0, yAxisIndex: 0,
        data: hidden.has(n) ? [] : values,
        showSymbol: false, symbol: 'none', smooth: false, connectNulls: false, silent: true, z: 3,
        lineStyle: { width: LINE_WIDTH[n] || 1.25, color }, itemStyle: { color }, emphasis: { disabled: true },
      })),
      {
        id: 'vol', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, silent: true, barMaxWidth: 18,
        data: rows.map((r) => ({ value: r[5], itemStyle: { color: r[4] >= r[1] ? up : down, opacity: 0.55 } })),
        emphasis: { disabled: true },
      },
    ],
  }
}

function barDate(row, interval, lang) {
  if (interval === '1mo') return fmtDate(row[0], lang, { year: 'numeric', month: 'long' })
  if (interval === '1wk' && row[6] && row[6] !== row[0]) return `${fmtShortDate(row[0], lang)} – ${fmtDate(row[6], lang)}`
  return fmtDate(row[6] || row[0], lang)
}

export default function KLineView({ code, lang, live, interval }) {
  const S = summaryStrings(lang)
  const theme = useThemeStore((s) => s.theme)
  const k = useQuoteApi(`/api/us/quote/${code}/kline?interval=${interval}`, { ttl: 10 * 60_000 })
  const [hover, setHover] = useState(null)
  // Last candle in view when the reader has moved away from the newest one; null while the newest is in view
  const [edge, setEdge] = useState(null)
  // Averages the reader switched off stay off for the visit (the next ticker, the next candle length)
  const hiddenMa = useChartChoice((s) => s.hiddenMa)
  const toggle = useChartChoice((s) => s.toggleMa)
  const hidden = useMemo(() => new Set(hiddenMa), [hiddenMa])
  const chartRef = useRef(null)
  const zoom = useRef(null)            // the window the reader is looking at: { from, to, len }

  // Only the figures the candle is made of, so a refreshed quote with the same numbers does not redraw the chart
  const price = live?.price
  const tradeDate = live?.trade_date
  const { date: sDate, open: sOpen, high: sHigh, low: sLow, volume: sVol } = live?.session_bar || {}
  const quote = useMemo(() => ({
    price, trade_date: tradeDate,
    session_bar: sDate ? { date: sDate, open: sOpen, high: sHigh, low: sLow, volume: sVol } : null,
  }), [price, tradeDate, sDate, sOpen, sHigh, sLow, sVol])

  const bars = k.data?.bars
  const merged = useMemo(() => withLiveBar(bars, quote, interval), [bars, quote, interval])
  const rows = merged.rows
  const ok = rows.length > 1
  const lines = useMemo(() => {
    void theme // colours are re-read when the theme changes
    const closes = rows.map((r) => r[4])
    const colors = maLineColors()
    return MA_PERIODS.map((n) => ({ n, values: sma(closes, n), color: colors[n] }))
      .filter((m) => m.values.some((v) => v !== null))          // ten years of months cannot hold a 200-month average
  }, [rows, theme])
  const option = useMemo(() => (ok ? buildOption({ rows, lines, hidden, lang, interval, theme }) : null),
    [ok, rows, lines, hidden, lang, interval, theme])

  // When today's candle is added and the reader was at the right edge, move the window on with it
  const len = rows.length
  useEffect(() => {
    const chart = chartRef.current?.getEchartsInstance?.()
    const z = zoom.current
    if (!chart || !z || z.len === len) return
    const [from, to] = visibleWindow(len, z, 0)
    zoom.current = { from, to, len }
    chart.dispatchAction({ type: 'dataZoom', startValue: from, endValue: to })
  }, [len])

  const onChartReady = (chart) => {
    const n = chart.getOption().xAxis[0].data.length
    const [from, to] = visibleWindow(n, null, openingSpan(interval, chart.getWidth()))
    zoom.current = { from, to, len: n }
    chart.dispatchAction({ type: 'dataZoom', startValue: from, endValue: to })
  }
  const onEvents = useMemo(() => ({
    datazoom: (_e, chart) => {
      const o = chart.getOption()
      const z = o.dataZoom?.[0]
      if (!z || !isNum(z.startValue) || !isNum(z.endValue)) return
      const n = o.xAxis[0].data.length
      zoom.current = { from: z.startValue, to: z.endValue, len: n }
      setEdge(z.endValue >= n - 1 ? null : z.endValue)
    },
    updateAxisPointer: (e) => {
      const i = e.axesInfo?.find((a) => a.axisDim === 'x')?.value
      setHover(isNum(i) ? i : null)
    },
    globalout: () => setHover(null),
  }), [])

  // The candle the row describes: under the pointer, else the last one in view
  const inView = (i) => i !== null && i >= 0 && i < len
  const at = !ok ? -1 : inView(hover) ? hover : inView(edge) ? edge : len - 1
  const row = at >= 0 ? rows[at] : null
  const prev = at > 0 ? rows[at - 1][4] : null
  const chg = row && isNum(prev) && prev > 0 ? row[4] - prev : null
  const pct = chg !== null ? (chg / prev) * 100 : null
  const forming = merged.live && at === len - 1 && live?.market_status === 'open'
  const cell = (label, v) => <span className="f"><i>{label}</i>{row ? fmtPrice(v, lang, Math.max(2, priceDigits(v))) : DASH}</span>

  return (
    <>
      <div className="qs-k-read">
        <span className="d">{row ? barDate(row, interval, lang) : DASH}{forming && <em>{S.kInProgress}</em>}</span>
        {cell(S.kOpen, row?.[1])}{cell(S.kHigh, row?.[2])}{cell(S.kLow, row?.[3])}{cell(S.kClose, row?.[4])}
        <span className="f" style={{ color: changeColor(chg) }}>
          {chg !== null ? `${fmtSigned(chg, Math.abs(row[4]) < 5 ? 3 : 2)} (${fmtSignedPct(pct)})` : DASH}
        </span>
        <span className="f"><i>{S.kVol}</i>{row && isNum(row[5]) ? fmtCompact(row[5], lang) : DASH}</span>
      </div>
      <div className="qs-k-ma" role="group" aria-label={S.kMaGroup}>
        {(ok ? lines : MA_PERIODS.map((n) => ({ n, values: [], color: 'var(--border-glow)' }))).map(({ n, values, color }) => {
          const v = at >= 0 ? values[at] : null
          return (
            <button key={n} type="button" aria-pressed={!hidden.has(n)} disabled={!ok} onClick={() => toggle(n)}>
              <span className="sw" style={{ '--c': color }} aria-hidden="true" />
              <span className="n">MA{n}</span>
              <span className="v">{isNum(v) ? fmtPrice(v, lang, Math.max(2, priceDigits(v))) : DASH}</span>
            </button>
          )
        })}
      </div>
      <div className="qs-chart is-k">
        {ok && (
          <>
            <ReactECharts
              ref={chartRef} option={option} style={{ height: '100%', width: '100%' }} opts={{ renderer: 'canvas' }}
              onChartReady={onChartReady} onEvents={onEvents}
            />
            <span className="qs-k-pane" style={{ bottom: VOLUME.bottom + VOLUME.height - 12 }} aria-hidden="true">{S.kVol}</span>
          </>
        )}
        {!ok && k.loading && <div className="qp-skel" style={{ position: 'absolute', inset: 0 }} aria-hidden="true" />}
        {!ok && !k.loading && <div className="qs-chart-msg">{k.error ? S.chartLoadError : S.chartEmpty}</div>}
      </div>
      <p className="qp-note">{S.kNote}</p>
    </>
  )
}
