import { CC_BY_URL, PRACTICE, PRACTICE_ITEMS } from './practiceStrings'
import './practice.css'

// "Practice and games": the site's hands-on features with real photographs (public domain or CC BY, credited
// below the block). One large feature (the time machine) and three rows, so the block does not read as a grid of
// identical cards. `onOpen(item)` decides how to navigate (desktop tab change / phone router).

export default function PracticeGames({ lang, onOpen, variant = 'desktop' }) {
  const L = PRACTICE[lang] || PRACTICE.en
  const [big, ...rows] = PRACTICE_ITEMS
  const open = (item) => (e) => {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    onOpen(item)
  }
  const b = L[big.key]
  const [c0, who, c1, lic, c2] = L.credit
  return (
    <section className={`pg pg-${variant}`} aria-labelledby="pg-title">
      <h2 id="pg-title" className="pg-title">{L.title}</h2>
      <div className="pg-grid">
        <a className="pg-big" href={big.path} onClick={open(big)}>
          <img src={`/img/home/${big.img}-lg.webp`} width="1200" height="600" alt={b.alt} loading="lazy" decoding="async" />
          <span className="pg-kicker">{b.kicker}</span>
          <span className="pg-big-title">{b.title}</span>
          <span className="pg-big-text">{b.text}</span>
        </a>
        <ul className="pg-list" role="list">
          {rows.map((item) => {
            const x = L[item.key]
            return (
              <li key={item.key}>
                <a className="pg-row" href={item.path} onClick={open(item)}>
                  <img src={`/img/home/${item.img}-sm.webp`} width="480" height="320" alt={x.alt} loading="lazy" decoding="async" />
                  <span className="pg-row-body">
                    <span className="pg-row-title">{x.title}</span>
                    <span className="pg-row-text">{x.text}</span>
                    <span className="pg-row-note">{x.note}</span>
                  </span>
                </a>
              </li>
            )
          })}
        </ul>
      </div>
      <p className="pg-credit">{c0}{who}{c1}<a href={CC_BY_URL} target="_blank" rel="noopener noreferrer">{lic}</a>{c2}</p>
    </section>
  )
}
