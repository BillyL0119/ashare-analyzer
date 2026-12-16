// What the stock chart (StockCard) and its date boxes (ComparePanel) say when the chosen dates hold no candles,
// when the stock stopped trading before them, when From is after To, and when there is no price data at all.
// Five languages. The A-share history answers these cases with notice "no_trading_days" / "last_trade"
// (backend/routers/stocks.py) instead of the whole history since 1990.

const zh = {
  noTrades: (from, to) => (from === to ? `${from} 没有交易数据。` : `${from} 至 ${to} 没有交易数据。`),
  span: (first, last) => `这只股票的价格数据从 ${first} 到 ${last}。`,
  lastTrade: (from, to, last) => `${from} 至 ${to} 没有交易数据：最后一个交易日是 ${last}，下图是此前的走势。`,
  order: '起始日期不能晚于结束日期。',
  notFound: (code) => `没有 ${code} 的行情数据：代码可能有误，或这只股票已退市、转板。`,
}

const en = {
  noTrades: (from, to) => (from === to ? `No trades on ${from}.` : `No trades between ${from} and ${to}.`),
  span: (first, last) => `Price data for this stock runs from ${first} to ${last}.`,
  lastTrade: (from, to, last) => `No trades between ${from} and ${to}: the last trading day was ${last}. The chart shows the trading before it.`,
  order: 'The start date cannot be later than the end date.',
  notFound: (code) => `No price data for ${code}. The code may be wrong, or the stock may have been delisted or moved to another exchange.`,
}

const ja = {
  noTrades: (from, to) => (from === to ? `${from} の取引データはありません。` : `${from}〜${to} の取引データはありません。`),
  span: (first, last) => `この銘柄の価格データは ${first} から ${last} までです。`,
  lastTrade: (from, to, last) => `${from}〜${to} の取引データはありません。最終取引日は ${last} で、チャートはそれまでの値動きです。`,
  order: '開始日は終了日より後にできません。',
  notFound: (code) => `${code} の価格データはありません。コードの誤り、または上場廃止や市場変更の可能性があります。`,
}

const ko = {
  noTrades: (from, to) => (from === to ? `${from}에는 거래 데이터가 없습니다.` : `${from}~${to} 기간에는 거래 데이터가 없습니다.`),
  span: (first, last) => `이 종목의 가격 데이터는 ${first}부터 ${last}까지입니다.`,
  lastTrade: (from, to, last) => `${from}~${to} 기간에는 거래 데이터가 없습니다. 마지막 거래일은 ${last}이며, 차트는 그 이전의 움직임입니다.`,
  order: '시작일은 종료일보다 늦을 수 없습니다.',
  notFound: (code) => `${code}의 가격 데이터가 없습니다. 코드가 잘못되었거나 상장폐지 또는 시장 이전되었을 수 있습니다.`,
}

const fr = {
  noTrades: (from, to) => (from === to ? `Aucune cotation le ${from}.` : `Aucune cotation du ${from} au ${to}.`),
  span: (first, last) => `Les cours de cette action vont du ${first} au ${last}.`,
  lastTrade: (from, to, last) => `Aucune cotation du ${from} au ${to} : la dernière séance date du ${last}. Le graphique montre la période qui la précède.`,
  order: 'La date de début ne peut pas être postérieure à la date de fin.',
  notFound: (code) => `Aucun cours pour ${code}. Le code est peut-être erroné, ou l'action a été radiée ou transférée vers une autre Bourse.`,
}

const ALL = { zh, en, ja, ko, fr }
export default function chartRangeText(lang) { return ALL[lang] || en }
