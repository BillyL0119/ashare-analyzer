import { create } from 'zustand'
import { meApi } from '../lib/meApi'

// The signed-in person's price alerts and notifications (/api/me/alerts). Loaded by useAccountSync while
// someone is signed in, and after every change made here.
const EMPTY = { alerts: [], inbox: [], unread: 0, settings: { earnings: true }, devices: 0, watchUs: 0, pushKey: null, status: 'idle' }

const useAlertsStore = create((set, get) => ({
  ...EMPTY,
  lang: 'en',

  load: async (lang) => {
    const l = lang || get().lang
    if (get().status === 'idle') set({ status: 'loading' })
    try {
      const d = await meApi(`/alerts?lang=${l === 'zh' ? 'zh' : 'en'}`)
      set({ alerts: d.alerts, inbox: d.inbox, unread: d.unread, settings: d.settings, devices: d.devices,
        watchUs: d.watch_us, pushKey: d.push_key, status: 'ok', lang: l })
    } catch (e) {
      set({ status: e.status === 401 ? 'signin' : get().status === 'ok' ? 'ok' : 'error' })
    }
  },

  create: async (body) => {
    const a = await meApi('/alerts', { method: 'POST', body })
    set((s) => ({ alerts: [a, ...s.alerts] }))
    return a
  },

  remove: async (id) => {
    set((s) => ({ alerts: s.alerts.filter((a) => a.id !== id) }))
    try { await meApi(`/alerts/${id}`, { method: 'DELETE' }) } finally { get().load() }
  },

  setEarnings: async (on) => {
    set((s) => ({ settings: { ...s.settings, earnings: on } }))
    try { await meApi('/alerts/settings', { method: 'POST', body: { earnings: on } }) } catch { get().load() }
  },

  markSeen: async () => {
    if (!get().unread) return
    set({ unread: 0 })
    await meApi('/alerts/seen', { method: 'POST' }).catch(() => {})
  },

  reset: () => set({ ...EMPTY }),
}))

export default useAlertsStore
