import { useEffect, useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import Icon from '../Icon'
import useThemeStore from '../../store/themeStore'
import { maLineColors } from '../../utils/chartTheme'
import { trackFeature } from '../../utils/analytics'
import useChartChoice from '../quotepage/chartChoice'
import { MA_PERIODS } from '../quotepage/kline'
import { DASH, fmtDate, fmtMoney, fmtPct, fmtPrice, fmtSignedPct, isNum, changeColor } from '../quotepage/format'
import summaryStrings from '../quotepage/summaryStrings'
import TrainChart, { VOLUME_LABEL_BOTTOM } from './TrainChart'
import { KEEP, MIN_FOR_LUCK, axisRange, cleanRounds, leadAverages, roundLuck, share, summarize } from './trainStats'
import trainStrings, { fill, sectorName, sentences } from './trainStrings'
import '../quotepage/quotepage.css'
import '../quotepage/summary.css'
import './train.css'

// K-line training (/kline-training): a hidden stretch of a real stock's history. The reader says whether the
// close ends higher or lower some sessions later, then the candles that followed, the stock and the dates are
// shown. The score is kept in this browser and set beside a coin and "always higher".
//
// The server deals a round without saying what it is (services/kline_training.py) and tells only when asked
// with an answer, so nothing on the page can give the outcome away early.

const STORE = 'bfs_ktrain_v1'
const HORIZONS = [5, 20, 60]
const LISTED = 12                 // answered charts listed in the table
const AVOID = 40                  // stocks of the latest answers that the next chart should not repeat
const AHEAD_FRESH = 12 * 3600e3    // a chart fetched ahead is used within this time (its ticket lasts two days)
const TIMEOUT = 15000             // ms to wait for the server
const REVEAL_MS = 1400            // the candles that followed arrive over this long, whatever their number

function readStore() {
  try {
    const v = JSON.parse(localStorage.getItem(STORE) || 'null') || {}
    return {
      rounds: cleanRounds(v.rounds),
      skipped: Number.isInteger(v.skipped) && v.skipped > 0 ? v.skipped : 0,
      h: HORIZONS.includes(v.h) ? v.h : 20,
    }
  } catch {
    return { rounds: [], skipped: 0, h: 20 }
  }
}

function writeStore(v) {
  try { localStorage.setItem(STORE, JSON.stringify(v)) } catch { /* private mode: the score lasts for this visit */ }
}

// An answer that never arrives must not leave the page waiting for ever: after `ms` the request is given up
// and the page says so
async function getJson(url, ms = TIMEOUT) {
  const gate = new AbortController()
  const timer = setTimeout(() => gate.abort(), ms)
  try {
    const r = await fetch(url, { signal: gate.signal })
    if (!r.ok) throw Object.assign(new Error(`HTTP ${r.status}`), { status: r.status })
    return await r.json()
  } finally {
    clearTimeout(timer)
  }
}

// Fewer candles on a narrow page, so each keeps a readable width
const visibleFor = (width) => (width >= 900 ? 120 : width >= 560 ? 90 : 70)
const reducedMotion = () => typeof window !== 'undefined' && Boolean(window.matchMedia?.('(prefers-reduced-motion: reduce)').matches)

function Arrow({ down }) {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true" style={down ? { transform: 'rotate(180deg)' } : undefined}>
      <path d="M6 2.2 10.6 9.8H1.4Z" fill="currentColor" />
    </svg>
  )
}

