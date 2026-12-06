import axios from 'axios'

const api = axios.create({ baseURL: '/api' })

export const searchStocks = (q) => api.get('/stocks/search', { params: { q } })

export const getStockHistory = (symbol, params) =>
  api.get(`/stocks/${symbol}/history`, { params })

export const getRealtimeQuote = (symbol) =>
  api.get(`/stocks/${symbol}/realtime`)

export const getPairAnalysis = (symbol1, symbol2, params) =>
  api.get('/stocks/pair-analysis', { params: { symbol1, symbol2, ...params } })

export const getStockRisk = (symbol, params) =>
  api.get(`/stocks/${symbol}/risk`, { params })

export const getStockRegime = (symbol, params) =>
  api.get(`/stocks/${symbol}/regime`, { params })

export const getStockFactor = (symbol, params) =>
  api.get(`/stocks/${symbol}/factor`, { params })

export const getFinancial = (symbol) =>
  api.get(`/financial/${symbol}`)

// Hong Kong / Japan: same shapes as the US endpoints
export const getIntlStockHistory = (market, symbol, params) =>
  api.get(`/${market}/stock/${symbol}`, { params })

export const getIntlRealtime = (market, symbol) =>
  api.get(`/${market}/stock/${symbol}/realtime`)

export const searchIntlStocks = (market, query) =>
  api.get(`/${market}/search`, { params: { q: query } })

export const getIntlHot = (market) =>
  api.get(`/${market}/hot`)

export const getUSStockHistory = (symbol, params) =>
  api.get(`/us/stock/${symbol}`, { params })

export const getUSRealtime = (symbol) =>
  api.get(`/us/stock/${symbol}/realtime`)

export const searchUSStocks = (query) =>
  api.get('/us/search', { params: { q: query } })

export const getUSSimilarStocks = (symbol) =>
  api.get(`/us/similar/${symbol}`)

export const getSimilarStocks = (symbol) =>
  api.get(`/similar/${symbol}`)

export const getSimilarCross = (symbol) =>
  api.get(`/similar/${symbol}/cross`)

export const getNews = (symbol, market = 'cn', lang) =>
  api.get(`/news/${symbol}`, { params: { market, ...(lang ? { lang } : {}) } })

export const getGlobalNews = (params = {}) =>
  api.get('/news/global', { params })

export const getDailyMarketNews = (params = {}) =>
  api.get('/news/daily', { params })

export const getBankViews = (params = {}) =>
  api.get('/news/bank-views', { params })

export const getRadarScore = (symbol) =>
  api.get(`/radar/${symbol}`)

export const getKnowledgeToday = () =>
  api.get('/knowledge/today')

export const getStockScore = (symbol) =>
  api.get(`/stock/score/${symbol}`)

export const getBacktest = (symbol, strategy, period, fast, slow, market, short) =>
  api.get(`/stock/backtest/${encodeURIComponent(symbol)}`, { params: { strategy, period, market, ...(strategy === 'ma' ? { fast, slow, ...(short ? { short: 1 } : {}) } : {}) } })

export const getMaGrid = (symbol, period, market) =>
  api.get(`/stock/backtest/${encodeURIComponent(symbol)}/ma-grid`, { params: { period, market } })

// The report card of classic rules on every S&P 500 stock, with this stock's own lines (backend/routers/evidence.py)
export const getClassicEvidence = (symbol) =>
  api.get('/evidence/classic', { params: { symbol } })

// Build-your-own rules (backend/routers/rule_lab.py). A rule is a list of conditions from a fixed list.
export const postRuleBacktest = (symbol, rule, period, market) =>
  api.post(`/rules/backtest/${encodeURIComponent(symbol)}`, { rule, period, market })

export const postRuleOnStocks = (rule, symbol) =>
  api.post('/rules/many', { rule, symbol })

export const postRuleFromText = (text) =>
  api.post('/rules/from-text', { text })

export const getPairsEvidence = () =>
  api.get('/evidence/pairs')

export const getPairsLab = (market, a, b) =>
  api.get('/pairs/lab', { params: { market, a, b } })

export const getPairsIdeas = (market) =>
  api.get('/pairs/ideas', { params: { market } })

export const getHotStocks = (market = 'cn') =>
  api.get('/stocks/hot', { params: { market } })

export const analyzeKlineSegment = (params) =>
  api.post('/analysis/kline-segment', params)
