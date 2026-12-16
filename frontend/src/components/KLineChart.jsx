import { forwardRef, useMemo } from 'react'
import ReactECharts from '../lib/echarts'
import useLangStore from '../store/langStore'
import useThemeStore from '../store/themeStore'
import usePaneLink from '../hooks/usePaneLink'
import { buildKLineOption } from '../utils/chartHelpers'

const US_UP = '#4caf50'
const US_DOWN = '#e5484d'

// group: the history on screen; the K-line and the panes under it share one window (usePaneLink)
const KLineChart = forwardRef(function KLineChart({ candles, ma, group, market = 'cn' }, ref) {
  const lang = useLangStore((s) => s.lang)
  const theme = useThemeStore((s) => s.theme)
  // Built again only when what it draws changes (a new quote re-renders the card, not the chart). The option
  // carries no window, so neither a rebuild nor a theme switch moves the candles the reader is looking at.
  const option = useMemo(() => {
    void theme // the colours are read when the option is built
    if (!candles || candles.length === 0) return null
    const upColor = market !== 'cn' ? US_UP : undefined
    const downColor = market !== 'cn' ? US_DOWN : undefined
    return buildKLineOption(candles, ma, lang, upColor, downColor)
  }, [candles, ma, lang, theme, market])
  const link = usePaneLink(group, candles?.length || 0)
  if (!option) return null

  return (
    <ReactECharts
      ref={ref}
      option={option}
      style={{ height: '100%', width: '100%' }}
      opts={{ renderer: 'canvas' }}
      onChartReady={link.onChartReady}
      onEvents={link.onEvents}
      notMerge={false}
      lazyUpdate={true}
    />
  )
})

export default KLineChart
