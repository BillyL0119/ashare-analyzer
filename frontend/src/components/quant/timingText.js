// The three reference lines under a stock's rating (StockRating.jsx): its share of the model portfolio's risk, its
// moving-average state and its spread against the closest same-sector partner. The last two were each tested once
// on 2000-2020 (backend/research/timing_study.py) and did not pass the desk's rule for admitting a signal, so they
// are information only and never change a level.

const abs1 = (x) => Math.abs(x).toFixed(1)

export const TIMING = {
  zh: {
    title: '三项参考（不改变评级）',
    risk: (r) => `组合风险：它占模型组合 2% 的资金，但在最差的 5% 年份里承担 ${r.tail_share.toFixed(1)}% 的亏损（跟大盘的幅度 β ${r.beta.toFixed(2)}，年波动 ${r.vol}%）。${r.tail_share >= 3 ? '比平均一只更伤组合。' : r.tail_share <= 1.2 ? '比平均一只更稳。' : ''}`,
    ma: (g) => (g >= 0 ? `均线交叉：50 日均线在 200 日均线上方 ${abs1(g)}%，是“金叉”状态。` : `均线交叉：50 日均线在 200 日均线下方 ${abs1(g)}%，是“死叉”状态。`),
    maNone: '均线交叉：上市时间不够长，算不出 200 日均线。',
    pair: (p) => `配对交易：过去一年走势最像它的同行是 ${p.ticker}（相关 ${p.corr.toFixed(2)}）。它现在比这个同行${p.z >= 0 ? '贵' : '便宜'} ${Math.abs(p.z).toFixed(1)} 个标准差${Math.abs(p.z) >= 2 ? '，是少见的偏离。做配对的人会赌它收敛，但只买不卖空的人没法直接用。' : '，在平常范围里。'}`,
    pairNone: '配对交易：过去一年没有走势足够像的同行（相关都低于 0.6），做不了配对。',
    note: (t) => `均线和配对在 2000–2020 年的数据上各只检验了一次，标准事先写好：预测力的 t 值要到 2。结果是 ${t.ma} 和 ${t.pair}；拿来过滤买入，模型每年变化 ${t.maFilter} 和 ${t.pairFilter}。都没通过，所以只显示、不参与排名。`,
    backtest: '看它的均线策略回测', pairsLab: (a, b) => `在配对实验室里检验 ${a} ↔ ${b}`,
  },
  en: {
    title: 'Three reference lines (they do not change the level)',
    risk: (r) => `Portfolio risk: it is 2% of the model portfolio’s money and carries ${r.tail_share.toFixed(1)}% of the loss in the worst 5% of years (moves with the market β ${r.beta.toFixed(2)}, yearly volatility ${r.vol}%).${r.tail_share >= 3 ? ' Harder on the portfolio than the average holding.' : r.tail_share <= 1.2 ? ' Steadier than the average holding.' : ''}`,
    ma: (g) => (g >= 0 ? `Moving-average crossover: the 50-day average is ${abs1(g)}% above the 200-day average, the “golden cross” state.` : `Moving-average crossover: the 50-day average is ${abs1(g)}% below the 200-day average, the “death cross” state.`),
    maNone: 'Moving-average crossover: not listed long enough for a 200-day average.',
    pair: (p) => `Pairs trading: the peer that moved most like it over the last year is ${p.ticker} (correlation ${p.corr.toFixed(2)}). It is ${Math.abs(p.z).toFixed(1)} standard deviations ${p.z >= 0 ? 'rich' : 'cheap'} against that peer${Math.abs(p.z) >= 2 ? ', an unusual gap. A pairs trader would bet on it closing; a long-only holder cannot use it directly.' : ', within the usual range.'}`,
    pairNone: 'Pairs trading: no peer moved closely enough with it over the last year (all correlations under 0.6).',
    note: (t) => `The crossover and the pair spread were each tested once on 2000–2020, with the bar written down first: a predictive t-stat of 2. They scored ${t.ma} and ${t.pair}; used as a filter on new buys they changed the model by ${t.maFilter} and ${t.pairFilter} a year. Neither passed, so they are shown and never ranked on.`,
    backtest: 'Open its moving-average back-test', pairsLab: (a, b) => `Test ${a} ↔ ${b} in the pairs lab`,
  },
}

const signed = (x) => (x == null ? '—' : `${x > 0 ? '+' : x < 0 ? '−' : ''}${Math.abs(x).toFixed(1)}%`)

/** The four numbers of the one-off test, from signals.json → timing */
export function timingVerdict(timing) {
  if (!timing?.factors) return null
  return {
    ma: timing.factors.ma_trend?.ic_t?.toFixed(1) ?? '—', pair: timing.factors.pair_cheap?.ic_t?.toFixed(1) ?? '—',
    maFilter: signed(timing.filters?.['model E + MA filter']?.vs_model_annual),
    pairFilter: signed(timing.filters?.['model E + pair filter']?.vs_model_annual),
  }
}
