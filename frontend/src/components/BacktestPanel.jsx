import { useState, useCallback, useEffect } from 'react'
import ReactECharts from '../lib/echarts'
import useLangStore from '../store/langStore'
import { getBacktest } from '../api/stockApi'
import { THEME } from '../utils/chartHelpers'
import useThemeStore from '../store/themeStore'
import useCompareStore from '../store/compareStore'
import MaGrid from './backtest/MaGrid'

const ACCENT = '#4f86f7'
const ACCENT2 = '#7f77c2'

const STRATEGIES = [
  { key: 'ma',   zh: '均线交叉', en: 'MA Crossover' },
  { key: 'rsi',  zh: 'RSI 超买超卖',       en: 'RSI Overbought/Oversold' },
  { key: 'macd', zh: 'MACD 金叉死叉',      en: 'MACD Golden/Death Cross' },
  { key: 'boll', zh: '布林带策略',         en: 'Bollinger Band Breakout' },
]

// fast / slow averages offered for the crossover (backend: services/backtest_engine.MA_PRESETS)
const MA_PRESETS = [[5, 20], [10, 50], [20, 60], [50, 200]]

const PERIODS = [
  { key: '1y', zh: '1年', en: '1 Year' },
  { key: '2y', zh: '2年', en: '2 Years' },
  { key: '3y', zh: '3年', en: '3 Years' },
  { key: '5y', zh: '5年', en: '5 Years' },
]

