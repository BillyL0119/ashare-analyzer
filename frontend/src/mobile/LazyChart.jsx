import { Suspense } from 'react'
import { lazyPage } from './lazyPage'
import { Skeleton } from './ui'

// The chart library is the largest file of the phone site (about 260 KB compressed, four times the rest of a stock
// page). It downloads on its own, after the page: the price and the figures show first, and a grey block of the
// chart's size holds its place. If the download is lost, only the chart's place shows "failed, retry".
const Chart = lazyPage(() => import('../lib/echarts'))

/** ReactECharts with the same props; `height` sizes both the chart and its placeholder. */
export default function LazyChart({ height, style, ...props }) {
  return (
    <Suspense fallback={<Skeleton h={height} r={14} />}>
      <Chart {...props} waiting={<Skeleton h={height} r={14} />} style={{ height, width: '100%', ...style }} />
    </Suspense>
  )
}
