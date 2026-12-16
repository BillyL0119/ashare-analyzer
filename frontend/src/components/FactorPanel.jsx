import { useState, useEffect } from 'react'
import ReactECharts from '../lib/echarts'
import useCompareStore from '../store/compareStore'
import useLangStore from '../store/langStore'
import { T } from '../i18n/translations'
import { getStockFactor } from '../api/stockApi'
import { isShortHistory, shortHistoryText } from '../utils/shortHistory'
import { THEME } from '../utils/chartHelpers'
import useThemeStore from '../store/themeStore'

const COLORS = ['#6c9cff', '#f78166', '#4cc38a', '#d2a8ff']

function bold(text) {
  if (!text) return []
  return text.split(/(\*\*[^*]+\*\*)/).map((part, i) =>
    part.startsWith('**') ? (
      <strong key={i}>{part.slice(2, -2)}</strong>
    ) : (
      <span key={i}>{part}</span>
    )
  )
}

function MetricRow({ label, value, sub, color }) {
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center',
      padding: '6px 0', borderBottom: `1px solid ${THEME.border}` }}>
      <span style={{ color: 'var(--text-muted)', fontSize: 13 }}>{label}</span>
      <span style={{ color: color || THEME.text, fontWeight: 600, fontSize: 14 }}>
        {value}
        {sub && <span style={{ color: 'var(--text-muted)', fontSize: 12, marginLeft: 4 }}>{sub}</span>}
      </span>
    </div>
  )
}

function RollingBetaChart({ rolling, t }) {
  const validPoints = rolling.filter(p => p.beta !== null)
  if (validPoints.length === 0) return null

  const dates = validPoints.map(p => p.date)
  const betas = validPoints.map(p => p.beta)

  const option = {
    backgroundColor: 'transparent',
    grid: { top: 30, right: 20, bottom: 40, left: 50 },
    tooltip: {
      trigger: 'axis',
      backgroundColor: THEME.tooltipBg,
      borderColor: THEME.border,
      textStyle: { color: THEME.tooltipText, fontSize: 12 },
      formatter: (params) => {
        const p = params[0]
        return `${p.axisValue}<br/>Beta: <b>${p.value}</b>`
      },
    },
    xAxis: {
      type: 'category',
      data: dates,
      axisLabel: { color: THEME.text, fontSize: 11,
        formatter: (v) => v.substring(0, 4) !== dates[0].substring(0, 4) || dates.indexOf(v) === 0
          ? v.substring(0, 7) : v.substring(5, 7) },
      axisLine: { lineStyle: { color: THEME.border } },
    },
    yAxis: {
      type: 'value',
      axisLabel: { color: THEME.text, fontSize: 11 },
      splitLine: { lineStyle: { color: THEME.border, type: 'dashed' } },
    },
    series: [
      {
        type: 'line',
        data: betas,
        smooth: true,
        lineStyle: { color: '#6c9cff', width: 2 },
        areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1,
          colorStops: [{ offset: 0, color: 'rgba(108,156,255,0.3)' },
                       { offset: 1, color: 'rgba(108,156,255,0)' }] } },
        symbol: 'none',
      },
      {
        type: 'line',
        data: new Array(betas.length).fill(1),
        lineStyle: { color: THEME.text, width: 1, type: 'dashed' },
        symbol: 'none',
        tooltip: { show: false },
      },
    ],
  }

  return (
    <div style={{ background: THEME.gridBg, border: `1px solid ${THEME.border}`,
      borderRadius: 8, padding: 12, marginBottom: 12 }}>
      <div style={{ color: THEME.text, fontSize: 13, marginBottom: 8 }}>{t.factorRollingBeta}</div>
      <ReactECharts option={option} style={{ height: 200, width: '100%' }}
        opts={{ renderer: 'canvas' }} notMerge={true} />
    </div>
  )
}

