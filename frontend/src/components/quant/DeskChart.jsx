import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import ReactECharts from '../../lib/echarts'
import useThemeStore from '../../store/themeStore'
import { DASH, changeColor, fmtCompact, fmtDate, fmtPrice, fmtShortDate, fmtSignedPct, isNum } from '../quotepage/format'
import { firstSlot, forgetChart, rememberChart } from '../quotepage/klineLook'
import './deskChart.css'
import { buildOption, inkIndex, paneColors, slotColors } from './deskChartOption'
import { OPENING, SIZE, layout, priceDecimals, shortNumber, windowFor } from './deskChartLayout'
import {
  DEFAULT_PICKS, addPick, changeParams, cleanInst, overlaysOf, panesOf, pickKey, pickLabel, removePick, requestOf, sanitize,
} from './deskPicks'
import { chartText, paramLabel } from './chartText'
import IndicatorLibrary from './IndicatorLibrary'
import LevelsPanel from './LevelsPanel'
import { levelText } from './levelText'

// The desk's chart view (/admin/quant?view=chart): candles of a US stock, a futures contract or a coin, with
// indicators from the library computed on the server (/api/admin/quant/bars and /indicators). What is on the
// chart is kept in this browser; the instrument and the candle length are in the address.

const INTERVALS = ['1d', '1wk', '1mo']
const LAST_KEY = 'bfs_desk_chart'
const PICKS_KEY = 'bfs_desk_picks'
const LEVELS_KEY = 'bfs_desk_levels'
const read = (key) => { try { return JSON.parse(localStorage.getItem(key) || 'null') } catch { return null } }
const write = (key, v) => { try { localStorage.setItem(key, JSON.stringify(v)) } catch { /* private mode */ } }

function barDate(row, interval, lang) {
  if (interval === '1mo') return fmtDate(row[0], lang, { year: 'numeric', month: 'long' })
  if (interval === '1wk' && row[6] && row[6] !== row[0]) return `${fmtShortDate(row[0], lang)} – ${fmtDate(row[6], lang)}`
  return fmtDate(row[6] || row[0], lang)
}

// Settings of the pick the reader opened: one number box per parameter, and the way to take it off the chart
function PickEditor({ T, zh, pick, spec, reason, onApply, onRemove, error }) {
  const [typed, setTyped] = useState(() => pick.params.map(String))
  const submit = (e) => { e.preventDefault(); onApply(typed) }
  return (
    <div className="dc-edit" role="group" aria-label={T.editOf(pickLabel(pick, spec, zh))}>
      <div className="top">
        <h4>{zh ? spec.zh : spec.en}</h4>
        <span className="where">{T.where[spec.pane]}</span>
        <button type="button" className="dc-quiet" onClick={onRemove}>{T.remove}</button>
      </div>
      <p className="desc">{zh ? spec.zh_d : spec.en_d}</p>
      {reason && <p className="dc-bad">{T.notHere[reason] || T.notHereShort}</p>}
      {spec.params.length > 0 && (
        <form onSubmit={submit}>
          {spec.params.map((p, i) => (
            <label key={p.key}>
              <span>{paramLabel(T, spec.id, p.key)}</span>
              <input type="number" inputMode="decimal" min={p.min} max={p.max} step={p.int ? 1 : 'any'} value={typed[i]}
                onChange={(e) => setTyped((was) => was.map((v, k) => (k === i ? e.target.value : v)))} />
              <i>{T.range(p.min, p.max)}</i>
            </label>
          ))}
          <button type="submit" className="dc-btn">{T.apply}</button>
        </form>
      )}
      {error && <p className="dc-bad" role="alert">{T.same}</p>}
    </div>
  )
}

