import { useNavigate } from 'react-router-dom'
import './site.css'

// A plain text page (about, terms, methods, privacy): title, date, lead, numbered sections with a contents list.
// Paragraph strings may hold links written [text](/path); site paths open inside the app, files open as files.

export function RichText({ text }) {
  const navigate = useNavigate()
  const parts = []
  const re = /\[([^\]]+)\]\(([^)]+)\)/g
  let last = 0
  let m
  while ((m = re.exec(text))) {
    if (m.index > last) parts.push(text.slice(last, m.index))
    const [, label, href] = m
    const inApp = href.startsWith('/') && !href.includes('.')
    parts.push(
      <a key={m.index} href={href} onClick={inApp ? (e) => {
        if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
        e.preventDefault()
        navigate(href)
        window.scrollTo(0, 0)
      } : undefined}>{label}</a>,
    )
    last = m.index + m[0].length
  }
  if (last < text.length) parts.push(text.slice(last))
  return parts
}

function Block({ block }) {
  if (typeof block === 'string') return <p><RichText text={block} /></p>
  if (block.list) return <ul>{block.list.map((item) => <li key={item}><RichText text={item} /></li>)}</ul>
  return null
}

export default function DocPage({ doc, updated, contents = false, children }) {
  const ids = doc.sections.map((_, i) => `s${i + 1}`)
  return (
    <article className="doc">
      <header className="doc-head">
        <h1>{doc.title}</h1>
        {updated && <p className="doc-date">{updated}</p>}
        {doc.lead && <p className="doc-lead">{doc.lead}</p>}
      </header>
      {contents && (
        <nav className="doc-toc" aria-label={doc.title}>
          <ol>{doc.sections.map((s, i) => <li key={s.h}><a href={`#${ids[i]}`}>{s.h.replace(/^\d+\.\s*/, '')}</a></li>)}</ol>
        </nav>
      )}
      {doc.sections.map((s, i) => (
        <section key={s.h} id={ids[i]} className="doc-section">
          <h2>{s.h}</h2>
          {s.body.map((b, j) => <Block key={j} block={b} />)}
        </section>
      ))}
      {children}
    </article>
  )
}
