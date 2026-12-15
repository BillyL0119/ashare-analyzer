import { useState, useEffect } from 'react'
import { wordPieces, keepsTogether } from '../utils/wordPieces'
import './quote.css'

// The day's quote from a business leader, pinned to the top of the home page and set large.
// Quotes come in English and Chinese; the other languages show the English one.
// Each speaker has an ink-and-gold portrait (frontend/public/img/portraits, drawn from free-licence photographs by
// backend/tools/build_portraits.py); the quote names it in `portrait`, and the picture links to its credit.
// When the API marks the quote `memorial`, the band becomes a memorial block for that person instead.
const LABEL = { zh: '今日语录', en: 'Quote of the day', ja: '今日の言葉', ko: '오늘의 명언', fr: 'Citation du jour' }
const LOCALE = { zh: 'zh-CN', en: 'en-US', ja: 'ja-JP', ko: 'ko-KR', fr: 'fr-FR' }
const CREDITS = '/img/portraits/credits.html'
const CREDIT_LABEL = { zh: '画像来源', en: 'Portrait credit', ja: '肖像の出典', ko: '초상 출처', fr: 'Crédit du portrait' }

// The memorial block's own words. The last line is what he said of himself (Berkshire Hathaway's tribute of
// 1 December 2026: asked how he wished to be remembered, he chose the word "teacher").
const MEMORIAL = {
  zh: { label: '纪念', line: '有人问他希望怎样被人记住，他只选了一个词：老师。', credit: '照片：美国国际贸易管理局，2015 年，公有领域' },
  en: { label: 'In memoriam', line: 'Asked how he wished to be remembered, he chose one word: teacher.', credit: 'Photo: U.S. International Trade Administration, 2015, public domain' },
  ja: { label: '追悼', line: 'どのように記憶されたいかと問われ、彼が選んだ言葉はひとつ、「教師」でした。', credit: '写真：米国国際貿易局、2015年、パブリックドメイン' },
  ko: { label: '추모', line: '어떻게 기억되고 싶으냐는 질문에 그는 한 단어를 골랐습니다. 선생님.', credit: '사진: 미국 국제무역청, 2015년, 퍼블릭 도메인' },
  fr: { label: 'En mémoire', line: 'Quand on lui demandait quel souvenir il voulait laisser, il répondait d’un mot : professeur.', credit: 'Photo : U.S. International Trade Administration, 2015, domaine public' },
}

// A Chinese quote set this large reads badly when a line ends inside a word (了|解): it may only end between words
function Words({ text, lang }) {
  if (lang !== 'zh-CN') return text
  return wordPieces(text).map((p, i) => (keepsTogether(p) ? <span key={i} className="w">{p}</span> : p))
}

function Memorial({ quote, lang, text, textLang, author, title, phone }) {
  const M = MEMORIAL[lang] || MEMORIAL.en
  const m = quote.memorial
  const long = text.length > (textLang === 'en' ? 110 : 34)
  return (
    <section className={`bfs-memorial${phone ? ' is-phone' : ''}`} aria-label={`${M.label} ${author}`}>
      <img
        className="bfs-memorial-photo" alt="" decoding="async"
        src={`/img/memorial/${m.photo}-sm.webp`}
        srcSet={`/img/memorial/${m.photo}-sm.webp 665w, /img/memorial/${m.photo}-lg.webp 1151w`}
        sizes={phone ? '300px' : '440px'}
      />
      <div className="bfs-memorial-text">
        <p className="bfs-memorial-label">{M.label}</p>
        <h2 className="bfs-memorial-name">{author}</h2>
        <p className="bfs-memorial-years">{m.born}–{m.died}</p>
        <blockquote className={long ? 'is-long' : ''} lang={textLang}>
          <span className="mark" aria-hidden="true">“</span><Words text={text} lang={textLang} /><span className="mark" aria-hidden="true">”</span>
        </blockquote>
        <p className="bfs-memorial-line">{title && <span>{title}</span>}{M.line}</p>
        <p className="bfs-memorial-credit">{M.credit}</p>
      </div>
    </section>
  )
}

// variant: 'band' (one slim row at the top of the desktop home page) or the default stacked card (phone)
export default function QuoteBanner({ lang, variant }) {
  const [quote, setQuote] = useState(null)
  const [loading, setLoading] = useState(true)
  const [noFace, setNoFace] = useState(false)
  const zh = lang === 'zh'

  useEffect(() => {
    fetch('/api/quotes/today')
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => { setQuote(d?.quote_en || d?.quote_cn ? d : null); setLoading(false) })
      .catch(() => setLoading(false))
  }, [])

  if (loading) {
    return (
      <section className={`bfs-quote${variant === 'band' ? ' is-band' : ''}`} aria-hidden="true">
        <div className="skeleton" style={{ height: 14, width: 120, marginBottom: 20 }} />
        <div className="skeleton" style={{ height: 34, width: '80%', marginBottom: 12 }} />
        <div className="skeleton" style={{ height: 34, width: '55%' }} />
      </section>
    )
  }
  if (!quote) return null

  const text = zh ? (quote.quote_cn || quote.quote_en) : (quote.quote_en || quote.quote_cn)
  // The quote's own language (Chinese readers get the Chinese text), so the right typeface is used
  const textLang = text === quote.quote_cn ? 'zh-CN' : 'en'
  const author = zh ? (quote.author_cn || quote.author) : (quote.author || quote.author_cn)
  const title = zh ? (quote.title_cn || quote.title) : (quote.title || quote.title_cn)

  if (quote.memorial?.photo && Number.isFinite(quote.memorial.born) && Number.isFinite(quote.memorial.died)) {
    return <Memorial quote={quote} lang={lang} text={text} textLang={textLang} author={author} title={title} phone={variant !== 'band'} />
  }

  const today = new Date().toLocaleDateString(LOCALE[lang] || 'en-US', { month: 'long', day: 'numeric' })
  const long = text.length > (zh ? 60 : 140)
  const face = !noFace && typeof quote.portrait === 'string' && /^[a-z0-9-]+$/.test(quote.portrait) ? quote.portrait : null

  return (
    <figure className={`bfs-quote${variant === 'band' ? ' is-band' : ''}`}>
      <figcaption className="bfs-quote-head">
        <span>{LABEL[lang] || LABEL.en}</span>
        <span>{today}</span>
      </figcaption>
      <blockquote className={long ? 'is-long' : ''} lang={textLang}>
        <span className="mark" aria-hidden="true">“</span><Words text={text} lang={textLang} /><span className="mark-end" aria-hidden="true">”</span>
      </blockquote>
      {author && (
        <div className="bfs-quote-who">
          {face && (
            <a className="face" href={`${CREDITS}#${face}`} target="_blank" rel="noopener" title={CREDIT_LABEL[lang] || CREDIT_LABEL.en} aria-label={`${CREDIT_LABEL[lang] || CREDIT_LABEL.en}: ${author}`}>
              <img src={`/img/portraits/${face}.webp`} alt="" width="64" height="64" decoding="async" onError={() => setNoFace(true)} />
            </a>
          )}
          <span>
            <b>{author}</b>
            {title && <span className="role">{title}</span>}
          </span>
        </div>
      )}
    </figure>
  )
}
