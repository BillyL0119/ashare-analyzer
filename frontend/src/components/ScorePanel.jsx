import { useState, useEffect, useMemo } from 'react'
import ReactECharts from '../lib/echarts'
import useLangStore from '../store/langStore'
import { getStockScore } from '../api/stockApi'
import { THEME } from '../utils/chartHelpers'
import useThemeStore from '../store/themeStore'

const ACCENT = '#6c9cff'
const ACCENT2 = '#a99ad6'

const GRADE_COLOR = {
  'A+': '#00ff88', A: '#3fb67a', 'B+': '#84cc16',
  B: '#fbbf24', C: '#f97316', D: '#e5484d',
}

// English labels for the backend's per-factor keys (it sends raw keys like "pe", "drawdown")
const FACTOR_EN = {
  trend: 'Trend', rsi: 'RSI', macd: 'MACD', pe: 'P/E', pb: 'P/B', roe: 'ROE', revenue: 'Revenue',
  volume: 'Volume', news: 'News', volatility: 'Volatility', drawdown: 'Drawdown',
}
const factorLabel = (d, isCN) => isCN
  ? (d.dim_zh || d.dim)
  : (FACTOR_EN[d.dim] || (d.dim ? d.dim.charAt(0).toUpperCase() + d.dim.slice(1) : d.dim_zh))

const DIM_LABEL = {
  technical:   { zh: '技术面', en: 'Technical' },
  fundamental: { zh: '基本面', en: 'Fundamental' },
  sentiment:   { zh: '市场情绪', en: 'Sentiment' },
  risk:        { zh: '风险控制', en: 'Risk Control' },
}

// Parts of the score with no data behind them ("missing" in the answer) count neither for nor against the stock;
// these texts say so. Chinese or English, like the rest of this panel and the server's notes
const SCORE_TEXT = {
  zh: {
    noGrade: '数据不足，暂不评级', noData: '数据不足，暂不评分',
    leftOut: (n) => `另有 ${n} 分的指标暂无数据，不计入。`,
    notFound: '没有找到这只股票的数据。',
    failed: '暂时取不到数据，请稍后再试。',
  },
  en: {
    noGrade: 'Not enough data for a rating', noData: 'Not enough data, not scored',
    leftOut: (n) => `Parts worth ${n} more points have no data and are left out.`,
    notFound: 'No data was found for this symbol.',
    failed: 'The data could not be loaded just now. Please try again later.',
  },
}
const scoreText = (lang) => (lang === 'zh' ? SCORE_TEXT.zh : SCORE_TEXT.en)
// the dimensions with some data: one with none is left off the radar (a radar needs three axes)
const chartDims = (dimensions) => Object.entries(DIM_LABEL).filter(([k]) => dimensions[k]?.max > 0)
// points a dimension's parts without data would have carried
const missingWeight = (dim) => dim.details.reduce((s, d) => s + (d.missing ? d.weight || 0 : 0), 0)

function ScoreRing({ score, grade }) {
  const color = GRADE_COLOR[grade] || '#6c9cff'
  const r = 54, cx = 70, cy = 70
  const circ = 2 * Math.PI * r
  const dash = (score / 100) * circ

  return (
    <div style={{ position: 'relative', width: 140, height: 140, flexShrink: 0 }}>
      <svg width={140} height={140} style={{ transform: 'rotate(-90deg)' }}>
        <circle cx={cx} cy={cy} r={r} fill="none" stroke={THEME.border} strokeWidth={10} />
        <circle
          cx={cx} cy={cy} r={r} fill="none"
          stroke={color} strokeWidth={10}
          strokeDasharray={`${dash} ${circ}`}
          strokeLinecap="round"
          style={{ transition: 'stroke-dasharray 0.8s ease' }}
        />
      </svg>
      <div style={{
        position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
        alignItems: 'center', justifyContent: 'center',
      }}>
        <div style={{ fontSize: 32, fontWeight: 600, color, lineHeight: 1 }}>{grade}</div>
        <div style={{ fontSize: 16, fontWeight: 600, color: 'var(--text-primary)', marginTop: 4 }}>{score}</div>
        <div style={{ fontSize: 10, color: 'var(--text-muted)' }}>/ 100</div>
      </div>
    </div>
  )
}