function Score({ S, store, lang, onReset }) {
  const sum = useMemo(() => summarize(store.rounds), [store.rounds])
  const [asking, setAsking] = useState(false)
  let luck
  if (sum.n < MIN_FOR_LUCK) luck = fill(S.luckWait, { n: MIN_FOR_LUCK })
  else if (sum.luck === null) luck = S.luckNone
  else {
    const { kind, pct } = roundLuck(sum.luck)
    const said = fill(kind === 'under' ? S.luckUnder : kind === 'over' ? S.luckOver : S.luckAbout, { p: pct })
    luck = sentences([said, S.luckBase, sum.luck >= 0.1 ? S.luckHigh : sum.luck < 0.01 ? S.luckLow : ''], lang)
  }
  return (
    <section className="qp-card" aria-label={S.scoreTitle}>
      <div className="qp-head">
        <h2 className="qp-h">{S.scoreTitle}</h2>
        {store.skipped > 0 && <span className="qp-sub">{fill(S.skipped, { n: store.skipped })}</span>}
      </div>
      {sum.n === 0 ? <p className="kt-line first">{S.scoreEmpty}</p> : (
        <>
          <dl className="kt-strip">
            <div>
              <dt>{S.scoreYou}</dt>
              <dd><b>{share(sum.right, sum.n)}%</b><small>{fill(S.scoreOf, { k: sum.right, n: sum.n })}</small></dd>
            </div>
            <div>
              <dt>{S.scoreCoin}</dt>
              <dd><b>50%</b><small>{S.scoreCoinNote}</small></dd>
            </div>
            <div>
              <dt>{S.scoreAlways}</dt>
              <dd><b>{share(sum.ups, sum.n)}%</b><small>{fill(S.scoreOf, { k: sum.ups, n: sum.n })}</small></dd>
            </div>
          </dl>
          <p className="kt-line">{fill(S.scoreSplit, { g: sum.guessUps, a: sum.bothUp, d: sum.guessDowns, r: sum.bothDown })}</p>
          <p className="kt-line">{luck}</p>
          <div className="kt-reset">
            {asking ? (
              <>
                <span>{fill(S.resetAsk, { n: sum.n })}</span>
                <button type="button" className="qp-link" onClick={() => { setAsking(false); onReset() }}>{S.resetYes}</button>
                <button type="button" className="qp-link" onClick={() => setAsking(false)}>{S.resetNo}</button>
              </>
            ) : <button type="button" className="qp-link" onClick={() => setAsking(true)}>{S.reset}</button>}
          </div>
        </>
      )}
    </section>
  )
}

