import { useState, useEffect, useRef, useMemo, lazy, Suspense } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import ReactECharts from '../lib/echarts'
import KLineLesson from './KLineLesson'
import { useMobile } from '../hooks/useMobile'
import { T } from '../i18n/translations'
import useAuthStore from '../store/authStore'
import { THEME } from '../utils/chartHelpers'
import useThemeStore from '../store/themeStore'
import diagramNav, { STUDY_DIAGRAM_LINKS } from './diagrams/diagramNav'
import Markdown from '../mobile/Markdown'
const AITeacherPage = lazy(() => import('./AITeacherPage'))

const SIDEBAR_BG  = 'var(--bg-tertiary)'
const CONTENT_BG  = 'var(--bg-primary)'
const BDR         = 'var(--border-primary)'
const MUTED       = 'var(--text-muted)'
const GREEN       = '#4cc38a'
const PROGRESS_BG = 'var(--bg-hover)'

// label / title / board: Chinese; *_en: English; *_ja, *_ko, *_fr where the words are ours (exam names such as
// A-Level, IGCSE, IB and the full AP titles stay as they are in every language). examText() picks one.
const EXAMS = [
  { key: 'stocks', label: '股票入门', label_en: 'Stock Basics', label_ja: '株式入門', label_ko: '주식 입문', label_fr: 'Bases de la bourse',
    title: '美股与股票入门', title_en: 'US Stocks & Investing Basics', title_ja: '米国株と投資の基礎', title_ko: '미국 주식과 투자 기초', title_fr: "Actions américaines et bases de l'investissement",
    color: '#4f86f7', board: '美股 · 基本面 · 投资', board_en: 'US market · Fundamentals · Investing',
    board_ja: '米国市場 · ファンダメンタルズ · 投資', board_ko: '미국 시장 · 펀더멘털 · 투자', board_fr: 'Marché américain · Fondamentaux · Investissement' },
  { key: 'kline',  label: 'K线教学', label_en: 'Reading Charts', label_ja: 'ローソク足の読み方', label_ko: '캔들 차트 읽기', label_fr: 'Lire les chandeliers',
    title: 'K线图入门', title_en: 'Reading Candlestick Charts', color: '#4f86f7', board: 'Candlesticks' },
  { key: 'alevel', label: 'A-Level', label_en: 'A-Level', title: 'A-Level Economics',      title_en: 'A-Level Economics',      color: '#4f86f7', board: 'Cambridge 9708' },
  { key: 'igcse',  label: 'IGCSE',   label_en: 'IGCSE',   title: 'IGCSE Economics',        title_en: 'IGCSE Economics',        color: '#4f86f7', board: 'Cambridge 0455' },
  { key: 'ap_macro', label: 'AP宏观', label_en: 'AP Macro', label_ja: 'AP マクロ', label_ko: 'AP 거시', title: 'AP Macroeconomics', title_en: 'AP Macroeconomics', color: '#4f86f7', board: 'College Board' },
  { key: 'ap_micro', label: 'AP微观', label_en: 'AP Micro', label_ja: 'AP ミクロ', label_ko: 'AP 미시', title: 'AP Microeconomics', title_en: 'AP Microeconomics', color: '#4f86f7', board: 'College Board' },
  { key: 'ib',     label: 'IB',      label_en: 'IB',      title: 'IB Economics SL/HL',     title_en: 'IB Economics SL/HL',     color: '#4f86f7', board: 'IB SL/HL'       },
  { key: 'events', label: '历史事件', label_en: 'Economic History', label_ja: '経済史', label_ko: '경제사', label_fr: 'Histoire économique',
    title: '经济事件时间轴', title_en: 'Economic Event Timeline', color: '#4f86f7', board: 'Timeline' },
  { key: 'ai_teacher', label: 'AI老师', label_en: 'AI Tutor', label_ja: 'AI 先生', label_ko: 'AI 선생님', label_fr: 'Tuteur IA',
    title: 'AI经济学老师', title_en: 'AI Economics Tutor', color: '#4f86f7', board: 'DeepSeek' },
]
// An exam's label, title or board in the reader's language: Chinese, else that language, else English, else the
// one form it has (a name such as 'College Board')
function examText(exam, key, lang) {
  if (lang === 'zh') return exam[key]
  return exam[`${key}_${lang}`] || exam[`${key}_en`] || exam[key]
}

// Stock lessons store bilingual titles as "中文 / English"; show only the half for the reader.
function localTitle(item, lang) {
  if (!item) return ''
  if (lang !== 'zh' && (item[`title_${lang}`] || item.title_en)) return item[`title_${lang}`] || item.title_en
  const raw = item.title || ''
  if (!raw.includes(' / ')) return raw
  const [zhPart, enPart] = raw.split(' / ')
  return lang === 'zh' ? zhPart : enPart
}

function storageKey(exam) { return `bfs_study_${exam}` }
function loadProgress(exam) {
  try { return JSON.parse(localStorage.getItem(storageKey(exam)) || '{}') } catch { return {} }
}
function saveProgress(exam, p) {
  localStorage.setItem(storageKey(exam), JSON.stringify(p))
}

// ── Sidebar topic row ─────────────────────────────────────────────────────────
function TopicRow({ topic, active, read, accentColor, lang, onClick }) {
  const [hover, setHover] = useState(false)
  const displayTitle = localTitle(topic, lang)
  return (
    <div
      onClick={onClick}
      onMouseEnter={() => setHover(true)}
      onMouseLeave={() => setHover(false)}
      style={{
        display: 'flex', alignItems: 'flex-start', gap: 8,
        padding: '8px 12px', cursor: 'pointer', borderRadius: 8,
        background: active
          ? `rgba(${hexToRgb(accentColor)},0.12)`
          : hover ? 'var(--bg-hover)' : 'transparent',
        borderLeft: active ? `3px solid ${accentColor}` : '3px solid transparent',
        marginBottom: 2, transition: 'background 0.12s',
      }}
    >
      <span style={{
        fontSize: 14, lineHeight: '16px', flexShrink: 0,
        color: read ? GREEN : active ? accentColor : 'var(--text-muted)',
      }}>
        {read ? '✓' : '●'}
      </span>
      <div style={{ flex: 1, minWidth: 0 }}>
        {/* long titles wrap (one line cut "Long-Run Consequences of Stabilisation…" off at 199px) */}
        <div style={{
          fontSize: 12, lineHeight: 1.35,
          color: active ? 'var(--text-primary)' : 'var(--text-secondary)',
          fontWeight: active ? 600 : 400,
          overflowWrap: 'anywhere',
        }}>
          {displayTitle}
        </div>
        <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 1 }}>
          {topic.estimated_time}
        </div>
      </div>
    </div>
  )
}

// hex color → "r,g,b" string for rgba()
function hexToRgb(hex) {
  const r = parseInt(hex.slice(1, 3), 16)
  const g = parseInt(hex.slice(3, 5), 16)
  const b = parseInt(hex.slice(5, 7), 16)
  return `${r},${g},${b}`
}

// ── Paper group (collapsible) ─────────────────────────────────────────────────
function PaperGroup({ paper, activeId, progress, accentColor, lang, onSelect }) {
  const [open, setOpen] = useState(true)
  const readCount = paper.topics.filter((t) => progress[t.id]).length
  const paperTitle = localTitle(paper, lang)

  return (
    <div style={{ marginBottom: 8 }}>
      <div
        onClick={() => setOpen((v) => !v)}
        style={{
          display: 'flex', alignItems: 'center', justifyContent: 'space-between',
          padding: '6px 12px', cursor: 'pointer',
          fontSize: 11, fontWeight: 600, letterSpacing: 0,
          color: `rgba(${hexToRgb(accentColor)},0.7)`,
        }}
      >
        <span>{paperTitle}</span>
        <span style={{ fontSize: 10, color: MUTED }}>
          {readCount}/{paper.topics.length} {open ? '▲' : '▼'}
        </span>
      </div>
      {open && paper.topics.map((t) => (
        <TopicRow
          key={t.id}
          topic={t}
          active={t.id === activeId}
          read={!!progress[t.id]}
          accentColor={accentColor}
          lang={lang}
          onClick={() => onSelect(t.id)}
        />
      ))}
    </div>
  )
}

// ── Key term pill ─────────────────────────────────────────────────────────────
function KeyTermPill({ term }) {
  return (
    <span style={{
      fontSize: 11, padding: '3px 9px', borderRadius: 12,
      background: 'rgba(95,115,184,0.15)',
      color: '#8f99dc',
      border: '1px solid rgba(95,115,184,0.2)',
      whiteSpace: 'nowrap',
    }}>
      {term}
    </span>
  )
}

