import { useState, useCallback, useEffect, useRef } from 'react'
import ReactECharts from '../lib/echarts'
import useLangStore from '../store/langStore'
import { getBacktest, postRuleBacktest } from '../api/stockApi'
import { THEME } from '../utils/chartHelpers'
import useThemeStore from '../store/themeStore'
import useCompareStore from '../store/compareStore'
import MaGrid from './backtest/MaGrid'
import ClassicReport from './backtest/ClassicReport'
import RuleBuilder from './backtest/RuleBuilder'
import RuleChecks from './backtest/RuleChecks'
import RuleEvidence from './backtest/RuleEvidence'
import RuleToPaper from './backtest/RuleToPaper'
import { backtestOpensWith } from './backtest/openWith'
import { canonical, defaultRule, errorText, hasPositionExit, ruleKey, ruleProblem } from './backtest/ruleKinds'
import { isShortHistory, shortHistoryText } from '../utils/shortHistory'
import { CUR } from '../utils/markets'
import useChartChoice from './quotepage/chartChoice'
import { parseRule } from './quotepage/marks'

const ACCENT = '#4f86f7'
const ACCENT2 = '#7f77c2'

const STRATEGIES = [
  { key: 'ma',   zh: '均线交叉', en: 'MA Crossover' },
  { key: 'rsi',  zh: 'RSI 超买超卖',       en: 'RSI Overbought/Oversold' },
  { key: 'macd', zh: 'MACD 金叉死叉',      en: 'MACD Golden/Death Cross' },
  { key: 'boll', zh: '布林带策略',         en: 'Bollinger Bands' },
  { key: 'custom', zh: '自己搭规则',       en: 'Build your own' },
]

// fast / slow averages offered for the crossover (backend: services/backtest_engine.MA_PRESETS)
const MA_PRESETS = [[5, 20], [10, 50], [20, 60], [50, 200]]

const PERIODS = [
  { key: '1y', zh: '1年', en: '1 Year' },
  { key: '2y', zh: '2年', en: '2 Years' },
  { key: '3y', zh: '3年', en: '3 Years' },
  { key: '5y', zh: '5年', en: '5 Years' },
  { key: '10y', zh: '10年', en: '10 Years' },
]

const STRATEGY_DESC = {
  ma:   { zh: '快线在慢线上方就持有，跌到下方就卖出（上穿买入、下穿卖出）。50/200 日就是常说的“金叉”“死叉”。', en: 'Hold while the fast average is above the slow one, sell when it drops below (buy on the cross up, sell on the cross down). 50/200 days is the well-known “golden cross / death cross”.' },
  rsi:  { zh: 'RSI 低于 30（超卖）时买入，高于 70（超买）时卖出。逆势规则：跌多了买，涨多了卖。', en: 'Buy when RSI is below 30 (oversold), sell when it is above 70 (overbought). A reversal rule: it buys after a fall and sells after a rise.' },
  macd: { zh: 'MACD 线上穿信号线（金叉）买入，下穿（死叉）卖出。顺势规则，信号比价格慢一步。', en: 'Buy when MACD crosses above its signal line (golden cross), sell when it crosses below (death cross). A trend rule: its signals come after the move has started.' },
  boll: { zh: '价格跌到布林带下轨买入，涨到上轨卖出。逆势规则：跌了买，涨了卖。', en: 'Buy at the lower Bollinger band, sell at the upper one. A reversal rule: it buys after a fall and sells after a rise.' },
}

function MetricCard({ label, value, sub, color }) {
  return (
    <div style={{
      background: 'var(--bg-tertiary)', border: '1px solid rgba(79,134,247,0.1)',
      borderRadius: 10, padding: '12px 16px', textAlign: 'center',
    }}>
      <div style={{ fontSize: 10, color: 'var(--text-muted)', marginBottom: 4 }}>{label}</div>
      <div style={{ fontSize: 22, fontWeight: 600, color: color || 'var(--text-primary)', lineHeight: 1.2 }}>{value}</div>
      {sub && <div style={{ fontSize: 10, color: 'var(--text-muted)', marginTop: 2 }}>{sub}</div>}
    </div>
  )
}

