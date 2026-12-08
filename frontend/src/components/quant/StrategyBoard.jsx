import { useCallback, useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { isNum } from '../quotepage/format'
import './deskChart.css'
import './strategyBoard.css'
import { boardText, drop, one, outside, ret, rho, score, whole, wonShare } from './boardText'

// The desk's strategy board (/admin/quant?view=board): the textbook rules of the report card run on every large
// US stock and every coin of the desk, ranked by what they made a year, and every figure set against luck. All of
// it is worked out on the server (services/strategy_board.py, GET /api/admin/quant/board); this file only lays it
// out. The market is in the address; the order, the rule and the search are kept while the page is open.

const MARKETS = ['us', 'crypto']
const SORTS = ['cagr', 'lead', 'timing']
const PAGE = 50
const SEP = new Set([3, 8, 10])            // the first column of each group of the table

// Where a rule's middle timing sits (0 to 100) beside the range the luck boards give it
function Band({ real, luck }) {
  if (!isNum(real) || !isNum(luck?.lo) || !isNum(luck?.hi)) return null
  return (
    <span className="sb-band">
      <i className="lane" />
      <i className="luck" style={{ left: `${luck.lo}%`, width: `${Math.max(1, luck.hi - luck.lo)}%` }} />
      <i className="mid" />
      <i className="real" style={{ left: `${real}%` }} />
    </span>
  )
}

function Rules({ T, b, m }) {
  const nine = b.of_nine
  return (
    <section className="qp-card" aria-label={T.rulesTitle(b.rules.length)}>
      <div className="qp-head"><div>
        <h3 className="qp-h">{T.rulesTitle(b.rules.length)}</h3>
        <p className="qd-sub">{T.rulesSub}</p>
      </div></div>
      <div className="fl-table-wrap">
        <table className="fl-table dk-table sb-rules">
          <thead><tr>{T.rulesCols(m).map((c, i) => <th key={c || i} scope="col" aria-hidden={c ? undefined : 'true'} className={c ? undefined : 'sb-band-cell'}>{c}</th>)}</tr></thead>
          <tbody>
            {b.by_rule.map((r) => (
              <tr key={r.id}>
                <td><span className="sb-name">{T.rule(r.id)}</span><span className="dk-why">{T.says(r.id)}</span></td>
                <td className="strong">{one(r.median_pct)}</td>
                <td>{isNum(r.luck.lo) ? T.range(one(r.luck.lo), one(r.luck.hi)) : '—'}</td>
                <td className="sb-band-cell" aria-hidden="true"><Band real={r.median_pct} luck={r.luck} /></td>
                <td>{isNum(r.share_beat) ? `${one(r.share_beat)}%` : '—'}</td>
                <td>{r.top100}</td>
                <td>{ret(r.median_cagr)}</td>
                <td>{whole(r.median_time)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="sb-key" aria-hidden="true">
        <span><i className="k-band" />{T.rulesKey.band}</span>
        <span><i className="k-dot" />{T.rulesKey.dot}</span>
        <span><i className="k-mid" />{T.rulesKey.mid}</span>
      </p>
      <p className="qp-note">{T.rulesNote}</p>
      {nine && (
        <>
          <p className="sb-p">{T.nine(b.rules.length)}</p>
          <p className="sb-say">{T.nineBest(nine.best, T.rule(nine.best.id))}{T.nineBestWhere[nine.best.where]}</p>
          <p className="sb-say">{T.nineWorst(nine.worst, T.rule(nine.worst.id))}{T.nineWorstWhere[nine.worst.where]}</p>
        </>
      )}
    </section>
  )
}

function Memory({ T, b }) {
  const mem = b.memory
  const out = outside(mem)
  const share = (v) => (isNum(v) ? `${one(v)}%` : '—')
  const line = (label, x, f) => (
    <tr key={label}>
      <td>{label}</td>
      <td className="strong">{f(x.real)}</td>
      <td>{f(x.luck.median)}</td>
      <td>{isNum(x.luck.lo) ? T.range(f(x.luck.lo), f(x.luck.hi)) : '—'}</td>
      <td>{T.where[x.where]}</td>
    </tr>
  )
  return (
    <section className="qp-card" aria-label={T.memTitle}>
      <div className="qp-head"><h3 className="qp-h">{T.memTitle}</h3></div>
      <p className="sb-p sb-first">{T.memLead(mem.halves)}</p>
      <div className="fl-table-wrap">
        <table className="fl-table dk-table sb-mem">
          <thead><tr>{T.memCols.map((c, i) => <th key={c || i} scope="col">{c}</th>)}</tr></thead>
          <tbody>
            {line(T.memRows.ret, mem.ret, rho)}
            {line(T.memRows.timing, mem.timing, rho)}
            {line(T.memRows.stay(mem.stay.tenth), mem.stay, share)}
          </tbody>
        </table>
      </div>
      <p className="qp-note">{T.memNote}</p>
      {out !== null && <p className="sb-say">{T.memSay(out)}</p>}

      <h4 className="sb-h">{T.decTitle}</h4>
      <div className="fl-table-wrap">
        <table className="fl-table dk-table dk-narrow sb-dec">
          <thead><tr>{T.decCols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
          <tbody>
            {mem.deciles.map((g) => (
              <tr key={g.group}>
                <td>{T.group(g.group, mem.deciles.length)}</td><td>{g.n}</td><td>{ret(g.first)}</td><td>{ret(g.second)}</td><td>{score(g.rank2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="qp-note">{T.decNote}</p>
    </section>
  )
}

export default function StrategyBoard({ lang, token }) {
  const T = boardText(lang === 'zh')
  const [params, setParams] = useSearchParams()
  const market = params.get('market') === 'crypto' ? 'crypto' : 'us'
  const [sort, setSort] = useState('cagr')
  const [rule, setRule] = useState('all')
  const [typed, setTyped] = useState('')
  const [q, setQ] = useState('')                       // what was typed, a moment later
  useEffect(() => {
    const t = setTimeout(() => setQ(typed.trim()), 300)
    return () => clearTimeout(t)
  }, [typed])

  const setMarket = (next) => {
    setTyped('')
    setQ('')
    setParams((prev) => {
      const p = new URLSearchParams(prev)
      p.set('view', 'board')
      if (next === 'crypto') p.set('market', 'crypto')
      else p.delete('market')
      return p
    }, { replace: true })
  }
  // the instrument's candles in the desk's chart view; Back returns to the board
  const openChart = (code) => setParams((prev) => {
    const p = new URLSearchParams(prev)
    p.set('view', 'chart')
    p.set('inst', `${market}:${code}`)
    p.set('iv', '1d')
    p.delete('market')
    return p
  })

  const get = useCallback(async (query, signal) => {
    const r = await fetch(`/api/admin/quant/board?${query}`, { headers: { Authorization: `Bearer ${token}` }, cache: 'no-store', signal })
    if (!r.ok) throw new Error(`HTTP ${r.status}`)
    return r.json()
  }, [token])

  // One page of the board in the order asked for. Each answer also carries the market's summary, which does not
  // depend on the order or the filter: it is kept by market, so changing the order redraws the rows only.
  const query = `market=${market}&sort=${sort}&rule=${encodeURIComponent(rule)}&q=${encodeURIComponent(q)}`
  const [got, setGot] = useState({ query: null, market: null, failed: false, rows: [], total: 0 })
  const [blocks, setBlocks] = useState({})
  const [round, setRound] = useState(0)
  useEffect(() => {
    const ctl = new AbortController()
    get(`${query}&limit=${PAGE}`, ctl.signal)
      .then((j) => {
        setBlocks((was) => ({ ...was, [market]: j }))
        setGot({ query, market, failed: false, rows: j.rows || [], total: j.total || 0 })
      })
      .catch((e) => { if (e.name !== 'AbortError') setGot({ query, market, failed: true, rows: [], total: 0 }) })
    return () => ctl.abort()
  }, [get, query, market, round])

  const b = blocks[market]
  const current = got.query === query
  const rows = got.market === market ? got.rows : []
  const [adding, setAdding] = useState({ busy: false, failed: false })
  const more = async () => {
    setAdding({ busy: true, failed: false })
    try {
      const j = await get(`${query}&limit=${PAGE}&offset=${rows.length}`)
      if (!j.ready || j.built !== b?.built) setRound((n) => n + 1)         // built again in between: read it from the top
      else setGot((was) => (was.query === query ? { ...was, rows: [...was.rows, ...j.rows], total: j.total } : was))
      setAdding({ busy: false, failed: false })
    } catch {
      setAdding({ busy: false, failed: true })
    }
  }

  const head = (
    <div className="qp-head">
      <div className="sb-head-text">
        <h3 className="qp-h">{T.title}</h3>
        <p className="qd-sub">{T.cardSub}</p>
      </div>
      <div className="qp-seg" role="group" aria-label={T.marketLabel}>
        {MARKETS.map((k) => <button key={k} type="button" aria-pressed={market === k} onClick={() => setMarket(k)}>{T.market[k]}</button>)}
      </div>
    </div>
  )
  if (!b || !b.ready) {
    const failed = !b && current && got.failed
    return (
      <div className="sb">
        <section className="qp-card" aria-label={T.title}>
          {head}
          {b && <p className="sb-p sb-first" role="status">{b.markets?.length ? T.notBuiltHere[market] : T.notBuilt}</p>}
          {failed && <div className="dc-msg is-inline" role="alert"><p>{T.failed}</p><button type="button" className="dc-btn" onClick={() => setRound((n) => n + 1)}>{T.retry}</button></div>}
          {!b && !failed && <div className="qp-skel" style={{ height: 320 }} role="status" aria-label={T.loading} />}
        </section>
      </div>
    )
  }

  const m = b.method
  const c = T.cols
  const names = b.names || {}
  const zhName = lang === 'zh'
  return (
    <div className="sb">
      <section className="qp-card" aria-label={T.title}>
        {head}
        <div className="sb-cols">
          <div>
            <h4 className="sb-h">{T.onTitle}</h4>
            <p className="sb-p">{T.lead(b)}{b.left_out?.length > 0 && T.leftOut(b.left_out)}</p>
            <p className="sb-p">{T.money(b)}</p>
            <p className="sb-p">{T.noFutures}</p>
            <h4 className="sb-h">{T.luckTitle}</h4>
            <p className="sb-p">{T.luckOne}</p>
            <p className="sb-p">{T.luckBoards(b)}</p>
          </div>
          <div>
            <h4 className="sb-h">{T.topTitle}</h4>
            <p className="sb-say">{T.top(b.top)}{T.topWhere[b.top.where]}</p>
            <p className="sb-p">{T.best(b.top)}</p>
            <p className="sb-say">{T.beat(b.beat, m)}{T.beatWhere[b.beat.where]}</p>
            <p className="qp-note">{T.asOf(b)}</p>
          </div>
        </div>
      </section>

      <section className="qp-card" aria-label={T.boardTitle}>
        <div className="qp-head">
          <h3 className="qp-h">{T.boardTitle}</h3>
          <span className="sb-count" role="status">{current && !got.failed && got.total > 0 ? T.count(rows.length, got.total) : ''}</span>
        </div>
        <div className="sb-bar">
          <div className="qp-seg" role="group" aria-label={T.sortLabel}>
            {SORTS.map((k) => <button key={k} type="button" aria-pressed={sort === k} onClick={() => setSort(k)}>{T.sort[k]}</button>)}
          </div>
          <label className="dc-select">
            <span className="sr-only">{T.ruleLabel}</span>
            <select value={rule} onChange={(e) => setRule(e.target.value)}>
              <option value="all">{T.allRules}</option>
              {b.rules.map((r) => <option key={r.id} value={r.id}>{T.rule(r.id)}</option>)}
            </select>
          </label>
          <label className="dc-ticker">
            <span className="sr-only">{T.find}</span>
            <input type="search" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={T.findPh[market]} maxLength={12}
              autoComplete="off" autoCapitalize="characters" spellCheck={false} />
          </label>
        </div>
        {current && got.failed ? (
          <div className="dc-msg is-inline" role="alert"><p>{T.failed}</p><button type="button" className="dc-btn" onClick={() => setRound((n) => n + 1)}>{T.retry}</button></div>
        ) : (
          <div className="fl-table-wrap">
            <table className="fl-table sb-table" aria-busy={current ? undefined : 'true'}>
              <thead>
                <tr className="sb-groups">
                  <td colSpan={3} />
                  <th colSpan={5} scope="colgroup" className="sb-sep">{T.groups.rule}</th>
                  <th colSpan={2} scope="colgroup" className="sb-sep">{T.groups.hold}</th>
                  <th colSpan={2} scope="colgroup" className="sb-sep">{T.groups.luck}</th>
                </tr>
                <tr>
                  {[c.rank, c.rule, c.code, c.cagr, c.dd, c.time, c.trades, c.won, c.holdCagr, c.holdDd, c.luckCagr, c.pct].map((label, i) => (
                    <th key={i} scope="col" className={SEP.has(i) ? 'sb-sep' : undefined}>{label}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const name = names[r.code]?.[zhName ? 'zh' : 'en']
                  return (
                    <tr key={`${r.rule}|${r.code}`}>
                      <td>{r.rank}</td>
                      <td>{T.rule(r.rule)}</td>
                      <td>
                        <button type="button" className="sb-code" onClick={() => openChart(r.code)} aria-label={T.openChart(r.code)}>{r.code}</button>
                        {name && name !== r.code && <>{' '}<span className="sb-coin">{name}</span></>}
                      </td>
                      <td className={`sb-sep strong${r.cagr > 0 ? ' up' : r.cagr < 0 ? ' down' : ''}`}>{ret(r.cagr)}</td>
                      <td>{drop(r.dd)}</td>
                      <td>{whole(r.time)}</td>
                      <td>{r.closed}</td>
                      <td>{wonShare(r)}</td>
                      <td className="sb-sep">{ret(r.hold_cagr)}</td>
                      <td>{drop(r.hold_dd)}</td>
                      <td className="sb-sep">{ret(r.luck_cagr)}</td>
                      <td>{score(r.pct)}</td>
                    </tr>
                  )
                })}
                {current && rows.length === 0 && <tr><td colSpan={12} className="sb-none">{T.none}</td></tr>}
              </tbody>
            </table>
          </div>
        )}
        {current && !got.failed && rows.length < got.total && (
          <div className="sb-more">
            <button type="button" className="dc-btn" onClick={more} disabled={adding.busy}>{T.more(Math.min(PAGE, got.total - rows.length))}</button>
            {adding.failed && <span className="dc-bad" role="alert">{T.failed}</span>}
          </div>
        )}
        {T.tableNotes(m).map((t) => <p key={t} className="qp-note">{t}</p>)}
      </section>

      <Rules T={T} b={b} m={m} />
      <Memory T={T} b={b} />

      <section className="qp-card" aria-label={T.limitsTitle}>
        <div className="qp-head"><h3 className="qp-h">{T.limitsTitle}</h3></div>
        <ul className="fl-read sb-limits">{T.limits(b).map((t) => <li key={t}>{t}</li>)}</ul>
        <details className="lv-method">
          <summary>{T.methodTitle}</summary>
          <ul>{T.method(b, m).map((t) => <li key={t}>{t}</li>)}</ul>
          <p>{T.fixed(m)}</p>
        </details>
      </section>
    </div>
  )
}
