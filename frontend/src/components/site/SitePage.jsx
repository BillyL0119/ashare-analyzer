import { useState } from 'react'
import DocPage, { RichText } from './DocPage'
import { ABOUT } from './aboutText'
import { TERMS, TERMS_UPDATED } from './termsText'
import { METHOD } from './methodText'

// /about, /terms, /methodology and /contact inside the site's shell. Chinese readers get Chinese; every other
// language gets the English text (these pages are not translated further).

const CONTACT = {
  zh: {
    title: '联系我们', lead: '发现数据错误、页面问题，或者有想法和建议，都可以在这里告诉我们。老师想在课堂上使用网站，也欢迎留言。',
    topic: '关于什么', topics: { bug: '页面出错或打不开', data: '数据不对', idea: '建议和想法', school: '老师和学校', privacy: '隐私或删除数据', other: '其他' },
    message: '想说的话', messageHint: '越具体越好：哪个页面、哪只股票、看到了什么。',
    email: '你的邮箱（可不填）', emailHint: '只用来回复你；不填就无法回复。', name: '怎么称呼你（可不填）',
    send: '发送', sending: '发送中…', tooShort: '请多写几个字。', failed: '没能发送，请稍后再试。', tooMany: '发送得太频繁了，请过一小时再试。',
    badEmail: '邮箱格式好像不对。', doneTitle: '收到了，谢谢！', doneText: '我们会尽快看。如果留了邮箱，需要时会回复你。',
    privacy: '留言只保存在我们的服务器上，详见[隐私政策](/privacy)。',
  },
  en: {
    title: 'Contact us', lead: 'Found a data error or a problem on a page, or have an idea? Tell us here. Teachers who would like to use the site in class are welcome to write too.',
    topic: 'About', topics: { bug: 'A page is broken', data: 'Wrong data', idea: 'Ideas and suggestions', school: 'Teachers and schools', privacy: 'Privacy or deleting data', other: 'Something else' },
    message: 'Your message', messageHint: 'The more specific the better: which page, which stock, what you saw.',
    email: 'Your e-mail (optional)', emailHint: 'Used only to reply; without it we cannot answer you.', name: 'Your name (optional)',
    send: 'Send', sending: 'Sending…', tooShort: 'Please write a little more.', failed: 'Could not send. Please try again later.', tooMany: 'Too many messages; please try again in an hour.',
    badEmail: 'That e-mail address looks wrong.', doneTitle: 'Thank you, it’s on its way!', doneText: 'We will read it soon, and reply if you left an e-mail address and a reply is needed.',
    privacy: 'Messages are stored only on our server; see the [privacy policy](/privacy).',
  },
}

function ContactPage({ zh }) {
  const L = CONTACT[zh ? 'zh' : 'en']
  const [f, setF] = useState({ topic: 'data', message: '', email: '', name: '', website: '' })
  const [state, setState] = useState('idle')
  const [error, setError] = useState('')
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }))
  const send = async (e) => {
    e.preventDefault()
    if (f.message.trim().length < 5) { setError(L.tooShort); return }
    setState('sending'); setError('')
    try {
      const r = await fetch('/api/contact', { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...f, page: document.referrer ? new URL(document.referrer).pathname : null, lang: zh ? 'zh' : 'en' }) })
      if (r.ok) { setState('done'); return }
      const j = await r.json().catch(() => ({}))
      setError(r.status === 429 ? L.tooMany : /e-mail/.test(j.detail || '') ? L.badEmail : L.failed)
    } catch { setError(L.failed) }
    setState('idle')
  }
  const doc = { title: L.title, lead: L.lead, sections: [] }
  return (
    <DocPage doc={doc}>
      {state === 'done' ? (
        <div className="contact-done" role="status"><h2>{L.doneTitle}</h2><p>{L.doneText}</p></div>
      ) : (
        <form className="contact-form" onSubmit={send} noValidate>
          <label htmlFor="ct-topic">{L.topic}
            <select id="ct-topic" value={f.topic} onChange={set('topic')}>
              {Object.entries(L.topics).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
          <label htmlFor="ct-message">{L.message}
            <textarea id="ct-message" value={f.message} onChange={set('message')} maxLength={3000} required />
            <small>{L.messageHint}</small>
          </label>
          <div className="contact-row">
            <label htmlFor="ct-email">{L.email}
              <input id="ct-email" type="email" autoComplete="email" value={f.email} onChange={set('email')} maxLength={254} />
              <small>{L.emailHint}</small>
            </label>
            <label htmlFor="ct-name">{L.name}
              <input id="ct-name" autoComplete="nickname" value={f.name} onChange={set('name')} maxLength={80} />
            </label>
          </div>
          <label className="contact-hp" htmlFor="ct-website" aria-hidden="true">Website
            <input id="ct-website" tabIndex={-1} autoComplete="off" value={f.website} onChange={set('website')} />
          </label>
          {error && <p className="contact-error" role="alert">{error}</p>}
          <div className="contact-actions">
            <button type="submit" className="contact-send" disabled={state === 'sending'}>{state === 'sending' ? L.sending : L.send}</button>
          </div>
          <p className="contact-note"><RichText text={L.privacy} /></p>
        </form>
      )}
    </DocPage>
  )
}

export default function SitePage({ kind, lang }) {
  const zh = lang === 'zh'
  const part = zh ? 'zh' : 'en'
  if (kind === 'contact') return <ContactPage zh={zh} />
  if (kind === 'terms') return <DocPage doc={TERMS[part]} updated={TERMS_UPDATED[part]} contents />
  if (kind === 'methodology') return <DocPage doc={METHOD[part]} contents />
  return <DocPage doc={ABOUT[part]} />
}
