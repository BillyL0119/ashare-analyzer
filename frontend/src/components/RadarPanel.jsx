import { useState, useEffect, useMemo } from 'react'
import ReactECharts from '../lib/echarts'
import useLangStore from '../store/langStore'
import { T } from '../i18n/translations'
import { getRadarScore } from '../api/stockApi'
import { THEME } from '../utils/chartHelpers'
import useThemeStore from '../store/themeStore'
import { useMobile } from '../hooks/useMobile'

const COLORS = ['#6c9cff', '#a99ad6', '#3fb67a', '#ffa726']

// The answer lists the axes with no data behind them in "missing" (their number is only a stand-in): they are
// left out of the chart and the table, and named under it. Chinese or English, like the axis names they list
const RADAR_TEXT = {
  zh: {
    missing: (c, n) => `${c}：${n}数据不足，没有画出。`, notFound: (c) => `${c}：没有找到这只股票的数据。`,
    failed: (c) => `${c}：暂时取不到数据，请稍后再试。`, sep: '、',
  },
  en: {
    missing: (c, n) => `${c}: not enough data for ${n}, so left out.`, notFound: (c) => `${c}: no data was found for this symbol.`,
    failed: (c) => `${c}: the data could not be loaded just now. Please try again later.`, sep: ', ',
  },
}

