import { meApi } from './meApi'

// Browser notifications for alerts. public/sw.js only shows the messages the server pushes and opens the
// page a click leads to: it does not cache anything, so the site itself behaves exactly as before.

export function pushSupport() {
  if (typeof window === 'undefined') return 'none'
  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    // Safari on iPhone and iPad only offers web notifications to sites added to the home screen
    return /iPhone|iPad|iPod/.test(navigator.userAgent) ? 'ios' : 'none'
  }
  return 'yes'
}

export function permission() {
  return typeof Notification === 'undefined' ? 'default' : Notification.permission   // 'granted' | 'denied' | 'default'
}

function keyBytes(b64) {
  const s = (b64 + '='.repeat((4 - (b64.length % 4)) % 4)).replace(/-/g, '+').replace(/_/g, '/')
  return Uint8Array.from(atob(s), (c) => c.charCodeAt(0))
}

export async function currentSubscription() {
  if (pushSupport() !== 'yes') return null
  const reg = await navigator.serviceWorker.getRegistration('/')
  return reg ? reg.pushManager.getSubscription() : null
}

/** Ask for permission, subscribe this browser and register it with the account. */
export async function enablePush(serverKey) {
  if (pushSupport() !== 'yes' || !serverKey) return 'unsupported'
  const perm = await Notification.requestPermission()
  if (perm !== 'granted') return perm
  const reg = await navigator.serviceWorker.register('/sw.js', { scope: '/', updateViaCache: 'none' })
  await navigator.serviceWorker.ready
  let sub = await reg.pushManager.getSubscription()
  const want = keyBytes(serverKey)
  const old = sub?.options?.applicationServerKey
  if (sub && old && !new Uint8Array(old).every((b, i) => b === want[i])) {      // made for another server key
    await sub.unsubscribe()
    sub = null
  }
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: want })
  await meApi('/push', { method: 'POST', body: { subscription: sub.toJSON() } })
  return 'granted'
}

/** Stop notifications in this browser (and tell the server, while the session still lets us). */
export async function disablePush() {
  const sub = await currentSubscription().catch(() => null)
  if (!sub) return
  await meApi('/push/remove', { method: 'POST', body: { endpoint: sub.endpoint } }).catch(() => {})
  await sub.unsubscribe().catch(() => {})
}

export async function testPush() {
  const sub = await currentSubscription()
  if (!sub) throw Object.assign(new Error('no subscription'), { status: 404 })
  return meApi('/push/test', { method: 'POST', body: { endpoint: sub.endpoint } })
}