function RadarChart({ dimensions }) {
  const isCN = useLangStore((s) => s.lang) === 'zh'
  const shown = chartDims(dimensions)
  const indicators = shown.map(([, v]) => ({
    name: isCN ? v.zh : v.en,
    max: 100,
  }))
  const data = shown.map(([k]) => Math.round(dimensions[k].score / dimensions[k].max * 100))
  const option = {
    backgroundColor: 'transparent',
    radar: {
      indicator: indicators,
      shape: 'polygon',
      radius: '68%',
      splitNumber: 4,
      axisName: { color: THEME.text, fontSize: 12, fontWeight: 600 },
      splitLine: { lineStyle: { color: THEME.border } },
      splitArea: { show: true, areaStyle: { color: ['transparent', 'rgba(108,156,255,0.05)'] } },
      axisLine: { lineStyle: { color: THEME.border } },
    },
    series: [{
      type: 'radar',
      data: [{
        value: data,
        name: isCN ? '评分' : 'Score',
        symbol: 'circle',
        symbolSize: 5,
        lineStyle: { color: ACCENT, width: 2 },
        itemStyle: { color: ACCENT },
        areaStyle: { color: 'rgba(108,156,255,0.25)' },
      }],
    }],
  }
  return <ReactECharts option={option} style={{ height: 260, width: '100%' }} opts={{ renderer: 'svg' }} />
}

function DimCard({ dimKey, dim, isCN, lang }) {
  const label = DIM_LABEL[dimKey]
  const tx = scoreText(lang)
  const empty = !(dim.max > 0)              // no part of this dimension has data
  const pct = empty ? 0 : Math.round(dim.score / dim.max * 100)
  const barColor = pct >= 70 ? '#3fb67a' : pct >= 50 ? '#fbbf24' : '#e5484d'
  const leftOut = missingWeight(dim)
  return (
    <div style={{
      background: 'var(--bg-tertiary)', border: '1px solid var(--border-primary)',
      borderRadius: 10, padding: '12px 14px',
    }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 }}>
        <span style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary)' }}>
          {isCN ? label.zh : label.en}
        </span>
        <span style={{ fontSize: 13, fontWeight: 600, color: empty ? 'var(--text-muted)' : barColor }}>
          {empty ? tx.noData : `${dim.score} / ${dim.max}`}
        </span>
      </div>
      {!empty && (
        <div style={{ height: 5, background: 'var(--border-primary)', borderRadius: 3, overflow: 'hidden', marginBottom: 10 }}>
          <div style={{
            height: '100%', width: `${pct}%`, borderRadius: 3,
            background: `${barColor}`,
            transition: 'width 0.6s ease',
          }} />
        </div>
      )}
      {dim.details.map((d, i) => (
        <div key={i} style={{
          display: 'grid', gridTemplateColumns: '68px minmax(0, 1fr) auto', alignItems: 'baseline',
          padding: '6px 0', borderTop: i > 0 ? '1px solid var(--border-primary)' : 'none',
          gap: 8,
        }}>
          <span style={{ fontSize: 11, fontWeight: 600, color: 'var(--text-secondary)' }}>
            {factorLabel(d, isCN)}
          </span>
          <span style={{ fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.45 }}>
            {isCN ? d.note_zh : d.note_en}
          </span>
          <span style={{
            fontSize: 11, fontWeight: 600, fontVariantNumeric: 'tabular-nums',
            color: d.missing ? 'var(--text-muted)'
              : d.score >= d.max * 0.7 ? '#3fb67a' : d.score >= d.max * 0.4 ? '#fbbf24' : '#e5484d',
          }}>
            {d.missing ? '—' : `${d.score}/${d.max}`}
          </span>
        </div>
      ))}
      {!empty && leftOut > 0 && (
        <div style={{ fontSize: 11, color: 'var(--text-muted)', marginTop: 4 }}>{tx.leftOut(leftOut)}</div>
      )}
    </div>
  )
}

