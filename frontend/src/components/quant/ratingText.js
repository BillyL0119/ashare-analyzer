// Single-stock rating on the quant desk (StockRating.jsx, desktop and phone). The level is the desk's own rule:
//   A  ranks 1-50              the rule buys it at a quarterly review
//   B  rest of the top 30%     the rule keeps it if already held, does not buy it new
//   C  30% .. 70%              the rule does not pick it
//   D  bottom 30%              the rule avoids it
// The evidence beside it comes from research/rating_study.py (signals.json → rating). It reports what the rule
// says; it is not advice and promises nothing.

export const WEAK = {
  zh: { earnings_yield: '相对利润贵', sales_yield: '相对销售额贵', fcf_yield: '相对现金流贵', ebitda_ev: '相对经营利润贵',
    gross_profit: '资产赚钱效率低', roe: '给股东赚钱少', share_issuance: '在增发股票、稀释股东' },
  en: { earnings_yield: 'expensive for its profits', sales_yield: 'expensive for its sales', fcf_yield: 'expensive for its cash flow',
    ebitda_ev: 'expensive for its operating profit', gross_profit: 'earns little on its assets', roe: 'low return for shareholders',
    share_issuance: 'issuing new shares' },
}

const norm = (s) => String(s || '').toUpperCase().replace(/[\s.\-/]/g, '')

// Exact ticker first, then names (Chinese or English) that start with / contain the query
// unrated: large caps the model cannot score yet (signals.unrated), searchable so the card can say why
export function findStocks(ranking, query, unrated = []) {
  const q = query.trim()
  if (!q) return []
  const pool = [...ranking, ...unrated.map((u) => ({ ...u, unrated: true }))]
  const nq = norm(q)
  const exact = pool.find((r) => norm(r.ticker) === nq)
  if (exact) return [exact]
  const lq = q.toLowerCase()
  const starts = [], contains = []
  for (const r of pool) {
    const names = [r.name_zh || '', (r.name || '').toLowerCase()]
    if (names.some((n) => n && n.startsWith(lq))) starts.push(r)
    else if (names.some((n) => n && lq.length >= 2 && n.includes(lq))) contains.push(r)
  }
  return [...starts, ...contains].slice(0, 6)
}

export function levelOf(row, size) {
  if (row.top) return 'A'
  if (row.keep) return 'B'
  return row.rank > size * 0.7 ? 'D' : 'C'
}

