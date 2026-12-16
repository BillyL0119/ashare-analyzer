import { useMemo } from 'react'
import ReactECharts from '../lib/echarts'
import useLangStore from '../store/langStore'
import useThemeStore from '../store/themeStore'
import usePaneLink from '../hooks/usePaneLink'
import { buildVolumeOption } from '../utils/chartHelpers'

const US_UP = '#4caf50'
const US_DOWN = '#e5484d'

export default function VolumeChart({ candles, group, market = 'cn' }) {
  const lang = useLangStore((s) => s.lang)
  const theme = useThemeStore((s) => s.theme)
  const option = useMemo(() => {
    void theme
    if (!candles || candles.length === 0) return null
    const upColor = market !== 'cn' ? US_UP : undefined
    const downColor = market !== 'cn' ? US_DOWN : undefined
    return buildVolumeOption(candles, lang, upColor, downColor)
  }, [candles, lang, theme, market])
  const link = usePaneLink(group, candles?.length || 0)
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
