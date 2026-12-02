import { useCallback, useEffect, useState } from 'react'
import useAuthStore from '../../store/authStore'
import './site.css'

// /admin/errors: JavaScript errors reported by visitors' browsers (utils/errorReport.js), grouped; admin only.

const S = {
  zh: { title: '页面报错', sub: (a, b) => `最近 24 小时 ${a} 次，累计 ${b} 次`, empty: '没有报错记录。访客的页面出错时会自动记到这里。', clear: '清空（修好之后）',
    signIn: '请先登录管理员账号', denied: '这个账号没有权限。', failed: '加载失败，请稍后重试。', times: (n) => `${n} 次`, recent: (n) => `24 小时内 ${n} 次`,
    first: '第一次', last: '最近一次', pages: '出现的页面', browsers: '浏览器', builds: '版本', stack: '出错位置（技术细节）',
    kinds: { error: '脚本错误', rejection: '未处理的失败', boundary: '页面显示了“出错了”' },
    note: '同一个错误合并成一条。不记录访客的 IP、账号或网址参数，只有页面路径和浏览器类型。' },
  en: { title: 'Page errors', sub: (a, b) => `${a} in the last 24 hours, ${b} in all`, empty: 'No errors recorded. When a visitor’s page breaks it is logged here.', clear: 'Clear (after a fix)',
    signIn: 'Sign in with an admin account', denied: 'This account has no access.', failed: 'Could not load. Try again later.', times: (n) => `${n}×`, recent: (n) => `${n} in 24 h`,
    first: 'First', last: 'Latest', pages: 'Pages', browsers: 'Browsers', builds: 'Builds', stack: 'Where it broke (technical)',
    kinds: { error: 'Script error', rejection: 'Unhandled failure', boundary: 'The page showed the error box' },
    note: 'The same error is one row. No IP address, account or query string is kept: only the page path and the browser family.' },
}
const when = (t) => t.replace('T', ' ').slice(0, 16)
const list = (o) => Object.entries(o || {}).sort((a, b) => b[1] - a[1]).map(([k, n]) => `${k} (${n})`).join(' · ')

export default function AdminErrors({ lang }) {
  const L = S[lang === 'zh' ? 'zh' : 'en']
  const { session, loading } = useAuthStore()
  const token = session?.access_token
  const [data, setData] = useState(null)
  const [state, setState] = useState('loading')
  const call = useCallback((path, opts = {}) => fetch(`/api/admin/client-errors${path}`, {
    ...opts, cache: 'no-store', headers: { Authorization: `Bearer ${token}` } }), [token])
  const load = useCallback(async () => {
    if (loading) return
    if (!token) { setState('signin'); return }
    try {
      const r = await call('')
      if (r.status === 401) { setState('signin'); return }
      if (r.status === 403) { setState('denied'); return }
      if (!r.ok) throw new Error(String(r.status))
      setData(await r.json()); setState('ok')
    } catch { setState('failed') }
  }, [loading, token, call])
  useEffect(() => { load() }, [load])
  const clear = async () => { const r = await call('/clear', { method: 'POST' }); if (r.ok) load() }

  return (
    <article className="doc">
      <header className="doc-head">
        <h1>{L.title}</h1>
        {state === 'ok' && <p className="doc-date">{L.sub(data.last_24h, data.total)}</p>}
      </header>
      {state === 'signin' && <p className="doc-lead">{L.signIn}</p>}
      {state === 'denied' && <p className="doc-lead">{L.denied}</p>}
      {state === 'failed' && <p className="doc-lead" role="alert">{L.failed}</p>}
      {state === 'ok' && (data.errors.length === 0 ? <p className="doc-lead">{L.empty}</p> : (
        <>
          <ul className="msg-list">
            {data.errors.map((e) => (
              <li key={e.id} className="msg-item">
                <div className="msg-meta">
                  <span>{L.kinds[e.kind] || e.kind}</span><span>{L.times(e.count)}</span>{e.last_24h > 0 && <span>{L.recent(e.last_24h)}</span>}
                  <span>{L.first} {when(e.first)}</span><span>{L.last} {when(e.last)}</span>
                </div>
                <p className="msg-text">{e.message}</p>
                <div className="msg-meta err-where">
                  {list(e.paths) && <span>{L.pages}: {list(e.paths)}</span>}
                  {list(e.browsers) && <span>{L.browsers}: {list(e.browsers)}</span>}
                  {e.builds?.length > 0 && <span>{L.builds}: {e.builds.join(', ')}</span>}
                </div>
                {e.stack && <details className="err-stack"><summary>{L.stack}</summary><pre>{e.stack}</pre></details>}
              </li>
            ))}
          </ul>
          <div className="msg-actions"><button type="button" onClick={clear}>{L.clear}</button></div>
        </>
      ))}
      <p className="contact-note" style={{ marginTop: 16 }}>{L.note}</p>
    </article>
  )
}