export const RT = {
  zh: {
    title: '单只股票评级',
    sub: '输入美股代码或公司名。评级来自量化台的选股规则（每 3 个月检查一次），只覆盖美国市值最大的约 1000 家公司。',
    placeholder: '例如 AAPL、苹果、Microsoft', go: '评级', pick: '你要找的是哪一只？',
    level: {
      A: { label: 'A · 模型会买', line: (r, n) => `排名第 ${r} / ${n}，在前 50 名。照规则，季度检查时会把它买进 50 只等权组合（每只约占 2%）。在前 50 名里排第几不重要：第 1 名和第 50 名一样各占约 2%，规则没有说排名越靠前越会涨。` },
      B: { label: 'B · 拿着可以，不新买', line: (r, n, k) => `排名第 ${r} / ${n}，在前 30%（前 ${k} 名）里，但不在前 50。照规则：已经持有就继续拿，没有就不新买。` },
      C: { label: 'C · 模型不选', line: (r, n) => `排名第 ${r} / ${n}，在中间。照规则不会买；如果已经持有，下次季度检查会换掉。` },
      D: { label: 'D · 模型回避', line: (r, n) => `排名第 ${r} / ${n}，在最后 30%。照规则不会买。` },
    },
    unratedLabel: '暂时不能评级',
    newListing: (date, n) => `${date} 才上市，还没有以上市公司身份公布过季度财报。模型的 ${n} 个指标全部来自正式财报，所以现在没法打分；等第一份财报出来后，每周更新时会自动出现评级。`,
    partial: (k, n) => `模型至少要一半的指标才能打分，这只目前只有 ${k} / ${n} 个指标有数据，所以暂时不评。`,
    mcap: (b) => `市值约 ${b >= 1000 ? `${(b / 1000).toFixed(2)} 万亿` : `${Math.round(b * 10)} 亿`}美元`,
    none: (q) => `没找到“${q}”。评级只覆盖美国市值最大的约 1000 家上市公司；还没上市的公司没有股票可买，也就没有评级。ETF、小公司、外国公司在美国挂牌的股票（ADR，比如阿里巴巴、台积电），或者代码打错，都会找不到。`,
    score: (s) => `综合分 ${s} / 100`,
    horizonTitle: '这是长线评级，不能用来做短线',
    long: (h) => `照这套规则，历史上一只股票被选中后，中位数拿了 ${h.median_months} 个月；${h.share_12_months_or_more}% 拿了一年以上，只有 ${h.share_3_months_or_less}% 不到 3 个月就换掉。规则每 3 个月才检查一次。`,
    short: (dev, hold) => `几天到一个月：不适用。历史上前 50 名的股票一个月后跑赢指数的比例只有 ${dev}%（2005–2020）和 ${hold}%（2020 年后），跟抛硬币差不多。量化台没有短线信号，测过的短线指标（短期反转、动量、财报后的反应）都没用。`,
    evTitle: (L) => `${L} 档股票过去的表现（对比市值加权的大盘，类似标普 500）`,
    evWho: (L) => `这张表不是这只股票自己的成绩：它是 2005 年以来每个月被评为 ${L} 档的全部股票，一只一只算出来再平均。`,
    evCols: ['持有多久', '跑赢大盘的比例', '平均比大盘多赚（少赚）'],
    evSub: ['2005–2020', '2020 年后'],
    hz: { 1: '1 个月（短线）', 3: '3 个月', 6: '6 个月', 12: '12 个月（长线）' },
    ladderTitle: '四档对比：持有 12 个月，平均比大盘多赚（少赚）', ladderCols: ['档', '2005–2020', '2020 年后'],
    you: '这只',
    evNote: '跑赢比例大多不到 50%，因为大盘被少数超大公司拉高，大多数单只股票本来就跑不赢指数。更该看四档之间的差别：2020 年后，从 A 到 D 一档比一档差，D 档明显落后；2005–2020 年四档几乎没有差别。所以这个评级更适合用来避开 D 档，不能证明 A 档的股票一定会跑赢。',
    basket: (v) => `整篮 50 只照规则一直拿着（每 3 个月检查一次），结果和单只不一样：2005–2020 年每年 ${v.devModel}%，大盘 ${v.devIndex}%，几乎一样；2020 年 11 月以后每年 ${v.hoModel}%，大盘 ${v.hoIndex}%，但 ${v.years} 年里有 ${v.behind} 年跑输大盘。一只一只看是抛硬币，规则的优势（如果有）只在整篮、拿很多年时才看得出来；2020 年以后这段还太短，不能排除是运气。`,
    good: '分数高在', weak: '分数低在', risk: '要注意',
    market: '大盘那一层',
    open: '看行情',
    foot: '这是模型规则算出来的结果，不是投资建议，也不保证赚钱。单只股票的结果接近一半对一半；规则的优势（如果有）只在一篮子 50 只、拿一年以上时才看得出来。',
  },
  en: {
    title: 'Rate one stock',
    sub: 'Type a US ticker or company name. The rating comes from the desk’s stock rule (checked every 3 months) and covers only the ~1000 largest US companies.',
    placeholder: 'e.g. AAPL, Apple, Microsoft', go: 'Rate', pick: 'Which one did you mean?',
    level: {
      A: { label: 'A · the rule buys it', line: (r, n) => `Rank ${r} of ${n}, in the top 50. At a quarterly review the rule buys it into the equal-weight 50-stock basket (about 2% each). The place inside the top 50 does not matter: rank 1 and rank 50 each get about 2%, and the rule makes no claim that a higher rank will do better.` },
      B: { label: 'B · keep, do not add', line: (r, n, k) => `Rank ${r} of ${n}: in the top 30% (top ${k}) but not the top 50. The rule keeps it if already held and does not buy it new.` },
      C: { label: 'C · not picked', line: (r, n) => `Rank ${r} of ${n}, in the middle. The rule does not buy it, and replaces it at the next quarterly review if held.` },
      D: { label: 'D · the rule avoids it', line: (r, n) => `Rank ${r} of ${n}, in the bottom 30%. The rule does not buy it.` },
    },
    unratedLabel: 'Not rated yet',
    newListing: (date, n) => `Listed only on ${date} and has not published a quarterly report as a public company yet. All ${n} of the model’s measures come from those filings, so it cannot be scored now; a rating appears in the weekly update after its first report.`,
    partial: (k, n) => `The model needs at least half of its measures to score a stock; only ${k} of ${n} are available for this one, so it is not rated yet.`,
    mcap: (b) => `Market value about $${b >= 1000 ? `${(b / 1000).toFixed(2)} trillion` : `${Math.round(b)} billion`}`,
    none: (q) => `No match for “${q}”. Ratings cover only the ~1000 largest listed US companies; companies that are not public yet have no shares to buy, so no rating. ETFs, small companies, foreign companies’ US listings (ADRs such as BABA or TSM), or a typo will not be found.`,
    score: (s) => `Combined score ${s} / 100`,
    horizonTitle: 'A long-term rating, not for short-term trading',
    long: (h) => `Under this rule a picked stock was held for a median of ${h.median_months} months; ${h.share_12_months_or_more}% stayed a year or more and only ${h.share_3_months_or_less}% were replaced within 3 months. The rule looks again only every 3 months.`,
    short: (dev, hold) => `Days to a month: does not apply. Top-50 stocks beat the index over the next month only ${dev}% of the time (2005–2020) and ${hold}% (since 2020), about a coin flip. The desk has no short-term signal; the short-term measures tested (reversal, momentum, reaction after earnings) did not work.`,
    evTitle: (L) => `How level ${L} stocks did (against the cap-weighted market, like the S&P 500)`,
    evWho: (L) => `This is not this stock’s own record: it covers every stock rated ${L} at each month-end since 2005, each counted on its own, then averaged.`,
    evCols: ['Held for', 'Share that beat the market', 'Average gain (loss) vs the market'],
    evSub: ['2005–2020', 'since 2020'],
    hz: { 1: '1 month (short term)', 3: '3 months', 6: '6 months', 12: '12 months (long term)' },
    ladderTitle: 'All four levels: held 12 months, average gain (loss) vs the market', ladderCols: ['Level', '2005–2020', 'since 2020'],
    you: 'this stock',
    evNote: 'Most shares are under 50% because a few giant companies pulled the index up; most single stocks trail it. Compare the four levels instead: since 2020 each level did worse than the one above, and D clearly lagged; in 2005–2020 the levels barely differed. So the rating is more useful for steering clear of level D than as proof that an A stock will beat the market.',
    basket: (v) => `The whole basket of 50, held by the rule (checked every 3 months), tells a different story from single stocks: in 2005–2020 it made ${v.devModel}% a year and the market ${v.devIndex}%, about the same; since November 2020 it made ${v.hoModel}% a year and the market ${v.hoIndex}%, but it trailed the market in ${v.behind} of ${v.years} years. One stock at a time is a coin flip; the rule’s edge, if any, shows only in the whole basket over many years, and the years since 2020 are still too few to rule out luck.`,
    good: 'Scores well on', weak: 'Scores poorly on', risk: 'Watch out',
    market: 'The market layer',
    open: 'Quote',
    foot: 'This is what the model’s rule computes. It is not investment advice and promises no gain. For one stock the outcome is close to a coin flip; the rule’s edge, if any, shows only across a basket of 50 held for a year or more.',
  },
}
