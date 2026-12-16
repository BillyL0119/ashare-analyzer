import { useState, useEffect, useRef, useCallback } from 'react'
import { getStockHistory, getRealtimeQuote, getIntlStockHistory, getIntlRealtime } from '../api/stockApi'
import visibleInterval from '../utils/visibleInterval'

const cache = new Map()

// Hong Kong / Japan: the server says this code is a listing too new to have any prices (code "no_prices" on its 404,
// routers/global_stocks.py). Shown as such, without a Retry that cannot help. A failed source (503), a delisted or an
// unknown code keep the usual error and its Retry.
export const NO_PRICES = 'no_prices'

function cacheKey(market, symbol, period, startDate, endDate, adjust) {
  return `${market}_${symbol}_${period}_${startDate}_${endDate}_${adjust}`
}

export function useStockData(symbol, { period, startDate, endDate, adjust, market = 'cn' }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [errorStatus, setErrorStatus] = useState(null)   // the HTTP status of a failed history request (404: no data at all)
  const [quote, setQuote] = useState(null)
  const [retryCount, setRetryCount] = useState(0)
  const intervalRef = useRef(null)

  const key = cacheKey(market, symbol, period, startDate, endDate, adjust)

  const refetch = useCallback(() => {
    cache.delete(key)
    setRetryCount((c) => c + 1)
  }, [key])

  useEffect(() => {
    if (!symbol) return

    const fetchHistory = async () => {
      if (cache.has(key)) {
        setData(cache.get(key))
        setError(null)
        setErrorStatus(null)
        return
      }
      setLoading(true)
      setError(null)
      setErrorStatus(null)
      try {
        let res
        if (market !== 'cn') {
          res = await getIntlStockHistory(market, symbol, {
            period,
            start_date: startDate,
            end_date: endDate,
          })
        } else {
          res = await getStockHistory(symbol, {
            period,
            start_date: startDate,
            end_date: endDate,
            adjust,
          })
        }
        cache.set(key, res.data)
        setData(res.data)
      } catch (e) {
        const detail = e.response?.data?.detail
        setError((market === 'hk' || market === 'jp') && e.response?.status === 404 && e.response.data?.code === 'no_prices'
          ? NO_PRICES : detail || e.message || 'Failed to fetch data')
        setErrorStatus(e.response?.status ?? null)
      } finally {
        setLoading(false)
      }
    }

    const fetchQuote = async () => {
      try {
        if (market !== 'cn') {
          const res = await getIntlRealtime(market, symbol)
          const d = res.data
          setQuote({
            price: d.price,
            pct_change: d.change_pct,
            change: d.change,
            volume: d.volume,
            name: d.name,
            // HK / Japan send every name variant and the currency
            name_en: d.name_en, name_zh: d.name_zh, name_local: d.name_local, currency: d.currency, lot_size: d.lot_size,
            // no live quote yet: the price is the last daily candle's (a new listing)
            from_daily: Boolean(d.from_daily), as_of: d.as_of,
          })
        } else {
          const res = await getRealtimeQuote(symbol)
          setQuote(res.data)
        }
      } catch (e) {
        // Market closed or a slow source: the next poll tries again. Hong Kong / Japan: a 404 means no quote and no
        // daily price for this code (a failed source answers 503), which will not change within the visit, so
        // polling stops.
        if ((market === 'hk' || market === 'jp') && e?.response?.status === 404) intervalRef.current?.()
      }
    }

    fetchHistory()
    fetchQuote()

    // Poll A-shares every 5s; US / HK / Japan every 60s
    const pollInterval = market !== 'cn' ? 60000 : 5000
    intervalRef.current = visibleInterval(fetchQuote, pollInterval)
    return () => intervalRef.current()
  }, [symbol, period, startDate, endDate, adjust, market, retryCount]) // eslint-disable-line react-hooks/exhaustive-deps

  return { data, loading, error, errorStatus, quote, refetch }
}
