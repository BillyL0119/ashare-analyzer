// How old a market's quotes are, measured 2026-11-26 against the sources' own timestamps (Tencent, Yahoo):
// US (Nasdaq), A-shares and Hong Kong are real time (within a few seconds); Japan is about 20 minutes late at the
// source (the free Japanese feeds are exchange-delayed, Yahoo's too). Shown so nobody trades on a stale price.
const JP = {
  zh: '日股行情约延迟 20 分钟（免费数据源的交易所规定）',
  en: 'Japanese quotes are delayed about 20 minutes (exchange rule for free data)',
  ja: '日本株の株価は約20分遅れです（無料データの取引所ルール）',
  ko: '일본 주가는 약 20분 지연됩니다 (무료 데이터의 거래소 규정)',
  fr: 'Les cours japonais sont différés d’environ 20 minutes (règle de la bourse pour les données gratuites)',
}

/** The delay notice for a market, or null when its quotes are real time. */
export function delayNote(market, lang) {
  return market === 'jp' ? (JP[lang] || JP.en) : null
}

// Hong Kong / Japan: a stock the data sources do not carry yet (a very new listing) has no price at all.
const NO_PRICES = {
  zh: '数据源里还没有这只股票的价格。刚上市的股票会出现这种情况。',
  en: 'Our data source has no prices for this stock yet. This happens with very new listings.',
  ja: 'データソースにこの銘柄の株価がまだありません。上場したばかりの銘柄ではこうなることがあります。',
  ko: '데이터 소스에 아직 이 종목의 가격이 없습니다. 막 상장한 종목에서 이런 경우가 있습니다.',
  fr: 'Notre source de données n’a pas encore de cours pour ce titre. Cela arrive avec les toutes nouvelles cotations.',
}

/** Said instead of "try again" when the server has no prices at all for a Hong Kong / Japanese code. */
export function noPricesNote(lang) {
  return NO_PRICES[lang] || NO_PRICES.en
}

// Daily candles but no live quote (usually a new listing the quote feed does not carry yet): the server sends the last
// daily price (from_daily, as_of)
const FROM_DAILY = {
  zh: (d) => `暂无实时报价：价格取自日线数据（${d}）`,
  en: (d) => `No live quote: price from the daily data (${d})`,
  ja: (d) => `リアルタイム株価なし：日足データの価格（${d}）`,
  ko: (d) => `실시간 시세 없음: 일봉 데이터의 가격(${d})`,
  fr: (d) => `Pas de cotation en direct : cours tiré des données journalières (${d})`,
}
const LOCALE = { zh: 'zh-CN', en: 'en-US', ja: 'ja-JP', ko: 'ko-KR', fr: 'fr-FR' }

/** The note shown beside a price that is the last daily candle's, with that candle's day in the reader's language. */
export function fromDailyNote(asOf, lang) {
  const at = /^\d{4}-\d{2}-\d{2}$/.test(asOf || '') ? new Date(`${asOf}T00:00:00Z`) : null
  const day = at ? at.toLocaleDateString(LOCALE[lang] || 'en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }) : (asOf || '')
  return (FROM_DAILY[lang] || FROM_DAILY.en)(day)
}
