import { useState, useEffect } from 'react'
import { getFinancial } from '../api/stockApi'
import useLangStore from '../store/langStore'
import { T } from '../i18n/translations'
import { THEME } from '../utils/chartHelpers'
import useThemeStore from '../store/themeStore'

const CARD_SECTIONS = [
  {
    titleKey: 'financialValuation',
    metrics: [
      { key: 'pe_ttm',  labelKey: 'financialPE',  src: 'valuation', unit: 'x',  noYoY: true },
      { key: 'pb',      labelKey: 'financialPB',   src: 'valuation', unit: 'x',  noYoY: true },
    ],
  },
  {
    titleKey: 'financialProfitability',
    metrics: [
      { key: 'gross_margin', labelKey: 'financialGrossMargin', src: 'profitability', unit: '%' },
      { key: 'net_margin',   labelKey: 'financialNetMargin',   src: 'profitability', unit: '%' },
      { key: 'roe',          labelKey: 'financialROE',          src: 'profitability', unit: '%' },
    ],
  },
  {
    titleKey: 'financialGrowth',
    metrics: [
      { key: 'revenue_growth', labelKey: 'financialRevenueGrowth', src: 'growth', unit: '%' },
    ],
  },
  {
    titleKey: 'financialCashflow',
    metrics: [
      // Sina's financial summary (the source) has no total operating cash flow, only the figure per share
      { key: 'operating_cf_per_share', textKey: 'cfPerShare', src: 'cashflow', unit: 'CNY', noYoY: true, captionKey: 'cfNoTotal' },
    ],
  },
]

// Texts this panel adds; ja/ko/fr like the market names in EarningsPanel
const FIN_TEXT = {
  zh: {
    cfPerShare: '每股经营现金流', cny: '元',
    cfNoTotal: '新浪财务摘要只有每股数据，没有总额',
    grossBasis: '主营业务：100% 减成本率',
    left: (list) => `新浪财务摘要里没有这家公司的${list}，这几项不显示。`,
    ratiosFailed: '暂时读不到新浪的财务指标，请稍后再试。',
    sep: '、',
  },
  en: {
    cfPerShare: 'Operating cash flow per share', cny: 'CNY',
    cfNoTotal: "Sina's financial summary gives this per share only, with no total",
    grossBasis: 'Main business: 100% minus the cost ratio',
    left: (list) => `Not in Sina's financial summary for this company, so not shown: ${list}.`,
    ratiosFailed: 'Financial ratios could not be loaded from Sina just now. Please try again later.',
    sep: ', ',
  },
  ja: {
    cfPerShare: '1株当たり営業キャッシュフロー', cny: '元',
    cfNoTotal: '新浪の財務サマリーは1株当たりの数値のみで、総額はありません',
    grossBasis: '主要事業：100%から原価率を引いた値',
    left: (list) => `新浪の財務サマリーにこの企業のデータがないため表示していません：${list}`,
    ratiosFailed: '新浪の財務指標を今は読み込めません。しばらくしてからもう一度お試しください。',
    sep: '、',
  },
  ko: {
    cfPerShare: '주당 영업현금흐름', cny: 'CNY',
    cfNoTotal: '시나 재무 요약에는 주당 수치만 있고 총액은 없습니다',
    grossBasis: '주력 사업: 100%에서 원가율을 뺀 값',
    left: (list) => `시나 재무 요약에 이 회사의 데이터가 없어 표시하지 않습니다: ${list}`,
    ratiosFailed: '지금은 시나의 재무 지표를 불러올 수 없습니다. 잠시 후 다시 시도해 주세요.',
    sep: ', ',
  },
  fr: {
    cfPerShare: 'Flux de tréso. opérationnel par action', cny: 'CNY',
    cfNoTotal: 'Le résumé financier de Sina ne donne que le montant par action, sans total',
    grossBasis: 'Activité principale : 100 % moins le taux de coût',
    left: (list) => `Absent du résumé financier de Sina pour cette société, donc non affiché : ${list}.`,
    ratiosFailed: 'Les ratios financiers de Sina sont indisponibles pour le moment. Réessayez plus tard.',
    sep: ', ',
  },
}
const finText = (lang) => FIN_TEXT[lang] || FIN_TEXT.en

