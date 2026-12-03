// Words for the 执行清单 card (RebalancePlan.jsx). They describe what the desk's rule would do; they never say it will
// make money. Kept outside the .jsx so react-refresh can hot-reload the component.

const partZh = (p) => `第 ${p + 1} 份`
const partEn = (p) => `part ${p + 1}`

export const PLAN = {
  zh: {
    title: '执行清单：照研究台规则，你的账户该怎么调',
    sub: '把研究台的规则（前 50 名平均买、每季度复查一次、5 份趋势开关）换算成你账户里具体的股数。只是照规则算出来的结果，不是投资建议；做不做、做多少由你决定。',
    amount: '交给这套规则的钱（美元）', amountPh: '例如 10000',
    amountHint: (m) => `不填就用投资记录里的数字：标为"按研究台规则"的持仓 + 现金 = ${m}`,
    amountHintEmpty: '投资记录还是空的，先填一个金额看看。',
    names: '分成几只', namesHint: '规则本身是 50 只；钱少时可以先选前 30 或前 20，但只数越少，单只出事影响越大，历史测试也只做过 50 只。',
    fractional: '券商能买零股吗', fracYes: '能（按小数股算）', fracNo: '不能（只买整股）',
    fracHint: '嘉信、富达、IBKR、Robinhood 等大多支持零股；只能买整股时，贵的股票可能一股都买不起。',
    broker: '券商', brokers: { wealthsimple_usd: 'Wealthsimple 美元账户', wealthsimple_cad: 'Wealthsimple 加元账户', other: '其他券商' },
    fxCad: (m) => `加元账户买卖美股，每一笔买入和卖出都要付 1.5% 的换汇费，这张清单大约是 ${m}。按这套规则过去的换手率估算（2026-12-01 用研究台数据测的）：选股部分每年少赚约 1.6–1.7 个百分点，趋势开关来回切换每年再少约 2 个百分点。这比规则在 2005–2020 年测出来的超额收益（每年 0.1–0.5 个百分点）大得多。`,
    usdAccount: '美元账户里买卖美股不收换汇费，但美元账户每月要 10 加元（一年 120 加元；本金 1 万美元时约等于每年 0.9%）。趋势开关转成现金时，把钱留在美元账户里（美元现金或美元短期国债 ETF），不要换回加元，否则每来回一次大约要付 3%。',
    wsFractional: 'Wealthsimple 的零股是按金额下单（最少 1 美元），下单时填"金额"那一列。不是每只股票都能买零股：在 App 里看股票页有没有 "Fractional shares" 标签；没有的，点这一行的"只能买整股"，清单会按整股重新算。',
    byAmount: '按金额下单', wholeOnly: '只能买整股', wholeUndo: '改回可买零股',
    noDesk: '研究台还没有发布数据，暂时算不了。', failed: '清单加载失败，请稍后重试。',
    needsAmount: '先在上面填一个金额，或者在投资记录里记一笔入金。',
    mode: { start: '首次建仓。', review: '到了季度复查。', between: '两次复查之间。' },
    modeWhy: (p) => (p.mode === 'start' ? '你还没有按规则买的持仓（买入时"这笔属于"选"按研究台规则"），所以清单是从零买入前几名。'
      : p.mode === 'review' ? `上次复查是 ${p.last_review}（${p.days_since_review} 天前）。规则：还在前 30% 的继续拿，掉出去的卖掉，空出来的位置用新的前几名补上，然后把每只调回一样多的钱。`
        : `上次复查是 ${p.last_review}，下次在 ${p.next_review} 以后。中间不换股票，只按趋势开关调整股票和现金的比例。`),
    trend: (i, n, s, c) => `趋势开关：${n} 份里有 ${i} 份在股票 → 股票部分 ${s}，其余 ${c} 放现金或短期国债。`,
    pending: (p) => `${partZh(p.part)}刚检查完：转为${p.to === 'stocks' ? '股票' : '现金'}，在 ${p.trade_on} 收盘前操作。${p.close_call ? '（这次离触发线很近，差不到 0.5%，算法用的是 SPY 近似，结果有一定偶然性）' : ''}`,
    nextChecks: (cs) => `接下来的检查日：${cs.map((c) => `${c.date}（${partZh(c.part)}）`).join('、')}`,
    preview: '看看如果今天就复查会怎样（只是预览）',
    forced: '这是提前预览：还没到 91 天，规则这时候不换股票。',
    backToNow: '回到现在该做的',
    warn: {
      small_per_name: (w) => `每只只分到 $${w.per_name}。钱这么少，可以考虑少分几只，或者直接买标普 500 指数基金。`,
      cannot_afford: (w) => `只买整股时，这些股票一股都买不起，这部分钱先留作现金：${w.tickers.join('、')}。换一个能买零股的券商就没有这个问题。`,
      no_price: (w) => `这些股票暂时拿不到价格，没有算进去：${w.tickers.join('、')}。`,
      fewer_names: (w) => `你选了只买前 ${w.n} 只。规则的历史测试是 50 只${Number.isFinite(w.gap) ? `；按风险模型对今天这份名单的估计，只买前 ${w.n} 只时，一年的结果和买满 50 只相比，大约三分之二的时候相差在 ${w.gap} 个点以内（可能多也可能少），其余时候差得更远` : ''}。只数越少，结果越看个别股票的运气。`,
    },
    sumTrades: (k) => `要做 ${k} 笔交易`, sumSell: (m) => `卖出 ${m}`, sumBuy: (m) => `买入 ${m}`, sumCash: (m) => `做完后现金 ${m}`,
    cols: ['操作', '股票', '排名', '原因', '现价', '现在持有', '买 / 卖（股）', '金额', ''],
    action: { buy_new: '买入', add: '加仓', trim: '减仓', sell_all: '全部卖出', hold: '不动', cannot_afford: '买不起', no_price: '没有价格' },
    reason: { top: '规则选中', kept: '还在前 30%', dropped: '掉出前 30%', unranked: '不在研究台的股票池里了',
      dropped_wait: '掉出前 30%，下次复查时卖', unranked_wait: '不在股票池里了，下次复查时卖' },
    record: '记一笔', copy: '复制清单', copied: '已复制', copyFallback: '复制下面的清单：',
    done: '我已按清单完成这次操作', doneConfirm: '把今天记为这次建仓或复查的日期？下次复查会在 91 天后。',
    doneOk: '已记下，下次复查在 91 天后。',
    recordReason: (r, mode) => `按研究台规则（${mode === 'start' ? '首次建仓' : mode === 'review' ? '季度复查' : '趋势开关调整'}）：${r.ticker} 排名 ${r.rank ?? '—'}，${({ top: '规则选中', kept: '还在前 30%', dropped: '掉出前 30%', unranked: '不在股票池里了', dropped_wait: '掉出前 30%', unranked_wait: '不在股票池里了' })[r.reason] || ''}。`,
    foot: (d) => `排名来自研究台 ${d} 的数据，价格来自腾讯和 Nasdaq，可能有延迟；实际成交价会不同。照规则操作不代表会赚钱：这套规则过去大约一半年份跑输标普 500。`,
  },
  en: {
    title: 'Action list: the desk rule applied to your account',
    sub: 'Turns the desk rule (top 50 in equal amounts, a review every quarter, five trend parts) into share counts for your account. It is what the rule works out to, not advice; whether and how much to do is your call.',
    amount: 'Money given to the rule (USD)', amountPh: 'e.g. 10000',
    amountHint: (m) => `Leave empty to use the journal: holdings marked "From the desk rule" + cash = ${m}`,
    amountHintEmpty: 'The journal is still empty: type an amount to see the list.',
    names: 'How many stocks', namesHint: 'The rule holds 50. With little money you can take the top 30 or 20, but fewer names means one bad stock matters more, and only 50 was tested.',
    fractional: 'Fractional shares at your broker?', fracYes: 'Yes (fractions)', fracNo: 'No (whole shares)',
    fracHint: 'Schwab, Fidelity, IBKR, Robinhood and most others sell fractions; with whole shares only, pricey stocks may not fit.',
    broker: 'Broker', brokers: { wealthsimple_usd: 'Wealthsimple USD account', wealthsimple_cad: 'Wealthsimple CAD account', other: 'Other broker' },
    fxCad: (m) => `In a CAD account every buy and every sell of a US stock pays a 1.5% conversion fee: about ${m} for this list. With this rule's past turnover (measured on the desk data, 2026-12-01) that costs the stock part about 1.6–1.7 points a year, and the trend switches about 2 more, far more than the rule's measured edge in 2005–2020 (0.1–0.5 points a year).`,
    usdAccount: 'US stock trades in the USD account pay no conversion fee, but the USD account costs CA$10 a month (CA$120 a year; about 0.9% a year on US$10,000). When a trend part moves to cash, keep the money in the USD account (US dollars or a US Treasury-bill ETF); converting back to CAD and again later costs about 3% per round trip.',
    wsFractional: 'Wealthsimple fractional orders are by dollar amount (from $1): type the "Amount" column. Not every stock offers fractions: check the stock page in the app for the "Fractional shares" label; if it is missing, click "Whole shares only" on that row and the list is worked out again in whole shares.',
    byAmount: 'order by amount', wholeOnly: 'Whole shares only', wholeUndo: 'Fractions OK again',
    noDesk: 'The desk has not published data yet.', failed: 'Could not load the list. Try again later.',
    needsAmount: 'Type an amount above, or record a deposit in the journal.',
    mode: { start: 'First purchase.', review: 'Quarterly review due.', between: 'Between reviews.' },
    modeWhy: (p) => (p.mode === 'start' ? 'No holdings bought under the rule yet (mark buys "From the desk rule"), so the list buys the top names from scratch.'
      : p.mode === 'review' ? `Last review ${p.last_review} (${p.days_since_review} days ago). The rule keeps names still in the top 30%, sells the rest, fills the gaps from the top and resets every name to the same amount.`
        : `Last review ${p.last_review}; the next is after ${p.next_review}. No swaps in between: only the trend parts change the stock/cash split.`),
    trend: (i, n, s, c) => `Trend parts: ${i} of ${n} in stocks → ${s} in stocks, the other ${c} in cash or Treasury bills.`,
    pending: (p) => `${partEn(p.part)} was just checked: moves to ${p.to === 'stocks' ? 'stocks' : 'cash'}, trade before the close on ${p.trade_on}.${p.close_call ? ' (Within 0.5% of the trigger; SPY stands in for the index, so this one is close to a coin toss.)' : ''}`,
    nextChecks: (cs) => `Next check days: ${cs.map((c) => `${c.date} (${partEn(c.part)})`).join(', ')}`,
    preview: 'Show what a review today would do (preview only)',
    forced: 'This is a preview: 91 days have not passed, so the rule makes no swaps yet.',
    backToNow: 'Back to what is due now',
    warn: {
      small_per_name: (w) => `Only $${w.per_name} per name. With this little money, fewer names or an S&P 500 index fund may make more sense.`,
      cannot_afford: (w) => `With whole shares only, one share of these costs more than their slice; that money stays in cash: ${w.tickers.join(', ')}. A broker with fractions avoids this.`,
      no_price: (w) => `No price right now, left out: ${w.tickers.join(', ')}.`,
      fewer_names: (w) => `You chose the top ${w.n} only. The rule was tested with 50${Number.isFinite(w.gap) ? `; by the risk model’s estimate for today’s list, a year with the top ${w.n} lands within about ${w.gap} points of a year with all 50 roughly two times in three (above or below), and further away the rest of the time` : ''}. Fewer names lean more on single-stock luck.`,
    },
    sumTrades: (k) => `${k} trades`, sumSell: (m) => `sell ${m}`, sumBuy: (m) => `buy ${m}`, sumCash: (m) => `cash afterwards ${m}`,
    cols: ['Action', 'Stock', 'Rank', 'Why', 'Price', 'Held now', 'Buy / sell (shares)', 'Amount', ''],
    action: { buy_new: 'Buy', add: 'Add', trim: 'Trim', sell_all: 'Sell all', hold: 'No change', cannot_afford: 'Too pricey', no_price: 'No price' },
    reason: { top: 'picked by the rule', kept: 'still top 30%', dropped: 'fell out of top 30%', unranked: 'no longer in the desk universe',
      dropped_wait: 'fell out of top 30%, sold at the next review', unranked_wait: 'left the universe, sold at the next review' },
    record: 'Record', copy: 'Copy list', copied: 'Copied', copyFallback: 'Copy the list below:',
    done: 'I have carried out this list', doneConfirm: 'Record today as the date of this purchase or review? The next review falls 91 days later.',
    doneOk: 'Recorded; the next review is 91 days from today.',
    recordReason: (r, mode) => `Desk rule (${mode === 'start' ? 'first purchase' : mode === 'review' ? 'quarterly review' : 'trend change'}): ${r.ticker} rank ${r.rank ?? '—'}, ${({ top: 'picked by the rule', kept: 'still top 30%', dropped: 'fell out of top 30%', unranked: 'left the universe', dropped_wait: 'fell out of top 30%', unranked_wait: 'left the universe' })[r.reason] || ''}.`,
    foot: (d) => `Ranking from the desk data of ${d}; prices from Tencent and Nasdaq, possibly delayed, and fills will differ. Following the rule does not mean making money: it trailed the S&P 500 in about half of past years.`,
  },
}

