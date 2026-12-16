import { useState, useEffect } from 'react'
import { T } from '../i18n/translations'
import { getKnowledgeToday } from '../api/stockApi'

const LS_KEY = 'bfs_knowledge_date'
const CATEGORY_COLOR = {
  '宏观经济': '#a99ad6',
  '微观经济': '#9d97d3',
  '估值':    '#6c9cff',
  '技术分析': '#3fb67a',
  '基本面':  '#ffa726',
  'A股特色': '#f06292',
  '投资理念': '#4cc38a',
}

function CardPanel({ item, lang }) {
  if (!item) return null
  const zh = lang === 'zh'
  const t = T[lang] || T.en
  // Chinese, else English (the server sends category_en and tags_en; an older answer without them shows no
  // category or tags rather than Chinese ones). Formula and example: Chinese for Chinese readers when there is one.
  const topic    = zh ? item.topic_zh   : item.topic_en
  const content  = zh ? item.content_zh : item.content_en
  const category = zh ? item.category : item.category_en
  const tags     = (zh ? item.tags : item.tags_en) || []
  const formula  = zh ? item.key_formula_zh || item.key_formula : item.key_formula
  const example  = zh ? item.example_zh || item.example : item.example
  const color    = CATEGORY_COLOR[item.category] || '#6c9cff'

  return (
    <div style={{ marginBottom: 14 }}>
      {/* Category + difficulty */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
        {category && (
          <span style={{
            fontSize: 11, fontWeight: 600, padding: '2px 8px', borderRadius: 10,
            background: `${color}20`, color, border: `1px solid ${color}40`,
          }}>
            {category}
          </span>
        )}
        <span style={{ fontSize: 11, color: 'var(--text-muted)' }}>
          {'★'.repeat(Number(item.difficulty) || 1)}
        </span>
      </div>

      {/* Topic */}
      <div style={{ fontSize: 14, fontWeight: 600, color: 'var(--text-primary)', marginBottom: 6 }}>
        {topic}
      </div>

      {/* Content */}
      <div style={{ fontSize: 12, color: 'var(--text-secondary)', lineHeight: 1.65, marginBottom: 8 }}>
        {content}
      </div>

      {/* Formula */}
      {formula && (
        <div style={{
          background: 'rgba(108,156,255,0.07)',
          border: '1px solid rgba(108,156,255,0.18)',
          borderRadius: 6, padding: '6px 10px', marginBottom: 8,
        }}>
          <div style={{ fontSize: 10, color: '#6c9cff', fontWeight: 600, marginBottom: 3, letterSpacing: 0 }}>
            {t.knowledgeFormula}
          </div>
          <div style={{ fontSize: 11, color: 'var(--text-secondary)', fontFamily: 'monospace', lineHeight: 1.5 }}>
            {formula}
          </div>
        </div>
      )}

      {/* Example */}
      {example && (
        <div style={{ marginBottom: 8 }}>
          <div style={{ fontSize: 10, color: 'var(--green-bright)', fontWeight: 600, marginBottom: 3, letterSpacing: 0 }}>
            {t.knowledgeExample}
          </div>
          <div style={{ fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.55 }}>
            {example}
          </div>
        </div>
      )}

      {/* Tags */}
      {tags.length > 0 && (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
          {tags.map((tag) => (
            <span key={tag} style={{
              fontSize: 10, color: 'var(--text-muted)',
              background: 'rgba(255,255,255,0.05)',
              border: '1px solid rgba(255,255,255,0.08)',
              borderRadius: 5, padding: '2px 6px',
            }}>
              #{tag}
            </span>
          ))}
        </div>
      )}
    </div>
  )
}

export default function KnowledgeCard({ lang, open, onClose }) {
  const t = T[lang]
  const [data,    setData]    = useState(null)
  const [loading, setLoading] = useState(false)
  const [tab,     setTab]     = useState('economics')  // 'economics' | 'finance'

  // Fetch when first opened
  useEffect(() => {
    if (open && !data && !loading) {
      setLoading(true)
      getKnowledgeToday()
        .then((res) => setData(res.data))
        .catch(() => {})
        .finally(() => setLoading(false))
    }
  }, [open]) // eslint-disable-line react-hooks/exhaustive-deps

  const TAB_LABEL = {
    economics: t.catEconomics,
    finance:   t.catFinance,
  }

  if (!open) return null

  return (
    <div style={{
      position: 'fixed', top: 56, right: 16, zIndex: 900,
      width: 320,
      background: 'var(--bg-secondary)',
      border: '1px solid var(--border-primary)',
      borderRadius: 14,
      boxShadow: 'var(--shadow-pop)',
      overflow: 'hidden',
    }}>
      {/* Header */}
      <div style={{
        background: 'rgba(79,134,247,0.12)',
        borderBottom: '1px solid var(--border-primary)',
        padding: '10px 14px',
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
      }}>
        <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary)' }}>
          {t.knowledgeBtn}
        </span>
        <button onClick={onClose} style={{
          background: 'none', border: 'none', color: 'var(--text-muted)',
          cursor: 'pointer', fontSize: 18, lineHeight: 1, padding: '0 2px',
        }}>
          {t.knowledgeClose}
        </button>
      </div>

      {/* Tabs */}
      <div style={{ display: 'flex', borderBottom: '1px solid var(--border-primary)' }}>
        {['economics', 'finance'].map((key) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            style={{
              flex: 1, padding: '7px 0', fontSize: 12, fontWeight: tab === key ? 600 : 400,
              border: 'none', cursor: 'pointer',
              background: tab === key ? 'rgba(79,134,247,0.08)' : 'transparent',
              color: tab === key ? '#4f86f7' : 'var(--text-muted)',
              borderBottom: tab === key ? '2px solid #4f86f7' : '2px solid transparent',
              transition: 'all 0.15s',
            }}
          >
            {TAB_LABEL[key]}
          </button>
        ))}
      </div>

      <div style={{ padding: '12px 14px 14px' }}>
        {loading && (
          <div style={{ color: 'var(--text-muted)', fontSize: 13, textAlign: 'center', padding: '20px 0' }}>
            ...
          </div>
        )}
        {data && !loading && (
          <CardPanel item={data[tab]} lang={lang} />
        )}
      </div>
    </div>
  )
}