// Axis label in the market's currency: $1.2M; A-shares ¥120万 in Chinese, ¥1.20M otherwise.
function money(v, market) {
  if (market === 'cn' && useLangStore.getState().lang === 'zh') return `¥${(v / 10000).toFixed(0)}万`
  return `${CUR[market] || ''}${(v / 1e6).toFixed(2)}M`
}

function EquityChart({ data, isCN, market }) {
  const dates = data.dates || []
  const equity = data.equity || []
  const benchmark = data.benchmark_equity || []
  const hold = data.hold_equity || []
  const bm_name = isCN ? data.benchmark_name : data.benchmark_name_en

  const series = [
    {
      name: isCN ? '策略资金曲线' : 'Strategy Equity',
      type: 'line',
      data: equity,
      smooth: true,
      lineStyle: { color: ACCENT, width: 2 },
      itemStyle: { color: ACCENT },
      showSymbol: false,
      areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: 'rgba(79,134,247,0.15)' }, { offset: 1, color: 'rgba(79,134,247,0.01)' }] } },
    },
  ]

  if (hold.length > 0) {
    series.push({
      name: isCN ? '一直拿着不动' : 'Buy and hold', type: 'line', data: hold, smooth: true, showSymbol: false,
      lineStyle: { color: '#d9a441', width: 1.5 }, itemStyle: { color: '#d9a441' },
    })
  }

  if (benchmark.length > 0) {
    series.push({
      name: bm_name || 'Benchmark',
      type: 'line',
      data: benchmark,
      smooth: true,
      lineStyle: { color: ACCENT2, width: 1.5, type: 'dashed' },
      itemStyle: { color: ACCENT2 },
      showSymbol: false,
    })
  }

  const option = {
    backgroundColor: 'transparent',
    tooltip: {
      trigger: 'axis',
      backgroundColor: THEME.tooltipBg,
      borderColor: THEME.border,
      textStyle: { color: THEME.tooltipText, fontSize: 12 },
      formatter: (params) => {
        const date = params[0]?.axisValue || ''
        let s = `<div style="font-weight:600;margin-bottom:4px">${date}</div>`
        params.forEach((p) => {
          const v = Number(p.value).toLocaleString(undefined, { maximumFractionDigits: 0 })
          s += `<div>${p.seriesName}: ${CUR[market] || ''}${v}</div>`
        })
        return s
      },
    },
    legend: {
      textStyle: { color: THEME.text, fontSize: 11 },
      top: 4,
    },
    grid: { top: 40, right: 16, bottom: 36, left: 70 },
    xAxis: {
      type: 'category',
      data: dates,
      axisLine: { lineStyle: { color: 'rgba(79,134,247,0.1)' } },
      axisLabel: { color: THEME.text, fontSize: 10,
        formatter: (v) => v?.slice(0, 7) || v,
        interval: Math.floor(dates.length / 6),
      },
    },
    yAxis: {
      type: 'value',
      scale: true,  // fit the curves instead of starting at $0
      axisLine: { show: false },
      splitLine: { lineStyle: { color: 'rgba(79,134,247,0.06)' } },
      axisLabel: { color: THEME.text, fontSize: 10,
        formatter: (v) => money(v, market),
      },
    },
    series,
  }

  return <ReactECharts option={option} style={{ height: 320, width: '100%' }} opts={{ renderer: 'canvas' }} notMerge />
}