const STRATEGY_DESC = {
  ma:   { zh: '快线在慢线上方就持有，跌到下方就卖出（上穿买入、下穿卖出）。50/200 日就是常说的“金叉”“死叉”。', en: 'Hold while the fast average is above the slow one, sell when it drops below (buy on the cross up, sell on the cross down). 50/200 days is the well-known “golden cross / death cross”.' },
  rsi:  { zh: 'RSI<30时买入（超卖反弹），RSI>70时卖出（超买回调）。逆势策略。', en: 'Buy when RSI<30 (oversold), sell when RSI>70 (overbought). Mean-reversion strategy.' },
  macd: { zh: 'MACD金叉买入，死叉卖出。动量策略，信号滞后但可靠。', en: 'Buy on MACD golden cross, sell on death cross. Momentum strategy with lagging signals.' },
  boll: { zh: '价格触及布林带下轨买入，触及上轨卖出。震荡行情表现较好。', en: 'Buy at lower Bollinger band, sell at upper. Works well in ranging markets.' },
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

// Axis label in the market's currency: $1.2M for US; A-shares ¥120万 in Chinese, ¥1.20M otherwise.
function money(v, us) {
  if (us) return `$${(v / 1e6).toFixed(2)}M`
  return useLangStore.getState().lang === 'zh' ? `¥${(v / 10000).toFixed(0)}万` : `¥${(v / 1e6).toFixed(2)}M`
}

function EquityChart({ data, isCN, us }) {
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
          s += `<div>${p.seriesName}: ${us ? '$' : '¥'}${v}</div>`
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
        formatter: (v) => money(v, us),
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
                isCN ? '买入日期' : 'Buy Date',
                isCN ? '买入价' : 'Buy Price',
                isCN ? '卖出日期' : 'Sell Date',
                isCN ? '卖出价' : 'Sell Price',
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
                  <td style={{ padding: '6px 10px', color: 'var(--text-muted)' }}>{t.buy_date}</td>
                  <td style={{ padding: '6px 10px', color: 'var(--text-primary)', fontFamily: 'monospace' }}>{t.buy_price}</td>
                  <td style={{ padding: '6px 10px', color: 'var(--text-muted)' }}>{t.sell_date}</td>
                  <td style={{ padding: '6px 10px', color: 'var(--text-primary)', fontFamily: 'monospace' }}>{t.sell_price}</td>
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

  const [strategy, setStrategy] = useState('ma')
  const [period, setPeriod] = useState('1y')
  const [ma, setMa] = useState(MA_PRESETS[0])
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [activeStock, setActiveStock] = useState(null)

  const stock = activeStock || stocks?.[0]
  const us = useCompareStore((st) => st.market) === 'us'

  const run = useCallback(async () => {
    if (!stock) return
    setLoading(true); setError(null); setResult(null)
    try {
      const r = await getBacktest(stock.code, strategy, period, ma[0], ma[1])
      setResult(r.data)
    } catch (e) {
      setError(e.response?.data?.detail || e.message)
    } finally {
      setLoading(false)
    }
  }, [stock, strategy, period, ma])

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
              <button key={s.code} onClick={() => { setActiveStock(s); setResult(null) }}
                style={btnStyle(stock?.code === s.code)}>
                {s.name || s.code}
              </button>
            ))}
          </div>
        )}

        {/* Strategy selector */}
        <div style={{ display: 'flex', gap: 6, marginBottom: 10, flexWrap: 'wrap', alignItems: 'center' }}>
          <span style={{ fontSize: 12, color: 'var(--text-muted)', flexShrink: 0 }}>
            {isCN ? '策略：' : 'Strategy:'}
          </span>
          {STRATEGIES.map((s) => (
            <button key={s.key} onClick={() => { setStrategy(s.key); setResult(null) }}
              style={btnStyle(strategy === s.key)}>
              {isCN ? s.zh : s.en}
            </button>
          ))}
        </div>

        {strategy === 'ma' && (
          <div style={{ display: 'flex', gap: 6, marginBottom: 10, flexWrap: 'wrap', alignItems: 'center' }}>
            <span style={{ fontSize: 12, color: 'var(--text-muted)', flexShrink: 0 }}>{isCN ? '快线 / 慢线：' : 'Fast / slow:'}</span>
            {MA_PRESETS.map((p) => (
              <button key={p.join('-')} onClick={() => { setMa(p); setResult(null) }} aria-pressed={ma === p} style={btnStyle(ma === p)}>
                {isCN ? `${p[0]} 日 / ${p[1]} 日` : `${p[0]} / ${p[1]} days`}
              </button>
            ))}
          </div>
        )}

        {/* Strategy description */}
        <div style={{
          fontSize: 11, color: 'var(--text-muted)', marginBottom: 10,
          padding: '6px 10px', background: 'var(--bg-primary)',
          borderRadius: 6, border: '1px solid rgba(79,134,247,0.07)',
        }}>
          {isCN ? STRATEGY_DESC[strategy].zh : STRATEGY_DESC[strategy].en}
        </div>

        {/* Period selector */}
        <div style={{ display: 'flex', gap: 6, marginBottom: 14, flexWrap: 'wrap', alignItems: 'center' }}>
          <span style={{ fontSize: 12, color: 'var(--text-muted)', flexShrink: 0 }}>
            {isCN ? '时间范围：' : 'Period:'}
          </span>
          {PERIODS.map((p) => (
            <button key={p.key} onClick={() => { setPeriod(p.key); setResult(null) }}
              style={btnStyle(period === p.key)}>
              {isCN ? p.zh : p.en}
            </button>
          ))}
        </div>

        {/* Run button */}
        <button
          onClick={run}
          disabled={loading}
          style={{
            padding: '8px 28px', borderRadius: 20, border: 'none', cursor: loading ? 'not-allowed' : 'pointer',
            fontSize: 13, fontWeight: 600,
            background: loading ? 'rgba(79,134,247,0.15)' : `${ACCENT}`,
            color: loading ? 'var(--text-muted)' : '#fff',
            transition: 'all 0.2s',
          }}
        >
          {loading
            ? (isCN ? '回测中…（约10-20秒）' : 'Running… (~10-20s)')
            : (isCN ? '▶ 开始回测' : '▶ Run Backtest')
          }
        </button>
      </div>

      {/* Error */}
      {error && (
        <div style={{ color: 'var(--red-bright)', fontSize: 13, padding: '10px 16px',
          background: 'rgba(229,72,77,0.08)', borderRadius: 8, border: '1px solid rgba(229,72,77,0.2)' }}>
          {error}
        </div>
      )}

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
              value={`${result.win_rate?.toFixed(1)}%`}
              sub={`${result.total_trades} ${isCN ? '次交易' : 'trades'}${result.time_in_market != null ? (isCN ? ` · 持仓 ${result.time_in_market}% 的时间` : ` · invested ${result.time_in_market}% of the time`) : ''}`}
              color={result.win_rate >= 50 ? '#3fb67a' : '#e5484d'}
            />
          </div>

          {result.hold_return != null && (
            <div style={{ fontSize: 13, lineHeight: 1.6, color: 'var(--text-secondary)', padding: '10px 14px', borderRadius: 10, border: `1px solid ${THEME.border}`, background: THEME.gridBg }}>
              {(() => {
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
              {isCN ? `资金曲线（初始 100 万${us ? '美元' : '元'}）` : `Equity Curve (initial ${us ? '$1M' : '¥1M'})`}
            </div>
            <EquityChart data={result} isCN={isCN} us={us} />
          </div>

          {/* Trade log */}
          <div style={{ background: THEME.gridBg, border: `1px solid ${THEME.border}`, borderRadius: 12, padding: '14px 16px' }}>
            <div style={{ fontSize: 13, fontWeight: 600, color: 'var(--text-primary)', marginBottom: 10 }}>
              {isCN ? `交易记录（共 ${result.total_trades} 笔）` : `Trade Log (${result.total_trades} total)`}
            </div>
            <TradeTable trades={result.trades || []} isCN={isCN} />
          </div>

          {strategy === 'ma' && <MaGrid symbol={stock.code} period={period === '1y' || period === '2y' ? '5y' : period} lang={lang} active={ma} />}

          <div style={{ fontSize: 10, color: 'var(--text-muted)', textAlign: 'right' }}>
            {isCN
              ? `* 回测仅为历史模拟，不代表未来收益。信号在收盘后才知道，所以按第二天的收盘价成交，已扣手续费。${result.is_cn ? 'A股已按T+1规则处理。' : ''}`
              : `* A historical simulation, not a guarantee of future returns. A signal is only known after the close, so it trades at the next day’s close, after fees.`
            }
          </div>
        </div>
      )}
    </div>
  )
}