// What the answer lists under "unavailable", in the order of the cards (the per-share cash flow has its own text;
// the total cash flow is covered by that card's caption)
const LEFT_OUT = [
  ['gross_margin', 'financialGrossMargin'], ['net_margin', 'financialNetMargin'], ['roe', 'financialROE'],
  ['revenue_growth', 'financialRevenueGrowth'],
]

function MetricCard({ label, value, unit, yoy, date, caption, lang }) {
  const t = T[lang]
  const isPositive = yoy !== null && yoy !== undefined && yoy > 0
  const isNegative = yoy !== null && yoy !== undefined && yoy < 0
  const hasYoY = yoy !== null && yoy !== undefined

  const fmtVal = (v) => {
    if (v === null || v === undefined) return '—'
    const n = Number(v)
    if (isNaN(n)) return '—'
    return n.toFixed(2)
  }

  return (
    <div
      style={{
        background: 'rgba(255,255,255,0.04)',
        border: `1px solid ${THEME.border}`,
        borderRadius: 8,
        padding: '14px 16px',
        display: 'flex',
        flexDirection: 'column',
        gap: 8,
        minWidth: 150,
      }}
    >
      <div style={{ fontSize: 12, color: 'var(--text-muted)', fontWeight: 500 }}>{label}</div>

      <div style={{ display: 'flex', alignItems: 'baseline', gap: 4 }}>
        <span style={{ fontSize: 22, fontWeight: 600, color: 'var(--text-primary)' }}>
          {fmtVal(value)}
        </span>
        <span style={{ fontSize: 13, color: 'var(--text-muted)' }}>{unit === 'CNY' ? finText(lang).cny : unit}</span>
      </div>

      {hasYoY && (
        <div
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 4,
            fontSize: 12,
          }}
        >
          <span style={{ color: 'var(--text-muted)' }}>{t.financialYoY}:</span>
          <span
            style={{
              color: isPositive ? '#3fb67a' : isNegative ? '#e5484d' : 'var(--text-muted)',
              fontWeight: 600,
            }}
          >
            {isPositive ? '+' : ''}{fmtVal(yoy)}{unit}
          </span>
        </div>
      )}

      {date && (
        <div style={{ fontSize: 11, color: 'var(--text-muted)' }}>
          {t.financialReportDate}: {date}
        </div>
      )}

      {caption && (
        <div style={{ fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.4, maxWidth: 220 }}>{caption}</div>
      )}
    </div>
  )
}

function SectionBlock({ titleKey, metrics: allMetrics, data, lang }) {
  const t = T[lang]
  const tx = finText(lang)
  // a figure the source has none of for this company is left out (a note under the cards names it)
  const missing = new Set(data?.unavailable || [])
  const metrics = allMetrics.filter((m) => !missing.has(m.key))
  if (!metrics.length) return null

  return (
    <div style={{ marginBottom: 20 }}>
      <div
        style={{
          fontSize: 13,
          fontWeight: 600,
          color: 'var(--text-muted)',
          letterSpacing: 0,
          marginBottom: 10,
          paddingBottom: 6,
          borderBottom: `1px solid ${THEME.border}`,
        }}
      >
        {t[titleKey]}
      </div>
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 10 }}>
        {metrics.map(({ key, labelKey, textKey, src, unit, noYoY, captionKey }) => {
          const bucket = data?.[src] || {}
          const raw = bucket[key]
          let value, yoy, date

          if (raw !== null && raw !== undefined && typeof raw === 'object') {
            value = raw.value
            yoy = noYoY ? undefined : raw.yoy
            date = raw.date
          } else {
            value = raw
            yoy = undefined
            date = undefined
          }
          // gross margin: Sina's own margin row is empty, so the server takes 100% minus its cost ratio
          const caption = captionKey ? tx[captionKey] : raw?.basis === 'cost_ratio' ? tx.grossBasis : null

          return (
            <MetricCard
              key={key}
              label={textKey ? tx[textKey] : t[labelKey]}
              value={value}
              unit={unit}
              yoy={yoy}
              date={date}
              caption={caption}
              lang={lang}
            />
          )
        })}
      </div>
    </div>
  )
}

