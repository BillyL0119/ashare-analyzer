import { useEffect, useMemo, useState } from 'react'
import ReactECharts from '../../lib/echarts'
import { getPairsIdeas, getPairsLab } from '../../api/stockApi'
import { THEME } from '../../utils/chartHelpers'
import useThemeStore from '../../store/themeStore'
import { pairPct, pairsStrings } from './pairsText'
import PairsEvidence from './PairsEvidence'
import '../factors/factors.css'
import './pairs.css'

// The "Pairs trading" tab of a stock page: pick a second stock, then the three steps of services/pairs.py
// (are they tied together / where is the spread / what did the rule do on data the fit never saw).

const BLUE = '#4f86f7', GOLD = '#d9a441'
const pass = (v) => v === 'strong' || v === 'yes'                 // the cointegration test at the 5% level
const tval = (t) => (t == null ? '—' : `${t < 0 ? '−' : ''}${Math.abs(t).toFixed(2)}`)

function base(dates, extra = {}) {
  return {
    backgroundColor: 'transparent', animation: false,
    grid: { top: 34, right: 18, bottom: 30, left: 52 },
    legend: { top: 2, textStyle: { color: THEME.text, fontSize: 11 } },
    tooltip: { trigger: 'axis', backgroundColor: THEME.tooltipBg, borderColor: THEME.border, textStyle: { color: THEME.tooltipText, fontSize: 12 } },
    xAxis: { type: 'category', data: dates, axisLine: { lineStyle: { color: THEME.border } },
      axisLabel: { color: THEME.text, fontSize: 10, formatter: (v) => v?.slice(0, 7), interval: Math.floor(dates.length / 6) } },
    yAxis: { type: 'value', scale: true, axisLine: { show: false }, splitLine: { lineStyle: { color: THEME.border, opacity: 0.5 } },
      axisLabel: { color: THEME.text, fontSize: 10 } },
    ...extra,
  }
}
const line = (name, data, color, more = {}) => ({ name, type: 'line', data, showSymbol: false, lineStyle: { color, width: 1.6 }, itemStyle: { color }, ...more })

function useCharts({ d, L, nameA, nameB }) {
  const s = d.series
  const split = d.split
  const splitMark = { symbol: 'none', silent: true, lineStyle: { color: THEME.text, type: 'dotted', opacity: 0.6 }, label: { show: false }, data: [{ xAxis: split }] }
  const prices = useMemo(() => base(s.dates, { series: [line(nameA, s.a, BLUE, { markLine: splitMark }), line(nameB, s.b, GOLD)] }), [s, nameA, nameB, split]) // eslint-disable-line react-hooks/exhaustive-deps
  const zOpt = useMemo(() => {
    const r = d.rule
    const h = (y, type) => ({ yAxis: y, lineStyle: { color: THEME.text, type, opacity: type === 'solid' ? 0.55 : 0.4 } })
    const entries = (d.backtest.list || []).map((t) => [t.entry, s.z[t.entry_i]])
    return base(s.dates, {
      series: [
        line('z', s.z, BLUE, {
          markLine: { symbol: 'none', silent: true, label: { show: false },
            data: [h(0, 'solid'), h(r.entry, 'dashed'), h(-r.entry, 'dashed'), h(r.stop, 'dashed'), h(-r.stop, 'dashed')] },
          markArea: { silent: true, itemStyle: { color: THEME.text, opacity: 0.06 }, label: { show: true, color: THEME.text, fontSize: 10, position: 'insideTopLeft' },
            data: [[{ name: L.learnArea, xAxis: s.dates[0] }, { xAxis: split }]] },
        }),
        { name: L.entry, type: 'scatter', data: entries, symbolSize: 8, itemStyle: { color: GOLD } },
      ],
    })
  }, [d, s, split, L])
  const from = d.split_index
  const eqOpt = useMemo(() => base(s.dates.slice(from), {
    series: [line(L.legendRule, s.equity.slice(from), BLUE), line(L.legendHold, s.hold.slice(from), GOLD, { lineStyle: { color: GOLD, width: 1.4, type: 'dashed' } })],
  }), [s, from, L])
  const chart = (title, option, height, note) => (
    <figure className="pl-chart">
      <figcaption>{title}</figcaption>
      <ReactECharts option={option} notMerge style={{ height, width: '100%' }} opts={{ renderer: 'canvas' }} />
      {note && <p className="pl-note">{note}</p>}
    </figure>
  )
  return { prices: chart(L.chartPrices, prices, 240), z: chart(L.chartZ, zOpt, 260, L.bandsNote), equity: chart(L.chartEquity, eqOpt, 240) }
}