function RiskDecompositionBar({ pctSys, pctIdio, t }) {
  return (
    <div style={{ marginBottom: 12 }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
        <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>{t.factorSysRisk}: {pctSys}%</span>
        <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>{t.factorIdioRisk}: {pctIdio}%</span>
      </div>
      <div style={{ display: 'flex', height: 10, borderRadius: 5, overflow: 'hidden',
        background: THEME.border }}>
        <div style={{ width: `${pctSys}%`, background: '#6c9cff', transition: 'width 0.5s' }} />
        <div style={{ width: `${pctIdio}%`, background: '#4cc38a', transition: 'width 0.5s' }} />
      </div>
      <div style={{ display: 'flex', gap: 16, marginTop: 4 }}>
        <span style={{ color: '#6c9cff', fontSize: 11 }}>■ {t.factorSysLegend}</span>
        <span style={{ color: 'var(--green-bright)', fontSize: 11 }}>■ {t.factorIdioLegend}</span>
      </div>
    </div>
  )
}

function CorrelationBars({ correlations, t }) {
  const items = Object.entries(correlations)
    .filter(([, v]) => v.correlation !== null)
    .sort((a, b) => Math.abs(b[1].correlation) - Math.abs(a[1].correlation))

  if (items.length === 0) return null

  return (
    <div style={{ background: THEME.gridBg, border: `1px solid ${THEME.border}`,
      borderRadius: 8, padding: 12, marginBottom: 12 }}>
      <div style={{ color: THEME.text, fontSize: 13, marginBottom: 10 }}>{t.factorCorrelations}</div>
      <div style={{ display: 'grid', gridTemplateColumns: 'auto 1fr auto auto', gap: '6px 12px',
        alignItems: 'center' }}>
        {items.map(([sym, v]) => {
          const pct = Math.abs(v.correlation) * 100
          const isPos = v.correlation >= 0
          return [
            <span key={`n-${sym}`} style={{ color: 'var(--text-muted)', fontSize: 12, whiteSpace: 'nowrap' }}>
              {t === T.zh ? v.zh : v.en}
            </span>,
            <div key={`b-${sym}`} style={{ position: 'relative', height: 8, borderRadius: 4,
              background: THEME.border, overflow: 'hidden' }}>
              <div style={{ position: 'absolute', left: 0, top: 0, height: '100%',
                width: `${pct}%`, background: isPos ? '#6c9cff' : '#e5484d',
                borderRadius: 4, transition: 'width 0.5s' }} />
            </div>,
            <span key={`c-${sym}`} style={{ color: isPos ? '#6c9cff' : '#e5484d',
              fontSize: 12, fontWeight: 600 }}>
              {v.correlation.toFixed(3)}
            </span>,
            <span key={`bt-${sym}`} style={{ color: 'var(--text-muted)', fontSize: 12 }}>
              β={v.beta.toFixed(2)}
            </span>,
          ]
        })}
      </div>
    </div>
  )
}

function StockFactor({ stock, color, t, lang, params }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  useEffect(() => {
    setLoading(true)
    setError(null)
    getStockFactor(stock.code, params)
      .then(res => { setData(res.data); setLoading(false) })
      .catch(err => {
        const body = err.response?.data      // too few prices: {code, days, need} beside the detail text, worded below
        setError(isShortHistory(body) ? { short: body } : body?.detail || 'Error')
        setLoading(false)
      })
  }, [stock.code, params.period, params.start_date, params.end_date, params.adjust])

  const cardStyle = {
    background: 'rgba(255,255,255,0.04)',
    border: `1px solid ${THEME.border}`,
    borderRadius: 10,
    padding: 16,
    flex: '1 1 400px',
    minWidth: 320,
  }

  // "贵州茅台 (600519)"; just the code while the stock has no other name (opened from its address, before its quote names it)
  const heading = stock.name && stock.name !== stock.code ? `${stock.name} (${stock.code})` : stock.code

  if (loading) return (
    <div style={cardStyle}>
      <div style={{ color, fontWeight: 600, marginBottom: 12 }}>{heading}</div>
      <div style={{ color: 'var(--text-muted)', fontSize: 13 }}>{t.factorLoading}</div>
    </div>
  )

  if (error) return (
    <div style={cardStyle}>
      <div style={{ color, fontWeight: 600, marginBottom: 12 }}>{heading}</div>
      {error.short
        ? <div role="status" style={{ color: 'var(--text-secondary)', fontSize: 13, lineHeight: 1.6 }}>{shortHistoryText(error.short, lang, 'analysis')}</div>
        : <div style={{ color: 'var(--red-bright)', fontSize: 13 }}>{error}</div>}
    </div>
  )

  const betaColor = data.beta > 1.2 ? '#e5484d' : data.beta < 0.8 ? '#4cc38a' : '#6c9cff'
  const alphaColor = data.alpha_annual_pct >= 0 ? '#e5484d' : '#3fb67a'

  return (
    <div style={cardStyle}>
      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        marginBottom: 14 }}>
        <span style={{ color, fontWeight: 600, fontSize: 15 }}>{heading}</span>
        <span style={{ color: 'var(--text-muted)', fontSize: 12 }}>{t.factorSummary} · {data.sample_days}d</span>
      </div>

      {/* Key metrics strip */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: 8, marginBottom: 14 }}>
        {[
          { label: t.factorBeta, val: data.beta.toFixed(2), color: betaColor },
          { label: t.factorAlpha, val: `${data.alpha_annual_pct > 0 ? '+' : ''}${data.alpha_annual_pct.toFixed(1)}%`, color: alphaColor },
          { label: t.factorRSquared, val: data.r_squared.toFixed(2), color: THEME.text },
          { label: t.factorTreynor, val: data.treynor_ratio !== null ? data.treynor_ratio.toFixed(2) : 'N/A', color: THEME.text },
        ].map(({ label, val, color: c }) => (
          <div key={label} style={{ background: THEME.gridBg, border: `1px solid ${THEME.border}`,
            borderRadius: 6, padding: '8px 10px', textAlign: 'center' }}>
            <div style={{ color: 'var(--text-muted)', fontSize: 11, marginBottom: 3 }}>{label}</div>
            <div style={{ color: c, fontWeight: 600, fontSize: 16 }}>{val}</div>
          </div>
        ))}
      </div>

      {/* Secondary metrics */}
      <div style={{ background: THEME.gridBg, border: `1px solid ${THEME.border}`,
        borderRadius: 8, padding: '4px 12px', marginBottom: 12 }}>
        <MetricRow label={t.factorAnnReturn}
          value={`${data.ann_return_pct > 0 ? '+' : ''}${data.ann_return_pct.toFixed(1)}%`}
          color={data.ann_return_pct >= 0 ? '#e5484d' : '#3fb67a'} />
        <MetricRow label={t.factorMktReturn}
          value={`${data.mkt_ann_return_pct > 0 ? '+' : ''}${data.mkt_ann_return_pct.toFixed(1)}%`}
          color={data.mkt_ann_return_pct >= 0 ? '#e5484d' : '#3fb67a'} />
        <MetricRow label={t.factorAnnVol} value={`${data.ann_vol_pct.toFixed(1)}%`} />
        <MetricRow label={t.factorInfoRatio}
          value={data.information_ratio !== null ? data.information_ratio.toFixed(2) : 'N/A'} />
        <MetricRow label={t.factorTrackingError} value={`${data.tracking_error_pct.toFixed(1)}%`} />
        <MetricRow label={t.factorBetaSE} value={data.beta_se.toFixed(4)} />
      </div>

      {/* Risk decomposition */}
      <RiskDecompositionBar pctSys={data.pct_systematic} pctIdio={data.pct_idiosyncratic} t={t} />

      {/* Rolling beta chart */}
      <RollingBetaChart rolling={data.rolling_beta} t={t} />

      {/* Index correlations */}
      <CorrelationBars correlations={data.correlations} t={t} />

      {/* Interpretation */}
      <div style={{ background: THEME.gridBg, border: `1px solid ${THEME.border}`,
        borderRadius: 8, padding: 12 }}>
        <div style={{ color: THEME.text, fontSize: 13, fontWeight: 600, marginBottom: 8 }}>
          {t.factorInterpret}
        </div>
        {(lang === 'zh' ? data.interpretation.zh : data.interpretation.en)
          .split('\n\n')
          .map((para, i) => (
            <p key={i} style={{ color: 'var(--text-muted)', fontSize: 13, lineHeight: 1.7, margin: '0 0 8px' }}>
              {bold(para)}
            </p>
          ))}
      </div>
    </div>
  )
}

export default function FactorPanel({ stocks }) {
  useThemeStore((s) => s.theme) // re-render on theme toggle
  const { period, startDate, endDate, adjust } = useCompareStore()
  const lang = useLangStore((s) => s.lang)
  const t = T[lang]

  const params = {
    period,
    start_date: startDate,
    end_date: endDate,
    adjust,
  }

  return (
    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 16 }}>
      {stocks.map((stock, i) => (
        <StockFactor
          key={stock.code}
          stock={stock}
          color={COLORS[i % COLORS.length]}
          t={t}
          lang={lang}
          params={params}
        />
      ))}
    </div>
  )
}