// ── Economic Diagrams (AP Macro) ───────────────────────────────────────────────
const DA = 'rgba(79,134,247,0.45)'   // axis
const DL = 'rgba(154,160,166,0.8)'    // axis label
const DT = 'rgba(232,234,240,0.88)'   // text on diagram

function DiagramWrap({ title, caption, children }) {
  return (
    <div style={{
      background: 'rgba(245,158,11,0.04)',
      border: '1px solid rgba(245,158,11,0.18)',
      borderRadius: 10, padding: '12px 14px 10px',
      marginLeft: 15, marginBottom: 14,
    }}>
      <div style={{ fontSize: 10, fontWeight: 600, color: 'var(--accent-gold)', letterSpacing: 0, marginBottom: 8 }}>
        {title}
      </div>
      <svg viewBox="0 0 500 295" overflow="visible" style={{ width: '100%', display: 'block', maxWidth: 520 }}>
        {children}
      </svg>
      {caption && (
        <div style={{ fontSize: 11, color: 'rgba(154,160,166,0.72)', marginTop: 6, lineHeight: 1.5 }}>
          {caption}
        </div>
      )}
    </div>
  )
}

function ChartAxes({ xlabel, ylabel }) {
  return (
    <>
      <line x1="55" y1="235" x2="420" y2="235" stroke={DA} strokeWidth="1.5"/>
      <polygon points="418,231 426,235 418,239" fill={DA}/>
      <line x1="55" y1="235" x2="55" y2="18" stroke={DA} strokeWidth="1.5"/>
      <polygon points="51,20 55,12 59,20" fill={DA}/>
      <text x="237" y="270" textAnchor="middle" fill={DL} fontSize="11" fontWeight="600">{xlabel}</text>
      <text x="15" y="127" textAnchor="middle" fill={DL} fontSize="11" fontWeight="600" transform="rotate(-90,15,127)">{ylabel}</text>
    </>
  )
}

function PPCDiagram() {
  return (
    <DiagramWrap
      title="Production Possibilities Curve (PPC)"
      caption="Concave shape = increasing opportunity costs. Points ON curve = productive efficiency. Outward shift = long-run economic growth (better technology or more resources)."
    >
      <ChartAxes xlabel="Good X →" ylabel="Good Y →"/>
      {/* PPC: quarter-ellipse a=290 b=180, κ=0.5523
          M(55+290,235) C(55+290,235−κ·180) (55+κ·290,235−180) (55,235−180)
          = M(345,235) C(345,136) (215,55) (55,55) */}
      <path d="M 345,235 C 345,136 215,55 55,55" fill="none" stroke="#f59e0b" strokeWidth="2.5"/>
      {/* PPC'(growth): same ellipse ×1.25 → a'=362.5 b'=225
          M(418,235) C(418,111) (255,10) (55,10) — every point 1.25× farther from origin */}
      <path d="M 418,235 C 418,111 255,10 55,10" fill="none" stroke="#f59e0b" strokeWidth="1.8" strokeDasharray="6,4" opacity="0.55"/>
      <text x="62" y="48" fill="#f59e0b" fontSize="11" fontWeight="700">PPC</text>
      <text x="70" y="22" fill="#f59e0b" fontSize="10" opacity="0.62">PPC' (growth)</text>
      {/* A: Efficient — on PPC at t=45°: (55+290·cos45°, 235−180·sin45°)=(260,108) */}
      <circle cx="260" cy="108" r="5.5" fill="#f59e0b" stroke="#0f1117" strokeWidth="2"/>
      <text x="252" y="100" textAnchor="end" fill={DT} fontSize="10.5">A: Efficient</text>
      {/* B: Inefficient — inside PPC; (155/290)²+(70/180)²=0.44<1 ✓ */}
      <circle cx="210" cy="165" r="5.5" fill="#6c9cff" stroke="#0f1117" strokeWidth="2"/>
      <text x="220" y="160" fill={DT} fontSize="10.5">B: Inefficient</text>
      {/* C: outside PPC, inside PPC'; (250/290)²+(135/180)²=1.31>1, (250/362.5)²+(135/225)²=0.84<1 ✓ */}
      <circle cx="305" cy="100" r="5.5" fill="#e5484d" stroke="#0f1117" strokeWidth="2"/>
      <text x="315" y="95" fill={DT} fontSize="10.5">C: Unattainable</text>
      {/* Growth arrow: from PPC outward to PPC' at t≈30° */}
      <path d="M 310,143 Q 338,131 366,122" stroke="#f59e0b" strokeWidth="1.3" fill="none" opacity="0.5"/>
      <polygon points="365,116 372,122 364,127" fill="#f59e0b" opacity="0.5"/>
    </DiagramWrap>
  )
}

function ASModelDiagram() {
  return (
    <DiagramWrap
      title="Aggregate Supply — SRAS & LRAS"
      caption="SRAS slopes up: sticky wages in short run. LRAS is vertical at Yf (potential output). A leftward SRAS shift (e.g. oil shock) causes stagflation: ↑P and ↓Y simultaneously."
    >
      <ChartAxes xlabel="Real GDP →" ylabel="Price Level (P) →"/>
      <line x1="268" y1="235" x2="268" y2="18" stroke="#9d97d3" strokeWidth="2.2" strokeDasharray="6,4"/>
      <text x="271" y="14" fill="#9d97d3" fontSize="10.5" fontWeight="700">LRAS</text>
      <text x="262" y="254" fill="#9d97d3" fontSize="10">Yf</text>
      <line x1="75" y1="55" x2="390" y2="228" stroke="#f59e0b" strokeWidth="1.8" opacity="0.72"/>
      <text x="73" y="51" fill="#f59e0b" fontSize="10.5" fontWeight="700">AD</text>
      <line x1="68" y1="228" x2="385" y2="52" stroke="#4cc38a" strokeWidth="2.2"/>
      <text x="388" y="48" fill="#4cc38a" fontSize="10.5" fontWeight="700">SRAS₁</text>
      <line x1="68" y1="188" x2="345" y2="42" stroke="#4cc38a" strokeWidth="1.8" strokeDasharray="6,4" opacity="0.52"/>
      <text x="348" y="38" fill="#4cc38a" fontSize="10" opacity="0.62">SRAS₂</text>
      <circle cx="228" cy="139" r="5.5" fill="white" stroke="#0f1117" strokeWidth="2"/>
      <text x="236" y="134" fill={DT} fontSize="10">E₁</text>
      <circle cx="195" cy="121" r="4.5" fill="#e5484d" stroke="#0f1117" strokeWidth="1.5"/>
      <text x="190" y="110" textAnchor="end" fill="#e5484d" fontSize="10">E₂ (stagflation)</text>
      <path d="M 224,136 L 198,122" stroke="rgba(229,72,77,0.55)" strokeWidth="1.3" strokeDasharray="3,3"/>
      <line x1="52" y1="139" x2="228" y2="139" stroke="rgba(255,255,255,0.08)" strokeWidth="1" strokeDasharray="4,3"/>
      <text x="36" y="143" fill="rgba(232,234,240,0.5)" fontSize="10">P₁</text>
      <line x1="52" y1="121" x2="195" y2="121" stroke="rgba(229,72,77,0.14)" strokeWidth="1" strokeDasharray="4,3"/>
      <text x="36" y="125" fill="rgba(229,72,77,0.55)" fontSize="10">P₂↑</text>
    </DiagramWrap>
  )
}