function TradeTable({ trades, isCN }) {
  const [page, setPage] = useState(0)
  const PAGE = 10
  const paged = trades.slice(page * PAGE, (page + 1) * PAGE)
  const total = Math.ceil(trades.length / PAGE)
  const hasShort = trades.some((t) => t.side === 'short')
  // US trades carry the closes as they were quoted on the two days; the engine's own prices are on the series with
  // dividends reinvested, which no chart shows. The money columns stay the engine's.
  const quoted = trades.some((t) => t.buy_quote != null)
  const price = (q, own) => (q == null ? own : q >= 1 ? q.toFixed(2) : q.toFixed(4))

  if (!trades.length) return (
    <div style={{ textAlign: 'center', padding: 20, color: 'var(--text-muted)', fontSize: 12 }}>
      {isCN ? '该策略在此期间无交易信号' : 'No trades generated in this period'}
    </div>
  )

  return (
    <div>
      <div style={{ overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
          <thead>
            <tr style={{ color: 'var(--text-muted)' }}>
              {[
                ...(hasShort ? [isCN ? '方向' : 'Side'] : []),
                isCN ? '开仓日期' : 'Opened',
                isCN ? '开仓价' : 'Entry Price',
                isCN ? '平仓日期' : 'Closed',
                isCN ? '平仓价' : 'Exit Price',
                isCN ? '盈亏' : 'P&L',
                isCN ? '收益率' : 'Return',
              ].map((h) => (
                <th key={h} style={{ padding: '6px 10px', textAlign: 'left', fontWeight: 600, whiteSpace: 'nowrap' }}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {paged.map((t, i) => {
              const color = t.win ? '#3fb67a' : '#e5484d'
              return (
                <tr key={i} style={{ borderTop: '1px solid rgba(79,134,247,0.06)' }}>
                  {hasShort && <td style={{ padding: '6px 10px', color: 'var(--text-secondary)' }}>{t.side === 'short' ? (isCN ? '做空' : 'Short') : (isCN ? '做多' : 'Long')}</td>}
                  <td style={{ padding: '6px 10px', color: 'var(--text-muted)' }}>{t.buy_date}</td>
                  <td style={{ padding: '6px 10px', color: 'var(--text-primary)', fontFamily: 'monospace' }}>{price(t.buy_quote, t.buy_price)}</td>
                  <td style={{ padding: '6px 10px', color: 'var(--text-muted)' }}>{t.sell_date}</td>
                  <td style={{ padding: '6px 10px', color: 'var(--text-primary)', fontFamily: 'monospace' }}>{price(t.sell_quote, t.sell_price)}</td>
                  <td style={{ padding: '6px 10px', color, fontFamily: 'monospace', fontWeight: 600 }}>
                    {t.pnl >= 0 ? '+' : ''}{t.pnl.toLocaleString()}
                  </td>
                  <td style={{ padding: '6px 10px', color, fontFamily: 'monospace' }}>
                    {t.pnl_pct >= 0 ? '+' : ''}{t.pnl_pct.toFixed(2)}%
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {quoted && (
        <p style={{ margin: '10px 0 0', fontSize: 12, lineHeight: 1.6, color: 'var(--text-muted)' }}>
          {isCN
            ? '两个价格是当天的收盘价，和 K 线图上的一致。盈亏和收益率还算上了持有期间的分红和手续费，所以和只按这两个价格算出来的不完全一样。'
            : 'The two prices are the closes of those days, the same as on the K-line chart. P&L and return also count the fees and the dividends paid while the trade was open, so they are not exactly what the two prices alone would give.'}
        </p>
      )}
      {total > 1 && (
        <div style={{ display: 'flex', gap: 6, justifyContent: 'center', marginTop: 10 }}>
          {Array.from({ length: total }, (_, i) => (
            <button key={i} onClick={() => setPage(i)} style={{
              padding: '3px 9px', borderRadius: 8, border: 'none', cursor: 'pointer', fontSize: 11,
              background: page === i ? `${ACCENT}` : 'var(--bg-hover)',
              color: page === i ? '#fff' : 'var(--text-muted)',
            }}>{i + 1}</button>
          ))}
        </div>
      )}
    </div>
  )
}

export default function BacktestPanel({ stocks }) {
  useThemeStore((s) => s.theme) // re-render on theme toggle
  const lang = useLangStore((s) => s.lang)
  const isCN = lang === 'zh'

  const market = useCompareStore((st) => st.market)
  const us = market === 'us'
  // A rule whose trades the reader has marked on the K-line (US quote page) is the one this tab opens on, over the
  // same ten years, so the trade list here is the list of those marks.
  const [marked] = useState(() => (us ? parseRule(useChartChoice.getState().marks) : null))
  // The paper desk's "build a rule" link opens the tab on the rule builder (backtest/openWith.js)
  const [strategy, setStrategy] = useState(() => marked?.strategy || (backtestOpensWith() === 'custom' ? 'custom' : 'ma'))
  const [period, setPeriod] = useState(marked ? '10y' : '1y')
  const [ma, setMa] = useState((marked?.strategy === 'ma' && MA_PRESETS.find(([f, sl]) => f === marked.fast && sl === marked.slow)) || MA_PRESETS[0])
  const [short, setShort] = useState(false)
  // "Build your own": the rule being edited, and the one last sent for testing (in the server's canonical form)
  const [draft, setDraft] = useState(defaultRule)
  const [applied, setApplied] = useState(() => canonical(defaultRule()))
  const [tried, setTried] = useState({})            // ticker -> the rules tested on it in this visit
  const asked = useRef(0)
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [activeStock, setActiveStock] = useState(null)

  const stock = activeStock || stocks?.[0]
  // The run is keyed on the code, not the stock object: a stock opened from its address is named a moment later (its
  // quote, App.jsx nameFromQuote), which hands this panel a new object for the same stock and would run it again
  const code = stock?.code

  const custom = strategy === 'custom'
  const run = useCallback(async () => {
    if (!code) return
    const id = ++asked.current                       // an answer that comes back after a newer question is dropped
    setLoading(true); setError(null); setResult(null)
    try {
      const r = custom
        ? await postRuleBacktest(code, applied, period, market)
        : await getBacktest(code, strategy, period, ma[0], ma[1], market, us && short)
      if (id !== asked.current) return
      setResult(r.data)
      if (custom) {
        const key = ruleKey(applied)
        setTried((t) => ((t[code] || []).includes(key) ? t : { ...t, [code]: [...(t[code] || []), key] }))
      }
    } catch (e) {
      if (id !== asked.current) return
      // A refused rule ({code, where, detail} as the detail) or too short a history ({code, days, need} beside the
      // detail text): both are worded when shown
      const body = e.response?.data
      const detail = body?.detail
      setError(isShortHistory(body) ? { short: body } : detail && typeof detail === 'object' ? { detail } : detail || e.message)
    } finally {
      if (id === asked.current) setLoading(false)
    }
  }, [code, strategy, custom, applied, period, ma, market, us, short])

  // The Run button: a built rule is sent only when the reader asks, never while they are still editing it
  const draftProblem = custom ? ruleProblem(draft) : null
  const start = () => {
    if (!custom) { run(); return }
    if (draftProblem) return
    const next = canonical(draft)
    if (ruleKey(next) === ruleKey(applied)) run()
    else setApplied(next)                            // the effect below runs it
  }

  // Run straight away so the tab opens on a result instead of an empty form.
  useEffect(() => { run() }, [run])

  if (!stocks?.length) return (
    <div style={{ textAlign: 'center', padding: 40, color: 'var(--text-muted)' }}>
      {isCN ? '请先搜索并添加股票' : 'Please add a stock first'}
    </div>
  )

  const btnStyle = (active) => ({
    padding: '5px 14px', borderRadius: 20, border: 'none', cursor: 'pointer',
    fontSize: 12, fontWeight: active ? 600 : 400,
    background: active ? `${ACCENT}` : 'var(--bg-hover)',
    color: active ? '#fff' : 'var(--text-secondary)', transition: 'all 0.2s',
    whiteSpace: 'nowrap',
  })

  const ret = result?.total_return
  const bm_ret = result?.benchmark_return

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
      {/* Config panel */}
      <div style={{
        background: THEME.gridBg, border: `1px solid ${THEME.border}`,
        borderRadius: 12, padding: '14px 18px',
      }}>
        {/* Stock selector (if multiple stocks) */}
        {stocks.length === 1 && (
          <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 10 }}>
            {isCN ? '回测股票：' : 'Backtesting: '}
            <span style={{ color: 'var(--text-primary)', fontWeight: 600 }}>{stock.code}</span>
            {stock.name && stock.name !== stock.code && <span style={{ marginLeft: 6 }}>{stock.name}</span>}
          </div>
        )}
        {stocks.length > 1 && (
          <div style={{ display: 'flex', gap: 6, marginBottom: 12, flexWrap: 'wrap' }}>
            <span style={{ fontSize: 12, color: 'var(--text-muted)', alignSelf: 'center' }}>
              {isCN ? '股票：' : 'Stock:'}
            </span>
            {stocks.map((s) => (
              <button key={s.code} onClick={() => { if (stock?.code !== s.code) { setActiveStock(s); setResult(null) } }}
                style={btnStyle(stock?.code === s.code)}>
                {s.name || s.code}
              </button>
            ))}
          </div>
        )}

        {/* Strategy selector. Choosing what is already chosen does nothing: the result is cleared only when a new run follows */}
        <div style={{ display: 'flex', gap: 6, marginBottom: 10, flexWrap: 'wrap', alignItems: 'center' }}>
          <span style={{ fontSize: 12, color: 'var(--text-muted)', flexShrink: 0 }}>
            {isCN ? '策略：' : 'Strategy:'}
          </span>
          {STRATEGIES.map((s) => (
            <button key={s.key} onClick={() => { if (strategy !== s.key) { setStrategy(s.key); setResult(null) } }}
              style={btnStyle(strategy === s.key)}>
              {isCN ? s.zh : s.en}
            </button>
          ))}
        </div>

        {strategy === 'ma' && (
          <div style={{ display: 'flex', gap: 6, marginBottom: 10, flexWrap: 'wrap', alignItems: 'center' }}>
            <span style={{ fontSize: 12, color: 'var(--text-muted)', flexShrink: 0 }}>{isCN ? '快线 / 慢线：' : 'Fast / slow:'}</span>
            {MA_PRESETS.map((p) => (
              <button key={p.join('-')} onClick={() => { if (ma !== p) { setMa(p); setResult(null) } }} aria-pressed={ma === p} style={btnStyle(ma === p)}>
                {isCN ? `${p[0]} 日 / ${p[1]} 日` : `${p[0]} / ${p[1]} days`}
              </button>
            ))}
            {us && (
              <label htmlFor="bt-short" style={{ display: 'inline-flex', alignItems: 'center', gap: 6, marginLeft: 8, fontSize: 12, color: 'var(--text-secondary)', cursor: 'pointer' }}>
                <input id="bt-short" type="checkbox" checked={short} onChange={(e) => { setShort(e.target.checked); setResult(null) }} />
                {isCN ? '死叉时反手做空（需要能卖空的账户）' : 'Also sell short on the cross down (needs a margin account)'}
              </label>
            )}
          </div>
        )}

        {/* Strategy description, or the rule builder */}
        {custom ? <RuleBuilder rule={draft} onChange={setDraft} lang={lang} /> : (
          <div style={{
            fontSize: 11, color: 'var(--text-muted)', marginBottom: 10,
            padding: '6px 10px', background: 'var(--bg-primary)',
            borderRadius: 6, border: '1px solid rgba(79,134,247,0.07)',
          }}>
            {isCN ? STRATEGY_DESC[strategy].zh : STRATEGY_DESC[strategy].en}
          </div>
        )}

        {/* Period selector */}
        <div style={{ display: 'flex', gap: 6, marginBottom: 14, flexWrap: 'wrap', alignItems: 'center' }}>
          <span style={{ fontSize: 12, color: 'var(--text-muted)', flexShrink: 0 }}>
            {isCN ? '时间范围：' : 'Period:'}
          </span>
          {PERIODS.map((p) => (
            <button key={p.key} onClick={() => { if (period !== p.key) { setPeriod(p.key); setResult(null) } }}
              style={btnStyle(period === p.key)}>
              {isCN ? p.zh : p.en}
            </button>
          ))}
        </div>

        {/* Run button */}
        <button
          onClick={start}
          disabled={loading || Boolean(draftProblem)}
          style={{
            padding: '8px 28px', borderRadius: 20, border: 'none', cursor: loading || draftProblem ? 'not-allowed' : 'pointer',
            fontSize: 13, fontWeight: 600,
            background: loading || draftProblem ? 'rgba(79,134,247,0.15)' : `${ACCENT}`,
            color: loading || draftProblem ? 'var(--text-muted)' : '#fff',
            transition: 'all 0.2s',
          }}
        >
          {loading
            ? (isCN ? '回测中…（约10-20秒）' : 'Running… (~10-20s)')
            : custom ? (isCN ? '回测这条规则' : 'Test this rule')
            : (isCN ? '▶ 开始回测' : '▶ Run Backtest')
          }
        </button>
        {custom && !loading && !draftProblem && result && ruleKey(canonical(draft)) !== ruleKey(applied) && (
          <span style={{ marginLeft: 12, fontSize: 12, color: 'var(--text-muted)' }}>
            {isCN ? '规则改过了，下面还是上一条规则的结果。' : 'The rule has changed; the result below is still the previous rule’s.'}
          </span>
        )}
      </div>

      {/* Error; too short a history is no failure, so it is said as a plain note */}
      {error && (error.short ? (
        <div role="status" style={{ fontSize: 13, lineHeight: 1.6, color: 'var(--text-secondary)', padding: '10px 14px',
          borderRadius: 10, border: `1px solid ${THEME.border}`, background: THEME.gridBg }}>
          {shortHistoryText(error.short, lang)}
        </div>
      ) : (
        <div style={{ color: 'var(--red-bright)', fontSize: 13, padding: '10px 16px',
          background: 'rgba(229,72,77,0.08)', borderRadius: 8, border: '1px solid rgba(229,72,77,0.2)' }}>
          {typeof error === 'object' ? errorText(error.detail, lang) : error}
        </div>
      ))}

      {/* Results */}
      {result && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
          {/* Key metrics */}
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: 10 }}>
            <MetricCard
              label={isCN ? '总收益率' : 'Total Return'}
              value={`${ret >= 0 ? '+' : ''}${ret?.toFixed(2)}%`}
              color={ret >= 0 ? '#3fb67a' : '#e5484d'}
            />
            <MetricCard
              label={isCN ? '年化收益率' : 'CAGR'}
              value={`${result.cagr >= 0 ? '+' : ''}${result.cagr?.toFixed(2)}%`}
              color={result.cagr >= 0 ? '#3fb67a' : '#e5484d'}
            />
            {result.hold_return != null && (
              <MetricCard
                label={isCN ? '一直拿着不动' : 'Buy and hold'}
                value={`${result.hold_return >= 0 ? '+' : ''}${result.hold_return.toFixed(2)}%`}
                sub={isCN ? `最大回撤 -${result.hold_max_drawdown?.toFixed(1)}%` : `max drawdown -${result.hold_max_drawdown?.toFixed(1)}%`}
                color={result.hold_return >= 0 ? '#3fb67a' : '#e5484d'}
              />
            )}
            {bm_ret != null && (
              <MetricCard
                label={isCN ? `${result.benchmark_name}收益` : `${result.benchmark_name_en} Return`}
                value={`${bm_ret >= 0 ? '+' : ''}${bm_ret?.toFixed(2)}%`}
                color={bm_ret >= 0 ? '#84cc16' : '#f97316'}
              />
            )}
            <MetricCard
              label={isCN ? '最大回撤' : 'Max Drawdown'}
              value={`-${result.max_drawdown?.toFixed(2)}%`}
              color='#f97316'
            />
            <MetricCard
              label={isCN ? '夏普比率' : 'Sharpe Ratio'}
              value={result.sharpe?.toFixed(2)}
              color={result.sharpe >= 1 ? '#3fb67a' : result.sharpe >= 0 ? '#fbbf24' : '#e5484d'}
            />
            <MetricCard
              label={isCN ? '胜率' : 'Win Rate'}
              value={result.total_trades ? `${result.win_rate?.toFixed(1)}%` : '—'}
              sub={`${result.total_trades} ${isCN ? '次交易' : result.total_trades === 1 ? 'trade' : 'trades'}${result.time_in_market != null ? (isCN ? `，持仓 ${result.time_in_market}% 的时间` : `, invested ${result.time_in_market}% of the time`) : ''}`}
              color={!result.total_trades ? 'var(--text-muted)' : result.win_rate >= 50 ? '#3fb67a' : '#e5484d'}
            />
          </div>

          {result.hold_return != null && (
            <div style={{ fontSize: 13, lineHeight: 1.6, color: 'var(--text-secondary)', padding: '10px 14px', borderRadius: 10, border: `1px solid ${THEME.border}`, background: THEME.gridBg }}>
              {(() => {
                // A rule that never bought was not tested: its "return" is what the cash earned
                if (!result.total_trades && !result.open_position) {
                  return isCN
                    ? `这段时间里，这条规则一次也没有买入${result.cash_rate != null ? '，上面的收益只是现金利息' : ''}。这次回测其实没有检验到它。`
                    : `The rule did not buy once in this period${result.cash_rate != null ? ', so the return above is cash interest only' : ''}. This run did not really test it.`
                }
                const d = ret - result.hold_return
                const dd = result.hold_max_drawdown - result.max_drawdown
                if (isCN) return `这段时间里，这条规则比“买了一直拿着”${d >= 0 ? '多' : '少'}赚 ${Math.abs(d).toFixed(1)} 个百分点，最大回撤${dd >= 0 ? '浅' : '深'} ${Math.abs(dd).toFixed(1)} 个百分点。择时规则要打败的是“拿着不动”，不是大盘。${result.open_position ? '期末仍持有，未卖出的这一笔不计入胜率。' : ''}`
                return `Over this period the rule made ${Math.abs(d).toFixed(1)} points ${d >= 0 ? 'more' : 'less'} than buying and holding, with a maximum drawdown ${Math.abs(dd).toFixed(1)} points ${dd >= 0 ? 'shallower' : 'deeper'}. A timing rule has to beat holding the stock, not the index.${result.open_position ? ' Still invested at the end; that open trade is not in the win rate.' : ''}`
              })()}
            </div>
          )}

          {/* Equity curve */}
          <div style={{ background: THEME.gridBg, border: `1px solid ${THEME.border}`, borderRadius: 12, padding: '14px 16px' }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary)', marginBottom: 10 }}>
              {isCN ? `资金曲线（初始 100 万${{ us: '美元', cn: '元', hk: '港元', jp: '日元' }[market]}）` : `Equity Curve (initial ${CUR[market]}1M)`}
            </div>
            <EquityChart data={result} isCN={isCN} market={market} />
          </div>

          {/* Trade log */}
          <div style={{ background: THEME.gridBg, border: `1px solid ${THEME.border}`, borderRadius: 12, padding: '14px 16px' }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary)', marginBottom: 10 }}>
              {isCN ? `交易记录（共 ${result.total_trades} 笔）` : `Trade Log (${result.total_trades} total)`}
            </div>
            <TradeTable trades={result.trades || []} isCN={isCN} />
          </div>

          {result.strategy === 'custom' && <RuleChecks halves={result.halves} tries={(tried[stock.code] || []).length} code={stock.code} lang={lang} />}
          {result.strategy === 'custom' && us && <RuleEvidence rule={result.rule} symbol={stock.code} lang={lang} />}
          {result.strategy === 'custom' && us && <RuleToPaper rule={result.rule} symbol={stock.code} lang={lang} />}
          {strategy === 'ma' && <MaGrid symbol={stock.code} market={market} period={period === '1y' || period === '2y' ? '5y' : period} lang={lang} active={ma} short={us && short} />}
          {!custom && us && <ClassicReport symbol={stock.code} lang={lang} strategy={strategy} ma={ma} />}

          {result.wiped_out && (
            <div role="alert" style={{ fontSize: 13, color: 'var(--red-bright)' }}>
              {isCN ? '做空的那一笔亏光了全部本金（股价涨了一倍多），模拟到此为止。做空的亏损没有上限。' : 'The short position lost the whole account (the price more than doubled) and the simulation stopped there. A short’s loss has no limit.'}
            </div>
          )}
          <ul style={{ margin: 0, paddingLeft: 18, fontSize: 12, lineHeight: 1.7, color: 'var(--text-muted)' }}>
            {(isCN ? [
              `实际检验的是 ${result.dates[0]} 到 ${result.dates[result.dates.length - 1]}（${result.dates.length} 个交易日）；之前的 ${result.warmup_days} 天只用来让指标先算出来。`,
              `信号在收盘后才知道，所以按第二天的收盘价成交。手续费：买 ${result.fee_pct?.[0]}%，卖 ${result.fee_pct?.[1]}%。${result.is_cn ? 'A股按T+1处理。' : ''}`,
              result.signal_prices === 'quoted'
                ? '规则读的是图上的收盘价（按拆股调整，不含分红），所以买卖点和 K 线图上线交叉的位置一致；盈亏按把分红算进去的价格算（分红再投资），“一直拿着”的收益也包含分红。'
                : result.total_return_prices ? '价格已把分红算进去（分红再投资），所以“一直拿着”的收益包含分红。' : '价格没有把分红加回去，“一直拿着”的收益略被低估。',
              result.cash_rate != null ? `空仓时现金按美国 3 个月国债利率计息（这段时间平均年化 ${result.cash_rate}%）。` : '空仓时现金不计利息（偏保守）。',
              ...(result.short ? [`做空的股票按年化 ${result.borrow_pct}% 付借券费；难借的股票实际会贵得多。`] : []),
              ...(result.strategy === 'custom' && hasPositionExit(result.rule) ? ['止损、止盈也按收盘价判断，在第二天收盘成交，所以实际的亏损或盈利会和设定的比例有出入：跳空下跌时亏得比止损线多。“买入价”指买入那天的收盘价。'] : []),
              '回测是历史模拟，不代表未来收益。',
            ] : [
              `Tested from ${result.dates[0]} to ${result.dates[result.dates.length - 1]} (${result.dates.length} trading days); the ${result.warmup_days} days before that only let the indicators form.`,
              `A signal is known only after the close, so it trades at the next day’s close. Fees: ${result.fee_pct?.[0]}% to buy, ${result.fee_pct?.[1]}% to sell.${result.is_cn ? ' A-shares follow T+1.' : ''}`,
              result.signal_prices === 'quoted'
                ? 'The rule reads the quoted closes (adjusted for splits, not for dividends), so its trades sit where the lines cross on the K-line chart; the money is counted on prices with dividends reinvested, and so is buy-and-hold.'
                : result.total_return_prices ? 'Prices include dividends (reinvested), so buy-and-hold’s return includes them.' : 'Prices do not add dividends back, so buy-and-hold is slightly understated.',
              result.cash_rate != null ? `Idle cash earns the 3-month US Treasury bill rate (${result.cash_rate}% a year on average over this period).` : 'Idle cash earns nothing here (the conservative side).',
              ...(result.short ? [`Shares sold short pay a borrowing fee of ${result.borrow_pct}% a year; hard-to-borrow shares cost far more.`] : []),
              ...(result.strategy === 'custom' && hasPositionExit(result.rule) ? ['Stops and targets are also read at the close and traded at the next close, so the loss or gain taken differs from the percentage set: on a gap down the loss is larger than the stop. “The price paid” is the close of the day of the buy.'] : []),
              'A back-test is a simulation of the past, not a promise about the future.',
            ]).map((x) => <li key={x}>{x}</li>)}
          </ul>
        </div>
      )}
    </div>
  )
}