export function planText(plan, L, zh, byAmount = false) {
  const lines = [`${L.title} · ${plan.today}`, `${L.mode[plan.mode]} ${L.trend(plan.parts_in, plan.parts_n, `$${plan.stock_money}`, `$${(plan.budget - plan.stock_money).toFixed(2)}`)}`, '']
  for (const r of plan.rows.filter((x) => x.delta_shares)) {
    const n = Number(Math.abs(r.delta_shares).toFixed(3))
    const dollars = Math.abs(r.delta_value).toFixed(2)
    if (byAmount && r.delta_shares > 0 && !r.whole_only) {
      lines.push(zh ? `${L.action[r.action]} ${r.ticker} $${dollars}（按金额下单，约 ${n} 股，现价 $${r.price}）`
        : `${L.action[r.action]} ${r.ticker} $${dollars} (dollar order, about ${n} sh, last $${r.price})`)
      continue
    }
    lines.push(zh
      ? `${L.action[r.action]} ${r.ticker} ${n} 股（约 $${Math.abs(r.delta_value).toFixed(0)}，现价 $${r.price}）`
      : `${L.action[r.action]} ${r.ticker} ${n} sh (about $${Math.abs(r.delta_value).toFixed(0)}, last $${r.price})`)
  }
  lines.push('', `${L.sumSell(`$${plan.sells}`)} · ${L.sumBuy(`$${plan.buys}`)} · ${L.sumCash(`$${plan.cash_after}`)}`)
  if (plan.fx) lines.push(L.fxCad(`$${plan.fx.cost}`))
  return lines.join('\n')
}
