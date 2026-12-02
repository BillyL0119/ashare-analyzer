import { useEffect, useRef } from 'react'
import useAuthStore from '../store/authStore'
import useWatchlistStore from '../store/watchlistStore'
import useAlertsStore from '../store/alertsStore'
import { meApi } from '../lib/meApi'
import { currentSubscription } from '../lib/push'

// Keeps a signed-in person's watchlist the same on every device (stored on our server, /api/me/watchlist) and
// their alert notifications fresh. Used once by each page shell (App.jsx, MobileApp.jsx).
//
// Signing in: the account's list wins. The first time a browser syncs with an account, stocks it had saved while
// signed out are added to the account's list instead of being dropped. Accounts from before this existed kept
// their list in the Supabase profile (user_metadata.watchlist): it seeds the server once.
// Signing out clears the list (and notifications) from this browser: it belongs to the account, and school and
// family computers are shared.

const OWNER = 'bfs_watchlist_owner'
const PUSH_OWNER = 'bfs_push_owner'
const POLL_MS = 3 * 60 * 1000

const key = (list) => JSON.stringify((list || []).map((x) => [x.market || '', x.code]))
const union = (a, b) => {
  const seen = new Set(a.map((x) => x.code))
  return [...a, ...b.filter((x) => x && x.code && !seen.has(x.code))]
}
const store = {
  get: (k) => { try { return localStorage.getItem(k) } catch { return null } },
  set: (k, v) => { try { localStorage.setItem(k, v) } catch { /* private mode */ } },
  del: (k) => { try { localStorage.removeItem(k) } catch { /* ignore */ } },
}

export default function useAccountSync(lang) {
  const user = useAuthStore((s) => s.user)
  const loading = useAuthStore((s) => s.loading)
  const uid = user?.id || null
  const ready = useRef(false)          // the first sync with this account has finished
  const saved = useRef(null)           // the list as the server last had it
  const dirty = useRef(false)          // a save failed: send the local list at the next chance
  const timer = useRef(null)

  // Sign-in, sign-out and coming back to the tab
  useEffect(() => {
    if (loading) return undefined
    const wl = useWatchlistStore.getState()
    if (!uid) {
      ready.current = false
      if (store.get(OWNER)) { wl.setList([]); store.del(OWNER) }
      if (store.get(PUSH_OWNER)) { currentSubscription().then((s) => s?.unsubscribe()).catch(() => {}); store.del(PUSH_OWNER) }
      return undefined
    }
    let live = true
    const apply = (list) => { saved.current = key(list); useWatchlistStore.getState().setList(list) }
    const save = async (list) => {
      saved.current = key(list)
      try { await meApi('/watchlist', { method: 'POST', body: { items: list } }); dirty.current = false } catch { dirty.current = true }
    }
    const first = async () => {
      const server = await meApi('/watchlist')
      if (!live) return
      const local = useWatchlistStore.getState().list
      const owner = store.get(OWNER)
      let next
      if (!server.exists) next = union(local, user?.user_metadata?.watchlist || [])
      else if (owner !== uid) next = union(server.items, owner ? [] : local)     // another account's list is not merged in
      else next = server.items
      apply(next)
      store.set(OWNER, uid)
      if (!server.exists || key(next) !== key(server.items)) await save(next)
      ready.current = true
    }
    const refresh = async () => {
      if (!ready.current) return first().catch(() => {})
      if (dirty.current) return save(useWatchlistStore.getState().list)
      const server = await meApi('/watchlist').catch(() => null)
      if (live && server?.exists && key(server.items) !== saved.current && !timer.current) apply(server.items)
    }
    first().catch(() => {})
    const onVisible = () => { if (document.visibilityState === 'visible') refresh() }
    document.addEventListener('visibilitychange', onVisible)
    return () => { live = false; ready.current = false; document.removeEventListener('visibilitychange', onVisible) }
  }, [uid, loading]) // eslint-disable-line react-hooks/exhaustive-deps

  // Local changes (star buttons, the watchlist panel) are saved half a second later
  useEffect(() => useWatchlistStore.subscribe((s) => {
    if (!ready.current || key(s.list) === saved.current) return
    clearTimeout(timer.current)
    timer.current = setTimeout(async () => {
      timer.current = null
      const list = useWatchlistStore.getState().list
      saved.current = key(list)
      try { await meApi('/watchlist', { method: 'POST', body: { items: list } }); dirty.current = false } catch { dirty.current = true }
    }, 500)
  }), [])

  // Alerts and notifications: on sign-in, every 3 minutes while the tab is visible, and when it is shown again
  useEffect(() => {
    const a = useAlertsStore.getState()
    if (!uid) { a.reset(); return undefined }
    a.load(lang)
    const tick = () => { if (document.visibilityState === 'visible') useAlertsStore.getState().load(lang) }
    const id = setInterval(tick, POLL_MS)
    document.addEventListener('visibilitychange', tick)
    return () => { clearInterval(id); document.removeEventListener('visibilitychange', tick) }
  }, [uid, lang])
}

export function markPushOwner(uid) {
  if (uid) store.set(PUSH_OWNER, uid)
}
