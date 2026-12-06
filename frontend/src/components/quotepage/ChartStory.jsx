import { useRef, useState } from 'react'
import summaryStrings, { fill } from './summaryStrings'

// "Explain this stretch": the stretch of the K-line chart on screen, told by AI from facts the program worked out
// (POST /api/us/chart-story/{symbol}: backend/services/kline_story.py). The server checks every number of the
// AI's text against those facts and drops a text that fails; the facts are listed under the text either way, so
// the reader can check it too. Chinese readers get Chinese, everyone else English, as with the site's other
// AI-written text.

const MIN_DAYS = 5          // kline_story.MIN_DAYS: a shorter stretch is refused
const WHY = { busy: 'kStoryBusy', short: 'kStoryShort', fail: 'kStoryError' }
// A date is written 2026-11-20 and a line may break at its hyphens: each date is kept in one piece
const DATE = /(\d{4}-\d{2}-\d{2})/
const whole = (line) => line.split(DATE).map((part, i) => (i % 2 ? <span key={i} className="nw">{part}</span> : part))

export default function ChartStory({ code, lang, from, to }) {
  const S = summaryStrings(lang)
  const [res, setRes] = useState(null)        // { code, lang } with loading, error or data
  const asked = useRef(0)
  // An answer belongs to the stock and the language it was asked for: never shown for another
  const mine = res && res.code === code && res.lang === lang ? res : null
  const ready = Boolean(code && from && to)

  const ask = async () => {
    const id = ++asked.current
    setRes({ code, lang, loading: true })
    let next
    try {
      const r = await fetch(`/api/us/chart-story/${encodeURIComponent(code)}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ start: from, end: to, lang }),
      })
      next = r.ok ? { data: await r.json() } : { error: r.status === 429 ? 'busy' : r.status === 400 ? 'short' : 'fail' }
    } catch { next = { error: 'fail' } }
    if (id === asked.current) setRes({ code, lang, ...next })       // a newer question has not been asked meanwhile
  }

  const d = mine?.data
  return (
    <div className="qs-k-story">
      <div className="ask">
        <button type="button" disabled={!ready || Boolean(mine?.loading)} onClick={ask}>{S.kStoryBtn}</button>
        {ready && <span className="span">{fill(S.kStorySpan, { from, to })}</span>}
      </div>
      <div aria-live="polite">
        {mine?.loading && <p className="wait">{S.kStoryLoading}</p>}
        {mine?.error && <p className="wait">{fill(S[WHY[mine.error]], { n: MIN_DAYS })}</p>}
        {d && (
          <section className="told">
            <div className="top">
              <h4>{fill(S.kStoryTitle, { from: d.start, to: d.end, n: d.days })}</h4>
              <button type="button" className="qp-link" onClick={() => setRes(null)}>{S.kStoryHide}</button>
            </div>
            {d.text && <p className="text" lang={d.lang}>{whole(d.text)}</p>}
            <p className="qp-note">{d.text ? S.kStoryBy : S.kStoryNoText}</p>
            <h5>{S.kStoryFacts}</h5>
            <ul lang={d.lang}>{d.facts.map((line) => <li key={line}>{whole(line)}</li>)}</ul>
            <p className="qp-note">{S.kStoryFactsNote}</p>
          </section>
        )}
      </div>
    </div>
  )
}