export default function RadarPanel({ stocks }) {
  useThemeStore((s) => s.theme) // re-render on theme toggle
  const lang = useLangStore((s) => s.lang)
  const t = T[lang]
  const isMobile = useMobile()
  const isCN = lang === 'zh'
  const rx = isCN ? RADAR_TEXT.zh : RADAR_TEXT.en

  const [dataMap, setDataMap] = useState({})
  const [loading, setLoading] = useState(false)

  const stocksKey = useMemo(() => stocks?.map((s) => s.code).join(',') ?? '', [stocks])

  useEffect(() => {
    if (!stocks || stocks.length === 0) return
    setLoading(true)
    Promise.all(
      stocks.map((s) =>
        getRadarScore(s.code)
          .then((r) => ({ code: s.code, name: r.data.name || s.name, scores: r.data.scores, missing: r.data.missing || [] }))
          .catch((e) => ({ code: s.code, name: s.name, scores: null, notFound: e?.response?.status === 404 }))
      )
    ).then((results) => {
      const map = {}
      results.forEach((r) => { map[r.code] = r })
      setDataMap(map)
      setLoading(false)
    })
  }, [stocksKey]) // eslint-disable-line react-hooks/exhaustive-deps

  const indicators = [
    { name: isCN ? 'PE估值' : 'Valuation', key: 'valuation' },
    { name: isCN ? 'PB市净率' : 'P/B Ratio', key: 'pb' },
    { name: isCN ? '近年涨幅' : 'Momentum', key: 'momentum' },
    { name: isCN ? '稳定性' : 'Stability', key: 'stability' },
    { name: isCN ? '成交活跃' : 'Volume Act.', key: 'volume' },
    { name: isCN ? '市场相关' : 'Mkt Corr', key: 'similarity' },
  ]

  if (!stocks || stocks.length === 0) {
    return (
      <div style={{ color: 'var(--text-muted)', textAlign: 'center', padding: '40px 0', fontSize: 13 }}>
        {t.radarNoStocks}
      </div>
    )
  }

  const validStocks = stocks.filter((s) => dataMap[s.code]?.scores)
  // null: an axis without data behind it
  const valueOf = (code, key) => {
    const d = dataMap[code]
    return d?.missing?.includes(key) ? null : d?.scores?.[key] ?? null
  }
  const hasAnyValue = validStocks.some((s) => indicators.some((ind) => valueOf(s.code, ind.key) != null))
  // The chart has the axes every stock has data for (ECharts draws a gap as a 0 at the centre); the table below
  // lists all six. A radar needs three axes.
  const chartAxes = indicators.filter((ind) => validStocks.every((s) => valueOf(s.code, ind.key) != null))
  const showChart = validStocks.length > 0 && chartAxes.length >= 3

  const radarSeries = validStocks.map((s) => ({
    name: `${s.code} ${dataMap[s.code]?.name || s.name}`,
    value: chartAxes.map((ind) => valueOf(s.code, ind.key)),
  }))
  const notes = stocks.map((s) => {
    const d = dataMap[s.code]
    if (!d) return null
    if (!d.scores) return d.notFound ? rx.notFound(s.code) : rx.failed(s.code)
    const names = indicators.filter((ind) => d.missing?.includes(ind.key)).map((ind) => ind.name)
    return names.length ? rx.missing(s.code, names.join(rx.sep)) : null
  }).filter(Boolean)

  const option = {
    backgroundColor: 'transparent',
    legend: {
      data: validStocks.map((s, i) => ({
        name: `${s.code} ${dataMap[s.code]?.name || s.name}`,
        itemStyle: { color: COLORS[i % COLORS.length] },
        textStyle: { color: COLORS[i % COLORS.length], fontSize: 12 },
      })),
      top: 4,
    },
    radar: {
      indicator: chartAxes.map((ind) => ({ name: ind.name, max: 100 })),
      center: ['50%', isMobile ? '52%' : '54%'],
      radius: isMobile ? '52%' : '62%',
      splitNumber: 4,
      axisName: {
        color: THEME.text,
        fontSize: isMobile ? 10 : 12, fontWeight: 600,
      },
      splitLine: {
        lineStyle: { color: THEME.border },
      },
      splitArea: {
        areaStyle: {
          color: ['transparent', 'rgba(108,156,255,0.05)'],
        },
      },
      axisLine: {
        lineStyle: { color: THEME.border },
      },
    },
    series: [
      {
        type: 'radar',
        data: radarSeries.map((s, i) => ({
          ...s,
          lineStyle: { color: COLORS[i % COLORS.length], width: 2 },
          areaStyle: { color: COLORS[i % COLORS.length], opacity: 0.12 },
          itemStyle: { color: COLORS[i % COLORS.length] },
          symbol: 'circle',
          symbolSize: 5,
        })),
      },
    ],
    tooltip: {
      trigger: 'item',
      backgroundColor: THEME.tooltipBg,
      borderColor: THEME.border,
      textStyle: { color: THEME.tooltipText, fontSize: 12 },
      formatter: (params) => {
        const vals = params.value
        return [
          `<b>${params.name}</b>`,
          ...chartAxes.map((ind, i) => `${ind.name}: <b>${vals[i]}</b>`),
        ].join('<br/>')
      },
    },
  }

  return (
    <div
      style={{
        background: THEME.gridBg,
        border: `1px solid ${THEME.border}`,
        borderRadius: 8,
        padding: 16,
      }}
    >
      <div style={{ fontSize: 14, fontWeight: 600, color: THEME.text, marginBottom: 14 }}>
        {t.radarTitle}
      </div>

      {loading ? (
        <div
          style={{
            height: 400,
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            color: 'var(--text-muted)',
            fontSize: 13,
          }}
        >
          {t.radarLoading}
        </div>
      ) : (
        <>
          {showChart && (
            <ReactECharts
              option={option}
              style={{ height: isMobile ? 320 : 460, width: '100%' }}
              opts={{ renderer: 'canvas' }}
              notMerge={true}
            />
          )}

          {/* Score table */}
          {hasAnyValue && (
            <div
              style={{
                marginTop: 16,
                borderTop: `1px solid ${THEME.border}`,
                paddingTop: 14,
                overflowX: 'auto',
              }}
            >
              <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
                <thead>
                  <tr>
                    <th style={{ textAlign: 'left', color: 'var(--text-muted)', fontWeight: 600, padding: '4px 8px', whiteSpace: 'nowrap' }}>
                      {isCN ? '维度' : 'Dimension'}
                    </th>
                    {validStocks.map((s, i) => (
                      <th key={s.code} style={{ textAlign: 'center', color: COLORS[i % COLORS.length], fontWeight: 600, padding: '4px 8px', whiteSpace: 'nowrap' }}>
                        {s.code}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {indicators.map((ind) => (
                    <tr key={ind.key}>
                      <td style={{ color: 'var(--text-muted)', padding: '5px 8px', whiteSpace: 'nowrap' }}>{ind.name}</td>
                      {validStocks.map((s) => {
                        const score = valueOf(s.code, ind.key)
                        const color = score == null ? 'var(--text-muted)' : score >= 70 ? '#3fb67a' : score >= 40 ? '#e8c34a' : '#e5484d'
                        return (
                          <td key={s.code} style={{ textAlign: 'center', color, fontWeight: 600, padding: '5px 8px' }}>
                            {score ?? '—'}
                          </td>
                        )
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}

          {notes.length > 0 && (
            <div style={{ marginTop: 12, fontSize: 12, lineHeight: 1.6, color: 'var(--text-muted)' }}>
              {notes.map((n) => <div key={n}>{n}</div>)}
            </div>
          )}
        </>
      )}
    </div>
  )
}
