import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import ReactECharts from '../../lib/echarts'
import useThemeStore from '../../store/themeStore'
import { THEME, riseColor, fallColor } from '../../utils/chartHelpers'   // also installs the page-scroll wheel guard
import { chartFont, maLineColors } from '../../utils/chartTheme'
import useChartChoice from './chartChoice'
import useQuoteApi from './useQuoteApi'
import { DASH, fmtCompact, fmtDate, fmtPrice, fmtShortDate, fmtSigned, fmtSignedPct, isNum, changeColor } from './format'
import { MA_PERIODS, boll, candleScale, dotLonePoints, macd, rsi, sma, visibleWindow, withLiveBar } from './kline'
import { LINE_WIDTH, dateLabelRule, firstSlot, forgetChart, priceDigits, rememberChart, roomBefore, textWidth } from './klineLook'
import { RULES, parseRule, ruleUrl, tradeMarks } from './marks'
import useCompareStore from '../../store/compareStore'
import ChartStory from './ChartStory'
import summaryStrings, { fill } from './summaryStrings'
import { isShortHistory, shortHistoryText } from '../../utils/shortHistory'

// The K-line (candlestick) view of the summary chart: candles, five moving averages, volume underneath.
// The figures of the candle under the pointer are written in a row above the chart instead of a floating box,
// which would cover the candles being read; with no pointer on the chart the row shows the latest candle.

// How many candles the chart opens with: about six months of days, two years of weeks, ten years of months,
// and fewer on a narrow chart so that a candle keeps a readable width (about 6px). A stock with fewer candles
// than that keeps the same room, the candles at the right and empty room before them (klineLook.js firstSlot).
const OPENING_SPAN = { '1d': 120, '1wk': 104, '1mo': 120 }
const MIN_SPAN = 20
const openingSpan = (interval, width) => Math.min(OPENING_SPAN[interval] || 120, Math.max(40, Math.floor((width - 60) / 6)))
// Layout from the bottom up (px), so the same numbers work at every chart height:
// zoom slider, date labels, the indicator pane when one is chosen, volume pane, candle pane.
const SLIDER = { bottom: 4, height: 18 }
const FOOT = 48                  // under the lowest pane: the dates and the slider
const VOLUME_H = 64
const PANE_H = 84                // with a pane the chart is PANE_H + GAP taller (summary.css: .has-pane)
const GAP = 16                   // between panes: the name of the pane below is written in it
const RIGHT = 56
const paneLayout = (pane) => {
  const ind = pane ? { bottom: FOOT, height: PANE_H } : null
  const volume = { bottom: FOOT + (ind ? PANE_H + GAP : 0), height: VOLUME_H }
  return { ind, volume, priceBottom: volume.bottom + VOLUME_H + GAP }
}
const PANE_TITLE = { macd: 'MACD (12, 26, 9)', rsi: 'RSI (14)' }

// The lines of the pane under the volume. Neither uses the candles' green and red: the MACD bars are neutral and
// show their sign by standing above or below the zero line.
function paneSeries(pane, ind, at, colors) {
  const base = { xAxisIndex: at, yAxisIndex: at, silent: true, emphasis: { disabled: true } }
  const line = (id, data, color) => ({
    ...base, id, type: 'line', data, showSymbol: false, symbol: 'none', smooth: false, connectNulls: false,
    lineStyle: { width: 1.25, color }, itemStyle: { color },
  })
  const guide = (values, lineStyle) => ({
    silent: true, symbol: 'none', animation: false, lineStyle,
    label: { show: true, position: 'end', distance: 6, color: THEME.text, fontSize: 11, formatter: ({ value }) => String(value) },
    data: values.map((v) => ({ yAxis: v })),
  })
  if (pane === 'macd') {
    return [
      { ...base, id: 'hist', type: 'bar', barMaxWidth: 18, data: ind.hist, itemStyle: { color: THEME.text, opacity: 0.5 } },
      { ...line('dif', ind.dif, colors.ink), markLine: guide([0], { type: 'solid', color: THEME.border, width: 1 }) },
      line('dea', ind.dea, colors.slow),
    ]
  }
  return [{ ...line('rsi', ind, colors.ink), markLine: guide([70, 30], { type: 'dashed', color: colors.guide, width: 1 }) }]
}

