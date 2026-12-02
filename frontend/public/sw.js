// Best Friend Stock: browser notifications for price and earnings alerts (/alerts).
// It only shows the messages our server pushes and opens the page a click leads to. There is no fetch handler,
// so it never caches or changes how the site loads. Registered only when someone turns notifications on.

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

self.addEventListener('push', (event) => {
  let d = {}
  try { d = event.data ? event.data.json() : {} } catch { d = { body: event.data ? event.data.text() : '' } }
  const url = typeof d.url === 'string' && d.url.startsWith('/') && !d.url.startsWith('//') ? d.url : '/alerts'
  event.waitUntil(self.registration.showNotification(d.title || 'Best Friend Stock', {
    body: d.body || '',
    tag: d.tag || undefined,
    renotify: Boolean(d.tag),
    icon: '/apple-touch-icon.png',
    badge: '/favicon-32.png',
    data: { url },
  }))
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const target = new URL(event.notification.data?.url || '/alerts', self.location.origin).href
  event.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    const same = wins.find((w) => w.url === target)
    if (same) return same.focus()
    return self.clients.openWindow(target)
  })())
})
