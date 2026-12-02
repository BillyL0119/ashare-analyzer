import useAuthStore from '../store/authStore'

// Calls to /api/me (the signed-in person's watchlist, alerts and notification settings). The server finds the
// account from the Supabase token; a call without one fails with status 401 before anything is sent.
export async function meApi(path, { method = 'GET', body } = {}) {
  const token = useAuthStore.getState().session?.access_token
  if (!token) throw Object.assign(new Error('signin'), { status: 401 })
  const r = await fetch(`/api/me${path}`, {
    method, cache: 'no-store', body: body ? JSON.stringify(body) : undefined,
    headers: { Authorization: `Bearer ${token}`, ...(body ? { 'Content-Type': 'application/json' } : {}) },
  })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw Object.assign(new Error(data.detail || String(r.status)), { status: r.status, detail: data.detail })
  return data
}

// Ask the page shell (App.jsx on the full site, MobileApp.jsx on phones) to show its sign-in panel
export function openSignIn() {
  window.dispatchEvent(new CustomEvent('bfs:open-auth'))
}