function ADASDiagram() {
  return (
    <DiagramWrap
      title="AD-AS Model — Recessionary Gap & Self-Correction"
      caption="Y₁ < Yf → recessionary gap. Self-correction: excess unemployment → wages fall → SRAS shifts right → economy returns to Yf at lower P. Active policy: fiscal/monetary stimulus shifts AD₁→AD₂."
    >
      <ChartAxes xlabel="Real GDP →" ylabel="Price Level (P) →"/>
      <line x1="285" y1="235" x2="285" y2="18" stroke="#9d97d3" strokeWidth="2.2" strokeDasharray="7,4"/>
      <text x="288" y="14" fill="#9d97d3" fontSize="10.5" fontWeight="700">LRAS</text>
      <text x="279" y="250" fill="#9d97d3" fontSize="10">Yf</text>
      <line x1="68" y1="228" x2="390" y2="50" stroke="#4cc38a" strokeWidth="2"/>
      <text x="393" y="47" fill="#4cc38a" fontSize="10.5" fontWeight="700">SRAS</text>
      <line x1="68" y1="52" x2="375" y2="228" stroke="#6c9cff" strokeWidth="2"/>
      <text x="65" y="48" fill="#6c9cff" fontSize="10.5" fontWeight="700">AD₁</text>
      <line x1="130" y1="52" x2="418" y2="215" stroke="#6c9cff" strokeWidth="1.8" strokeDasharray="6,4" opacity="0.52"/>
      <text x="422" y="219" fill="#6c9cff" fontSize="10" opacity="0.62">AD₂</text>
      <path d="M 224,141 L 257,124" stroke="#6c9cff" strokeWidth="1.3" fill="none" opacity="0.58"/>
      <polygon points="251,118 259,124 251,130" fill="#6c9cff" opacity="0.58"/>
      <circle cx="224" cy="141" r="5.5" fill="white" stroke="#0f1117" strokeWidth="2"/>
      <text x="232" y="136" fill={DT} fontSize="10">E₁</text>
      <line x1="224" y1="235" x2="224" y2="240" stroke={DA} strokeWidth="1.5"/>
      <line x1="224" y1="242" x2="285" y2="242" stroke="rgba(229,72,77,0.58)" strokeWidth="1.5"/>
      <polygon points="283,238 290,242 283,246" fill="rgba(229,72,77,0.58)"/>
      <text x="218" y="250" fill="rgba(232,234,240,0.52)" fontSize="10">Y₁</text>
      <text x="254" y="250" fill="rgba(229,72,77,0.72)" textAnchor="middle" fontSize="9.5">gap</text>
      <line x1="55" y1="141" x2="224" y2="141" stroke="rgba(255,255,255,0.08)" strokeWidth="1" strokeDasharray="4,3"/>
      <text x="38" y="145" fill="rgba(232,234,240,0.52)" fontSize="10">P*</text>
    </DiagramWrap>
  )
}

function MoneyMarketDiagram() {
  return (
    <DiagramWrap
      title="Money Market — Nominal Interest Rate Determination"
      caption="Ms is vertical (Fed-controlled). Md slopes down: lower i → hold more money. Fed buys bonds (OMO) → Ms shifts right → i falls → investment rises → AD shifts right."
    >
      <ChartAxes xlabel="Quantity of Money →" ylabel="Nominal Interest Rate (i) →"/>
      <line x1="225" y1="235" x2="225" y2="22" stroke="#4cc38a" strokeWidth="2.2"/>
      <text x="228" y="18" fill="#4cc38a" fontSize="10.5" fontWeight="700">Ms₁</text>
      <text x="219" y="254" fill="rgba(232,234,240,0.52)" fontSize="10">M*</text>
      <line x1="290" y1="235" x2="290" y2="22" stroke="#4cc38a" strokeWidth="1.8" strokeDasharray="6,4" opacity="0.48"/>
      <text x="293" y="18" fill="#4cc38a" fontSize="10" opacity="0.52">Ms₂</text>
      <line x1="72" y1="52" x2="398" y2="228" stroke="#6c9cff" strokeWidth="2.2"/>
      <text x="70" y="48" fill="#6c9cff" fontSize="11" fontWeight="700">Md</text>
      <circle cx="225" cy="135" r="5.5" fill="white" stroke="#0f1117" strokeWidth="2"/>
      <line x1="55" y1="135" x2="225" y2="135" stroke="rgba(255,255,255,0.08)" strokeWidth="1" strokeDasharray="4,3"/>
      <text x="32" y="139" fill="rgba(232,234,240,0.62)" fontSize="10">i*</text>
      <circle cx="290" cy="170" r="4.5" fill="#4cc38a" stroke="#0f1117" strokeWidth="1.5" opacity="0.68"/>
      <line x1="55" y1="170" x2="290" y2="170" stroke="rgba(76,195,138,0.16)" strokeWidth="1" strokeDasharray="4,3"/>
      <text x="32" y="174" fill="rgba(76,195,138,0.62)" fontSize="10">i₂↓</text>
      <path d="M 50,138 L 50,166" stroke="rgba(76,195,138,0.5)" strokeWidth="1.3"/>
      <polygon points="46,163 50,170 54,163" fill="rgba(76,195,138,0.5)"/>
      <text x="308" y="152" fill="rgba(76,195,138,0.65)" fontSize="10">Fed buys</text>
      <text x="308" y="164" fill="rgba(76,195,138,0.65)" fontSize="10">bonds →</text>
      <text x="308" y="176" fill="rgba(76,195,138,0.65)" fontSize="10">i falls</text>
    </DiagramWrap>
  )
}

function LoanableFundsDiagram() {
  return (
    <DiagramWrap
      title="Loanable Funds Market — Real Interest Rate"
      caption="S_LF = household saving + capital inflows. D_LF = private investment + gov't borrowing. Gov't deficit shifts D right → r rises → private investment is crowded out."
    >
      <ChartAxes xlabel="Quantity of Loanable Funds →" ylabel="Real Interest Rate (r) →"/>
      <line x1="68" y1="228" x2="392" y2="52" stroke="#4cc38a" strokeWidth="2.2"/>
      <text x="394" y="48" fill="#4cc38a" fontSize="10.5" fontWeight="700">S_LF</text>
      <line x1="68" y1="52" x2="392" y2="228" stroke="#6c9cff" strokeWidth="2.2"/>
      <text x="65" y="48" fill="#6c9cff" fontSize="10.5" fontWeight="700">D_LF</text>
      <line x1="130" y1="52" x2="418" y2="210" stroke="#6c9cff" strokeWidth="1.8" strokeDasharray="6,4" opacity="0.52"/>
      <text x="422" y="214" fill="#6c9cff" fontSize="10" opacity="0.62">D₂</text>
      <circle cx="230" cy="140" r="5.5" fill="white" stroke="#0f1117" strokeWidth="2"/>
      <line x1="55" y1="140" x2="230" y2="140" stroke="rgba(255,255,255,0.08)" strokeWidth="1" strokeDasharray="4,3"/>
      <text x="32" y="144" fill="rgba(232,234,240,0.62)" fontSize="10">r*</text>
      <circle cx="260" cy="124" r="4.5" fill="#e5484d" stroke="#0f1117" strokeWidth="1.5"/>
      <line x1="55" y1="124" x2="260" y2="124" stroke="rgba(229,72,77,0.16)" strokeWidth="1" strokeDasharray="4,3"/>
      <text x="32" y="128" fill="rgba(229,72,77,0.65)" fontSize="10">r₂↑</text>
      <text x="275" y="138" fill="#e5484d" fontSize="10">Crowding</text>
      <text x="275" y="150" fill="#e5484d" fontSize="10">out ↑r</text>
      <path d="M 50,137 L 50,127" stroke="rgba(229,72,77,0.5)" strokeWidth="1.3"/>
      <polygon points="46,130 50,123 54,130" fill="rgba(229,72,77,0.5)"/>
      <path d="M 228,137 L 257,122" stroke="#6c9cff" strokeWidth="1.2" fill="none" opacity="0.52"/>
      <polygon points="255,118 262,124 254,130" fill="#6c9cff" opacity="0.52"/>
    </DiagramWrap>
  )
}

function PhillipsDiagram() {
  return (
    <DiagramWrap
      title="Phillips Curve — SRPC & LRPC"
      caption="SRPC: short-run trade-off (↓ unemployment → ↑ inflation). LRPC: vertical at NAIRU — no long-run trade-off. Supply shock or rising expectations shifts SRPC right: stagflation."
    >
      <ChartAxes xlabel="Unemployment Rate (%) →" ylabel="Inflation Rate (%) →"/>
      <line x1="232" y1="235" x2="232" y2="20" stroke="#9d97d3" strokeWidth="2.2" strokeDasharray="7,4"/>
      <text x="236" y="16" fill="#9d97d3" fontSize="10.5" fontWeight="700">LRPC</text>
      <text x="219" y="252" fill="#9d97d3" fontSize="10">NAIRU</text>
      <path d="M 95,52 Q 200,130 390,220" fill="none" stroke="#f59e0b" strokeWidth="2.2"/>
      <text x="92" y="48" fill="#f59e0b" fontSize="10.5" fontWeight="700">SRPC₁</text>
      <path d="M 158,52 Q 265,130 420,208" fill="none" stroke="#f59e0b" strokeWidth="1.8" strokeDasharray="6,4" opacity="0.52"/>
      <text x="424" y="212" fill="#f59e0b" fontSize="10" opacity="0.62">SRPC₂</text>
      <path d="M 262,130 L 300,130" stroke="#e5484d" strokeWidth="1.3" fill="none"/>
      <polygon points="299,126 306,130 299,134" fill="#e5484d"/>
      <text x="308" y="118" fill="#e5484d" fontSize="10">Stagflation /</text>
      <text x="308" y="130" fill="#e5484d" fontSize="10">↑ expectations</text>
      <circle cx="148" cy="88" r="5.5" fill="#f59e0b" stroke="#0f1117" strokeWidth="2"/>
      <text x="156" y="84" fill={DT} fontSize="10.5">A (low u, high π)</text>
      <circle cx="320" cy="186" r="5.5" fill="#f59e0b" stroke="#0f1117" strokeWidth="2"/>
      <text x="432" y="182" textAnchor="end" fill={DT} fontSize="10.5">B (high u, low π)</text>
      <path d="M 314,183 L 159,91" stroke="rgba(232,234,240,0.18)" strokeWidth="1.2" strokeDasharray="3,3"/>
      <text x="222" y="148" fill="rgba(232,234,240,0.38)" fontSize="9.5" transform="rotate(-33,222,148)">trade-off</text>
    </DiagramWrap>
  )
}