function Result({ d, L, nameA, nameB }) {
  const c = useCharts({ d, L, nameA, nameB })
  const b = d.backtest
  const learnEnd = d.series.dates[d.split_index - 1]
  return (
    <>
      <section className="pl-step">
        <h3>{L.step1}</h3>
        <p className="pl-period">{L.learnHalf(d.from, learnEnd)} · {L.testHalf(d.split, d.to)}</p>
        <p className={`pl-verdict is-${d.learn.verdict}`}>{L.verdict[d.learn.verdict](tval(d.learn.adf_t))}</p>
        {d.test.verdict !== 'unknown' && <p className="pl-text">{L.held[pass(d.learn.verdict) ? (pass(d.test.verdict) ? 'both' : 'broke') : (pass(d.test.verdict) ? 'late' : 'neither')](tval(d.test.adf_t))}</p>}
        <p className="pl-text pl-muted">{L.corrNote(d.correlation.toFixed(2))}</p>
        {c.prices}
      </section>

      <section className="pl-step">
        <h3>{L.step2}</h3>
        <dl className="pl-facts">
          <div><dt>{L.facts.corr}</dt><dd>{d.correlation.toFixed(2)}</dd></div>
          <div><dt>{L.facts.beta}</dt><dd>{d.beta.toFixed(2)}</dd><dd className="pl-fact-note">{d.beta > 0 ? L.facts.betaNote(nameA, nameB, d.beta.toFixed(2)) : ''}</dd></div>
          <div><dt>{L.facts.half}</dt><dd>{d.learn.half_life ? L.facts.halfDays(Math.round(d.learn.half_life)) : L.facts.halfNone}</dd></div>
          <div><dt>{L.facts.z}</dt><dd>{d.z_now > 0 ? '+' : ''}{d.z_now.toFixed(2)}</dd><dd className="pl-fact-note">{L.facts.zNote(d.z_now, nameA, nameB)}</dd></div>
        </dl>
        {c.z}
      </section>

      <section className="pl-step">
        <h3>{L.step3}</h3>
        <p className="pl-text pl-muted">{L.rule(d.rule)}</p>
        {!b.tradable ? <p className="pl-verdict is-no">{L.notTradable}</p> : (
          <>
            {!pass(d.learn.verdict) && <p className="pl-verdict is-weak">{L.caution}</p>}
            <p className="pl-text">{L.result(b)}</p>
            <p className="pl-text">{L.result2(b)}</p>
            {c.equity}
            {b.list.length > 0 && (
              <div className="fl-table-wrap">
                <table className="fl-table pl-table">
                  <thead><tr>{L.cols.map((h) => <th key={h} scope="col">{h}</th>)}</tr></thead>
                  <tbody>
                    {[...b.list].reverse().slice(0, 12).map((t) => (
                      <tr key={t.entry}>
                        <td>{L.side[t.side](nameA, nameB)}</td><td>{t.entry}</td><td>{t.exit || '—'}</td><td>{t.days}</td>
                        <td className={t.pnl > 0 ? 'up' : t.pnl < 0 ? 'down' : ''}>{pairPct(t.pnl)}</td><td>{L.reason[t.reason] || ''}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </>
        )}
      </section>

      <section className="pl-step pl-read">
        <h3>{L.readTitle}</h3>
        <ul>{L.read.map((x) => <li key={x}>{x}</li>)}</ul>
      </section>
    </>
  )
}

export default function PairsLab({ stocks, market, lang }) {
  useThemeStore((s) => s.theme)                     // charts are redrawn in the new colours on a theme switch
  const L = pairsStrings(lang)
  const first = stocks?.[0]
  const [pair, setPair] = useState(() => (stocks?.length >= 2 ? [stocks[0].code, stocks[1].code] : null))
  const [typed, setTyped] = useState('')
  const [ideas, setIdeas] = useState({ pairs: [], names: {} })
  const [res, setRes] = useState({ key: '', data: null, error: '' })

  useEffect(() => {
    let live = true
    getPairsIdeas(market).then((r) => { if (live) setIdeas(r.data) }).catch(() => {})
    return () => { live = false }
  }, [market])

  const key = pair ? `${market}|${pair[0]}|${pair[1]}` : ''
  useEffect(() => {
    if (!key) return undefined
    let live = true
    const [, a, b] = key.split('|')
    getPairsLab(market, a, b).then((r) => { if (live) setRes({ key, data: r.data, error: '' }) })
      .catch((e) => {
        const detail = String(e.response?.data?.detail || '')
        const code = detail.startsWith('no_history') ? 'no_history' : L.errors[detail] ? detail : detail === 'unknown symbol' ? 'unknown' : 'failed'
        if (live) setRes({ key, data: null, error: code })
      })
    return () => { live = false }
  }, [key, market]) // eslint-disable-line react-hooks/exhaustive-deps

  const zh = lang === 'zh'
  const nameOf = (code) => {
    const st = (stocks || []).find((s) => s.code === code)
    if (market === 'us') return code
    return ideas.names?.[code]?.[zh ? 'zh' : 'en'] || (st?.name && st.name !== code ? st.name : code)
  }
  const mine = first ? ideas.pairs.filter((p) => p.a === first.code || p.b === first.code) : []
  const partner = (p) => (p.a === first.code ? p.b : p.a)
  const current = res.key === key ? res : { data: null, error: '' }

  return (
    <div className="pl">
      <header className="pl-head">
        <h2>{L.title}</h2>
        <p>{L.sub}</p>
      </header>

      <section className="pl-pick" aria-label={L.pickTitle}>
        {pair && <p className="pl-pair"><b>{nameOf(pair[0])}</b><span aria-hidden="true"> ↔ </span><b>{nameOf(pair[1])}</b>
          <button type="button" className="pl-link" onClick={() => setPair(null)}>{L.change}</button></p>}
        {!pair && (
          <>
            <h3>{L.pickTitle}</h3>
            <p className="pl-muted">{L.pickSub}</p>
            {first && (
              <form className="pl-form" onSubmit={(e) => { e.preventDefault(); const v = typed.trim().toUpperCase(); if (v) setPair([first.code, v]) }}>
                <label htmlFor="pl-other">{L.with(nameOf(first.code))}</label>
                <div className="pl-form-row">
                  <input id="pl-other" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={L.other} autoCapitalize="characters" autoComplete="off" spellCheck="false" />
                  <button type="submit" className="pl-btn" disabled={!typed.trim()}>{L.go}</button>
                </div>
                {mine.length > 0 && <div className="pl-chips">{mine.map((p) => (
                  <button key={partner(p)} type="button" className="pl-chip" onClick={() => setPair([first.code, partner(p)])}>{nameOf(partner(p))}</button>))}</div>}
              </form>
            )}
            {ideas.pairs.length > 0 && (
              <>
                <h4>{L.classics}</h4>
                <div className="pl-chips">{ideas.pairs.map((p) => (
                  <button key={`${p.a}-${p.b}`} type="button" className="pl-chip" onClick={() => setPair([p.a, p.b])}>{nameOf(p.a)} ↔ {nameOf(p.b)}</button>))}</div>
              </>
            )}
          </>
        )}
      </section>

      {pair && !current.data && !current.error && <p className="pl-muted" role="status">{L.loading}</p>}
      {pair && current.error && <p className="pl-error" role="alert">{L.errors[current.error] || L.errors.failed}</p>}
      {pair && current.data && <Result d={current.data} L={L} nameA={nameOf(current.data.a)} nameB={nameOf(current.data.b)} />}
      {market === 'us' && <PairsEvidence lang={lang} onPick={(a, b) => { setPair([a, b]); window.scrollTo({ top: 0, behavior: 'smooth' }) }} />}
      <p className="pl-foot">{L.foot}</p>
    </div>
  )
}
