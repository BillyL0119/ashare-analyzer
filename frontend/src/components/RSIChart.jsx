import { useMemo } from 'react'
import ReactECharts from '../lib/echarts'
import useThemeStore from '../store/themeStore'
import usePaneLink from '../hooks/usePaneLink'
import { buildRSIOption } from '../utils/chartHelpers'

export default function RSIChart({ rsi, group }) {
  const theme = useThemeStore((s) => s.theme)
  const option = useMemo(() => {
    void theme
    return rsi && rsi.length > 0 ? buildRSIOption(rsi) : null
  }, [rsi, theme])
  const link = usePaneLink(group, rsi?.length || 0)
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
