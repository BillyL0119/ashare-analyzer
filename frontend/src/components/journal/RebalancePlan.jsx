import { useCallback, useEffect, useState } from 'react'
import { PLAN, planText } from './planText'
import { STALE, staleDays } from '../quant/simpleText'

// 执行清单: the desk's rule (top 50, quarterly review, five trend parts) applied to this account, in shares.
// Computed on the server (/api/admin/journal/plan, services/rebalance.py). Rows can be copied into the journal form.

const PREFS = 'bfs_plan_prefs'
const readPrefs = () => { try { return JSON.parse(localStorage.getItem(PREFS)) || {} } catch { return {} } }
const money = (v, d = 0) => (v == null ? '—' : `${v < 0 ? '−' : ''}$${Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })}`)
const shares = (v) => (v == null ? '—' : Number(v.toFixed(3)).toLocaleString('en-US', { maximumFractionDigits: 3 }))

export default function RebalancePlan({ call, lang, onRecord, onReviewed }) {
  const zh = lang === 'zh'
  const L = PLAN[zh ? 'zh' : 'en']
  const saved = readPrefs()
  const [amount, setAmount] = useState(saved.amount ?? '')
  const [n, setN] = useState(saved.n ?? 50)
  const [fractional, setFractional] = useState(saved.fractional ?? true)
  const [preview, setPreview] = useState(false)
  const [plan, setPlan] = useState(null)
  const [state, setState] = useState('loading')
  const [copied, setCopied] = useState(false)
  const [done, setDone] = useState('')

  useEffect(() => { try { localStorage.setItem(PREFS, JSON.stringify({ amount, n, fractional })) } catch { /* private mode */ } }, [amount, n, fractional])

  const load = useCallback(async () => {
    setState('loading')
    const q = new URLSearchParams({ n: String(n), fractional: fractional ? '1' : '0', review: preview ? '1' : '0' })
    const a = parseFloat(String(amount).replace(/[$,\s]/g, ''))
    if (a > 0) q.set('amount', String(a))
    try {
      const r = await call(`/plan?${q}`)
      if (r.status === 404) { setState('nodesk'); return }
      if (!r.ok) throw new Error(String(r.status))
      setPlan(await r.json())
      setState('ok')
    } catch { setState('failed') }
  }, [call, amount, n, fractional, preview])
  useEffect(() => { const t = setTimeout(load, 400); return () => clearTimeout(t) }, [load])

  const broker = plan?.broker || 'other'
  const ws = broker.startsWith('wealthsimple')
  const saveSettings = async (next) => {
    const r = await call('/settings', { method: 'PUT', body: JSON.stringify(next) })
    if (r.ok) load()
  }
  const setBroker = (b) => saveSettings({ broker: b, whole_only: plan?.whole_only_list || [] })
  const toggleWhole = (t) => {
    const cur = new Set(plan?.whole_only_list || [])
    if (cur.has(t)) cur.delete(t); else cur.add(t)
    saveSettings({ broker, whole_only: [...cur] })
  }
  const trades = plan?.rows?.filter((r) => r.delta_shares) || []
  const copy = async () => {
    const text = planText(plan, L, zh, ws && fractional)
    try { await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 2000) } catch { window.prompt(L.copyFallback, text) }
  }
  const markDone = async () => {
    if (!window.confirm(L.doneConfirm)) return
    const r = await call('/plan/done', { method: 'POST' })
    if (r.ok) { setDone(L.doneOk); setPreview(false); onReviewed?.(); load() }
  }
  const record = (row) => onRecord({
    type: row.delta_shares > 0 ? 'buy' : 'sell', ticker: row.ticker, shares: String(Math.abs(row.delta_shares)),
    price: row.price ? String(row.price) : '', tag: 'model', reason: L.recordReason(row, plan.mode),
  })

  return (
    <section className="qp-card jn-plan" aria-label={L.title}>
      <div className="qp-head"><h3 className="qp-h">{L.title}</h3></div>
      <p className="qd-note jn-plan-sub">{L.sub}</p>

      <div className="jn-plan-field jn-plan-broker">
        <span id="jn-plan-broker-label">{L.broker}</span>
        <div className="qp-seg" role="group" aria-labelledby="jn-plan-broker-label">
          {Object.keys(L.brokers).map((b) => (
            <button key={b} type="button" aria-pressed={broker === b} disabled={!plan || plan.needs_amount} onClick={() => setBroker(b)}>{L.brokers[b]}</button>
          ))}
        </div>
      </div>

      <div className="jn-plan-controls">
        <label htmlFor="jn-plan-amount">{L.amount}
          <input id="jn-plan-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)}
            placeholder={plan?.default_budget > 0 ? String(plan.default_budget) : L.amountPh} />
          <small>{plan?.default_budget > 0 ? L.amountHint(money(plan.default_budget)) : L.amountHintEmpty}</small>
        </label>
        <div className="jn-plan-field">
          <span id="jn-plan-n-label">{L.names}</span>
          <div className="qp-seg" role="group" aria-labelledby="jn-plan-n-label">
            {[50, 30, 20].map((k) => <button key={k} type="button" aria-pressed={n === k} onClick={() => setN(k)}>{k}</button>)}
          </div>
          <small>{L.namesHint}</small>
        </div>
        <div className="jn-plan-field">
          <span id="jn-plan-frac-label">{L.fractional}</span>
          <div className="qp-seg" role="group" aria-labelledby="jn-plan-frac-label">
            <button type="button" aria-pressed={fractional} onClick={() => setFractional(true)}>{L.fracYes}</button>
            <button type="button" aria-pressed={!fractional} onClick={() => setFractional(false)}>{L.fracNo}</button>
          </div>
          <small>{L.fracHint}</small>
        </div>
      </div>

      {state === 'loading' && !plan && <div className="qp-skel" style={{ height: 160 }} aria-busy="true" />}
      {state === 'nodesk' && <p className="qd-note">{L.noDesk}</p>}
      {state === 'failed' && <p className="jn-error" role="alert">{L.failed}</p>}
      {plan?.needs_amount && <p className="qd-note">{L.needsAmount}</p>}

      {plan && !plan.needs_amount && (
        <div className={state === 'loading' ? 'jn-plan-body is-loading' : 'jn-plan-body'}>
          {staleDays(plan) && <p className="qd-stale" role="alert">{STALE[zh ? 'zh' : 'en'](staleDays(plan))}</p>}
          <div className="jn-plan-status">
            <p><b>{L.mode[plan.mode]}</b> {L.modeWhy(plan)}</p>
            <p>{L.trend(plan.parts_in, plan.parts_n, money(plan.stock_money), money(plan.budget - plan.stock_money))}</p>
            {plan.trend?.pending?.map((p) => <p key={p.part} className="jn-plan-pending">{L.pending(p)}</p>)}
            {plan.next_checks?.length > 0 && <p className="qd-sub">{L.nextChecks(plan.next_checks)}</p>}
            {plan.mode === 'between' && (
              <label className="jn-plan-check" htmlFor="jn-plan-preview">
                <input id="jn-plan-preview" type="checkbox" checked={preview} onChange={(e) => setPreview(e.target.checked)} /> {L.preview}
              </label>
            )}
            {plan.forced_review && (
              <p className="jn-plan-pending">{L.forced}
                <button type="button" className="jn-link" onClick={() => setPreview(false)}>{L.backToNow}</button></p>
            )}
          </div>

          {ws && (
            <ul className="qd-points jn-plan-broker-notes">
              {broker === 'wealthsimple_cad' && plan.fx && (
                <li><span className="qd-dot down" aria-hidden="true" />{L.fxCad(money(plan.fx.cost))}</li>
              )}
              {broker === 'wealthsimple_usd' && <li><span className="qd-dot" aria-hidden="true" />{L.usdAccount}</li>}
              {fractional && <li><span className="qd-dot" aria-hidden="true" />{L.wsFractional}</li>}
            </ul>
          )}

          {plan.warnings?.length > 0 && (
            <ul className="qd-points">{plan.warnings.map((w) => (
              <li key={w.code}><span className="qd-dot down" aria-hidden="true" />{L.warn[w.code]?.(w) || w.code}</li>
            ))}</ul>
          )}

          <div className="jn-plan-sum">
            <span>{L.sumTrades(trades.length)}</span>
            <span>{L.sumSell(money(plan.sells))}</span>
            <span>{L.sumBuy(money(plan.buys))}</span>
            <span>{L.sumCash(money(plan.cash_after))}</span>
          </div>

          {plan.rows.length > 0 && (
            <div className="fl-table-wrap">
              <table className="fl-table jn-plan-table">
                <thead><tr>{L.cols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                <tbody>
                  {plan.rows.map((r) => (
                    <tr key={r.ticker} className={r.delta_shares ? '' : 'jn-dim'}>
                      <td className={`jn-act jn-act-${r.action}`}>{L.action[r.action]}</td>
                      <td><b>{r.ticker}</b><span className="fl-name">{zh && r.name_zh ? r.name_zh : r.name}</span></td>
                      <td>{r.rank ?? '—'}</td>
                      <td className="jn-plan-why">{L.reason[r.reason]}</td>
                      <td>{money(r.price, 2)}</td>
                      <td>{shares(r.now_shares)}</td>
                      <td className={r.delta_shares > 0 ? 'qd-up' : r.delta_shares < 0 ? 'qd-down' : ''}>
                        {r.delta_shares ? `${r.delta_shares > 0 ? '+' : '−'}${shares(Math.abs(r.delta_shares))}` : '—'}</td>
                      <td>{r.delta_value ? money(r.delta_value) : '—'}{ws && fractional && r.delta_shares > 0 && !r.whole_only ? <small className="jn-plan-dollar">{L.byAmount}</small> : null}</td>
                      <td><div className="jn-plan-links">
                        {r.delta_shares ? <button type="button" className="jn-link" onClick={() => record(r)}>{L.record}</button> : null}
                        {ws && fractional && (r.delta_shares > 0 || r.action === 'cannot_afford') ? (
                          <button type="button" className="jn-link" aria-pressed={(plan.whole_only_list || []).includes(r.ticker)} onClick={() => toggleWhole(r.ticker)}>
                            {(plan.whole_only_list || []).includes(r.ticker) ? L.wholeUndo : L.wholeOnly}
                          </button>
                        ) : null}
                      </div></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          <div className="jn-actions jn-plan-actions">
            {trades.length > 0 && <button type="button" className="qd-btn" onClick={copy}>{copied ? L.copied : L.copy}</button>}
            {(plan.mode === 'start' || plan.mode === 'review') && (
              <button type="button" className="qd-btn qd-btn-quiet" onClick={markDone}>{L.done}</button>
            )}
            {done && <span className="qd-sub" role="status">{done}</span>}
          </div>
          <p className="qd-foot">{L.foot(plan.as_of)}</p>
        </div>
      )}
    </section>
  )
}