export default function DeskChart({ lang, token }) {
  const zh = lang === 'zh'
  const T = chartText(zh)
  const LT = levelText(zh)
  const theme = useThemeStore((s) => s.theme)
  const [params, setParams] = useSearchParams()
  const [last] = useState(() => read(LAST_KEY) || {})
  const inst = cleanInst(params.get('inst')) || cleanInst(last.inst) || 'us:SPY'
  const interval = INTERVALS.includes(params.get('iv')) ? params.get('iv') : INTERVALS.includes(last.iv) ? last.iv : '1d'
  const [kind, code] = inst.split(':')
  const go = useCallback((next) => {
    setParams((prev) => {
      const p = new URLSearchParams(prev)
      p.set('view', 'chart')
      p.set('inst', next.inst || inst)
      p.set('iv', next.iv || interval)
      return p
    }, { replace: true })
  }, [setParams, inst, interval])
  useEffect(() => { write(LAST_KEY, { inst, iv: interval }) }, [inst, interval])

  const api = useCallback(async (path, signal) => {
    const r = await fetch(`/api/admin/quant/${path}`, { headers: { Authorization: `Bearer ${token}` }, cache: 'no-store', signal })
    if (!r.ok) {
      const err = new Error(`HTTP ${r.status}`)
      err.status = r.status
      try { err.code = (await r.json())?.detail?.code } catch { /* no body */ }
      throw err
    }
    return r.json()
  }, [token])

  // What can be opened and the indicator list, once
  const [cat, setCat] = useState(null)
  const [catError, setCatError] = useState(false)
  const [catTry, setCatTry] = useState(0)
  const [picks, setPicks] = useState(null)
  useEffect(() => {
    const ctl = new AbortController()
    api('markets', ctl.signal).then((j) => {
      const byId = Object.fromEntries(j.indicators.map((s) => [s.id, s]))
      setCat({ ...j, byId })
      setPicks(sanitize(read(PICKS_KEY) || DEFAULT_PICKS, byId))
      setCatError(false)
    }).catch((e) => { if (e.name !== 'AbortError') setCatError(true) })
    return () => ctl.abort()
  }, [api, catTry])
  const change = (next) => { setPicks(next); write(PICKS_KEY, next) }

  // The bars of the instrument on show. `again` asks for them once more (retry, or the bars moved on)
  const barsKey = `${inst}|${interval}`
  const [bars, setBars] = useState({ key: null, data: null, error: null })
  const [again, setAgain] = useState(0)
  useEffect(() => {
    const ctl = new AbortController()
    api(`bars?inst=${encodeURIComponent(inst)}&interval=${interval}`, ctl.signal)
      .then((data) => setBars({ key: `${inst}|${interval}`, data, error: null, round: again }))
      .catch((error) => { if (error.name !== 'AbortError') setBars({ key: `${inst}|${interval}`, data: null, error, round: again }) })
    return () => ctl.abort()
  }, [api, inst, interval, again])
  const current = bars.key === barsKey
  const data = current ? bars.data : null
  const rows = useMemo(() => data?.bars || [], [data])
  const ok = rows.length > 1
  const failed = current && !ok                       // answered, and there is nothing to draw
  // no such instrument (or a history too short to draw): trying again would not help
  const missing = failed && (Boolean(data) || bars.error?.code === 'no_data' || bars.error?.code === 'bad_instrument')
  const stamp = data?.stamp || null

  // The picked indicators on those bars. An answer made on other bars (its stamp differs: the source added a bar
  // in between) is not drawn: the bars are read again and the indicators asked for again, twice at most. If the
  // two still disagree the indicators are reported as not computed, so the page can never ask in a loop.
  const request = picks ? requestOf(picks) : ''
  const [ind, setInd] = useState({ stamp: null, lines: {}, failed: false })
  const rereads = useRef({ key: null, n: 0 })
  const round = bars.round
  useEffect(() => {
    if (!stamp || !request) return undefined
    const ctl = new AbortController()
    const key = `${inst}|${interval}`
    api(`indicators?inst=${encodeURIComponent(inst)}&interval=${interval}&ind=${encodeURIComponent(request)}`, ctl.signal)
      .then((j) => {
        if (j.stamp !== stamp) {
          const r = rereads.current.key === key ? rereads.current : { key, n: 0 }
          rereads.current = { key, n: r.n + 1 }
          if (r.n < 2) setAgain((n) => n + 1)
          else setInd((was) => ({ ...was, failed: true }))
          return
        }
        rereads.current = { key, n: 0 }
        setInd({ stamp, lines: Object.fromEntries(j.indicators.map((x) => [x.key, x.lines])), failed: false })
      })
      .catch((e) => { if (e.name !== 'AbortError') setInd((was) => ({ ...was, failed: true })) })
    return () => ctl.abort()
  }, [api, inst, interval, request, stamp, round])
  const linesOf = (key) => (ind.stamp === stamp && ind.lines[key]) || {}

  // Support and resistance of those bars (services/levels.py), when the reader has them switched on. As with the
  // indicators, an answer worked out on other bars is not drawn: the bars are read again, twice at most.
  const [showLevels, setShowLevels] = useState(() => read(LEVELS_KEY) !== false)
  const flipLevels = () => setShowLevels((was) => { write(LEVELS_KEY, !was); return !was })
  const [lv, setLv] = useState({ key: null, data: null, failed: false })
  const [lvTry, setLvTry] = useState(0)
  const lvRereads = useRef({ key: null, n: 0 })
  const lvKey = `${barsKey}|${stamp}`
  useEffect(() => {
    if (!stamp || !showLevels) return undefined
    const ctl = new AbortController()
    const series = `${inst}|${interval}`
    const key = `${series}|${stamp}`
    api(`levels?inst=${encodeURIComponent(inst)}&interval=${interval}`, ctl.signal)
      .then((j) => {
        if (j.stamp !== stamp) {
          const r = lvRereads.current.key === series ? lvRereads.current : { key: series, n: 0 }
          lvRereads.current = { key: series, n: r.n + 1 }
          if (r.n < 2) setAgain((n) => n + 1)
          else setLv({ key, data: null, failed: true })
          return
        }
        lvRereads.current = { key: series, n: 0 }
        setLv({ key, data: j, failed: false })
      })
      .catch((e) => { if (e.name !== 'AbortError') setLv({ key, data: null, failed: true }) })
    return () => ctl.abort()
  }, [api, inst, interval, stamp, showLevels, lvTry, round])
  const levelsView = showLevels && lv.key === lvKey ? lv.data : null
  const levelsStatus = lv.key !== lvKey ? 'loading' : lv.failed ? 'failed' : 'ok'
  // What the chart draws of them: every listed level, the nearest of each side told apart, and the control line
  const marks = useMemo(() => {
    if (!levelsView?.atr) return null
    const res = levelsView.levels.filter((v) => v.side === 'resistance')
    const sup = levelsView.levels.filter((v) => v.side === 'support')
    const near = [res[res.length - 1], sup[0]]
    return {
      control: isNum(levelsView.control) ? levelsView.control : null,
      lines: levelsView.levels.map((v) => ({ price: v.price, lo: v.lo, hi: v.hi, side: v.side, near: near.includes(v) })),
    }
  }, [levelsView])

  // Which picks this instrument can have (volume indicators need volume, two of them need it in money)
  const can = useMemo(() => ({ volume: Boolean(data?.volume), money: Boolean(data?.money_volume) }), [data])
  const reasonOf = useCallback((spec) => (!data || !spec ? null
    : spec.money && can.volume && !can.money ? 'needs_money_volume' : spec.volume && !can.volume ? 'needs_volume' : null), [data, can])
  const drawn = useMemo(() => {
    if (!picks || !cat) return { overlays: [], panes: [] }
    const use = (p) => ({ key: pickKey(p), spec: cat.byId[p.id], slot: p.slot, lines: (ind.stamp === stamp && ind.lines[pickKey(p)]) || {} })
    const able = (p) => cat.byId[p.id] && !reasonOf(cat.byId[p.id])
    return { overlays: overlaysOf(picks).filter(able).map(use), panes: panesOf(picks).filter(able).map(use) }
  }, [picks, cat, ind, stamp, reasonOf])

  // The chart. It is drawn anew when what it is made of changes (an indicator more or less, another instrument);
  // the window the reader was looking at is put back then, and kept through every other update.
  const chartRef = useRef(null)
  const zoom = useRef(null)            // { key, from, to, len }
  const [span, setSpan] = useState(null)
  const [hover, setHover] = useState(null)
  const hasVolume = can.volume
  const made = `${barsKey}|${hasVolume ? 'v' : ''}|${drawn.overlays.map((o) => `${o.key}@${o.slot}`).join(';')}|${drawn.panes.map((p) => p.key).join(';')}`
  const len = rows.length
  const chartId = useId()              // names this chart for the date-label rule (quotepage/klineLook.js)
  useEffect(() => () => forgetChart(chartId), [chartId])
  // Room for the opening window's candles: a short history keeps their width (klineLook.js firstSlot)
  const openSlots = OPENING[interval] || 160
  const option = useMemo(() => (ok ? buildOption({
    rows, interval, lang, theme, hasVolume, overlays: drawn.overlays, panes: drawn.panes, chartId, levels: marks, openSlots,
  }) : null), [ok, rows, interval, lang, theme, hasVolume, drawn, chartId, marks, openSlots])
  // Runs each time the chart is drawn anew: the window the reader had on this instrument, else the latest bars
  const place = (chart) => {
    rememberChart(chartId, chart)      // before the window is set: that drawing is the first one with dates
    const z = zoom.current && zoom.current.key === barsKey ? zoom.current : null
    const [from, to] = windowFor(len, z, openSlots, firstSlot(len, openSlots))
    zoom.current = { key: barsKey, from, to, len }
    setSpan([from, to])
    chart.dispatchAction({ type: 'dataZoom', startValue: from, endValue: to })
  }
  // When a bar is added and the reader was at the right edge, the window moves on with it
  useEffect(() => {
    const chart = chartRef.current?.getEchartsInstance?.()
    const z = zoom.current
    if (!chart || !z || z.key !== barsKey || z.len === len || len < 2) return
    const [from, to] = windowFor(len, z, 0, firstSlot(len, openSlots))
    zoom.current = { key: barsKey, from, to, len }
    chart.dispatchAction({ type: 'dataZoom', startValue: from, endValue: to })
  }, [len, barsKey, openSlots])
  const onEvents = useMemo(() => ({
    datazoom: (_e, chart) => {
      const o = chart.getOption()
      const z = o.dataZoom?.[0]
      if (!z || !isNum(z.startValue) || !isNum(z.endValue) || !zoom.current) return
      zoom.current = { ...zoom.current, from: z.startValue, to: z.endValue, len: o.xAxis[0].data.length }
      setSpan((was) => (was && was[0] === z.startValue && was[1] === z.endValue ? was : [z.startValue, z.endValue]))
    },
    updateAxisPointer: (e) => {
      const i = e.axesInfo?.find((a) => a.axisDim === 'x')?.value
      setHover(isNum(i) ? i : null)
    },
    globalout: () => setHover(null),
  }), [])

  // The candle the read-out describes: under the pointer, else the last one in view
  const inView = (i) => i !== null && i >= 0 && i < len
  const edge = span && span[1] < len - 1 ? span[1] : null
  const at = !ok ? -1 : inView(hover) ? hover : inView(edge) ? edge : len - 1
  const row = at >= 0 ? rows[at] : null
  const prev = at > 0 ? rows[at - 1][4] : null
  const chg = row && isNum(prev) && prev > 0 ? row[4] - prev : null
  const pct = chg !== null ? (chg / prev) * 100 : null
  // US stocks are written the usual way (cents, four decimals under a dollar); a contract or a coin with the
  // decimals its own prices use
  const own = useMemo(() => (kind === 'us' ? null : priceDecimals(rows)), [kind, rows])
  const digitsOf = (v) => own ?? (Math.abs(v) < 1 ? 4 : 2)
  const money = (v) => (isNum(v) ? fmtPrice(v, lang, digitsOf(v)) : DASH)
  // +35.30 / −1,923.12: the day's change, written like the prices beside it
  const signed = (v, like) => `${v > 0 ? '+' : v < 0 ? '−' : ''}${fmtPrice(Math.abs(v), lang, digitsOf(like))}`
  const figure = (v) => shortNumber(v, (x) => fmtCompact(x, lang))
  const cell = (label, v) => <span className="f"><i>{label}</i>{row ? money(v) : DASH}</span>

  // Settings of one pick, opened from its chip
  const [open, setOpen] = useState(null)             // the key of the pick whose settings are open
  const [clash, setClash] = useState(false)
  const openPick = picks?.find((p) => pickKey(p) === open) || null
  const add = (spec, given) => {
    const res = addPick(picks, spec, given)
    if (!res.error) change(res.picks)
    setClash(false)
    if (res.key) setOpen(res.key)
  }
  const apply = (typed) => {
    const res = changeParams(picks, open, cat.byId[openPick.id], typed)
    setClash(res.error === 'same')
    if (!res.error) { change(res.picks); setOpen(res.key) }
  }
  const remove = (key) => { change(removePick(picks, key)); setOpen(null); setClash(false) }

  // Picking what to look at
  const [ticker, setTicker] = useState('')
  const openTicker = (e) => {
    e.preventDefault()
    const next = cleanInst(`us:${ticker.trim()}`)
    if (next) { go({ inst: next }); setTicker('') }
  }
  const market = (k) => {
    if (k === kind) return
    go({ inst: k === 'us' ? 'us:SPY' : k === 'fut' ? 'fut:GC' : 'crypto:BTC' })
  }

  const L = layout(hasVolume, drawn.panes.length)
  const slots = slotColors()                         // read on every render, so they follow the theme
  const inks = paneColors()
  const name = data ? (zh ? data.zh : data.en) : code
  const notes = !data ? [] : [
    data.stale && T.stale(data.fetched_at.replace('T', ' ').replace('Z', ' UTC')),
    [
      T.src[kind],
      T.aggregated[interval],
      data.forming && (interval === '1d' ? T.last['1d'][kind] : T.last[interval]),
    ].filter(Boolean).join(zh ? '' : ' '),
    // counted in days, out of the daily bars the chart is built from (weeks and months too)
    data.repaired_opens > 0 && data.days > 0 && T.repaired(data.repaired_opens, ((data.repaired_opens / data.days) * 100).toFixed(1)),
    kind === 'fut' && !data.volume && T.noVolume,
    data.trimmed && T.trimmed(data.from),
  ].filter(Boolean)

  return (
    <div className="dc">
      <div className="dc-col">
      <section className="qp-card dc-main" aria-label={T.views.chart}>
        <div className="dc-bar">
          <div className="qp-seg" role="group" aria-label={T.marketLabel}>
            {['us', 'fut', 'crypto'].map((k) => <button key={k} type="button" aria-pressed={kind === k} onClick={() => market(k)}>{T.market[k]}</button>)}
          </div>
          {kind === 'us' && (
            <form className="dc-ticker" onSubmit={openTicker}>
              <label>
                <span className="sr-only">{T.ticker}</span>
                <input value={ticker} placeholder={T.tickerPh} autoComplete="off" spellCheck="false" maxLength={10}
                  onChange={(e) => setTicker(e.target.value.toUpperCase().replace(/[^A-Z0-9.-]/g, ''))} />
              </label>
              <button type="submit" className="dc-go" disabled={!cleanInst(`us:${ticker.trim()}`)}>{T.open}</button>
            </form>
          )}
          {kind === 'fut' && cat && (
            <label className="dc-select">
              <span className="sr-only">{T.pickFut}</span>
              <select value={inst} onChange={(e) => go({ inst: e.target.value })}>
                {cat.futures.map((g) => (
                  <optgroup key={g.group} label={zh ? g.zh : g.en}>
                    {g.items.map((f) => <option key={f.inst} value={f.inst}>{zh ? f.zh : f.en} ({f.code})</option>)}
                  </optgroup>
                ))}
              </select>
            </label>
          )}
          {kind === 'crypto' && cat && (
            <label className="dc-select">
              <span className="sr-only">{T.pickCoin}</span>
              <select value={inst} onChange={(e) => go({ inst: e.target.value })}>
                {cat.crypto.map((c) => <option key={c.inst} value={c.inst}>{zh ? c.zh : c.en} ({c.code})</option>)}
              </select>
            </label>
          )}
          <div className="qp-seg dc-iv" role="group" aria-label={T.intervalLabel}>
            {INTERVALS.map((iv) => <button key={iv} type="button" aria-pressed={interval === iv} onClick={() => go({ iv })}>{T.interval[iv]}</button>)}
          </div>
        </div>
        {kind === 'us' && cat && (
          <div className="dc-examples">
            {cat.us.examples.map((s) => <button key={s} type="button" className="dc-quiet" aria-pressed={code === s} onClick={() => go({ inst: `us:${s}` })}>{s}</button>)}
          </div>
        )}

        <div className="dc-title">
          <h3>{name}{name !== code && <span>{code}</span>}</h3>
          {data && <p>{T.unit(zh ? data.unit_zh : data.unit_en)}</p>}
          <label className="dc-check"><input type="checkbox" checked={showLevels} onChange={flipLevels} />{LT.toggle}</label>
        </div>
        {!failed && (
          <div className="dc-read">
            <span className="d">{row ? barDate(row, interval, lang) : DASH}{data?.forming && at === len - 1 && <em>{T.forming}</em>}</span>
            {cell(T.o, row?.[1])}{cell(T.h, row?.[2])}{cell(T.l, row?.[3])}{cell(T.c, row?.[4])}
            <span className="f" style={{ color: changeColor(chg) }}>
              {chg !== null ? `${signed(chg, row[4])} (${fmtSignedPct(pct)})` : DASH}
            </span>
            {hasVolume && <span className="f"><i>{T.vol}</i>{row && isNum(row[5]) ? fmtCompact(row[5], lang) : DASH}</span>}
          </div>
        )}

        <div className="dc-picks" role="group" aria-label={T.picksLabel}>
          {picks && cat && [...overlaysOf(picks), ...panesOf(picks)].map((p) => {
            const key = pickKey(p)
            const spec = cat.byId[p.id]
            const reason = reasonOf(spec)
            const lines = linesOf(key)
            return (
              <button key={key} type="button" className={reason ? 'is-off' : undefined} aria-expanded={open === key}
                aria-label={T.editOf(pickLabel(p, spec, zh))} onClick={() => { setOpen(open === key ? null : key); setClash(false) }}>
                {p.slot !== undefined && <span className="sw" style={{ '--c': slots[p.slot] }} aria-hidden="true" />}
                <span className="n">{pickLabel(p, spec, zh)}</span>
                {reason ? <span className="v">{T.notHereShort}</span> : spec.lines.map((line, i) => {
                  const color = p.slot === undefined && line.style !== 'bars' ? inks[inkIndex(spec, i) % inks.length] : null
                  const v = lines[line.key]?.[at]
                  return (
                    <span className="v" key={line.key}>
                      {color && spec.lines.length > 1 && <span className="sw" style={{ '--c': color }} aria-hidden="true" />}
                      {(zh ? line.zh : line.en) && <i>{zh ? line.zh : line.en}</i>}
                      {p.slot !== undefined ? money(v) : figure(v)}
                    </span>
                  )
                })}
              </button>
            )
          })}
        </div>
        {openPick && cat && (
          <PickEditor key={open} T={T} zh={zh} pick={openPick} spec={cat.byId[openPick.id]} reason={reasonOf(cat.byId[openPick.id])}
            error={clash} onApply={apply} onRemove={() => remove(open)} />
        )}

        <div className="dc-chart" style={{ height: failed ? 180 : L.height }}>
          {ok && (
            <>
              <ReactECharts key={made} ref={chartRef} option={option} style={{ height: '100%', width: '100%' }} opts={{ renderer: 'canvas' }}
                onChartReady={place} onEvents={onEvents} />
              {L.volume && <span className="dc-pane" style={{ top: L.volume.top - SIZE.gap + 3 }} aria-hidden="true">{T.volOf(T.volUnit[data.volume])}</span>}
              {drawn.panes.map((p, i) => (
                <span key={p.key} className="dc-pane" style={{ top: L.panes[i].top - SIZE.gap + 3 }} aria-hidden="true">
                  {pickLabel(picks.find((x) => pickKey(x) === p.key), p.spec, zh)}
                </span>
              ))}
            </>
          )}
          {!ok && !current && <div className="qp-skel" style={{ position: 'absolute', inset: 0 }} role="status" aria-label={T.loading} />}
          {failed && (
            <div className="dc-msg" role="alert">
              <p>{missing ? T.noData(code) : T.failed}</p>
              {!missing && <button type="button" className="dc-btn" onClick={() => { setBars({ key: null, data: null, error: null }); setAgain((n) => n + 1) }}>{T.retry}</button>}
            </div>
          )}
        </div>
        {marks && ok && (
          <p className="lv-key">
            <span><i aria-hidden="true" />{LT.key.level}</span>
            {marks.control !== null && <span><i className="dot" aria-hidden="true" />{LT.key.control}</span>}
          </p>
        )}
        {ind.failed && <p className="dc-bad" role="alert">{T.indFailed}</p>}
        <p className="qp-note">{T.zoomHint}</p>
        {notes.map((t) => <p key={t} className="qp-note">{t}</p>)}
        <p className="qp-note">{T.caution}</p>
      </section>
      {showLevels && ok && (
        <LevelsPanel T={LT} lang={lang} token={token} inst={inst} interval={interval} code={code} status={levelsStatus} view={levelsView}
          onRetry={() => { setLv({ key: null, data: null, failed: false }); setLvTry((n) => n + 1) }} onStale={() => setAgain((n) => n + 1)} />
      )}
      </div>

      {cat && picks && <IndicatorLibrary T={T} zh={zh} catalogue={cat.indicators} categories={cat.categories} picks={picks} can={data ? can : { volume: true, money: true }} onAdd={add} />}
      {!cat && catError && (
        <section className="qp-card dc-lib" aria-label={T.lib}>
          <div className="dc-msg is-inline" role="alert">
            <p>{T.libFailed}</p>
            <button type="button" className="dc-btn" onClick={() => setCatTry((n) => n + 1)}>{T.retry}</button>
          </div>
        </section>
      )}
    </div>
  )
}
