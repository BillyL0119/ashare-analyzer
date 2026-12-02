import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import useAuthStore from '../../store/authStore'
import useAlertsStore from '../../store/alertsStore'
import { openSignIn } from '../../lib/meApi'
import { currentSubscription, disablePush, enablePush, permission, pushSupport, testPush } from '../../lib/push'
import { markPushOwner } from '../../hooks/useAccountSync'
import CompanyLogo from '../CompanyLogo'
import Icon from '../Icon'
import { ago, alertLabel, alertStrings, noteText } from './alertText'
import './alerts.css'

// /alerts: every alert the account has, notifications in this browser, earnings reminders, recent notifications.
// The same page serves the full site and the phone UI (phone={true} drops the big heading margins).
export default function AlertsPage({ lang, phone = false }) {
  const L = alertStrings(lang)
  const nav = useNavigate()
  const user = useAuthStore((s) => s.user)
  const authLoading = useAuthStore((s) => s.loading)
  const { alerts, inbox, settings, devices, watchUs, pushKey, status, remove, setEarnings, load, markSeen } = useAlertsStore()

  useEffect(() => { if (status === 'ok') markSeen() }, [status, inbox.length, markSeen])

  const go = (e, url) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); nav(url); window.scrollTo(0, 0) }

  if (authLoading) return <article className={`alp${phone ? ' is-phone' : ''}`} aria-busy="true" />
  if (!user) {
    return (
      <article className={`alp${phone ? ' is-phone' : ''}`}>
        <header className="alp-head"><h1>{L.pageTitle}</h1><p className="alp-lead">{L.pageLead}</p></header>
        <section className="alp-card">
          <h2>{L.signInTitle}</h2>
          <p>{L.signIn}</p>
          <button type="button" className="al-primary" onClick={openSignIn}>{L.signInBtn}</button>
        </section>
      </article>
    )
  }

  const active = alerts.filter((a) => a.active)
  const fired = alerts.filter((a) => !a.active)
  return (
    <article className={`alp${phone ? ' is-phone' : ''}`}>
      <header className="alp-head"><h1>{L.pageTitle}</h1><p className="alp-lead">{L.pageLead}</p></header>
      {status === 'error' && <p className="al-error" role="alert">{L.loadFailed}</p>}

      <div className="alp-grid">
        <PushCard lang={lang} pushKey={pushKey} devices={devices} uid={user.id} onChange={load} />
        <section className="alp-card">
          <div className="alp-card-top">
            <h2>{L.earnings}</h2>
            <button type="button" role="switch" aria-checked={settings.earnings} className={`alp-switch${settings.earnings ? ' is-on' : ''}`}
              onClick={() => setEarnings(!settings.earnings)} aria-label={L.earnings}>
              <span>{settings.earnings ? L.on : L.off}</span>
            </button>
          </div>
          <p>{L.earningsText}</p>
          <p className="al-muted">{L.earningsCount(watchUs)}</p>
        </section>
      </div>

      <section className="alp-section">
        <h2>{L.listTitle}</h2>
        {alerts.length === 0 ? <p className="al-muted">{L.listEmpty}</p> : (
          <ul className="alp-list">
            {[...active, ...fired].map((a) => (
              <li key={a.id} className={a.active ? '' : 'is-fired'}>
                <a className="alp-stock" href={`/stock/${a.market}/${a.code}`} onClick={(e) => go(e, `/stock/${a.market}/${a.code}`)}>
                  {a.market === 'us' && <CompanyLogo symbol={a.code} size={24} placeholder={false} />}
                  <span className="alp-code">{a.code}</span>
                  {a.name && a.name !== a.code && <span className="alp-name">{a.name}</span>}
                </a>
                <span className="alp-cond">{alertLabel(a, lang)}</span>
                <span className="alp-state">{a.active ? L.waiting : L.firedOn(new Date(a.fired).toLocaleDateString(lang === 'zh' ? 'zh-CN' : 'en-US', { month: 'short', day: 'numeric' }))}</span>
                <button type="button" className="al-del" onClick={() => remove(a.id)} aria-label={L.removeOne(`${a.code} ${alertLabel(a, lang)}`)}>
                  <Icon name="trash" size={16} />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="alp-section">
        <h2>{L.inboxTitle}</h2>
        {inbox.length === 0 ? <p className="al-muted">{L.inboxEmpty}</p> : (
          <ul className="alp-inbox">
            {inbox.map((n) => {
              const t = noteText(n, lang)
              return (
                <li key={n.id}>
                  <a href={t.url} onClick={(e) => go(e, t.url)}>
                    <span className="al-n-title">{t.title}</span>
                    <span className="al-n-body">{t.body}</span>
                  </a>
                  <span className="al-n-time">{ago(n.ts, lang)}</span>
                </li>
              )
            })}
          </ul>
        )}
      </section>
    </article>
  )
}

function PushCard({ lang, pushKey, devices, uid, onChange }) {
  const L = alertStrings(lang)
  const support = pushSupport()
  const [perm, setPerm] = useState(() => permission())
  const [subscribed, setSubscribed] = useState(null)        // null while checking
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')

  useEffect(() => {
    let live = true
    currentSubscription().then((s) => { if (live) setSubscribed(!!s) }).catch(() => { if (live) setSubscribed(false) })
    return () => { live = false }
  }, [])

  const state = support !== 'yes' ? support : perm === 'denied' ? 'denied' : perm === 'granted' && subscribed ? 'on' : 'off'
  const others = Math.max(0, devices - (state === 'on' ? 1 : 0))

  const turnOn = async () => {
    setBusy(true); setNote('')
    try {
      const r = await enablePush(pushKey)
      setPerm(permission())
      if (r === 'granted') { setSubscribed(true); markPushOwner(uid); onChange() }
      else if (r !== 'denied' && r !== 'default') setNote(L.pushFailed)
    } catch { setNote(L.pushFailed) }
    setBusy(false)
  }
  const turnOff = async () => {
    setBusy(true); setNote('')
    await disablePush()
    setSubscribed(false); setBusy(false); onChange()
  }
  const test = async () => {
    setNote('')
    try { await testPush(); setNote(L.pushTestSent) } catch { setNote(L.pushFailed) }
  }

  return (
    <section className="alp-card">
      <div className="alp-card-top">
        <h2>{L.browser}</h2>
        {state === 'on' && <span className="alp-on"><Icon name="check" size={15} />{L.on}</span>}
      </div>
      <p>{L.pushStates[state]}</p>
      {state === 'off' && subscribed !== null && (
        <button type="button" className="al-primary" onClick={turnOn} disabled={busy || !pushKey}>{L.pushEnable}</button>
      )}
      {state === 'on' && (
        <div className="alp-actions">
          <button type="button" className="al-secondary" onClick={test}>{L.pushTest}</button>
          <button type="button" className="al-secondary" onClick={turnOff} disabled={busy}>{L.pushDisable}</button>
        </div>
      )}
      {others > 0 && <p className="al-muted">{L.pushOther(others)}</p>}
      {note && <p className="al-muted" role="status">{note}</p>}
    </section>
  )
}