// Says plainly what is not shown and why, instead of cards with a dash
function LeftOutNote({ data, lang }) {
  const t = T[lang]
  const tx = finText(lang)
  let text = null
  if (data.ratios_ok === false) {
    text = tx.ratiosFailed
  } else {
    const missing = new Set(data.unavailable || [])
    const names = LEFT_OUT.filter(([key, labelKey]) => labelKey && missing.has(key)).map(([, labelKey]) => t[labelKey])
    if (missing.has('operating_cf_per_share')) names.push(tx.cfPerShare)
    if (names.length) text = tx.left(names.join(tx.sep))
  }
  if (!text) return null
  return <div style={{ fontSize: 12, color: 'var(--text-muted)', lineHeight: 1.5 }}>{text}</div>
}

export default function FinancialPanel({ stocks }) {
  useThemeStore((s) => s.theme) // re-render on theme toggle
  const lang = useLangStore((s) => s.lang)
  const t = T[lang]

  const [dataMap, setDataMap] = useState({})
  const [loadingMap, setLoadingMap] = useState({})
  const [errorMap, setErrorMap] = useState({})

  useEffect(() => {
    stocks.forEach((stock) => {
      if (dataMap[stock.code] || loadingMap[stock.code]) return
      setLoadingMap((p) => ({ ...p, [stock.code]: true }))
      getFinancial(stock.code)
        .then((res) => {
          setDataMap((p) => ({ ...p, [stock.code]: res.data }))
          setErrorMap((p) => ({ ...p, [stock.code]: null }))
        })
        .catch((err) => {
          const msg = err?.response?.data?.detail || t.financialNoData
          setErrorMap((p) => ({ ...p, [stock.code]: msg }))
        })
        .finally(() => {
          setLoadingMap((p) => ({ ...p, [stock.code]: false }))
        })
    })
  }, [stocks]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {stocks.map((stock) => {
        const loading = loadingMap[stock.code]
        const error = errorMap[stock.code]
        const data = dataMap[stock.code]

        return (
          <div
            key={stock.code}
            style={{
              background: THEME.gridBg,
              border: `1px solid ${THEME.border}`,
              borderRadius: 8,
              padding: 16,
            }}
          >
            {/* Stock header */}
            <div
              style={{
                display: 'flex',
                alignItems: 'center',
                gap: 10,
                marginBottom: 16,
                paddingBottom: 12,
                borderBottom: `1px solid ${THEME.border}`,
              }}
            >
              <span
                style={{
                  background: 'rgba(108,156,255,0.08)',
                  border: '1px solid rgba(108,156,255,0.3)',
                  borderRadius: 4,
                  padding: '2px 8px',
                  fontSize: 12,
                  color: '#6c9cff',
                  fontFamily: 'monospace',
                }}
              >
                {stock.code}
              </span>
              <span style={{ fontSize: 15, fontWeight: 600, color: 'var(--text-primary)' }}>{stock.name}</span>
              <span style={{ fontSize: 12, color: 'var(--text-muted)', marginLeft: 'auto' }}>
                {t.financialAnalysis}
              </span>
            </div>

            {/* States */}
            {loading && (
              <div style={{ color: 'var(--text-muted)', fontSize: 13, padding: '20px 0' }}>
                {t.financialLoading}
              </div>
            )}

            {error && !loading && (
              <div
                style={{
                  color: 'var(--red-bright)',
                  fontSize: 13,
                  padding: '16px',
                  background: '#f8514910',
                  border: '1px solid #f8514930',
                  borderRadius: 6,
                }}
              >
                {error}
              </div>
            )}

            {data && !loading && (
              <div>
                {/* ratios_ok false: Sina could not be read, so only the quote's P/E and P/B are known */}
                {CARD_SECTIONS.filter((s) => data.ratios_ok !== false || s.titleKey === 'financialValuation')
                  .map(({ titleKey, metrics }) => (
                    <SectionBlock
                      key={titleKey}
                      titleKey={titleKey}
                      metrics={metrics}
                      data={data}
                      lang={lang}
                    />
                  ))}
                <LeftOutNote data={data} lang={lang} />
              </div>
            )}
          </div>
        )
      })}
    </div>
  )
}
