// A stock opened from its address (/stock/cn/600519) knows only its code: the factor and financial tabs, the
// overlay legend and the watchlist then read "600519 (600519)". Its quote names it.
import useCompareStore from '../store/compareStore.js'   // with the extensions: the tests run this file in Node as it is
import { localName } from './markets.js'

/** The name a quote gives a stock: Hong Kong and Japan quotes carry several, so take the reader's one */
export function quoteName(quote, market, lang) {
  if (!quote) return ''
  return (market === 'hk' || market === 'jp' ? localName(quote, lang, market) : quote.name) || ''
}

/** Look the stock's name up from its quote and put it in the store; an unknown code keeps showing its code */
export function nameFromQuote(market, code, lang) {
  const url = market === 'cn' ? `/api/stocks/${code}/realtime` : `/api/${market}/stock/${encodeURIComponent(code)}/realtime`
  return fetch(url)
    .then((r) => (r.ok ? r.json() : null))
    .then((quote) => {
      const name = quoteName(quote, market, lang)
      if (name && name !== code) useCompareStore.getState().nameSymbol(code, name)
    })
    .catch(() => {})
}
