// Too few prices for a test or an analysis. The server answers 400 with its usual "detail" text plus
// { code, days, need, period? } (routers/backtest.py short_history, the factor route in routers/stocks.py):
//   short_history  that is all the stock has (usually a new listing): trying again or other dates will not help;
//   short_window   the stock has older prices, the chosen dates hold too few of them (factor view): an earlier start helps.
// This words it in the reader's language.

const UNITS = {
  daily: { zh: '个交易日', en: ['trading day', 'trading days'], ja: '営業日', ko: '거래일', fr: ['jour de cotation', 'jours de cotation'] },
  weekly: { zh: '周', en: ['week', 'weeks'], ja: '週', ko: '주', fr: ['semaine de cotation', 'semaines de cotation'] },
  monthly: { zh: '个月', en: ['month', 'months'], ja: 'か月', ko: '개월', fr: ['mois de cotation', 'mois de cotation'] },
}

const plural = (forms, n) => (Array.isArray(forms) ? forms[n === 1 ? 0 : 1] : forms)

// have: what there is (listing / window / none); need: what the test or the analysis needs; earlier: the way out
const TEXT = {
  zh: {
    listing: (n, u) => `这只股票目前只有 ${n} ${u(n)}的价格数据，`,
    window: (n, u) => `所选日期内只有 ${n} ${u(n)}的价格数据，`,
    none: () => '这只股票还没有价格数据，',
    test: (n, u) => `这项测试至少需要 ${n} ${u(n)}。`,
    analysis: (n, u) => `这项分析至少需要 ${n} ${u(n)}。`,
    earlier: '请选择更早的开始日期。',
  },
  en: {
    listing: (n, u) => `This stock has only ${n} ${u(n)} of prices so far; `,
    window: (n, u) => `The chosen dates hold only ${n} ${u(n)} of prices; `,
    none: () => 'This stock has no prices yet; ',
    test: (n, u) => `this test needs at least ${n} ${u(n)}.`,
    analysis: (n, u) => `this analysis needs at least ${n} ${u(n)}.`,
    earlier: ' Choose an earlier start date.',
  },
  ja: {
    listing: (n, u) => `この銘柄の株価データはまだ${n}${u(n)}分しかありません。`,
    window: (n, u) => `選んだ期間の株価データは${n}${u(n)}分しかありません。`,
    none: () => 'この銘柄の株価データはまだありません。',
    test: (n, u) => `このテストには少なくとも${n}${u(n)}分が必要です。`,
    analysis: (n, u) => `この分析には少なくとも${n}${u(n)}分が必要です。`,
    earlier: '開始日をもっと前にしてください。',
  },
  ko: {
    listing: (n, u) => `이 종목의 가격 데이터는 아직 ${n}${u(n)}치뿐입니다. `,
    window: (n, u) => `선택한 기간의 가격 데이터는 ${n}${u(n)}치뿐입니다. `,
    none: () => '이 종목은 아직 가격 데이터가 없습니다. ',
    test: (n, u) => `이 테스트에는 최소 ${n}${u(n)}치 데이터가 필요합니다.`,
    analysis: (n, u) => `이 분석에는 최소 ${n}${u(n)}치 데이터가 필요합니다.`,
    earlier: ' 시작일을 더 앞으로 옮겨 주세요.',
  },
  fr: {
    listing: (n, u) => `Ce titre ne compte encore que ${n} ${u(n)} ; `,
    window: (n, u) => `Les dates choisies ne couvrent que ${n} ${u(n)} ; `,
    none: () => 'Ce titre n’a pas encore de cours ; ',
    test: (n) => `ce test en demande au moins ${n}.`,
    analysis: (n) => `cette analyse en demande au moins ${n}.`,
    earlier: ' Choisissez une date de début plus ancienne.',
  },
}

/** True when a server answer (the response body) is the too-few-prices answer. */
export function isShortHistory(body) {
  return Boolean(body && typeof body === 'object' && (body.code === 'short_history' || body.code === 'short_window')
    && Number.isFinite(body.need))
}

/**
 * The too-few-prices answer as one or two sentences in `lang` (zh, en, ja, ko, fr; anything else gets English).
 * `kind` is 'test' (back-tests) or 'analysis' (factor analysis).
 */
export function shortHistoryText(body, lang, kind = 'test') {
  const L = TEXT[lang] || TEXT.en
  const l = TEXT[lang] ? lang : 'en'
  const unit = UNITS[body.period] || UNITS.daily
  const u = (n) => plural(unit[l], n)
  const days = Math.max(0, Math.floor(Number(body.days) || 0))
  const need = Math.floor(Number(body.need))
  const chosen = body.code === 'short_window'
  const have = chosen ? L.window(days, u) : days > 0 ? L.listing(days, u) : L.none()
  return have + (kind === 'analysis' ? L.analysis : L.test)(need, u) + (chosen ? L.earlier : '')
}
