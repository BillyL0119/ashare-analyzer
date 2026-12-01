import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import '../home/practice.css'
import './dailyEvents.css'

// 今日大事 at the top of the news page: the day's four biggest market events (built after each US close by
// backend/services/daily_events.py), one large and three in rows, each with a free-licence photo (credited below).
// Hidden when nothing has been built yet.

const S = {
  zh: { title: '今日大事', kinds: { market: '市场', company: '公司', economy: '经济', world: '世界' }, by: '图片：', ai: '由 AI 根据当天行情和新闻标题整理，可能有误，以原始新闻为准。', plain: '根据当天行情整理。' },
  en: { title: 'Today’s big events', kinds: { market: 'Markets', company: 'Company', economy: 'Economy', world: 'World' }, by: 'Pictures: ', ai: 'Picked and summarised by AI from the day’s market data and headlines; it can be wrong, check the original news.', plain: 'From the day’s market data.' },
  ja: { title: '今日の大きな出来事', kinds: { market: '市場', company: '企業', economy: '経済', world: '世界' }, by: '画像：', ai: 'その日の市場データと見出しからAIが選び要約しました。誤りがある場合があります。', plain: 'その日の市場データから作成。' },
  ko: { title: '오늘의 주요 사건', kinds: { market: '시장', company: '기업', economy: '경제', world: '세계' }, by: '사진: ', ai: '당일 시장 데이터와 헤드라인을 바탕으로 AI가 고르고 요약했습니다. 틀릴 수 있습니다.', plain: '당일 시장 데이터로 정리했습니다.' },
  fr: { title: 'Les grands événements du jour', kinds: { market: 'Marchés', company: 'Entreprise', economy: 'Économie', world: 'Monde' }, by: 'Images : ', ai: 'Choisis et résumés par une IA à partir des données et des titres du jour ; elle peut se tromper.', plain: 'D’après les données de marché du jour.' },
}

const dayLabel = (iso, lang) => {
  if (!iso) return ''
  const d = new Date(`${iso}T12:00:00Z`)
  const loc = { zh: 'zh-CN', ja: 'ja-JP', ko: 'ko-KR', fr: 'fr-FR' }[lang] || 'en-US'
  return d.toLocaleDateString(loc, { month: 'long', day: 'numeric', timeZone: 'UTC' })
}

export default function DailyEvents({ lang }) {
  const L = S[lang] || S.en
  const [data, setData] = useState(null)
  const navigate = useNavigate()
  useEffect(() => {
    let live = true
    fetch(`/api/home/events?lang=${encodeURIComponent(lang)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => { if (live && j?.events?.length >= 1) setData(j) })
      .catch(() => {})
    return () => { live = false }
  }, [lang])
  if (!data) return null

  const open = (link) => (e) => {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    navigate(link)
  }
  const [big, ...rows] = data.events
  const kicker = (ev) => `${L.kinds[ev.kind] || L.kinds.world}${ev.ticker ? ` · ${ev.ticker}` : ''} · ${dayLabel(data.date, lang)}`
  const credits = []
  for (const ev of data.events) {
    const c = ev.picture?.credit
    if (c && !credits.some((x) => x.page === c.page)) credits.push(c)
  }
  return (
    <section className="pg de" aria-labelledby="de-title">
      <h2 id="de-title" className="pg-title">{L.title}</h2>
      <div className="pg-grid">
        <a className="pg-big" href={big.link} onClick={open(big.link)}>
          {big.picture && <img src={big.picture.lg} width="1200" height="600" alt="" loading="lazy" decoding="async" />}
          <span className="pg-kicker">{kicker(big)}</span>
          <span className="pg-big-title">{big.title}</span>
          <span className="pg-big-text">{big.text}</span>
        </a>
        <ul className="pg-list" role="list">
          {rows.map((ev) => (
            <li key={`${ev.title}`}>
              <a className="pg-row" href={ev.link} onClick={open(ev.link)}>
                {ev.picture ? <img src={ev.picture.sm} width="480" height="320" alt="" loading="lazy" decoding="async" /> : <span className="de-noimg" />}
                <span className="pg-row-body">
                  <span className="pg-row-note">{kicker(ev)}</span>
                  <span className="pg-row-title">{ev.title}</span>
                  <span className="pg-row-text">{ev.text}</span>
                </span>
              </a>
            </li>
          ))}
        </ul>
      </div>
      <p className="pg-credit">
        {data.source === 'model' ? L.ai : L.plain}
        {credits.length > 0 && <> {L.by}{credits.map((c, i) => (
          <span key={c.page || i}>{i ? '、' : ''}<a href={c.page} target="_blank" rel="noopener noreferrer">{c.author || 'Wikimedia Commons'}</a>{c.license ? ` (${c.license})` : ''}</span>
        ))}</>}
      </p>
    </section>
  )
}
