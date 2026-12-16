import { useMemo } from 'react'
import ReactECharts from '../lib/echarts'
import useThemeStore from '../store/themeStore'
import usePaneLink from '../hooks/usePaneLink'
import { buildMACDOption } from '../utils/chartHelpers'

export default function MACDChart({ macd, group }) {
  const theme = useThemeStore((s) => s.theme)
  const option = useMemo(() => {
    void theme
    return macd && macd.length > 0 ? buildMACDOption(macd) : null
  }, [macd, theme])
  const link = usePaneLink(group, macd?.length || 0)
  if (!option) return null

  return (
    <ReactECharts
      option={option}
      style={{ height: '100%', width: '100%' }}
      opts={{ renderer: 'canvas' }}
      onChartReady={link.onChartReady}
      onEvents={link.onEvents}
      notMerge={false}
      lazyUpdate={true}
    />
  )
}