function ForexDiagram() {
  return (
    <DiagramWrap
      title="Foreign Exchange Market — USD"
      caption="D_USD from foreigners buying US goods/assets. S_USD from Americans buying foreign goods/assets. Fed raises rates → D shifts right → USD appreciates (e rises) → NX falls → AD shifts left."
    >
      <ChartAxes xlabel="Quantity of USD →" ylabel="Exchange Rate (e = $/USD) →"/>
      <line x1="72" y1="52" x2="392" y2="228" stroke="#6c9cff" strokeWidth="2.2"/>
      <text x="68" y="48" fill="#6c9cff" fontSize="10.5" fontWeight="700">D_USD</text>
      <line x1="72" y1="228" x2="392" y2="52" stroke="#4cc38a" strokeWidth="2.2"/>
      <text x="394" y="48" fill="#4cc38a" fontSize="10.5" fontWeight="700">S_USD</text>
      <line x1="138" y1="52" x2="416" y2="210" stroke="#6c9cff" strokeWidth="1.8" strokeDasharray="6,4" opacity="0.52"/>
      <text x="420" y="214" fill="#6c9cff" fontSize="10" opacity="0.62">D₂</text>
      <circle cx="232" cy="140" r="5.5" fill="white" stroke="#0f1117" strokeWidth="2"/>
      <line x1="55" y1="140" x2="232" y2="140" stroke="rgba(255,255,255,0.08)" strokeWidth="1" strokeDasharray="4,3"/>
      <text x="31" y="144" fill="rgba(232,234,240,0.62)" fontSize="10">e*</text>
      <text x="226" y="254" fill="rgba(232,234,240,0.52)" fontSize="10">Q*</text>
      <circle cx="263" cy="123" r="4.5" fill="#6c9cff" stroke="#0f1117" strokeWidth="1.5" opacity="0.68"/>
      <line x1="55" y1="123" x2="263" y2="123" stroke="rgba(108,156,255,0.16)" strokeWidth="1" strokeDasharray="4,3"/>
      <text x="28" y="127" fill="rgba(108,156,255,0.65)" fontSize="10">e₂↑</text>
      <text x="282" y="136" fill="rgba(108,156,255,0.72)" fontSize="10">USD</text>
      <text x="282" y="148" fill="rgba(108,156,255,0.72)" fontSize="10">appreciates</text>
      <path d="M 50,137 L 50,126" stroke="rgba(108,156,255,0.5)" strokeWidth="1.3"/>
      <polygon points="46,129 50,122 54,129" fill="rgba(108,156,255,0.5)"/>
      <path d="M 228,137 L 260,121" stroke="#6c9cff" strokeWidth="1.2" fill="none" opacity="0.52"/>
      <polygon points="258,117 265,123 257,129" fill="#6c9cff" opacity="0.52"/>
    </DiagramWrap>
  )
}

function EconDiagram({ type }) {
  switch (type) {
    case 'ppc':            return <PPCDiagram />
    case 'as_model':       return <ASModelDiagram />
    case 'ad_as_gap':      return <ADASDiagram />
    case 'money_market':   return <MoneyMarketDiagram />
    case 'loanable_funds': return <LoanableFundsDiagram />
    case 'phillips':       return <PhillipsDiagram />
    case 'forex':          return <ForexDiagram />
    default:               return null
  }
}

// ── Section block ─────────────────────────────────────────────────────────────
const REAL_WORLD_LABEL = { zh: '现实案例', en: 'Real-world connection', ja: '現実の事例', ko: '실제 사례', fr: 'Lien avec le réel' }
const KEY_POINT_LABEL  = { zh: '要点', en: 'Key point', ja: 'ポイント', ko: '핵심', fr: 'À retenir' }
const EXAM_TIP_LABEL   = { zh: '考试要点', en: 'Exam tip', ja: '試験のポイント', ko: '시험 팁', fr: "Conseil d'examen" }

function SectionBlock({ section, index, total, lang, exam }) {
  const navigate = useNavigate()
  const pick = (key) => {
    if (lang === 'zh') return section[key]
    if (lang === 'en') return section[`${key}_en`] || section[key]
    return section[`${key}_${lang}`] || section[`${key}_en`] || section[key]
  }
  const heading   = pick('heading')
  const body      = pick('body')
  const realWorld = pick('real_world')
  const examTip   = pick('exam_tip')

  return (
    <div style={{ marginBottom: index < total - 1 ? 32 : 0 }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 14 }}>
        <h3 style={{ margin: 0, fontSize: 17, fontWeight: 600, color: 'var(--text-primary)' }}>
          {heading}
        </h3>
      </div>

      <p style={{ fontSize: 14, lineHeight: 1.85, color: 'var(--text-secondary)', margin: '0 0 14px', }}>
        {body}
      </p>

      {section.diagram_type && <EconDiagram type={section.diagram_type} />}
      {STUDY_DIAGRAM_LINKS[section.diagram_type] && (
        <a href={STUDY_DIAGRAM_LINKS[section.diagram_type]} onClick={(e) => { e.preventDefault(); navigate(STUDY_DIAGRAM_LINKS[section.diagram_type]) }}
          style={{ display: 'inline-flex', gap: 6, alignItems: 'center', margin: '-4px 0 14px 15px', fontSize: 13, fontWeight: 600, color: '#4f86f7', textDecoration: 'none' }}>
          {diagramNav(lang).openLab}
        </a>
      )}

      {(() => {
        const terms = (lang !== 'zh' && section.key_terms_en?.length > 0)
          ? section.key_terms_en
          : section.key_terms
        return terms?.length > 0 ? (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 14 }}>
            {terms.map((t) => <KeyTermPill key={t} term={t} />)}
          </div>
        ) : null
      })()}

      {realWorld && (
        <div style={{
          border: '1px solid var(--border-primary)',
          borderRadius: 6,
          padding: '12px 16px',
          marginBottom: 12,
        }}>
          <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--accent-gold)', marginBottom: 6, letterSpacing: 0 }}>
            {REAL_WORLD_LABEL[lang] || REAL_WORLD_LABEL.en}
          </div>
          <div style={{ fontSize: 13, lineHeight: 1.7, color: 'var(--text-secondary)' }}>
            {realWorld}
          </div>
        </div>
      )}

      {examTip && (
        <div style={{
          border: '1px solid var(--border-primary)',
          borderRadius: 6,
          padding: '12px 16px',
          marginBottom: 12,
        }}>
          <div style={{ fontSize: 11, fontWeight: 600, color: 'var(--accent-gold)', marginBottom: 6, letterSpacing: 0 }}>
            {(exam === 'stocks' ? KEY_POINT_LABEL : EXAM_TIP_LABEL)[lang] || EXAM_TIP_LABEL.en}
          </div>
          <div style={{ fontSize: 13, lineHeight: 1.7, color: 'var(--text-secondary)' }}>
            {examTip}
          </div>
        </div>
      )}

      {index < total - 1 && (
        <div style={{ height: 1, background: 'var(--border-primary)', margin: '24px 0 0' }} />
      )}
    </div>
  )
}