function buildOption({ rows, lines, hidden, lang, interval, theme, bands, pane, ind, colors, trades, chartId, slots }) {
  const light = theme === 'light'
  const up = riseColor('us')
  const down = fallColor('us')
  const dates = rows.map((r) => r[0])
  const room = roomBefore(rows.length, slots)       // a short history: room before the first candle
  const axisLine = { lineStyle: { color: THEME.border } }
  const L = paneLayout(pane)
  // ECharts 6 narrows a grid by itself when one of its axis labels would leave the canvas. Only the lowest pane
  // writes dates, so only that one would be narrowed and its bars would no longer sit under the candles: off.
  const fixed = { left: 4, right: RIGHT, outerBoundsMode: 'none' }
  const grids = [
    { ...fixed, top: 8, bottom: L.priceBottom },
    { ...fixed, height: VOLUME_H, bottom: L.volume.bottom },
    ...(L.ind ? [{ ...fixed, height: PANE_H, bottom: L.ind.bottom }] : []),
  ]
  const lowest = grids.length - 1
  const hiddenAxis = { axisLine: { show: false }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false }, axisPointer: { show: false } }
  const pointerLabel = {
    backgroundColor: light ? '#0a1f44' : '#dde3ee', color: light ? '#ffffff' : '#0e1625',
    fontSize: 11, padding: [3, 5], borderRadius: 3,
  }
  const zoomOn = { xAxisIndex: grids.map((_, i) => i), minValueSpan: MIN_SPAN }
  return {
    animation: false,
    textStyle: { fontFamily: chartFont() },
    axisPointer: { link: [{ xAxisIndex: 'all' }], label: pointerLabel },
    tooltip: {
      trigger: 'axis', showContent: false,
      axisPointer: { type: 'cross', lineStyle: { color: THEME.text, opacity: 0.55, type: 'dashed' }, crossStyle: { color: THEME.text, opacity: 0.55 } },
    },
    grid: grids,
    // One date axis per pane; only the lowest one writes the dates and the date under the pointer
    xAxis: grids.map((_, i) => ({
      type: 'category', gridIndex: i, data: dates, boundaryGap: true, axisLine, axisTick: { show: false }, ...room,
      ...(i === lowest
        // ISO dates: short, the same in every language, and never ambiguous about the year when the reader scrolls back
        // (which candles get their date: klineLook.js dateLabelRule; a date that would be cut by the canvas is left out)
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
        axisLabel: { color: THEME.text, fontSize: 11, formatter: (v) => fmtPrice(v, lang, priceDigits(v)) },
        axisPointer: { label: { formatter: ({ value }) => fmtPrice(value, lang, Math.max(2, priceDigits(value))) } },
      },
      { type: 'value', gridIndex: 1, position: 'right', min: 0, splitNumber: 1, ...hiddenAxis },
      // RSI always runs from 0 to 100; the MACD axis is left to include zero, where its bars stand
      ...(pane ? [{ type: 'value', gridIndex: 2, position: 'right', ...(pane === 'rsi' ? { min: 0, max: 100 } : {}), ...hiddenAxis }] : []),
    ],
    // No start or end here on purpose: the opening window is set once when the chart is ready, and every later
    // update (a new price, a line switched off, the theme) then keeps the window the reader has chosen.
    dataZoom: [
      // Plain wheel scrolls the page (see the wheel guard in chartHelpers); Ctrl + wheel or a pinch zooms, a drag moves.
      { type: 'inside', ...zoomOn, zoomOnMouseWheel: 'ctrl', moveOnMouseWheel: false },
      {
        type: 'slider', ...zoomOn, ...SLIDER, left: 8, right: RIGHT + 4,
        // The slider spreads its outline of the closes over its whole width, room or not: with room before a short
        // history it would no longer sit under the candles, so it is left out then
        showDataShadow: !room.min,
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
      ...lines.filter((m) => m.has).map(({ n, values, color }) => ({
        id: `ma${n}`, name: `MA${n}`, type: 'line', xAxisIndex: 0, yAxisIndex: 0,
        data: hidden.has(n) ? [] : dotLonePoints(values),
        // no dots, except on a lone value (dotLonePoints), which a line alone would not show
        showSymbol: true, showAllSymbol: true, symbol: 'none', smooth: false, connectNulls: false, silent: true, z: 3,
        lineStyle: { width: LINE_WIDTH[n] || 1.25, color }, itemStyle: { color }, emphasis: { disabled: true },
      })),
      // Bollinger bands: dashed lines in the colour of MA20, which is their middle. Empty when switched off, so the
      // series stay in place and the chart keeps the window the reader chose.
      ...['up', 'lo'].map((side) => ({
        id: `boll-${side}`, type: 'line', xAxisIndex: 0, yAxisIndex: 0, data: bands ? bands[side] : [],
        showSymbol: false, symbol: 'none', smooth: false, connectNulls: false, silent: true, z: 2,
        lineStyle: { width: 1, type: [5, 4], color: colors.band }, itemStyle: { color: colors.band }, emphasis: { disabled: true },
      })),
      // Back-test trades: a filled triangle under the candle of a buy, a hollow one over the candle of a sell.
      // Shape and place carry the meaning; green and red stay with the candles.
      ...[['buys', 0, 11, colors.mark, colors.mark], ['sells', 180, -11, colors.card, colors.mark]].map(([id, turn, shift, inside, outline]) => ({
        id, type: 'scatter', xAxisIndex: 0, yAxisIndex: 0, data: trades ? trades[id] : [],
        symbol: 'triangle', symbolSize: 10, symbolRotate: turn, symbolOffset: [0, shift], silent: true, z: 6,
        itemStyle: { color: inside, borderColor: outline, borderWidth: 1.5, opacity: 1 }, emphasis: { disabled: true },
      })),
      {
        id: 'vol', type: 'bar', xAxisIndex: 1, yAxisIndex: 1, silent: true, barMaxWidth: 18,
        data: rows.map((r) => ({ value: r[5], itemStyle: { color: r[4] >= r[1] ? up : down, opacity: 0.55 } })),
        emphasis: { disabled: true },
      },
      ...(pane ? paneSeries(pane, ind, 2, colors) : []),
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
  // The candles in view, [first, last], once the chart is drawn
  const [span, setSpan] = useState(null)
  // Averages the reader switched off stay off for the visit (the next ticker, the next candle length)
  const hiddenMa = useChartChoice((s) => s.hiddenMa)
  const toggle = useChartChoice((s) => s.toggleMa)
  const hidden = useMemo(() => new Set(hiddenMa), [hiddenMa])
  const bollOn = useChartChoice((s) => s.boll)
  const pane = useChartChoice((s) => s.pane)
  const toggleBoll = useChartChoice((s) => s.toggleBoll)
  const togglePane = useChartChoice((s) => s.togglePane)
  const rule = useChartChoice((s) => s.marks)
  const setMarks = useChartChoice((s) => s.setMarks)
  const openView = useCompareStore((s) => s.setViewMode)
  // The rule is read from daily closes, so its trades are marked on the daily candles only
  const daily = interval === '1d'
  const bt = useQuoteApi(rule && daily ? ruleUrl(code, rule) : null, { ttl: 10 * 60_000 })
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
  const closes = useMemo(() => rows.map((r) => r[4]), [rows])
  const colors = useMemo(() => {
    void theme // colours are re-read when the theme changes
    const ma = maLineColors()
    // guide: the axis text colour at 60%, mixed here because a line's opacity would also fade its label
    return {
      ma, band: ma[20], ink: THEME.dif, slow: ma[200], guide: theme === 'light' ? 'rgba(58, 79, 118, 0.6)' : 'rgba(174, 187, 209, 0.6)',
      mark: theme === 'light' ? '#0a1f44' : '#f2f6fd', card: theme === 'light' ? '#ffffff' : '#141e31',
    }
  }, [theme])
  // All five averages are listed above the chart; one with no value yet (ten years of months cannot hold a
  // 200-month average, a new listing has no 20-day one) is listed with a dash and has no line.
  const lines = useMemo(() => MA_PERIODS.map((n) => {
    const values = sma(closes, n)
    return { n, values, color: colors.ma[n], has: values.some((v) => v !== null) }
  }), [closes, colors])
  const bands = useMemo(() => (bollOn ? boll(closes) : null), [bollOn, closes])
  const ind = useMemo(() => (pane === 'macd' ? macd(closes) : pane === 'rsi' ? rsi(closes) : null), [pane, closes])
  const tested = bt.data
  const trades = useMemo(() => (tested ? tradeMarks(tested, rows) : null), [tested, rows])
  const chartId = useId()              // names this chart for the date-label rule (klineLook.js)
  useEffect(() => () => forgetChart(chartId), [chartId])
  // Room for how many candles: the opening window of an ordinary chart at this width, measured once when the
  // chart's box is first laid out (a resize then keeps the candles the reader sees, as zooming does)
  const [slots, setSlots] = useState(0)
  const boxRef = useCallback((el) => {
    if (el) setSlots((was) => was || openingSpan(interval, el.clientWidth || 0))
  }, [interval])
  const option = useMemo(() => (ok && slots ? buildOption({ rows, lines, hidden, lang, interval, theme, bands, pane, ind, colors, trades, chartId, slots }) : null),
    [ok, rows, lines, hidden, lang, interval, theme, bands, pane, ind, colors, trades, chartId, slots])

  // The price scale follows the candles in view (kline.js candleScale), set again whenever the window or the
  // candles change; ECharts would fit the averages and bands as well, and a 200-day average far above the candles
  // after a long fall pressed them flat. The averages and bands may run past the pane instead.
  const fitScale = useCallback((chart, o = chart.getOption()) => {
    // no option yet (o undefined) while a chart drawn anew (a pane added or taken away) is still being set up
    const z = o?.dataZoom?.[0]
    const k = o?.series?.find((x) => x.id === 'k')
    if (!z || !k || !isNum(z.startValue) || !isNum(z.endValue)) return
    const s = candleScale(k.data, z.startValue, z.endValue)
    const y = o.yAxis?.[0]
    if (!s || (y && y.min === s.min && y.max === s.max && y.interval === s.interval)) return
    chart.setOption({ yAxis: [s] })              // merged into the price axis alone
  }, [])
  useEffect(() => {
    const chart = chartRef.current?.getEchartsInstance?.()
    if (chart && !chart.isDisposed() && option) fitScale(chart)   // a new price can move the top or bottom of the candles in view
  }, [option, fitScale])

  // When today's candle is added and the reader was at the right edge, move the window on with it
  const len = rows.length
  useEffect(() => {
    const chart = chartRef.current?.getEchartsInstance?.()
    const z = zoom.current
    if (!chart || !z || z.len === len) return
    const [from, to] = visibleWindow(len, z, 0, firstSlot(len, slots))
    zoom.current = { from, to, len }
    chart.dispatchAction({ type: 'dataZoom', startValue: from, endValue: to })
  }, [len, slots])

  // Also runs when a pane is added or taken away (the chart is drawn anew): the reader's window is kept then
  const onChartReady = (chart) => {
    rememberChart(chartId, chart)      // before the window is set: that drawing is the first one with dates
    const n = chart.getOption().xAxis[0].data.length
    const [from, to] = visibleWindow(n, zoom.current, slots, firstSlot(n, slots))
    zoom.current = { from, to, len: n }
    setSpan([from, to])
    chart.dispatchAction({ type: 'dataZoom', startValue: from, endValue: to })
    fitScale(chart)
  }
  const onEvents = useMemo(() => ({
    datazoom: (_e, chart) => {
      const o = chart.getOption()
      const z = o.dataZoom?.[0]
      if (!z || !isNum(z.startValue) || !isNum(z.endValue)) return
      const n = o.xAxis[0].data.length
      zoom.current = { from: z.startValue, to: z.endValue, len: n }
      setSpan((was) => (was && was[0] === z.startValue && was[1] === z.endValue ? was : [z.startValue, z.endValue]))
      fitScale(chart, o)
    },
    updateAxisPointer: (e) => {
      const i = e.axesInfo?.find((a) => a.axisDim === 'x')?.value
      setHover(isNum(i) ? i : null)
    },
    globalout: () => setHover(null),
  }), [fitScale])

  // The candle the row describes: under the pointer, else the last one in view
  const inView = (i) => i !== null && i >= 0 && i < len
  const edge = span && span[1] < len - 1 ? span[1] : null     // null while the newest candle is in view
  const at = !ok ? -1 : inView(hover) ? hover : inView(edge) ? edge : len - 1
  const row = at >= 0 ? rows[at] : null
  const prev = at > 0 ? rows[at - 1][4] : null
  const chg = row && isNum(prev) && prev > 0 ? row[4] - prev : null
  const pct = chg !== null ? (chg / prev) * 100 : null
  const forming = merged.live && at === len - 1 && live?.market_status === 'open'
  const cell = (label, v) => <span className="f"><i>{label}</i>{row ? fmtPrice(v, lang, Math.max(2, priceDigits(v))) : DASH}</span>
  const money = (v) => (isNum(v) ? fmtPrice(v, lang, Math.max(2, priceDigits(v))) : DASH)
  const small = (v) => fmtSigned(v, lang, row && Math.abs(row[4]) < 5 ? 3 : 2)
  const figure = (label, text) => <span className="v">{label ? <i>{label}</i> : null}{text}</span>
  const L = paneLayout(pane)

  // What each indicator is, and what it says on the candle the row above describes
  const gap = lang === 'zh' || lang === 'ja' ? '' : ' '
  const picked = parseRule(rule)
  const ruleName = (r) => {
    const p = parseRule(r)
    return p.strategy === 'ma' ? fill(S.kMarksMa, { a: p.fast, b: p.slow }) : p.strategy === 'boll' ? S.kBoll : p.strategy.toUpperCase()
  }
  const ruleText = !picked ? '' : picked.strategy === 'ma' ? fill(S.kRuleMa, { a: picked.fast, b: picked.slow })
    : { rsi: S.kRuleRsi, macd: S.kRuleMacd, boll: S.kRuleBoll }[picked.strategy]
  // The candles in view; the window can start in the empty room before a short history (index below 0)
  const firstIn = span ? Math.max(0, span[0]) : null
  const lastIn = span && span[1] >= 0 ? span[1] : null
  // Marks can all lie outside the stretch on screen (a 50/200 crossing is rare): say so instead of showing nothing
  const shown = (list) => (span && rows[firstIn] && rows[lastIn]
    ? list.filter(([d]) => d >= rows[firstIn][0] && d <= rows[lastIn][0]).length : list.length)
  const marked = trades ? trades.buys.length + trades.sells.length : 0
  // The stretch on screen, for "explain this stretch": the first session of its first candle to the last of its last
  const first = ok && span && lastIn !== null ? rows[firstIn] : null
  const last = ok && span && lastIn !== null ? rows[lastIn] : null
  const outcome = !tested ? '' : [
    fill(S.kMarksCount, { from: tested.dates?.[0], to: tested.dates?.[tested.dates.length - 1], n: tested.total_trades }),
    fill(S.kMarksMoney, { rule: fmtSignedPct(tested.total_return, lang, 1), hold: fmtSignedPct(tested.hold_return, lang, 1) }),
    tested.open_position ? S.kMarksHolding : S.kMarksCash,
    ...(!marked ? [S.kMarksNoTrades] : shown(trades.buys) + shown(trades.sells) === 0 ? [S.kMarksOffScreen] : []),
  ].join(gap)
  const notes = []
  if (bollOn) {
    const [hi, lo] = [bands?.up[at], bands?.lo[at]]
    const where = !row || !isNum(hi) ? '' : row[4] > hi ? S.kBollAbove : row[4] < lo ? S.kBollBelow : S.kBollIn
    notes.push(['boll', S.kBollNote + (where ? gap + where : '')])
  }
  if (pane === 'macd') {
    const [dif, dea] = [ind?.dif[at], ind?.dea[at]]
    const where = !isNum(dif) || !isNum(dea) || dif === dea ? '' : dif > dea ? S.kMacdAbove : S.kMacdBelow
    notes.push(['macd', S.kMacdNote + (where ? gap + where : '')])
  }
  if (pane === 'rsi') {
    const v = ind?.[at]
    const where = !isNum(v) ? '' : fill(v > 70 ? S.kRsiHigh : v < 30 ? S.kRsiLow : S.kRsiMid, { v: fmtPrice(v, lang, 1) })
    notes.push(['rsi', S.kRsiNote + (where ? gap + where : '')])
  }

  return (
    <>
      <div className="qs-k-read">
        <span className="d">{row ? barDate(row, interval, lang) : DASH}{forming && <em>{S.kInProgress}</em>}</span>
        {cell(S.kOpen, row?.[1])}{cell(S.kHigh, row?.[2])}{cell(S.kLow, row?.[3])}{cell(S.kClose, row?.[4])}
        <span className="f" style={{ color: changeColor(chg) }}>
          {chg !== null ? `${fmtSigned(chg, lang, Math.abs(row[4]) < 5 ? 3 : 2)} (${fmtSignedPct(pct, lang)})` : DASH}
        </span>
        <span className="f"><i>{S.kVol}</i>{row && isNum(row[5]) ? fmtCompact(row[5], lang) : DASH}</span>
      </div>
      <div className="qs-k-ma" role="group" aria-label={S.kMaGroup}>
        {(ok ? lines : MA_PERIODS.map((n) => ({ n, values: [], color: 'var(--border-glow)', has: false }))).map(({ n, values, color, has }) => {
          const v = at >= 0 ? values[at] : null
          return (
            <button key={n} type="button" aria-pressed={has && !hidden.has(n)} disabled={!ok || !has} onClick={() => toggle(n)}>
              <span className="sw" style={{ '--c': color }} aria-hidden="true" />
              <span className="n">MA{n}</span>
              <span className="v">{isNum(v) ? fmtPrice(v, lang, Math.max(2, priceDigits(v))) : DASH}</span>
            </button>
          )
        })}
      </div>
      <div className="qs-k-ma qs-k-ind" role="group" aria-label={S.kIndGroup}>
        <button type="button" aria-pressed={bollOn} disabled={!ok} onClick={toggleBoll}>
          <span className="sw dash" style={{ '--c': colors.band }} aria-hidden="true" />
          <span className="n">{S.kBoll}</span>
          {bollOn && figure(S.kBollUp, money(bands?.up[at]))}
          {bollOn && figure(S.kBollLo, money(bands?.lo[at]))}
        </button>
        <button type="button" aria-pressed={pane === 'macd'} disabled={!ok} onClick={() => togglePane('macd')}>
          <span className="sw" style={{ '--c': colors.ink }} aria-hidden="true" />
          <span className="n">MACD</span>
          {pane === 'macd' && (
            <>
              {figure(S.kMacdDif, small(ind?.dif[at]))}
              <span className="sw" style={{ '--c': colors.slow }} aria-hidden="true" />
              {figure(S.kMacdDea, small(ind?.dea[at]))}
              {figure(S.kMacdHist, small(ind?.hist[at]))}
            </>
          )}
        </button>
        <button type="button" aria-pressed={pane === 'rsi'} disabled={!ok} onClick={() => togglePane('rsi')}>
          <span className="sw" style={{ '--c': colors.ink }} aria-hidden="true" />
          <span className="n">RSI</span>
          {pane === 'rsi' && figure('', isNum(ind?.[at]) ? fmtPrice(ind[at], lang, 1) : DASH)}
        </button>
        <label className="qs-k-marks">
          <span>{S.kMarks}</span>
          <select value={rule || ''} disabled={!ok} onChange={(e) => setMarks(e.target.value || null)}>
            <option value="">{S.kMarksNone}</option>
            {RULES.map((r) => <option key={r} value={r}>{ruleName(r)}</option>)}
          </select>
        </label>
      </div>
      <div ref={boxRef} className={`qs-chart is-k${pane ? ' has-pane' : ''}`}>
        {ok && option && (
          <>
            {/* A pane more or less is a different chart: it is drawn anew, on the window the reader had */}
            <ReactECharts
              key={pane || 'plain'} ref={chartRef} option={option} style={{ height: '100%', width: '100%' }} opts={{ renderer: 'canvas' }}
              onChartReady={onChartReady} onEvents={onEvents}
            />
            <span className="qs-k-pane" style={{ bottom: L.volume.bottom + VOLUME_H + 1 }} aria-hidden="true">{S.kVol}</span>
            {pane && <span className="qs-k-pane" style={{ bottom: L.ind.bottom + PANE_H + 1 }} aria-hidden="true">{PANE_TITLE[pane]}</span>}
          </>
        )}
        {!ok && k.loading && <div className="qp-skel" style={{ position: 'absolute', inset: 0 }} aria-hidden="true" />}
        {!ok && !k.loading && <div className="qs-chart-msg">{k.error ? S.chartLoadError : S.chartEmpty}</div>}
      </div>
      {picked && (
        <p className="qs-k-tested" aria-live="polite">
          {ruleText}{gap}
          {!daily ? S.kMarksDaily : tested ? outcome
            : bt.error ? (isShortHistory(bt.error.body) ? shortHistoryText(bt.error.body, lang) : S.kMarksError) : S.kMarksLoading}
          {daily && tested && <>{' '}<button type="button" className="qp-link" onClick={() => openView('backtest')}>{S.kMarksMore}</button></>}
        </p>
      )}
      <ChartStory code={code} lang={lang} from={first ? first[0] : null} to={last ? last[6] || last[0] : null} />
      <p className="qp-note">{S.kNote}{picked && daily ? gap + S.kMarksHow : ''}</p>
      {notes.map(([key, text]) => <p key={key} className="qp-note">{text}</p>)}
    </>
  )
}
