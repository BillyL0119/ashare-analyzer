// What the many-stock sample is made of, in one sentence, for the blocks under a back-test (ClassicReport.jsx,
// RuleEvidence.jsx). `universe.sample` comes from the server (strategy_evidence.made_of): the list is the S&P 500
// plus the site's own large foreign and other US listings, so it is not called "S&P 500 stocks".

export const sampleSays = {
  zh: (u, where = '') => (u?.sample
    ? `样本${where}：今天的标普 500 成分股 ${u.sample.members} 只，已经离开指数但还在上市的 ${u.sample.past} 只，另有在美上市的其他大公司 ${u.sample.others} 只（多数是外国公司）。`
    : `样本${where}：标普 500 现在和过去的成分股，加上在美上市的其他大公司。`),
  en: (u, where = '') => {
    if (!u?.sample) return `Sample${where}: the S&P 500’s members, today’s and past ones, plus other large companies listed in the US.`
    const { members, past, others } = u.sample
    return `Sample${where}: ${members} of today’s S&P 500 members, ${past} that left the index but ${past === 1 ? 'is' : 'are'} still listed, and ${others === 1 ? '1 other large company' : `${others} other large companies`} listed in the US${others > 1 ? ', most of them foreign' : ''}.`
  },
}

export const survivorsSay = {
  zh: '破产或被收购的公司没有免费价格，所以样本偏向活下来的公司。',
  en: 'Companies that went bankrupt or were bought out have no free prices, so the sample leans towards survivors.',
}