// ── AI Tutor ──────────────────────────────────────────────────────────────────
// The quick-ask box under a lesson, in the reader's language (the answer comes back in it too: lang goes to the server)
const TUTOR_TEXT = {
  zh: { title: 'AI 导师', sub: '对这个课题有任何问题，都可以问我', ph: '问AI导师任何问题...', thinking: 'AI 思考中...',
    unavailable: '抱歉，AI 暂时无法回答。', network: '网络错误，请重试。', shown: (n) => `显示最近 ${n} 条问答` },
  en: { title: 'Ask AI Tutor', sub: 'Ask anything about this topic', ph: 'Ask anything about this topic...', thinking: 'AI is thinking...',
    unavailable: 'Sorry, AI is temporarily unavailable.', network: 'Network error. Please try again.', shown: (n) => `Showing last ${n} Q&A` },
  ja: { title: 'AI 先生に質問', sub: 'このテーマについて何でも聞いてください', ph: 'このテーマについて質問する...', thinking: 'AI が考えています...',
    unavailable: '申し訳ありません。AI は今は回答できません。', network: '通信エラーです。もう一度お試しください。', shown: (n) => `最近の質問 ${n} 件を表示` },
  ko: { title: 'AI 선생님에게 질문', sub: '이 주제에 대해 무엇이든 물어보세요', ph: '이 주제에 대해 질문하기...', thinking: 'AI가 생각하는 중...',
    unavailable: '죄송합니다. 지금은 AI가 답할 수 없습니다.', network: '네트워크 오류입니다. 다시 시도하세요.', shown: (n) => `최근 질문 ${n}개 표시` },
  fr: { title: 'Demander au tuteur IA', sub: 'Posez n’importe quelle question sur ce thème', ph: 'Votre question sur ce thème...', thinking: 'L’IA réfléchit...',
    unavailable: 'Désolé, l’IA ne peut pas répondre pour le moment.', network: 'Erreur réseau. Réessayez.', shown: (n) => `${n} dernière${n > 1 ? 's' : ''} question${n > 1 ? 's' : ''}` },
}

function AITutor({ topicId, exam, lang, accentColor }) {
  const tx = TUTOR_TEXT[lang] || TUTOR_TEXT.en
  const [input,   setInput]   = useState('')
  const [loading, setLoading] = useState(false)
  const [history, setHistory] = useState([])   // [{q, answer, displayed}]
  const timerRef = useRef(null)

  // Typewriter: when a new answer arrives, animate it char by char
  useEffect(() => {
    const last = history[history.length - 1]
    if (!last || last.displayed === last.answer) return
    clearInterval(timerRef.current)
    let idx = last.displayed.length
    timerRef.current = setInterval(() => {
      idx += 2  // 2 chars per tick for speed
      setHistory((prev) => {
        const updated = [...prev]
        const item = updated[updated.length - 1]
        if (idx >= item.answer.length) {
          clearInterval(timerRef.current)
          updated[updated.length - 1] = { ...item, displayed: item.answer }
        } else {
          updated[updated.length - 1] = { ...item, displayed: item.answer.slice(0, idx) }
        }
        return updated
      })
    }, 18)
    return () => clearInterval(timerRef.current)
  }, [history.length]) // eslint-disable-line react-hooks/exhaustive-deps

  const submit = () => {
    const q = input.trim()
    if (!q || loading) return
    setInput('')
    setLoading(true)
    fetch('/api/study/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: q, topic_id: topicId, exam, lang }),
    })
      .then((r) => r.json())
      .then((d) => {
        const answer = d.answer || tx.unavailable
        setHistory((prev) => {
          const next = [...prev, { q, answer, displayed: '' }].slice(-3)
          return next
        })
        // Track AI tutor usage
        fetch('/api/analytics/track', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ device_id: localStorage.getItem('bfs_device_id') || 'anon', event: 'feature', feature: 'ai_tutor' }),
        }).catch(() => {})
      })
      .catch(() => {
        setHistory((prev) => [...prev, {
          q, answer: tx.network, displayed: '',
        }].slice(-3))
      })
      .finally(() => setLoading(false))
  }

  const handleKey = (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit() } }

  return (
    <div style={{ marginTop: 40, paddingTop: 28, borderTop: '1px solid rgba(79,134,247,0.10)' }}>
      {/* Header */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
        <div>
          <div style={{ fontSize: 15, fontWeight: 600, color: 'var(--text-primary)' }}>
            {tx.title}
          </div>
          <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 1 }}>
            {tx.sub}
          </div>
        </div>
      </div>

      {/* Past Q&A */}
      {history.map((item, i) => (
        <div key={i} style={{ marginBottom: 16 }}>
          {/* Question bubble */}
          <div style={{
            display: 'flex', justifyContent: 'flex-end', marginBottom: 8,
          }}>
            <div style={{
              background: `rgba(${hexToRgb(accentColor)},0.12)`,
              border: `1px solid rgba(${hexToRgb(accentColor)},0.2)`,
              borderRadius: '12px 12px 4px 12px',
              padding: '8px 14px',
              maxWidth: '75%',
              fontSize: 13, color: 'var(--text-primary)', lineHeight: 1.6,
            }}>
              {item.q}
            </div>
          </div>
          {/* Answer */}
          <div style={{
            borderLeft: '2px solid var(--border-glow)',
            background: 'transparent',
            borderRadius: 0,
            padding: '12px 16px',
            fontSize: 13, color: 'var(--text-primary)', lineHeight: 1.8,
            whiteSpace: 'pre-wrap',
          }}>
            <Markdown text={item.displayed} />
            {item.displayed.length < item.answer.length && (
              <span style={{ opacity: 0.5, animation: 'blink 1s infinite' }}>▋</span>
            )}
          </div>
        </div>
      ))}

      {/* Loading */}
      {loading && (
        <div style={{
          borderLeft: '3px solid rgba(79,134,247,0.4)',
          background: 'rgba(79,134,247,0.04)',
          borderRadius: '0 10px 10px 0',
          padding: '12px 16px',
          marginBottom: 16,
          fontSize: 13, color: 'var(--text-muted)',
        }}>
          {tx.thinking}
          <span style={{ marginLeft: 6, opacity: 0.6 }}>●●●</span>
        </div>
      )}

      {/* Input row */}
      <div style={{ display: 'flex', gap: 8 }}>
        <textarea
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKey}
          placeholder={tx.ph}
          rows={2}
          style={{
            flex: 1,
            background: 'var(--bg-hover)',
            border: `1px solid rgba(${hexToRgb(accentColor)},0.25)`,
            borderRadius: 10,
            color: 'var(--text-primary)',
            padding: '10px 14px',
            fontSize: 13,
            resize: 'none',
            outline: 'none',
            lineHeight: 1.6,
            fontFamily: 'inherit',
          }}
          disabled={loading}
        />
        <button
          onClick={submit}
          disabled={loading || !input.trim()}
          style={{
            background: input.trim() && !loading
              ? `${accentColor}`
              : 'var(--bg-hover)',
            border: 'none',
            borderRadius: 10,
            padding: '0 18px',
            color: input.trim() && !loading ? '#fff' : 'var(--text-muted)',
            fontSize: 18,
            cursor: input.trim() && !loading ? 'pointer' : 'default',
            transition: 'all 0.2s',
            flexShrink: 0,
          }}
        >
          {loading ? '⟳' : '↑'}
        </button>
      </div>
      {history.length > 0 && (
        <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 6, textAlign: 'right' }}>
          {tx.shown(history.length)}
        </div>
      )}
    </div>
  )
}


// ── Economic Event Price Chart ─────────────────────────────────────────────────
// The events file names each index in Chinese only; outside the Chinese site the chart's legend uses these
const INDEX_NAME_EN = { '^IXIC': 'Nasdaq', '000001.SS': 'Shanghai Composite', '^GSPC': 'S&P 500' }

function EventPriceChart({ eventId, tickers, zh, narrow }) {
  const [prices, setPrices] = useState(null)
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    if (!eventId) return
    setLoading(true)
    setPrices(null)
    fetch(`/api/study/events/${eventId}/prices`)
      .then((r) => r.json())
      .then((d) => setPrices(d.prices))
      .catch(console.error)
      .finally(() => setLoading(false))
  }, [eventId])

  const theme = useThemeStore((s) => s.theme)   // re-draw the chart (palette is read when the option is built) on a theme switch
  const option = useMemo(() => {
    if (!prices) return null
    const nameOf = (t) => (zh ? t.label : (INDEX_NAME_EN[t.symbol] || t.label))
    const series = tickers.map((t) => {
      const data = (prices[t.symbol] || []).map((p) => [p.date, p.value])
      return {
        name: nameOf(t),
        type: 'line',
        data,
        smooth: true,
        symbol: 'none',
        lineStyle: { width: 2, color: t.color },
        itemStyle: { color: t.color },
      }
    })
    return {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        backgroundColor: THEME.tooltipBg,
        borderColor: THEME.border,
        textStyle: { color: THEME.tooltipText, fontSize: 12 },
        formatter: (params) => {
          let s = `<div style="margin-bottom:4px;font-size:11px;color:var(--text-muted)">${params[0]?.axisValue}</div>`
          params.forEach((p) => {
            s += `<div style="display:flex;align-items:center;gap:6px;margin:2px 0">
              <span style="display:inline-block;width:8px;height:8px;border-radius:50%;background:${p.color}"></span>
              <span>${p.seriesName}: <b>${p.value?.[1]?.toFixed(1)}</b></span>
            </div>`
          })
          return s
        },
      },
      legend: {
        data: tickers.map(nameOf),
        textStyle: { color: THEME.text, fontSize: 12 },
        top: 8,
      },
      grid: { left: 48, right: 24, top: 40, bottom: 36 },
      xAxis: {
        type: 'time',
        axisLine: { lineStyle: { color: 'rgba(79,134,247,0.15)' } },
        axisLabel: { color: THEME.text, fontSize: 10 },
        splitLine: { show: false },
      },
      yAxis: {
        type: 'value',
        // at a phone's width the legend needs the whole top row, and the card's title already says "= 100 at the start"
        name: narrow ? '' : (zh ? '相对指数 (=100)' : 'Normalised (=100)'),
        nameTextStyle: { color: THEME.text, fontSize: 10 },
        axisLine: { show: false },
        axisLabel: { color: THEME.text, fontSize: 10 },
        splitLine: { lineStyle: { color: 'rgba(79,134,247,0.07)' } },
      },
      series,
    }
  }, [prices, tickers, zh, theme, narrow])

  if (loading) return (
    <div style={{ height: 260, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)', fontSize: 13 }}>
      {zh ? '加载价格数据...' : 'Loading price data...'}
    </div>
  )
  if (!prices) return null
  const allEmpty = tickers.every((t) => !(prices[t.symbol]?.length))
  if (allEmpty) return (
    <div style={{ height: 120, display: 'flex', alignItems: 'center', justifyContent: 'center', color: 'var(--text-muted)', fontSize: 13 }}>
      {zh ? '暂无价格数据' : 'Price data unavailable'}
    </div>
  )

  return (
    <ReactECharts
      option={option}
      style={{ height: 260 }}
      theme="dark"
      opts={{ renderer: 'svg' }}
    />
  )
}

