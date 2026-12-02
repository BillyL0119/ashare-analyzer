import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import useAlertsStore from '../../store/alertsStore'
import Icon from '../Icon'
import { ago, alertStrings, noteText } from './alertText'
import './alerts.css'

// The bell in the site header (signed-in visitors only): the latest notifications, a count of new ones, and a link
// to /alerts. Opening it marks everything as read.
export default function AlertBell({ lang }) {
  const L = alertStrings(lang)
  const nav = useNavigate()
  const inbox = useAlertsStore((s) => s.inbox)
  const unread = useAlertsStore((s) => s.unread)
  const status = useAlertsStore((s) => s.status)
  const markSeen = useAlertsStore((s) => s.markSeen)
  const [open, setOpen] = useState(false)
  const [fresh, setFresh] = useState(0)            // how many were new when the panel opened
  const wrap = useRef(null)

  useEffect(() => {
    if (!open) return undefined
    const away = (e) => { if (wrap.current && !wrap.current.contains(e.target)) setOpen(false) }
    const esc = (e) => { if (e.key === 'Escape') setOpen(false) }
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', esc) }
  }, [open])

  if (status === 'idle' || status === 'signin') return null
  const toggle = () => {
    if (!open) { setFresh(unread); markSeen() }
    setOpen((v) => !v)
  }
  const go = (url) => { setOpen(false); nav(url); window.scrollTo(0, 0) }
  const title = unread ? `${L.bell} · ${L.bellUnread(unread)}` : L.bell

  return (
    <div className="al-bell" ref={wrap}>
      <button type="button" className={`al-bell-btn${open ? ' is-open' : ''}`} onClick={toggle} title={title} aria-label={title}
        aria-expanded={open} aria-haspopup="dialog">
        <Icon name="bell" size={19} strokeWidth={1.9} />
        {unread > 0 && <span className="al-badge" aria-hidden="true">{unread > 9 ? '9+' : unread}</span>}
      </button>
      {open && (
        <div className="al-inbox" role="dialog" aria-label={L.bell}>
          <div className="al-inbox-head">{L.bell}</div>
          {inbox.length === 0 ? <p className="al-inbox-empty">{L.bellEmpty}</p> : (
            <ul>
              {inbox.slice(0, 8).map((n, i) => {
                const t = noteText(n, lang)
                return (
                  <li key={n.id}>
                    <a href={t.url} className={i < fresh ? 'is-new' : ''} onClick={(e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); go(t.url) }}>
                      <span className="al-n-title">{t.title}</span>
                      <span className="al-n-body">{t.body}</span>
                      <span className="al-n-time">{ago(n.ts, lang)}</span>
                    </a>
                  </li>
                )
              })}
            </ul>
          )}
          <a className="al-inbox-foot" href="/alerts" onClick={(e) => { if (e.metaKey || e.ctrlKey) return; e.preventDefault(); go('/alerts') }}>{L.manage}</a>
        </div>
      )}
    </div>
  )
}
