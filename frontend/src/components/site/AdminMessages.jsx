import { useCallback, useEffect, useState } from 'react'
import useAuthStore from '../../store/authStore'
import './site.css'

// /admin/messages: what people sent through the contact form (admin only; stored on the server).

const S = {
  zh: { title: '用户留言', sub: (n) => `${n} 条未处理`, empty: '还没有留言。', done: '标为已处理', isDone: '已处理', signIn: '请先登录管理员账号', denied: '这个账号没有权限。', failed: '加载失败，请稍后重试。',
    topics: { bug: '页面出错', data: '数据不对', idea: '建议', school: '老师和学校', privacy: '隐私/删除数据', report: 'App 举报昵称', other: '其他' } },
  en: { title: 'Messages', sub: (n) => `${n} open`, empty: 'No messages yet.', done: 'Mark as handled', isDone: 'Handled', signIn: 'Sign in with an admin account', denied: 'This account has no access.', failed: 'Could not load. Try again later.',
    topics: { bug: 'Broken page', data: 'Wrong data', idea: 'Idea', school: 'Teachers and schools', privacy: 'Privacy / deletion', report: 'Nickname report (app)', other: 'Other' } },
}

export default function AdminMessages({ lang }) {
  const L = S[lang === 'zh' ? 'zh' : 'en']
  const { session, loading } = useAuthStore()
  const token = session?.access_token
  const [data, setData] = useState(null)
  const [state, setState] = useState('loading')
  const call = useCallback((path, opts = {}) => fetch(`/api/admin/contact${path}`, {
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
  const markDone = async (id) => { const r = await call(`/${id}/done`, { method: 'POST' }); if (r.ok) load() }

  return (
    <article className="doc">
      <header className="doc-head">
        <h1>{L.title}</h1>
        {state === 'ok' && <p className="doc-date">{L.sub(data.open)}</p>}
      </header>
      {state === 'signin' && <p className="doc-lead">{L.signIn}</p>}
      {state === 'denied' && <p className="doc-lead">{L.denied}</p>}
      {state === 'failed' && <p className="doc-lead" role="alert">{L.failed}</p>}
      {state === 'ok' && (data.messages.length === 0 ? <p className="doc-lead">{L.empty}</p> : (
        <ul className="msg-list">
          {data.messages.map((m) => (
            <li key={m.id} className={`msg-item${m.done ? ' is-done' : ''}`}>
              <div className="msg-meta">
                <span>{m.ts.replace('T', ' ')}</span><span>{L.topics[m.topic] || m.topic}</span>
                {m.name && <span>{m.name}</span>}
                {m.email && <a href={`mailto:${m.email}`}>{m.email}</a>}
                {m.page && <span>{m.page}</span>}
              </div>
              <p className="msg-text">{m.message}</p>
              <div className="msg-actions">{m.done ? <span>{L.isDone}</span> : <button type="button" onClick={() => markDone(m.id)}>{L.done}</button>}</div>
            </li>
          ))}
        </ul>
      ))}
    </article>
  )
}