// ── Economic Events Timeline ───────────────────────────────────────────────────
// Study events that have a playable time-machine scenario
const TIME_MACHINE = { financial_crisis_2008: 'gfc_2008', covid_2020: 'covid_2020', ashare_crash_2015: 'ashare_2015', fed_hikes_2022: 'rates_2022' }

function EventTimeline({ zh }) {
  const navigate = useNavigate()
  const narrow = useMobile()   // a phone's width: the list above the text, not beside it (the text was one word wide)
  const [events, setEvents]       = useState([])
  const [loading, setLoading]     = useState(false)
  const [activeId, setActiveId]   = useState(null)
  const detailRef = useRef(null)
  // the site's accent and text tokens, so the list reads in both themes (the old teal at half strength did not)
  const ACCENT = 'var(--accent-blue)'
  // On a phone the list and the text flow with the page, the list above: a tap brings the event's text into view
  const pick = (id) => {
    setActiveId(id)
    if (narrow) requestAnimationFrame(() => detailRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
  }

  useEffect(() => {
    setLoading(true)
    fetch('/api/study/events')
      .then((r) => r.json())
      .then((d) => {
        setEvents(d.events || [])
        if (d.events?.length) setActiveId(d.events[0].id)
      })
      .catch(console.error)
      .finally(() => setLoading(false))
  }, [])

  const active = events.find((e) => e.id === activeId)

  return (
    <div style={{ display: 'flex', flex: 1, overflow: narrow ? 'visible' : 'hidden', flexDirection: narrow ? 'column' : 'row' }}>

      {/* ── Left timeline column (on a phone: the whole list above the text, no box of its own) ── */}
      <div style={{
        flexShrink: 0,
        ...(narrow ? { borderBottom: `1px solid ${BDR}` } : { width: 220, borderRight: `1px solid ${BDR}`, overflowY: 'auto' }),
        background: SIDEBAR_BG,
        padding: narrow ? '14px 0 8px' : '20px 0',
      }}>
        <div style={{ padding: '0 16px 12px', fontSize: 11, fontWeight: 600, color: 'var(--text-muted)', letterSpacing: 0 }}>
          {zh ? '历史大事件' : 'Major Events'}
        </div>

        {loading && (
          <div style={{ padding: '16px', color: MUTED, fontSize: 12 }}>
            {zh ? '加载中...' : 'Loading...'}
          </div>
        )}

        {/* Timeline items */}
        <div style={{ position: 'relative', paddingLeft: 16 }}>
          {/* Vertical line */}
          <div style={{
            position: 'absolute', left: 28, top: 8, bottom: 8,
            width: 2, background: 'var(--border-primary)', borderRadius: 1,
          }} />

          {events.map((ev) => {
            const isActive = ev.id === activeId
            return (
              <div
                key={ev.id}
                onClick={() => pick(ev.id)}
                style={{
                  display: 'flex', alignItems: 'flex-start', gap: 10,
                  padding: '10px 12px 10px 0', cursor: 'pointer',
                  position: 'relative',
                  borderRadius: 8,
                  background: isActive ? 'var(--accent-blue-soft)' : 'transparent',
                  marginBottom: 4,
                  transition: 'background 0.15s',
                }}
              >
                {/* Dot */}
                <div style={{
                  width: 12, height: 12, borderRadius: '50%', flexShrink: 0,
                  marginTop: 3, zIndex: 1,
                  background: isActive ? ACCENT : 'var(--border-glow)',
                  border: isActive ? `2px solid ${ACCENT}` : '2px solid var(--border-primary)',
                  transition: 'all 0.15s',
                }} />
                <div>
                  <div style={{ fontSize: 11, color: isActive ? ACCENT : 'var(--text-muted)', fontWeight: 600, marginBottom: 2 }}>
                    {ev.year}
                  </div>
                  <div style={{ fontSize: 12, color: isActive ? 'var(--text-primary)' : MUTED, lineHeight: 1.4, fontWeight: isActive ? 600 : 400 }}>
                    {zh ? ev.title : ev.title_en}
                  </div>
                  <div style={{ fontSize: 10, color: isActive ? 'var(--text-secondary)' : 'var(--text-muted)', marginTop: 2 }}>
                    {ev.date_range}
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      </div>

      {/* ── Right detail panel ── */}
      <div ref={detailRef} style={narrow
        ? { flex: 'none', background: CONTENT_BG, scrollMarginTop: 120 }
        : { flex: 1, background: CONTENT_BG, overflowY: 'auto' }}>
        {!active ? (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%', color: MUTED, fontSize: 14 }}>
            {zh ? '选择左侧事件' : 'Select an event'}
          </div>
        ) : (
          <div style={{ padding: narrow ? '20px 16px 40px' : '28px 36px 48px', maxWidth: 820 }}>

            {/* Header */}
            <div style={{ marginBottom: 24 }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap', marginBottom: 6 }}>
                <span style={{
                  fontSize: 11, fontWeight: 600, padding: '3px 10px', borderRadius: 12,
                  background: 'var(--accent-blue-soft)', color: ACCENT,
                  border: '1px solid var(--border-primary)',
                }}>
                  {active.date_range}
                </span>
              </div>
              <h1 style={{ margin: '0 0 6px', fontSize: 22, fontWeight: 600, color: 'var(--text-primary)' }}>
                {zh ? active.title : active.title_en}
              </h1>
              <p style={{ margin: 0, fontSize: 14, lineHeight: 1.8, color: 'var(--text-secondary)' }}>
                {zh ? active.description : active.description_en}
              </p>
              {TIME_MACHINE[active.id] && (
                <button onClick={() => navigate(`/time-machine?s=${TIME_MACHINE[active.id]}`)} style={{
                  marginTop: 12, padding: '8px 16px', borderRadius: 9, border: 'none', cursor: 'pointer', fontSize: 13, fontWeight: 600,
                  color: '#fff', background: '#4f86f7',
                }}>{zh ? '穿越回去，亲自交易这段历史' : 'Go back and trade through it yourself'}</button>
              )}
            </div>

            {/* Price chart */}
            <div style={{
              background: 'var(--bg-primary)',
              border: `1px solid ${BDR}`,
              borderRadius: 12,
              padding: '16px 20px',
              marginBottom: 24,
            }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: ACCENT, marginBottom: 12, letterSpacing: 0 }}>
                {zh ? '市场走势（以事件起点=100标准化）' : 'Market Performance (normalised to 100 at start)'}
              </div>
              <EventPriceChart eventId={active.id} tickers={active.tickers} zh={zh} narrow={narrow} />
            </div>

            {/* Exam points */}
            <div style={{
              background: 'var(--bg-primary)',
              border: `1px solid ${BDR}`,
              borderRadius: 12,
              padding: '16px 20px',
            }}>
              <div style={{ fontSize: 12, fontWeight: 600, color: 'var(--accent-gold)', marginBottom: 14, letterSpacing: 0 }}>
                {zh ? '考试考点' : 'Exam Connection Points'}
              </div>
              {(zh ? active.exam_points_zh : active.exam_points).map((ep, i) => (
                <div key={i} style={{
                  display: 'flex', gap: 12, marginBottom: i < active.exam_points.length - 1 ? 14 : 0,
                  paddingBottom: i < active.exam_points.length - 1 ? 14 : 0,
                  borderBottom: i < active.exam_points.length - 1 ? '1px solid rgba(79,134,247,0.07)' : 'none',
                }}>
                  <span style={{
                    flexShrink: 0, fontSize: 11, fontWeight: 600,
                    padding: '3px 10px', borderRadius: 10, height: 'fit-content',
                    background: 'rgba(251,191,36,0.1)', color: '#fbbf24',
                    border: '1px solid rgba(251,191,36,0.2)',
                    whiteSpace: 'nowrap',
                  }}>
                    {ep.exam}
                  </span>
                  <span style={{ fontSize: 13, lineHeight: 1.7, color: 'var(--text-primary)' }}>
                    {ep.point}
                  </span>
                </div>
              ))}
            </div>

          </div>
        )}
      </div>
    </div>
  )
}


// ── Main component ────────────────────────────────────────────────────────────
const VALID_EXAMS = EXAMS.map((e) => e.key)

export default function StudyCenter({ lang }) {
  const zh = lang === 'zh'
  const t = T[lang] || T.en
  const isMobile = useMobile()
  const { user, setStudyProgressPreference } = useAuthStore()
  const location = useLocation()
  const navigate = useNavigate()

  // /study/ib is an exam. A lesson of it is /study/ib?topic=ib_6 (the case library links this way) or, as the phone
  // site writes it, /study/ib/ib_6: a link copied on a phone opened the home page here. Either opens that lesson
  // once the curriculum has loaded.
  const [, examFromUrl, topicInPath] = location.pathname.match(/^\/study\/(\w+)(?:\/(\w+))?\/?$/) || []
  const [topicFromUrl] = useState(() => new URLSearchParams(location.search).get('topic') || topicInPath || null)
  const [activeExam, setActiveExam] = useState(
    () => VALID_EXAMS.includes(examFromUrl) ? examFromUrl : 'stocks'
  )
  const [curriculum,    setCurriculum]    = useState(null)
  const [activeId,      setActiveId]      = useState(null)
  const [topicData,     setTopicData]     = useState(null)
  const [progress,      setProgress]      = useState(() => loadProgress('stocks'))
  const [loadingTopic,  setLoadingTopic]  = useState(false)
  const [loadingCurr,   setLoadingCurr]   = useState(false)
  const [mobileView,    setMobileView]    = useState('list') // 'list' | 'content'
  const [aiInitialMsg,  setAiInitialMsg]  = useState('')

  const examMeta = EXAMS.find((e) => e.key === activeExam) || EXAMS[0]
  const accentColor = examMeta.color

  // Fetch curriculum whenever exam changes (skip for events/stocks tabs)
  useEffect(() => {
    if (activeExam === 'events' || activeExam === 'kline' || activeExam === 'ai_teacher') return
    setLoadingCurr(true)
    setCurriculum(null)
    setActiveId(null)
    setTopicData(null)
    setProgress(loadProgress(activeExam))
    setMobileView('list')
    fetch(`/api/study/curriculum?exam=${activeExam}`)
      .then((r) => r.json())
      .then((d) => {
        setCurriculum(d)
        const firstId = d.papers?.[0]?.topics?.[0]?.id
        const wanted = topicFromUrl && d.papers?.some((p) => p.topics?.some((t) => t.id === topicFromUrl)) ? topicFromUrl : null
        if (wanted || firstId) selectTopic(wanted || firstId, activeExam)
      })
      .catch(console.error)
      .finally(() => setLoadingCurr(false))
  }, [activeExam])

  // Keep the address in sync with the active course. The default course (stock basics) is /study itself, the address
  // the static page, the sitemap and search engines know: it used to become /study/stocks, which then declared itself
  // the canonical. ?lang= stays: /study?lang=en is the English version and must not turn into the Chinese one.
  useEffect(() => {
    const lang = new URLSearchParams(window.location.search).get('lang')
    navigate({ pathname: activeExam === 'stocks' ? '/study' : `/study/${activeExam}`, search: lang ? `?lang=${encodeURIComponent(lang)}` : '' }, { replace: true })
  }, [activeExam]) // eslint-disable-line

  // On login: load cloud study progress into localStorage and refresh current exam
  useEffect(() => {
    const cloud = user?.user_metadata?.study_progress
    if (!cloud) return
    Object.entries(cloud).forEach(([exam, prog]) => saveProgress(exam, prog))
    setProgress(loadProgress(activeExam))
  }, [user?.id]) // eslint-disable-line

  const selectTopic = (id, exam = activeExam) => {
    setActiveId(id)
    setLoadingTopic(true)
    setMobileView('content')
    fetch(`/api/study/topic/${exam}/${id}`)
      .then((r) => r.json())
      .then(setTopicData)
      .catch(console.error)
      .finally(() => setLoadingTopic(false))
  }

  const markRead = () => {
    if (!activeId) return
    const updated = { ...progress, [activeId]: true }
    setProgress(updated)
    saveProgress(activeExam, updated)
    if (user) {
      const allProgress = {}
      EXAMS.forEach((e) => {
        allProgress[e.key] = e.key === activeExam ? updated : loadProgress(e.key)
      })
      setStudyProgressPreference(allProgress)
    }
  }

  const isRead = activeId ? !!progress[activeId] : false

  const allTopics = curriculum?.papers?.flatMap((p) => p.topics) ?? []
  const readCount = allTopics.filter((t) => progress[t.id]).length
  const totalCount = allTopics.length
  const progressPct = totalCount ? (readCount / totalCount) * 100 : 0
  // On a phone the K-line lesson and the events timeline flow with the page: in a box of the window's height under
  // the ~200px phone header they scrolled inside the page. Elsewhere the centre fills the window below the header
  // (about 111px on a computer, so nothing hangs below the fold) and its panels scroll.
  const flows = isMobile && (activeExam === 'kline' || activeExam === 'events')

  return (
    <div style={{
      display: 'flex', flexDirection: 'column',
      height: flows ? 'auto' : isMobile ? 'calc(100vh - 60px)' : 'calc(100vh - 124px)', minHeight: flows ? undefined : 480,
      background: 'var(--bg-primary)', borderRadius: 12,
      border: `1px solid ${BDR}`, overflow: 'hidden',
    }}>

      {/* ── Exam tab bar ── */}
      <div className="tab-bar" style={{
        display: 'flex', alignItems: 'center', gap: 4,
        padding: '10px 14px 0',
        background: SIDEBAR_BG,
        borderBottom: `1px solid ${BDR}`,
        flexShrink: 0, overflowX: 'auto',
      }}>
        {EXAMS.map((exam) => {
          const active = exam.key === activeExam
          return (
            <button
              key={exam.key}
              onClick={() => { if (exam.key === 'ai_teacher') setAiInitialMsg(''); setActiveExam(exam.key) }}
              style={{
                padding: '7px 14px',
                whiteSpace: 'nowrap', flexShrink: 0,
                borderRadius: '8px 8px 0 0',
                border: 'none',
                cursor: 'pointer',
                fontSize: 13,
                fontWeight: active ? 600 : 500,
                background: active ? CONTENT_BG : 'transparent',
                color: active ? exam.color : 'var(--text-secondary)',
                borderTop: active ? `2px solid ${exam.color}` : '2px solid transparent',
                borderLeft: active ? `1px solid ${BDR}` : '1px solid transparent',
                borderRight: active ? `1px solid ${BDR}` : '1px solid transparent',
                transition: 'all 0.15s',
                letterSpacing: '0.3px',
              }}
            >
              {examText(exam, 'label', lang)}
            </button>
          )
        })}
      </div>

      {/* ── Body: sidebar + content (or EventTimeline) ── */}
      <div style={{ display: 'flex', flex: flows ? 'none' : 1, overflow: flows ? 'visible' : 'hidden' }}>

        {/* ── Events timeline special view ── */}
        {activeExam === 'events' && <EventTimeline zh={zh} />}

        {/* ── Stocks K-line lesson ── */}
        {activeExam === 'kline' && <KLineLesson zh={zh} />}

        {/* ── AI Teacher (full embedded) ── */}
        {activeExam === 'ai_teacher' && (
          <Suspense fallback={null}>
            <AITeacherPage lang={lang} initialQuestion={aiInitialMsg} embedded />
          </Suspense>
        )}

        {/* ── Left sidebar ── */}
        {activeExam !== 'events' && activeExam !== 'kline' && activeExam !== 'ai_teacher' &&
        (!isMobile || mobileView === 'list') &&
        <div style={{
          width: isMobile ? '100%' : 260, flexShrink: 0, background: SIDEBAR_BG,
          borderRight: isMobile ? 'none' : `1px solid ${BDR}`,
          display: 'flex', flexDirection: 'column', overflowY: 'auto',
        }}>
          {/* Header */}
          <div style={{ padding: '14px 14px 12px', borderBottom: `1px solid ${BDR}` }}>
            <div style={{
              fontSize: 13, fontWeight: 600, letterSpacing: '0.02em',
              color: accentColor, marginBottom: 2,
            }}>
              {examText(examMeta, 'title', lang)}
            </div>
            <div style={{ fontSize: 11, color: MUTED }}>{examText(examMeta, 'board', lang)}</div>

            {/* Progress bar */}
            <div style={{ marginTop: 12 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 11, color: MUTED, marginBottom: 5 }}>
                <span>{t.progress || 'Progress'}</span>
                <span style={{ color: readCount > 0 ? GREEN : MUTED }}>
                  {readCount} / {totalCount} {t.read || 'read'}
                </span>
              </div>
              <div style={{ height: 5, background: PROGRESS_BG, borderRadius: 3, overflow: 'hidden' }}>
                <div style={{
                  height: '100%', width: `${progressPct}%`,
                  background: `${GREEN}`,
                  borderRadius: 3, transition: 'width 0.4s ease',
                }} />
              </div>
            </div>
          </div>

          {/* Topic list */}
          <div style={{ padding: '10px 6px', flex: 1 }}>
            {loadingCurr ? (
              <div className="skeleton-appear" style={{ padding: '8px 6px', display: 'flex', flexDirection: 'column', gap: 6 }}>
                {[85, 70, 90, 65, 80].map((w, i) => (
                  <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8, padding: '6px 6px' }}>
                    <div className="skeleton" style={{ width: 10, height: 10, borderRadius: '50%', flexShrink: 0 }} />
                    <div className="skeleton" style={{ height: 11, width: `${w}%` }} />
                  </div>
                ))}
              </div>
            ) : (
              curriculum?.papers?.map((paper) => (
                <PaperGroup
                  key={paper.id}
                  paper={paper}
                  activeId={activeId}
                  progress={progress}
                  accentColor={accentColor}
                  lang={lang}
                  onSelect={selectTopic}
                />
              ))
            )}
          </div>
        </div>
        }

        {/* ── Right content area ── */}
        {activeExam !== 'events' && activeExam !== 'kline' && activeExam !== 'ai_teacher' &&
        (!isMobile || mobileView === 'content') &&
        <div style={{
          flex: 1, background: CONTENT_BG,
          overflowY: 'auto', display: 'flex', flexDirection: 'column',
        }}>
          {/* Mobile back button */}
          {isMobile && (
            <button
              onClick={() => setMobileView('list')}
              style={{
                display: 'flex', alignItems: 'center', gap: 6,
                padding: '10px 14px', background: SIDEBAR_BG,
                border: 'none', borderBottom: `1px solid ${BDR}`,
                color: 'var(--text-muted)', fontSize: 13, cursor: 'pointer',
                flexShrink: 0,
              }}
            >
              ← {t.back || 'Back'}
            </button>
          )}
          {!topicData && !loadingTopic ? (
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 1, color: MUTED, fontSize: 14 }}>
              {t.selectTopic || 'Select a topic from the sidebar to begin'}
            </div>
          ) : loadingTopic ? (
            <div className="skeleton-appear" style={{ padding: '28px 36px 40px', maxWidth: 780, display: 'flex', flexDirection: 'column', gap: 16 }}>
              {/* Title */}
              <div className="skeleton" style={{ height: 26, width: '60%', borderRadius: 6 }} />
              <div className="skeleton" style={{ height: 12, width: '35%' }} />
              {/* Section blocks */}
              {[0, 1, 2].map(i => (
                <div key={i} style={{ display: 'flex', flexDirection: 'column', gap: 10, paddingTop: i > 0 ? 16 : 0, borderTop: i > 0 ? `1px solid rgba(79,134,247,0.07)` : 'none' }}>
                  <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
                    <div className="skeleton" style={{ width: 3, height: 20, borderRadius: 2, flexShrink: 0 }} />
                    <div className="skeleton" style={{ height: 18, width: `${[55, 45, 60][i]}%` }} />
                  </div>
                  <div className="skeleton" style={{ height: 12, width: '100%' }} />
                  <div className="skeleton" style={{ height: 12, width: '90%' }} />
                  <div className="skeleton" style={{ height: 12, width: '75%' }} />
                </div>
              ))}
            </div>
          ) : (
            <div style={{ padding: '28px 36px 40px', maxWidth: 780 }}>
              {/* Topic header */}
              <div style={{ marginBottom: 28 }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 14, flexWrap: 'wrap' }}>
                  <h1 style={{ margin: 0, fontSize: 22, fontWeight: 600, color: 'var(--text-primary)', lineHeight: 1.2 }}>
                    {localTitle(topicData, lang)}
                  </h1>
                  {isRead && (
                    <span style={{
                      fontSize: 12, fontWeight: 600, padding: '3px 10px', borderRadius: 12,
                      background: 'rgba(76,195,138,0.15)', color: GREEN,
                      border: '1px solid rgba(76,195,138,0.25)',
                    }}>
                      ✓ {t.read || 'Read'}
                    </span>
                  )}
                </div>
                <div style={{ marginTop: 6, fontSize: 12, color: MUTED }}>
                  ⏱ {topicData.estimated_time} &nbsp;·&nbsp; {topicData.sections?.length} {t.sections || 'sections'}
                  &nbsp;·&nbsp; <span style={{ color: accentColor }}>{examText(examMeta, 'label', lang)}</span>
                </div>
              </div>

              {/* Sections */}
              {topicData.sections?.map((section, i) => (
                <SectionBlock
                  exam={activeExam}
                  key={i}
                  section={section}
                  index={i}
                  total={topicData.sections.length}
                  accentColor={accentColor}
                  lang={lang}
                />
              ))}

              {/* Link to full AI Teacher tab */}
              <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: 16 }}>
                <button
                  onClick={() => {
                    const title = lang === 'zh' ? topicData?.title
                      : (topicData?.[`title_${lang}`] || topicData?.title_en || topicData?.title)
                    setAiInitialMsg(lang === 'zh' ? `请深入讲解：${title}` : `Please explain in depth: ${title}`)
                    setActiveExam('ai_teacher')
                  }}
                  style={{
                    background: 'rgba(79,134,247,0.08)',
                    border: '1px solid rgba(79,134,247,0.20)',
                    borderRadius: 8, padding: '5px 14px', fontSize: 12,
                    color: '#4f86f7', cursor: 'pointer',
                  }}
                >
                  {t.discussWithAI || 'Discuss with AI Tutor'}
                </button>
              </div>

              {/* AI Tutor (inline quick-ask) */}
              <AITutor
                topicId={activeId}
                exam={activeExam}
                lang={lang}
                accentColor={accentColor}
              />

              {/* Mark as read + next topic */}
              <div style={{ marginTop: 36, paddingTop: 24, borderTop: `1px solid ${BDR}` }}>
                <button
                  onClick={markRead}
                  disabled={isRead}
                  style={{
                    background: isRead
                      ? 'rgba(76,195,138,0.1)'
                      : `${accentColor}`,
                    color: isRead ? GREEN : '#fff',
                    border: isRead ? `1px solid rgba(76,195,138,0.25)` : 'none',
                    borderRadius: 10, padding: '11px 28px',
                    fontSize: 14, fontWeight: 600,
                    cursor: isRead ? 'default' : 'pointer',
                    transition: 'all 0.2s',
                  }}
                >
                  {isRead
                    ? `✓ ${t.markedAsRead || 'Marked as Read'}`
                    : `${t.markAsRead || 'Mark as Read'} ✓`
                  }
                </button>

                {(() => {
                  if (!curriculum) return null
                  const flat = curriculum.papers.flatMap((p) => p.topics)
                  const idx  = flat.findIndex((t) => t.id === activeId)
                  const next = flat[idx + 1]
                  if (!next) return null
                  return (
                    <button
                      onClick={() => { markRead(); selectTopic(next.id) }}
                      style={{
                        marginLeft: 12,
                        background: `rgba(${hexToRgb(accentColor)},0.1)`,
                        color: accentColor,
                        border: `1px solid rgba(${hexToRgb(accentColor)},0.2)`,
                        borderRadius: 10, padding: '11px 22px',
                        fontSize: 14, fontWeight: 600, cursor: 'pointer',
                      }}
                    >
                      {t.nextTopic || 'Next Topic'} {localTitle(next, lang)}
                    </button>
                  )
                })()}
              </div>
            </div>
          )}
        </div>
        }
      </div>
    </div>
  )
}