function History({ S, rounds, lang }) {
  if (!rounds.length) return null
  const rows = rounds.slice(-LISTED).reverse()
  return (
    <section className="qp-card" aria-label={S.historyTitle}>
      <div className="qp-head">
        <h2 className="qp-h">{S.historyTitle}</h2>
        {rounds.length > LISTED && <span className="qp-sub">{fill(S.historyNote, { n: LISTED })}</span>}
      </div>
      <div className="qp-scroll">
        <table className="qp-table">
          <thead>
            <tr><th>{S.colStock}</th><th>{S.colDay}</th><th>{S.colAhead}</th><th>{S.colGuess}</th><th>{S.colEnd}</th><th>{S.colResult}</th></tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={`${r.t}-${r.s}-${r.d}`}>
                <td className="strong"><Link className="kt-sym" to={`/stock/us/${encodeURIComponent(r.s)}`}>{r.s}</Link></td>
                <td>{fmtDate(r.d, lang)}</td>
                <td>{fill(S.sessions, { n: r.h })}</td>
                <td>{r.g === 'u' ? S.higher : S.lower}</td>
                <td style={{ color: changeColor(r.r) }}>{fmtSignedPct(r.r, lang)}</td>
                <td className="strong">{(r.g === 'u') === (r.u === 1) ? S.right : S.wrong}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

export default function KLineTraining({ lang }) {
  const S = trainStrings(lang)
  const K = summaryStrings(lang)
  const theme = useThemeStore((s) => s.theme)
  const hiddenMa = useChartChoice((s) => s.hiddenMa)
  const toggleMa = useChartChoice((s) => s.toggleMa)
  const hidden = useMemo(() => new Set(hiddenMa), [hiddenMa])

  const [store, setStore] = useState(readStore)
  // A chart is asked for by number (want) and what came back carries the number it answers (got). While the two
  // differ the page is loading, so a chart that arrives late for an older request is never shown.
  const [want, setWant] = useState({ seq: 0, h: store.h, notice: null })
  // ask -> checking -> reveal (candles arriving, then the result), or error
  const [got, setGot] = useState({ seq: -1, status: 'error', round: null, answer: null, guess: null, notice: null })
  const [shown, setShown] = useState(0)          // candles revealed so far
  const [hover, setHover] = useState(null)
  const ticket = useRef(0)                        // the number of the latest request
  const ahead = useRef(null)                      // the next chart, fetched while this one is being read
  const latest = useRef(store)
  const root = useRef(null)
  const nextButton = useRef(null)
  const question = useRef(null)
  const toQuestion = useRef(false)              // the next chart should take the keyboard focus

  useEffect(() => { latest.current = store; writeStore(store) }, [store])
  // Another tab of this browser answered a chart: take its score, so neither tab overwrites the other's
  useEffect(() => {
    const onStorage = (e) => { if (e.key === STORE || e.key === null) setStore(readStore()) }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  useEffect(() => {
    let alive = true
    const { seq, h, notice } = want
    const n = visibleFor(root.current?.clientWidth || window.innerWidth)
    const avoid = [...new Set(latest.current.rounds.slice(-AVOID).map((r) => r.s))].join(',')
    const fetchOne = (ms) => getJson(`/api/kline-training/round?h=${h}&n=${n}${avoid ? `&avoid=${encodeURIComponent(avoid)}` : ''}`, ms)
    const kept = ahead.current
    ahead.current = null
    const ready = kept && kept.h === h && kept.n === n && Date.now() - kept.at < AHEAD_FRESH ? kept.promise : null
    // The chart fetched ahead may have failed, or fail while it is waited for. It is asked for once more, in
    // what is left of the same wait: the reader never waits longer than TIMEOUT for one chart.
    const since = Date.now()
    const again = () => {
      const left = TIMEOUT - (Date.now() - since)
      return left > 1000 ? fetchOne(left) : Promise.reject(new Error('timeout'))
    }
    ;(ready ? ready.then((r) => r || again()) : fetchOne())
      .then((round) => {
        if (!alive) return
        setGot({ seq, status: 'ask', round, answer: null, guess: null, notice })
        ahead.current = { h, n, at: Date.now(), promise: fetchOne().catch(() => null) }
      })
      .catch(() => {
        if (alive) setGot({ seq, status: 'error', round: null, answer: null, guess: null, notice: null })
      })
    return () => { alive = false }
  }, [want])

  const here = got.seq === want.seq
  const status = here ? got.status : 'loading'
  const round = here ? got.round : null
  const told = here ? got.answer : null
  const guess = here ? got.guess : null
  const notice = here ? got.notice : want.notice

  const deal = (h, note = null) => {
    const seq = ticket.current + 1
    ticket.current = seq
    setWant({ seq, h, notice: note })
    setShown(0)
    setHover(null)
  }

  const setHorizon = (h) => {
    if (h === store.h) return
    setStore((s) => ({ ...s, h }))
    deal(h)
  }

  const answer = (said) => {
    if (status !== 'ask') return
    const mine = ticket.current
    setGot((v) => ({ ...v, status: 'checking', guess: said, notice: null }))
    getJson(`/api/kline-training/reveal?id=${encodeURIComponent(round.id)}&guess=${said}`)
      .then((a) => {
        if (mine !== ticket.current) return
        const record = {
          t: Date.now(), s: a.symbol, d: a.dates[round.visible - 1], h: round.horizon,
          g: said === 'up' ? 'u' : 'd', u: a.up ? 1 : 0, r: a.change_pct,
        }
        setStore((s) => ({ ...s, rounds: [...s.rounds, record].slice(-KEEP) }))
        setShown(reducedMotion() ? round.horizon : 0)
        setGot((v) => ({ ...v, status: 'reveal', answer: a }))
        trackFeature('kline_training_answer')
      })
      .catch((e) => {
        if (mine !== ticket.current) return
        if (e.status === 410) {
          ahead.current = null                    // fetched at the same time as the one that expired
          deal(round.horizon, S.expired)
        } else setGot((v) => ({ ...v, status: 'ask', guess: null, notice: S.checkError }))
      })
  }

  const skip = () => {
    if (status !== 'ask') return
    setStore((s) => ({ ...s, skipped: s.skipped + 1 }))
    deal(store.h)
  }

  // The candles that followed arrive one after another. How many are drawn follows the clock, not the number of
  // ticks: a slow phone or a tab in the background skips candles instead of taking longer.
  const revealing = status === 'reveal' && round && shown < round.horizon
  useEffect(() => {
    if (!revealing) return undefined
    const all = round.horizon
    const step = REVEAL_MS / all
    const start = performance.now()
    const id = setInterval(() => {
      const due = Math.min(all, Math.max(1, Math.round((performance.now() - start) / step)))
      setShown((n) => Math.max(n, due))
    }, Math.max(25, step))
    return () => clearInterval(id)
  }, [revealing, round])
  const done = status === 'reveal' && !revealing
  useEffect(() => { if (done) nextButton.current?.focus({ preventScroll: true }) }, [done])
  // "Next chart" disappears when it is pressed. If the focus was on it, the question takes it, so a keyboard
  // or screen-reader user is not sent back to the top of the page for every chart.
  const next = () => {
    toQuestion.current = document.activeElement === nextButton.current
    deal(store.h)
  }
  const asking = status === 'ask'
  useEffect(() => {
    if (!asking || !toQuestion.current) return
    toQuestion.current = false
    question.current?.focus({ preventScroll: true })
  }, [asking])

  const future = told?.future
  const rows = useMemo(() => (round ? [...round.bars, ...(future ? future.slice(0, shown) : [])] : []), [round, future, shown])
  const total = round ? round.visible + round.horizon : 0
  const lines = useMemo(() => {
    void theme // colours are re-read when the theme changes
    if (!round) return []
    const ma = leadAverages(round.lead, [...round.bars, ...(future || [])].map((b) => b[3]), MA_PERIODS)
    const colors = maLineColors()
    return MA_PERIODS.map((n) => ({ n, values: ma[n], color: colors[n] }))
  }, [round, future, theme])
  // The scale covers what will be drawn once every candle has arrived, so it does not move while they do
  const [range, volMax] = useMemo(() => {
    if (!round) return [[0, 1], 1]
    const all = [...round.bars, ...(future || [])]
    const values = all.flatMap((b) => [b[1], b[2]])
    lines.forEach(({ n, values: line }) => { if (!hidden.has(n)) values.push(...line.slice(0, all.length)) })
    return [axisRange(values), Math.max(0, ...all.map((b) => b[4] || 0)) * 1.05]
  }, [round, future, lines, hidden])
  const dates = told?.dates || null

  // The candle the row above the chart describes: under the pointer, else the last one drawn
  const at = rows.length ? (hover !== null && hover >= 0 && hover < rows.length ? hover : rows.length - 1) : -1
  const row = at >= 0 ? rows[at] : null
  const before = !row ? null : at > 0 ? rows[at - 1][3] : round.lead[round.lead.length - 1]
  const pct = row && isNum(before) && before > 0 ? (row[3] / before - 1) * 100 : null
  const back = round ? round.visible - 1 - at : 0      // sessions between this candle and the last one shown
  const when = !row ? DASH
    : dates ? fmtDate(dates[at], lang)
      : back === 0 ? S.readNow : back === 1 ? S.readBefore1 : fill(S.readBefore, { n: back })
  const cell = (label, v) => <span className="f"><i>{label}</i>{row ? fmtPrice(v, lang, 2) : DASH}</span>

  const horizon = store.h
  const asked = round ? round.horizon : horizon
  let outcome = null
  if (done) {
    const end = future[future.length - 1][3]
    const text = told.change_pct > 0 ? S.resultUp : told.change_pct < 0 ? S.resultDown : S.resultFlat
    outcome = fill(text, { n: round.horizon, v: fmtPrice(end, lang, 2), pct: fmtPct(Math.abs(told.change_pct), lang) })
  }

  return (
    <div className="kt" ref={root}>
      <header>
        <h1 className="kt-title">{S.title}</h1>
        <p className="kt-intro">{S.intro}</p>
      </header>

      <section className="qp-card" aria-label={S.title}>
        {notice && <p className="kt-notice" role="status">{notice}</p>}

        <div className="qs-k-read">
          <span className="d">{when}</span>
          {cell(K.kOpen, row?.[0])}{cell(K.kHigh, row?.[1])}{cell(K.kLow, row?.[2])}{cell(K.kClose, row?.[3])}
          <span className="f" style={{ color: changeColor(pct) }}>{pct !== null ? fmtSignedPct(pct, lang) : DASH}</span>
        </div>
        <div className="qs-k-ma" role="group" aria-label={K.kMaGroup}>
          {(round ? lines : MA_PERIODS.map((n) => ({ n, values: [], color: 'var(--border-glow)' }))).map(({ n, values, color }) => {
            const v = at >= 0 ? values[at] : null
            return (
              <button key={n} type="button" aria-pressed={!hidden.has(n)} disabled={!round} onClick={() => toggleMa(n)}>
                <span className="sw" style={{ '--c': color }} aria-hidden="true" />
                <span className="n">MA{n}</span>
                <span className="v">{isNum(v) ? fmtPrice(v, lang, 2) : DASH}</span>
              </button>
            )
          })}
        </div>
        <div className="qs-chart is-k">
          {round && (
            <>
              <TrainChart
                rows={rows} total={total} visible={round.visible} lines={lines} hidden={hidden} range={range} volMax={volMax}
                dates={dates} nowLabel={S.now} areaLabel={fill(S.areaLabel, { n: round.horizon })} lang={lang} theme={theme} onHover={setHover}
              />
              <span className="qs-k-pane" style={{ bottom: VOLUME_LABEL_BOTTOM }} aria-hidden="true">{K.kVol}</span>
            </>
          )}
          {status === 'loading' && <div className="qp-skel" style={{ position: 'absolute', inset: 0 }} role="status" aria-label={S.loading} />}
          {status === 'error' && (
            <div className="qs-chart-msg">
              <div>
                <p className="kt-fail">{S.loadError}</p>
                <button type="button" className="qp-btn" onClick={() => deal(horizon)}>{S.retry}</button>
              </div>
            </div>
          )}
        </div>

        {/* The question and, once every candle has arrived, the answer to it take the same line; the buttons stay
            where they are, so one chart after another can be answered without scrolling. */}
        <div className="kt-ask">
          <p className="kt-q" ref={question} tabIndex={-1} role="status" aria-live="polite">
            {done ? (
              <>
                <span className="kt-verdict"><Icon name={told.correct ? 'check' : 'cross'} size={18} />{told.correct ? S.right : S.wrong}</span>
                {' '}
                <span className="kt-then">{outcome}</span>
              </>
            ) : fill(S.question, { n: asked, about: S[`h${asked}Hint`] })}
          </p>
          <div className="kt-row">
            <div className="kt-answers">
              <button type="button" className="kt-answer" disabled={status !== 'ask'} aria-pressed={guess === 'up'} onClick={() => answer('up')}>
                <Arrow />{S.higher}
              </button>
              <button type="button" className="kt-answer" disabled={status !== 'ask'} aria-pressed={guess === 'down'} onClick={() => answer('down')}>
                <Arrow down />{S.lower}
              </button>
              {status === 'ask' && <button type="button" className="qp-link" onClick={skip}>{S.skip}</button>}
              {done && <button type="button" className="qp-btn" ref={nextButton} onClick={next}>{S.next}</button>}
            </div>
            <div className="kt-horizon">
              <span className="kt-lab" id="kt-horizon">{S.horizonLabel}</span>
              <div className="qp-seg" role="group" aria-labelledby="kt-horizon">
                {HORIZONS.map((h) => (
                  <button key={h} type="button" aria-pressed={h === horizon} onClick={() => setHorizon(h)}>{S[`h${h}`]}</button>
                ))}
              </div>
            </div>
          </div>
          {done && (
            <div className="kt-result">
              <p>
                {sentences([
                  fill(S.whoIt, { who: told.name ? `${told.name} (${told.symbol})` : told.symbol }),
                  told.sector ? fill(S.sectorIt, { sector: sectorName(told.sector, lang) }) : '',
                  fill(S.whenIt, {
                    from: fmtDate(dates[0], lang), cut: fmtDate(dates[round.visible - 1], lang), n: round.horizon,
                    to: fmtDate(dates[dates.length - 1], lang), price: fmtMoney(told.price, lang),
                  }),
                ], lang)}{' '}
                <Link className="qp-link" to={`/stock/us/${encodeURIComponent(told.symbol)}`}>{fill(S.openStock, { symbol: told.symbol })}</Link>
              </p>
              <p>{fill(S.resultPath, { max: fmtSignedPct(told.max_pct, lang), min: fmtSignedPct(told.min_pct, lang) })}</p>
            </div>
          )}
        </div>
      </section>

      <Score S={S} store={store} lang={lang} onReset={() => setStore((s) => ({ ...s, rounds: [], skipped: 0 }))} />
      <History S={S} rounds={store.rounds} lang={lang} />

      <section className="qp-card kt-method" aria-label={S.methodTitle}>
        <div className="qp-head"><h2 className="qp-h">{S.methodTitle}</h2></div>
        <p>{S.method1}</p>
        <p>{S.method2}</p>
        <p>{S.method3}</p>
        <p>{S.method4}</p>
      </section>
    </div>
  )
}
