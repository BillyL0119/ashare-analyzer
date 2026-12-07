import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { ruleKey } from './ruleKinds'
import useAuthStore from '../../store/authStore'
import { fetchPaperAccount, freeCash, startRule } from '../paper/rulesApi'
import { DEFAULT_BUDGET, MAX_ON, MIN_BUDGET, errorText, nextWhen, textFor } from '../paper/autoRulesText'
import './maGrid.css'
import '../paper/autoRules.css'

// Under a built rule's back-test (US stocks): let the rule trade the reader's paper account by itself from now on
// (POST /api/paper/rules/start, backend/services/paper_rules.py). A back-test is the past the rule was shaped on;
// what it does on prices it has not seen is the test that counts, and paper money is where to watch that.

const DESK = '/paper?rules=1'

export default function RuleToPaper({ rule, symbol, lang }) {
  const L = textFor(lang)
  const navigate = useNavigate()
  const key = `${symbol}|${ruleKey(rule)}`
  const [acct, setAcct] = useState(null)             // { symbol, free, same, on }: what the paper account says
  const [budget, setBudget] = useState(String(DEFAULT_BUDGET))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)           // { key, text }
  const [done, setDone] = useState(null)             // { key, rule }: the rule just started, as the server saved it
  const saved = done?.key === key ? done : null

  // The paper account is the signed-in user's, else this browser's: wait until that is known, ask again when it changes
  const who = useAuthStore((s) => s.user?.id) || ''
  const authLoading = useAuthStore((s) => s.loading)
  useEffect(() => {
    if (authLoading) return undefined
    let live = true
    fetchPaperAccount(lang)
      .then((a) => {
        if (!live) return
        const on = (a.auto_rules || []).filter((r) => r.status === 'on')
        setAcct({ symbol, who, free: freeCash(a), same: on.some((r) => r.symbol === symbol), on: on.length })
      })
      .catch(() => {})                               // no answer: the form still works, the server checks everything
    return () => { live = false }
  }, [symbol, lang, done, who, authLoading])
  const mine = acct?.symbol === symbol && acct.who === who ? acct : null

  const submit = async (e) => {
    e.preventDefault()
    const amount = Number(String(budget).replace(/[,\s$]/g, ''))
    const refuse = (detail) => setError({ key, text: errorText({ detail }, lang) })
    if (!Number.isFinite(amount) || amount < MIN_BUDGET) { refuse({ code: 'budget' }); return }
    if (mine && amount > mine.free) { refuse({ code: 'no_cash', free: mine.free }); return }
    setBusy(true); setError(null)
    try {
      const out = await startRule(symbol, rule, amount)
      setDone({ key, rule: out.rule })
    } catch (err) {
      setError({ key, text: errorText(err, lang) })
    } finally {
      setBusy(false)
    }
  }
  const toDesk = (e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button) return
    e.preventDefault()
    navigate(DESK)
  }
  const deskLink = (label) => <a className="ar-link" href={DESK} onClick={toDesk}>{label}</a>

  return (
    <section className="mg" aria-labelledby="ar-start-title">
      <h3 className="mg-h" id="ar-start-title">{L.startTitle}</h3>
      <p className="mg-sub">{L.startSub(symbol)}</p>
      {saved ? (
        <p className="ar-done" role="status">{L.started(nextWhen(saved.rule, lang))}{deskLink(L.seeDesk)}</p>
      ) : mine?.same ? (
        <p className="ar-done">{L.sameRunning(symbol)}{deskLink(L.seeDesk)}</p>
      ) : mine?.on >= MAX_ON ? (
        <p className="ar-done">{L.error.too_many({ limit: MAX_ON })}{deskLink(L.seeRules)}</p>
      ) : (
        <form className="ar-form" onSubmit={submit} noValidate>
          <label htmlFor="ar-budget">{L.budget}</label>
          <span className="ar-money">$
            <input id="ar-budget" inputMode="decimal" autoComplete="off" value={budget}
              onChange={(e) => setBudget(e.target.value.replace(/[^\d.,]/g, '').slice(0, 12))} />
          </span>
          <button type="submit" className="ar-go" disabled={busy || authLoading}>{busy ? L.saving : L.start}</button>
          {mine && <p className="ar-hint">{L.free(mine.free)}</p>}
        </form>
      )}
      {error?.key === key && !saved && <p className="ar-bad" role="alert">{error.text}</p>}
      <ul className="ar-notes">{L.notes.map((t) => <li key={t}>{t}</li>)}</ul>
    </section>
  )
}