export default function ScorePanel({ stocks }) {
  useThemeStore((s) => s.theme) // re-render on theme toggle
  const lang = useLangStore((s) => s.lang)
  const isCN = lang === 'zh'
  const tx = scoreText(lang)
  const [dataMap, setDataMap] = useState({})
  const [loading, setLoading] = useState(false)

  const key = useMemo(() => stocks?.map((s) => s.code).join(',') ?? '', [stocks])

  useEffect(() => {
    if (!stocks?.length) return
    setLoading(true)
    Promise.all(
      stocks.map((s) =>
        getStockScore(s.code)
          .then((r) => [s.code, r.data])
          // 404: no source knows the symbol; anything else (503: no source answered) is worth another try later
          .catch((e) => [s.code, { error: true, notFound: e?.response?.status === 404 }])
      )
    ).then((pairs) => {
      const map = {}
      pairs.forEach(([code, data]) => { map[code] = data })
      setDataMap(map)
      setLoading(false)
    })
  }, [key]) // eslint-disable-line

  if (!stocks?.length) return (
    <div style={{ textAlign: 'center', padding: 40, color: 'var(--text-muted)' }}>
      {isCN ? '请先搜索并添加股票' : 'Please add a stock first'}
    </div>
  )

  if (loading) return (
    <div className="skeleton-appear" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      {stocks.map((s) => (
        <div key={s.code} style={{
          background: THEME.gridBg, border: `1px solid ${THEME.border}`,
          borderRadius: 12, padding: '16px 20px',
        }}>
          {/* Header row */}
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 16 }}>
            <div className="skeleton" style={{ height: 16, width: 100 }} />
            <div className="skeleton" style={{ height: 16, width: 52, marginLeft: 'auto', borderRadius: 12 }} />
          </div>
          {/* Radar + score ring */}
          <div style={{ display: 'flex', gap: 20, marginBottom: 16, flexWrap: 'wrap' }}>
            <div className="skeleton" style={{ flex: '1 1 200px', height: 200, borderRadius: 8 }} />
            <div className="skeleton" style={{ width: 140, height: 140, borderRadius: '50%', flexShrink: 0, alignSelf: 'center' }} />
          </div>
          {/* Dim cards */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(200px, 1fr))', gap: 10 }}>
            {[0, 1, 2, 3].map(i => (
              <div key={i} className="skeleton" style={{ height: 88, borderRadius: 10 }} />
            ))}
          </div>
        </div>
      ))}
      <div style={{ fontSize: 11, color: 'var(--text-muted)', textAlign: 'center', marginTop: 4 }}>
        {isCN ? '首次计算约需 10–20 秒' : 'First load may take 10–20s'}
      </div>
    </div>
  )

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {stocks.map((s) => {
        const d = dataMap[s.code]
        if (!d) return null
        if (d.error) return (
          <div key={s.code} style={{
            background: THEME.gridBg, border: `1px solid ${THEME.border}`,
            borderRadius: 10, padding: 20, color: d.notFound ? 'var(--text-secondary)' : '#e5484d', fontSize: 13,
          }}>
            {s.code}: {d.notFound ? tx.notFound : tx.failed}
          </div>
        )
        const gradeColor = GRADE_COLOR[d.grade] || ACCENT
        const graded = d.graded !== false
        return (
          <div key={s.code} style={{
            background: THEME.gridBg, border: `1px solid ${THEME.border}`,
            borderRadius: 12, padding: '16px 20px',
          }}>
            {/* Header */}
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16 }}>
              <span style={{ fontSize: 15, fontWeight: 600, color: 'var(--text-primary)' }}>{s.name || s.code}</span>
              {s.name && s.name !== s.code && <span style={{ fontSize: 12, color: 'var(--text-muted)' }}>{s.code}</span>}
              {graded && (
                <div style={{
                  marginLeft: 'auto', padding: '2px 12px',
                  background: `${gradeColor}22`, border: `1px solid ${gradeColor}55`,
                  borderRadius: 20, fontSize: 13, fontWeight: 600, color: gradeColor,
                }}>
                  {d.grade}
                </div>
              )}
            </div>

            {/* Top row: radar + score ring + summary */}
            <div style={{ display: 'flex', gap: 20, alignItems: 'flex-start', marginBottom: 16, flexWrap: 'wrap' }}>
              {chartDims(d.dimensions).length >= 3 && (
                <div style={{ flex: '1 1 220px', minWidth: 0 }}>
                  <RadarChart dimensions={d.dimensions} />
                </div>
              )}
              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 12, flexShrink: 0 }}>
                {graded ? <ScoreRing score={d.total} grade={d.grade} /> : (
                  // fewer than half of the points have data: no grade and no total
                  <div style={{
                    width: 140, minHeight: 140, borderRadius: '50%', border: `10px solid ${THEME.border}`,
                    display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center',
                    padding: 12, boxSizing: 'border-box', textAlign: 'center',
                  }}>
                    <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-secondary)', lineHeight: 1.35 }}>{tx.noGrade}</div>
                  </div>
                )}
              </div>
              <div style={{
                flex: '1 1 200px', minWidth: 0, fontSize: 13, lineHeight: 1.7, color: 'var(--text-secondary)',
                background: 'var(--bg-tertiary)', borderRadius: 8,
                border: '1px solid var(--border-primary)', padding: '10px 14px', alignSelf: 'center',
              }}>
                <div style={{ fontSize: 11, color: 'var(--text-muted)', marginBottom: 6, fontWeight: 600 }}>
                  {isCN ? '综合评语' : 'Summary'}
                </div>
                {isCN ? d.summary_zh : d.summary_en}
              </div>
            </div>

            {/* Dimension cards */}
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(240px, 1fr))', gap: 10 }}>
              {Object.entries(d.dimensions).map(([k, dim]) => (
                <DimCard key={k} dimKey={k} dim={dim} isCN={isCN} lang={lang} />
              ))}
            </div>

            <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 10, textAlign: 'right' }}>
              {isCN ? '* 评分仅供参考，不构成投资建议' : '* Scores for reference only, not investment advice'}
            </div>
          </div>
        )
      })}
    </div>
  )
}
