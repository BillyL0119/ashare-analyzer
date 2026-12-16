import { useMemo } from 'react'
import { joinPanes, movePanes } from '../utils/chartHelpers'

// What ties one pane of a stock card (K-line, volume, MACD, RSI) to the other panes of the same history
// (utils/chartHelpers.js joinPanes): the pane opens on the group's window, and a zoom or drag of it moves the
// others. `group` names the history on screen (StockCard), `count` its candles.
export default function usePaneLink(group, count) {
  return useMemo(() => ({
    onChartReady: (chart) => joinPanes(group, chart, count),
    onEvents: { datazoom: (e, chart) => movePanes(group, chart, e) },
  }), [group, count])
}
