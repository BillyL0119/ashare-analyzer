import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { describeRule } from '../backtest/ruleKinds'
import { openBacktestWith } from '../backtest/openWith'
import { StockLink, stockHref } from './ui'
import { removeRule, stopRule } from './rulesApi'
import { dayText, errorText, logLine, pct, standing, textFor, usd } from './autoRulesText'
import './autoRules.css'

// The paper desk's list of automatic rules (US account): rules built on the back-test page that trade the account
// by themselves near each close (backend/services/paper_rules.py). Each one is shown beside buying and holding the
// same budget, with its record, and can be stopped at any time.

const tone = (v) => (v > 0 ? 'is-up' : v < 0 ? 'is-down' : '')

function Rule({ r, lang, L, asking, busy, error, onAsk, onStop, onRemove }) {
  const on = r.status === 'on'
  const says = describeRule(r.rule, lang)
  return (
    <li className={`ar-rule${on ? '' : ' is-off'}`}>
      <div className="ar-top">
        <h4><StockLink market="us" code={r.symbol} name={r.name}>{r.symbol}<span>{r.name}</span></StockLink></h4>
        <span className="ar-state">{on ? L.on : L.off}</span>
        <span className="ar-acts">
          {on
            ? !asking && <button type="button" className="ar-btn" onClick={() => onAsk(r.id)}>{L.stop}</button>
            : <button type="button" className="ar-btn" disabled={busy} onClick={() => onRemove(r.id)}>{L.remove}</button>}
        </span>
      </div>
      {asking && (
        <div className="ar-ask" role="group" aria-label={L.stop}>
          <span>{L.stopAsk(r.shares)}</span>
          <button type="button" className="ar-btn is-danger" disabled={busy} onClick={() => onStop(r.id)}>{L.stopYes}</button>
          <button type="button" className="ar-btn" disabled={busy} onClick={() => onAsk(null)}>{L.stopNo}</button>
        </div>
      )}
      {error && <p className="ar-bad" role="alert">{error}</p>}
      <p className="ar-says">{says.buy}<br />{says.sell}</p>
      {r.base_day && (
        <table className="ar-figs">
          <thead>
            <tr><td>{L.cols.budget} {usd(r.budget, 0)}</td><th scope="col">{L.cols.now}</th><th scope="col">{L.cols.ret}</th></tr>
          </thead>
          <tbody>
            <tr><th scope="row">{L.rule}</th><td>{usd(r.value)}</td><td className={tone(r.return_pct)}>{pct(r.return_pct)}</td></tr>
            <tr><th scope="row">{L.hold}</th><td>{usd(r.hold)}</td><td className={tone(r.hold_pct)}>{pct(r.hold_pct)}</td></tr>
          </tbody>
        </table>
      )}
      <p className="ar-text">{standing(r, lang).join(lang === 'zh' ? '' : ' ')}</p>
      {r.base_day && <p className="ar-note">{L.holdNote(dayText(r.base_day, lang))}</p>}
      {r.log?.length > 0 && (
        <details className="ar-log">
          <summary>{L.log(r.log.length)}</summary>
          <ul>{r.log.map((e, i) => <li key={`${e.day}-${e.what}-${i}`}>{logLine(e, lang)}</li>)}</ul>
        </details>
      )}
    </li>
  )
}

// "Build a rule" opens a stock's back-test tab: one the reader holds, else a well-known one, never a stock that
// already has a rule running (its page would only say so). MAX_ON is under four, so one of the four is always free.
const KNOWN = ['AAPL', 'MSFT', 'NVDA', 'AMZN']

export default function AutoRules({ rules, lang, onChanged, held }) {
  const L = textFor(lang)
  const navigate = useNavigate()
  const [asking, setAsking] = useState(null)        // the rule whose Stop waits for a yes
  const [busy, setBusy] = useState(null)
  const [error, setError] = useState(null)          // { id, text }

  const act = async (call, id) => {
    setBusy(id); setError(null)
    try {
      await call(id)
      setAsking(null)
      await onChanged()
    } catch (e) {
      setError({ id, text: errorText(e, lang) })
    } finally {
      setBusy(null)
    }
  }
  const list = rules || []
  const taken = new Set(list.filter((r) => r.status === 'on').map((r) => r.symbol))
  const stock = [...(held || []), ...KNOWN].find((sym) => !taken.has(sym)) || KNOWN[0]
  const href = `${stockHref('us', stock)}?view=backtest`
  const build = (e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button) return
    e.preventDefault()
    openBacktestWith('custom')
    navigate(href)
  }
  return (
    <div className="ar">
      <p className="ar-intro">{L.intro}</p>
      {list.length === 0 ? (
        <div className="ar-empty">
          <p>{L.empty}</p>
          <a className="ar-link" href={href} onClick={build}>{L.build}</a>
        </div>
      ) : (
        <>
          <ul className="ar-list">
            {list.map((r) => (
              <Rule key={r.id} r={r} lang={lang} L={L} asking={asking === r.id} busy={busy === r.id}
                error={error?.id === r.id ? error.text : null}
                onAsk={setAsking} onStop={(id) => act(stopRule, id)} onRemove={(id) => act(removeRule, id)} />
            ))}
          </ul>
          <a className="ar-link" href={href} onClick={build}>{L.build}</a>
        </>
      )}
    </div>
  )
}
