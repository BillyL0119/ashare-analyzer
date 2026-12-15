import { useEffect, useMemo, useState } from 'react'
import casesStrings from '../../components/cases/casesStrings'
import diagramNav, { STUDY_DIAGRAM_LINKS } from '../../components/diagrams/diagramNav'
import governorStrings from '../../components/governor/governorStrings'
import { Navigate, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import useLangStore from '../../store/langStore'
import { useT } from '../i18n'
import { useAPI } from '../data'
import { loc } from '../helpers'
import { Icon } from '../icons'
import { ErrorBox, Section, Skeleton, SkeletonRows } from '../ui'
import LineIcon from '../../components/Icon'
import Elsewhere from '../Elsewhere'

const EXAM_ORDER = ['stocks', 'alevel', 'igcse', 'ap_macro', 'ap_micro', 'ib']
const EXAM_LABEL = { alevel: 'A-Level', igcse: 'IGCSE', ap_macro: 'AP Macro', ap_micro: 'AP Micro', ib: 'IB', stocks: '股票入门' }
const KEY = 'bfs_m_progress'

function useProgress() {
  const [done, setDone] = useState(() => { try { return new Set(JSON.parse(localStorage.getItem(KEY) || '[]')) } catch { return new Set() } })
  const toggle = (exam, id) => {
    const t = `${exam}/${id}`; const next = new Set(done)
    if (next.has(t)) next.delete(t); else next.add(t)
    setDone(next); try { localStorage.setItem(KEY, JSON.stringify([...next])) } catch { /* ignore */ }
  }
  return { has: (exam, id) => done.has(`${exam}/${id}`), toggle }
}

// The study centre's chart lesson and history timeline (full site: /study/kline, /study/events): title, one line
const FULL_SITE = {
  kline: {
    zh: ['K线图入门', '开盘、收盘、最高、最低，常见形态和小测验'],
    en: ['Reading candlestick charts', 'Open, close, high and low, the common patterns, a short quiz'],
    ja: ['ローソク足の読み方', '始値・終値・高値・安値、よくある形と小テスト'],
    ko: ['캔들 차트 읽기', '시가·종가·고가·저가, 자주 보는 모양과 짧은 퀴즈'],
    fr: ['Lire les chandeliers', 'Ouverture, clôture, plus haut, plus bas, les figures courantes, un petit quiz'],
  },
  events: {
    zh: ['经济事件时间轴', '亚洲金融危机、2008 年、新冠冲击……和当时的市场走势'],
    en: ['Economic event timeline', 'The Asian crisis, 2008, the Covid crash, with the markets at the time'],
    ja: ['経済イベント年表', 'アジア通貨危機、2008年、コロナ・ショックと当時の相場'],
    ko: ['경제 사건 연표', '아시아 금융위기, 2008년, 코로나 충격과 당시의 시장'],
    fr: ['Chronologie économique', 'La crise asiatique, 2008, le krach du Covid, avec les marchés de l’époque'],
  },
}

function List() {
  const t = useT(); const nav = useNavigate(); const lang = useLangStore((s) => s.lang)
  const { data, error, reload } = useAPI('/study/curriculum')
  const asked = useLocation().state?.exam   // the address named an exam (ExamAddress below)
  const [exam, setExam] = useState(() => (EXAM_ORDER.includes(asked) ? asked : localStorage.getItem('bfs_m_exam') || 'stocks'))
  const progress = useProgress()
  useEffect(() => {
    // centre the chosen exam in its strip; only the strip moves (scrollIntoView also scrolled the tab itself
    // down on a short phone, cutting off the title)
    const btn = document.querySelector('.m-strip [aria-pressed="true"]'), strip = btn?.closest('.m-strip')
    if (!strip) return
    const b = btn.getBoundingClientRect(), r = strip.getBoundingClientRect()
    strip.scrollLeft += b.left - r.left - (r.width - b.width) / 2
  }, [exam])
  const cur = data?.curricula?.find((c) => c.key === exam)
  const all = useMemo(() => (cur ? (cur.papers ? cur.papers.flatMap((p) => p.topics) : cur.topics || []) : []), [cur])
  const done = all.filter((x) => progress.has(exam, x.id)).length
  const choose = (k) => { setExam(k); try { localStorage.setItem('bfs_m_exam', k) } catch { /* ignore */ } navigator.vibrate?.(8) }

  const topicCard = (topics) => (
    <div className="m-card flush">
      {topics.map((tp) => (
        <button key={tp.id} className="m-row" style={{ padding: '12px 16px' }} onClick={() => nav(`/study/${exam}/${tp.id}`)}>
          <span style={{ width: 22, height: 22, borderRadius: 11, flex: 'none', display: 'grid', placeItems: 'center',
            ...(progress.has(exam, tp.id) ? { background: '#3fb67a', color: '#fff' } : { border: '2px solid var(--text-3)', opacity: .6 }) }}>
            {progress.has(exam, tp.id) && <span style={{ width: 13, height: 13, display: 'block' }}>{Icon.check}</span>}
          </span>
          <div className="m-grow"><div style={{ fontWeight: 600, fontSize: 15 }}>{loc(tp, 'title', lang)}</div><div className="m-label" style={{ marginTop: 3 }}>{t('%lld 个章节', tp.section_count)}</div></div>
          <span className="m-chip">{tp.estimated_time}</span>
          <span style={{ width: 16, color: 'var(--text-3)' }}>{Icon.chevron}</span>
        </button>
      ))}
    </div>
  )

  return (
    <div className="m-stack" style={{ gap: 18 }}>
      <h1 className="m-title" style={{ marginBottom: 0 }}>{t('学习中心')}</h1>
      <button className="m-card" onClick={() => nav('/cases')} style={{ display: 'flex', gap: 12, alignItems: 'center', textAlign: 'left', width: '100%' }}>
        <LineIcon name="file" size={24} style={{ color: 'var(--accent)' }} />
        <span style={{ display: 'grid', gap: 3, minWidth: 0 }}>
          <b style={{ fontSize: 15 }}>{casesStrings(lang).title}</b>
          <span className="m-muted" style={{ fontSize: 13, lineHeight: 1.45 }}>{casesStrings(lang).subtitle}</span>
        </span>
        <span className="m-muted" aria-hidden="true" style={{ marginLeft: 'auto', flex: 'none' }}>›</span>
      </button>
      <button className="m-card" onClick={() => nav('/diagrams')} style={{ display: 'flex', gap: 12, alignItems: 'center', textAlign: 'left', width: '100%' }}>
        <LineIcon name="curves" size={24} style={{ color: 'var(--accent)' }} />
        <span style={{ display: 'grid', gap: 3, minWidth: 0 }}>
          <b style={{ fontSize: 15 }}>{diagramNav(lang).title}</b>
          <span className="m-muted" style={{ fontSize: 13, lineHeight: 1.45 }}>{diagramNav(lang).card}</span>
        </span>
        <span className="m-muted" aria-hidden="true" style={{ marginLeft: 'auto', flex: 'none' }}>›</span>
      </button>
      <button className="m-card" onClick={() => nav('/governor')} style={{ display: 'flex', gap: 12, alignItems: 'center', textAlign: 'left', width: '100%' }}>
        <LineIcon name="landmark" size={24} style={{ color: 'var(--accent)' }} />
        <span style={{ display: 'grid', gap: 3, minWidth: 0 }}>
          <b style={{ fontSize: 15 }}>{governorStrings(lang).title}</b>
          <span className="m-muted" style={{ fontSize: 13, lineHeight: 1.45 }}>{governorStrings(lang).card}</span>
        </span>
        <span className="m-muted" aria-hidden="true" style={{ marginLeft: 'auto', flex: 'none' }}>›</span>
      </button>
      {/* two parts of the study centre the phone UI does not draw itself: they open the full site's page */}
      <div className="m-card flush">
        {['kline', 'events'].map((k) => (
          <button key={k} className="m-row" style={{ padding: '12px 16px', gap: 12 }} onClick={() => nav(`/study/${k}`)}>
            <LineIcon name={k === 'kline' ? 'candles' : 'clock'} size={22} style={{ color: 'var(--accent)', flex: 'none' }} />
            <div className="m-grow">
              <div style={{ fontWeight: 600, fontSize: 15 }}>{(FULL_SITE[k][lang] || FULL_SITE[k].en)[0]}</div>
              <div className="m-label" style={{ marginTop: 3, lineHeight: 1.4 }}>{(FULL_SITE[k][lang] || FULL_SITE[k].en)[1]}</div>
            </div>
            <span style={{ width: 16, flex: 'none', color: 'var(--text-3)' }}>{Icon.chevron}</span>
          </button>
        ))}
      </div>
      <div className="m-strip" style={{ gap: 8 }}>
        {EXAM_ORDER.map((k) => (
          <button key={k} onClick={() => choose(k)} aria-pressed={exam === k} style={{ flex: 'none', padding: '8px 16px', borderRadius: 999, fontWeight: 600, fontSize: 14,
            background: exam === k ? 'var(--accent-fill)' : 'var(--surface-hi)', color: exam === k ? '#fff' : 'var(--text)' }}>{EXAM_LABEL[k].startsWith('股') ? t(EXAM_LABEL[k]) : EXAM_LABEL[k]}</button>
        ))}
      </div>
      {!data ? (error ? <ErrorBox onRetry={reload} /> : <><Skeleton h={78} r={20} /><SkeletonRows rows={4} /></>) : !cur ? null : (
        <>
          <div className="m-card" style={{ display: 'grid', gap: 12 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline' }}>
              <b style={{ fontSize: 14 }}>{t('学习进度')}</b><span className="m-num m-muted" style={{ fontSize: 12, fontWeight: 600 }}>{t('%lld/%lld 已学完', done, all.length)}</span>
            </div>
            <div style={{ height: 8, borderRadius: 4, background: 'var(--surface-hi)', overflow: 'hidden' }}>
              <div style={{ height: '100%', width: `${all.length ? (done / all.length) * 100 : 0}%`, minWidth: done ? 8 : 0, borderRadius: 4, background: 'var(--accent)', transition: 'width .4s' }} />
            </div>
          </div>
          {cur.papers?.length ? cur.papers.map((p) => (
            <Section key={p.id} title={loc(p, 'title', lang)} action={<span className="m-num m-muted">{p.topics.filter((x) => progress.has(exam, x.id)).length}/{p.topics.length}</span>}>{topicCard(p.topics)}</Section>
          )) : topicCard(all)}
        </>
      )}
    </div>
  )
}

function Topic() {
  const { exam, topic } = useParams()
  const t = useT(); const nav = useNavigate(); const lang = useLangStore((s) => s.lang)
  const progress = useProgress()
  const { data, error, reload } = useAPI(`/study/topic/${exam}/${topic}`)
  const gone = error?.message === 'HTTP 404'   // no such lesson (an old or mistyped address): open the exam's list
  const { data: cur } = useAPI('/study/curriculum')
  const [open, setOpen] = useState({})
  const course = useMemo(() => {
    const c = cur?.curricula?.find((x) => x.key === exam)
    return c ? (c.papers ? c.papers.flatMap((p) => p.topics) : c.topics || []) : []
  }, [cur, exam])
  const idx = course.findIndex((x) => x.id === topic)
  const nextTopic = idx >= 0 ? course[idx + 1] || null : null
  // key terms only exist in zh and en
  const terms = (s) => (lang !== 'zh' && s.key_terms_en?.length ? s.key_terms_en : s.key_terms) || []
  const done = progress.has(exam, topic)
  const label = EXAM_ORDER.includes(exam) ? EXAM_LABEL[exam] : null   // not EXAM_LABEL[exam] alone: /study/constructor/x is an address too
  const examName = label?.startsWith('股') ? t(label) : (label || exam.toUpperCase())

  return (
    <div className="m-stack" style={{ gap: 16 }}>
      <div className="m-nav"><button className="m-iconbtn" onClick={() => (window.history.length > 1 ? nav(-1) : nav('/study'))} aria-label={t('返回')}>{Icon.back}</button></div>
      {!data ? (gone ? <Navigate to="/study" replace state={{ exam }} /> : error ? <ErrorBox onRetry={reload} /> : <><Skeleton h={40} w="80%" /><Skeleton h={220} r={20} /></>) : (
        <>
          <div>
            <h1 style={{ fontSize: 28, fontWeight: 600, margin: '0 2px 12px', letterSpacing: -.3, lineHeight: 1.2 }}>{loc(data, 'title', lang)}</h1>
            <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
              <span className="m-chip" style={{ color: 'var(--accent)', background: 'color-mix(in srgb, var(--accent) 14%, transparent)' }}>{examName}</span>
              <span className="m-chip">{t('%lld 个章节', data.sections.length)}</span><span className="m-chip">{data.estimated_time}</span>
            </div>
          </div>
          {data.sections.map((s, i) => {
            const isOpen = open[i] !== false
            return (
              <div className="m-card" key={i} style={{ display: 'grid', gap: 14 }}>
                <button onClick={() => setOpen({ ...open, [i]: !isOpen })} style={{ display: 'flex', alignItems: 'center', gap: 12, textAlign: 'left', width: '100%' }} aria-expanded={isOpen}>
                  <span className="m-num" style={{ width: 28, height: 28, borderRadius: 14, flex: 'none', display: 'grid', placeItems: 'center', fontWeight: 600, fontSize: 13, color: 'var(--accent)', background: 'color-mix(in srgb, var(--accent) 14%, transparent)' }}>{i + 1}</span>
                  <b style={{ flex: 1, fontSize: 17 }}>{loc(s, 'heading', lang)}</b>
                  <span style={{ width: 16, color: 'var(--text-2)', transform: isOpen ? 'rotate(90deg)' : 'none', transition: 'transform .2s' }}>{Icon.chevron}</span>
                </button>
                {isOpen && (
                  <>
                    <p style={{ margin: 0, lineHeight: 1.65, fontSize: 15.5, whiteSpace: 'pre-wrap' }}>{loc(s, 'body', lang)}</p>
                    {STUDY_DIAGRAM_LINKS[s.diagram_type] && (
                      <button onClick={() => nav(STUDY_DIAGRAM_LINKS[s.diagram_type])} style={{ display: 'flex', gap: 8, alignItems: 'center', textAlign: 'left', padding: '10px 12px', borderRadius: 14, fontWeight: 600, fontSize: 14, color: 'var(--accent)', background: 'color-mix(in srgb, var(--accent) 10%, transparent)' }}>
                        <LineIcon name="curves" size={18} />{diagramNav(lang).openLab}<span aria-hidden="true" style={{ marginLeft: 'auto' }}>›</span>
                      </button>
                    )}
                    {terms(s).length > 0 && (
                      <div><div className="m-label" style={{ marginBottom: 8, fontWeight: 600 }}>{t('关键术语')}</div>
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>{terms(s).map((k) => <span key={k} className="m-chip" style={{ fontSize: 12.5, padding: '5px 10px', color: 'var(--accent)', background: 'color-mix(in srgb, var(--accent) 14%, transparent)' }}>{k}</span>)}</div></div>
                    )}
                    {loc(s, 'real_world', lang) && <Callout title={t('真实案例')} color="var(--accent)" text={loc(s, 'real_world', lang)} />}
                    {loc(s, 'exam_tip', lang) && <Callout title={t('考试技巧')} color="#F28B3C" text={loc(s, 'exam_tip', lang)} />}
                  </>
                )}
              </div>
            )
          })}
          <button className="m-btn" onClick={() => progress.toggle(exam, topic)} style={done ? { background: 'color-mix(in srgb, #3fb67a 16%, transparent)', color: '#3fb67a' } : undefined}>
            <span style={{ width: 20, height: 20, marginRight: 8, display: 'inline-block' }}>{Icon.check}</span>{done ? t('已学完') : t('标记为已学完')}
          </button>
          {nextTopic && (
            <button className="m-card" onClick={() => { setOpen({}); nav(`/study/${exam}/${nextTopic.id}`); window.scrollTo(0, 0) }} style={{ display: 'flex', alignItems: 'center', gap: 12, textAlign: 'left', width: '100%' }}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="m-label" style={{ fontWeight: 600 }}>{t('下一课')}</div>
                <div style={{ fontWeight: 600, fontSize: 15, marginTop: 3 }}>{loc(nextTopic, 'title', lang)}</div>
              </div>
              <span style={{ width: 34, height: 34, borderRadius: 17, flex: 'none', display: 'grid', placeItems: 'center', color: 'var(--accent)', background: 'color-mix(in srgb, var(--accent) 14%, transparent)' }}>
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><line x1="5" y1="12" x2="19" y2="12" /><polyline points="12 5 19 12 12 19" /></svg>
              </span>
            </button>
          )}
          <div className="m-footer">{t('仅供学习，不构成投资建议')}</div>
        </>
      )}
    </div>
  )
}

function Callout({ title, color, text }) {
  return (
    <div style={{ padding: 12, borderRadius: 14, background: `color-mix(in srgb, ${color} 10%, transparent)` }}>
      <div style={{ fontSize: 12, fontWeight: 600, color, marginBottom: 6 }}>{title}</div>
      <div style={{ fontSize: 14.5, lineHeight: 1.55 }}>{text}</div>
    </div>
  )
}

// The full site's study addresses, opened on a phone: /study/ib is an exam and /study/ib?topic=ib_6 a lesson of it
// (the case pages link to lessons this way), where this UI writes /study/ib/ib_6. They showed an empty page.
// Reading charts and the big events (/study/kline, /study/events) are pages only the full site has.
function ExamAddress() {
  const { exam } = useParams()
  const topic = new URLSearchParams(useLocation().search).get('topic')
  if (exam === 'ai_teacher') return <Navigate to="/ai-teacher" replace />
  if (!EXAM_ORDER.includes(exam)) return <Elsewhere to="/study" />
  return topic && /^\w+$/.test(topic)
    ? <Navigate to={`/study/${exam}/${topic}`} replace />
    : <Navigate to="/study" replace state={{ exam }} />
}

export default function Learning() {
  return (
    <Routes>
      <Route index element={<List />} />
      <Route path=":exam/:topic" element={<Topic />} />
      <Route path=":exam" element={<ExamAddress />} />
      <Route path="*" element={<Navigate to="/study" replace />} />
    </Routes>
  )
}
