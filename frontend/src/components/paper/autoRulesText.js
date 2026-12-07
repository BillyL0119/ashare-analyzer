// Wording for automatic rules: the block under a built rule's back-test (backtest/RuleToPaper.jsx) and the list on
// the paper desk (paper/AutoRules.jsx). Chinese and English; the desk's other languages read the English.
// Every sentence is put together from the figures the server sends (services/paper_rules.py): nothing here judges
// a rule beyond what those figures say.

export const SHORT_RUN = 60          // fewer checked sessions than this (about a quarter), and the page says the record is too short to read
export const FEW_TRADES = 10         // after that, fewer fills than this, and it says how much of the result is still luck
export const MIN_BUDGET = 1000
export const MAX_ON = 3              // rules running at a time in one account (the server's PR.MAX_ON)
export const IDLE_DAYS = 60          // days nobody opened the account before its rules stop by themselves (PR.IDLE_DAYS)
export const DEFAULT_BUDGET = 10000

export const usd = (v, d = 2) => (v == null || Number.isNaN(Number(v)) ? '—'
  : `${v < 0 ? '−' : ''}$${Math.abs(Number(v)).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })}`)
export const pct = (v) => (v == null ? '—' : `${v > 0 ? '+' : v < 0 ? '−' : ''}${Math.abs(v).toFixed(2)}%`)
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "12 月 8 日" / "Dec 8": a session's date as the exchange counts it. The year is added when it is not `thisYear`. */
export function dayText(day, lang, thisYear = new Date().getFullYear()) {
  if (!day) return ''
  const [y, m, d] = day.split('-').map(Number)
  if (lang === 'zh') return `${y === thisYear ? '' : `${y} 年 `}${m} 月 ${d} 日`
  return `${MONTHS[m - 1]} ${d}${y === thisYear ? '' : `, ${y}`}`
}

/** "12 月 8 日 04:50" / "Dec 8, 04:50": a moment in the reader's own time zone (`timeZone` is for tests). */
export function whenText(iso, lang, timeZone) {
  const t = new Date(iso || NaN)
  if (Number.isNaN(t.getTime())) return ''
  const parts = new Intl.DateTimeFormat('en-US', { timeZone, month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(t)
  const get = (k) => parts.find((x) => x.type === k)?.value
  const m = Number(get('month')), d = Number(get('day')), hm = `${get('hour')}:${get('minute')}`
  return lang === 'zh' ? `${m} 月 ${d} 日 ${hm}` : `${MONTHS[m - 1]} ${d}, ${hm}`
}

/** How far the rule is ahead of (+) or behind (−) buying and holding, in percentage points; null before the first check. */
export const gap = (r) => (r.return_pct == null || r.hold_pct == null ? null : Math.round((r.return_pct - r.hold_pct) * 100) / 100)

const zh = {
  name: '自动规则',
  // the block on the back-test page
  startTitle: '让这条规则在模拟盘里自己跑',
  startSub: (sym) => `回测看的是过去。想知道一条规则往后怎样，只能让它在没见过的行情里跑一段时间。存下来之后，每个交易日收盘前十分钟系统按这条规则检查一次 ${sym}：前一个收盘出了买入信号就买，出了卖出信号就卖。只动模拟盘里的虚拟资金，随时可以停。`,
  budget: '给它的本金',
  free: (v) => `美股模拟账户现在能用的现金：${usd(v, 0)}`,
  start: '开始自动跑', saving: '正在保存…',
  yourTime: (t) => `${t}（你这里的时间）`,
  byClose: (day) => `${day}收盘前（美东时间）`,
  started: (when) => `已经存好。第一次检查在 ${when}，在那之前什么都不会发生。`,
  seeDesk: '到模拟盘看这条规则', seeRules: '到模拟盘看正在跑的规则',
  sameRunning: (sym) => `${sym} 已经有一条规则在自动跑。一只股票同时只能有一条：要换规则，先到模拟盘把原来那条停掉。`,
  notes: [
    '和回测的算法一样：信号读前一个交易日的收盘价，在下一个交易日收盘前成交；买入时用它的全部本金买整数股，卖出时全部卖出。成交价是收盘前那一刻的价格，和当天的收盘价会差一点。',
    '它只花自己的本金，只卖自己买的股票。账户里其余的现金和你手动买的股票不受影响。它买的股票请不要手动卖，否则账目对不上，规则会停下来。',
    `最多同时跑 ${MAX_ON} 条，每只股票一条，目前只支持美股。连续 ${IDLE_DAYS} 天没有打开模拟盘，规则会自动停下。模拟盘的现金没有利息。`,
  ],
  // the list on the paper desk
  intro: '你自己搭的规则，每个交易日收盘前十分钟自动检查一次，该买就买，该卖就卖。只动模拟盘里的虚拟资金。',
  empty: '还没有自动规则。先在“策略回测”里搭一条规则、看过它的回测，再让它在这里自己跑。',
  build: '去搭一条规则',
  on: '运行中', off: '已停止',
  stop: '停止', stopAsk: (n) => (n ? `停止后它不再下单，买的 ${n} 股会留在账户里。` : '停止后它不再下单。'), stopYes: '确定停止', stopNo: '继续运行',
  remove: '移除',
  cols: { budget: '本金', now: '现在', ret: '收益' },
  rule: '这条规则', hold: '一直拿着',
  holdNote: (day) => `“一直拿着”：${day}第一次检查时用同样的本金买入，之后不动。两边都含分红。`,
  ahead: (g) => (g === 0 ? '到现在，规则和“一直拿着”一样。' : `到现在，规则比“一直拿着”${g > 0 ? '多' : '少'} ${Math.abs(g).toFixed(2)} 个百分点。`),
  waitFirst: (when) => `第一次检查在 ${when}。在那之前什么都不会发生。`,
  holding: (n, paid) => `现在持有 ${n} 股，买入价 ${usd(paid)}。`,
  inCash: (cash) => `现在空仓，${usd(cash)} 是现金，在等下一个买入信号。`,
  neverBought: '还没有买入过，在等第一个买入信号。',
  checked: (n, when) => `已检查 ${n} 个交易日，下次检查在 ${when}。`,
  shortRun: (n) => `才跑了 ${n} 个交易日。这么短的一段，赢了输了都说明不了这条规则好不好。`,
  fewTrades: (n, m) => `跑了 ${n} 个交易日，${m ? `只成交了 ${m} 次` : '还没有成交过'}。买卖这么少，结果里运气的成分还很大。`,
  stoppedOn: (day) => `${day}停止，上面是停止时的数字。`,
  left: (n) => `它买的 ${n} 股还在你的账户里，要卖请自己下单。`,
  why: {
    stopped: '你停止了这条规则。',
    shares_missing: '它买的股票有一部分被手动卖出了，账目对不上，规则停下了。',
    no_prices: '连续 10 个交易日拿不到这只股票的价格，规则停下了。',
    idle: `连续 ${IDLE_DAYS} 天没有人打开这个模拟账户，规则自动停下了。`,
  },
  log: (n) => `记录（${n} 条）`,
  line: {
    buy: (e) => `买入 ${e.shares} 股，成交价 ${usd(e.price)}${e.late ? '。这是补买：按规则本该更早买入' : ''}${e.short ? `。账户现金不够，少买了 ${e.short} 股` : ''}`,
    sell: (e) => `卖出 ${e.shares} 股，成交价 ${usd(e.price)}，这一笔${e.pl < 0 ? '亏' : '赚'} ${usd(Math.abs(e.pl))}${e.late ? '。这是补卖：按规则本该更早卖出' : ''}`,
    no_cash: (e) => `该买入，但账户里能用的现金只有 ${usd(e.have)}，一股（${usd(e.price)}）都买不了。之后每个交易日会再试`,
    rejected: (e) => `${e.side === 'sell' ? '卖出' : '买入'}没有成交，下个交易日再试`,
    missed: (e) => `之前有 ${e.n} 个交易日没有检查（没拿到价格，或者服务器在维护），今天按规则补上`,
    dividend: (e) => `收到分红 ${usd(e.amount)}，记在这条规则的现金里`,
    split: (e) => `拆股，现在持有 ${e.shares} 股`,
    stopped: (e) => ({ stopped: '停止', shares_missing: '停止（它买的股票被手动卖出了一部分）', no_prices: '停止（连续 10 个交易日拿不到价格）', idle: `停止（连续 ${IDLE_DAYS} 天没有打开模拟盘）` }[e.why] || '停止'),
  },
  error: {
    us_only: '自动规则目前只支持美股。',
    bad_rule: '这条规则有问题，请回到上面检查条件。',
    no_price: '现在拿不到这只股票的价格，请稍后再试。',
    budget: `本金最少 ${usd(MIN_BUDGET, 0)}。`,
    no_cash: (d) => `美股模拟账户里现在能用的现金只有 ${usd(d.free, 0)}（已经留给其他规则的不算）。请把本金调低。`,
    one_share: (d) => `这只股票一股要 ${usd(d.price)}，这点本金一股都买不了。`,
    too_many: (d) => `最多同时运行 ${d.limit} 条规则。先到模拟盘停掉一条。`,
    same_stock: (d) => `${d.symbol} 已经有一条规则在运行，一只股票同时只能有一条。`,
    no_history: '这只股票的历史价格太短，规则里的指标还算不出来。',
    full: '自动规则的名额暂时满了，请过几天再试。',
    rate: '操作太频繁了，请等一分钟再试。',
    still_on: '运行中的规则要先停止，才能移除。',
    not_found: '找不到这条规则，可能已经被移除了。',
    sign_in: '登录已过期，请重新登录。',
    other: '没有成功，请稍后再试。',
  },
}

const days = (n) => (n === 1 ? 'one trading day' : `${n} trading days`)
const shares = (n) => (n === 1 ? 'one share' : `${n} shares`)

const en = {
  name: 'Automatic rules',
  startTitle: 'Let this rule trade your paper account',
  startSub: (sym) => `A back-test looks at the past. The only way to see how a rule does from here on is to let it run on prices it has not seen. Once saved, the rule checks ${sym} ten minutes before each close: it buys after a buy signal at the previous close and sells after a sell signal. It moves paper money only and can be stopped at any time.`,
  budget: 'Its budget',
  free: (v) => `Cash available in your US paper account: ${usd(v, 0)}`,
  start: 'Start the rule', saving: 'Saving…',
  yourTime: (t) => `${t} your time`,
  byClose: (day) => `just before the close on ${day} (New York time)`,
  started: (when) => `Saved. First check: ${when}. Nothing happens before then.`,
  seeDesk: 'See the rule on the paper desk', seeRules: 'See the running rules on the paper desk',
  sameRunning: (sym) => `A rule is already running on ${sym}. A stock takes one rule at a time: to change it, stop the old one on the paper desk first.`,
  notes: [
    'The same conventions as the back-test: a signal is read from the previous close and traded just before the next close; a buy puts the whole budget into whole shares, a sale sells them all. The fill is the price of that moment, a little off the day’s official close.',
    'It spends its own budget only and sells only the shares it bought. The rest of your cash and the shares you bought by hand are left alone. Do not sell its shares by hand: its books would no longer match the account, and the rule stops.',
    `Up to ${MAX_ON} rules at a time, one per stock, US stocks only for now. A rule stops by itself once the paper desk has not been opened for ${IDLE_DAYS} days. Cash in the paper account earns no interest.`,
  ],
  intro: 'Rules you built, checked automatically ten minutes before each close: they buy when the rule says buy and sell when it says sell. Paper money only.',
  empty: 'No automatic rules yet. Build a rule on a stock’s back-test tab, read its back-test, then let it run here by itself.',
  build: 'Build a rule',
  on: 'Running', off: 'Stopped',
  stop: 'Stop', stopAsk: (n) => (n ? `Once stopped it places no more orders; its ${shares(n)} ${n === 1 ? 'stays' : 'stay'} in the account.` : 'Once stopped it places no more orders.'), stopYes: 'Stop the rule', stopNo: 'Keep it running',
  remove: 'Remove',
  cols: { budget: 'Budget', now: 'Now', ret: 'Return' },
  rule: 'This rule', hold: 'Buy and hold',
  holdNote: (day) => `Buy and hold: the same budget put into the stock at the first check on ${day} and left there. Both sides include dividends.`,
  ahead: (g) => (g === 0 ? 'So far the rule and buying and holding are level.' : `So far the rule is ${Math.abs(g).toFixed(2)} percentage points ${g > 0 ? 'ahead of' : 'behind'} buying and holding.`),
  waitFirst: (when) => `First check: ${when}. Nothing happens before then.`,
  holding: (n, paid) => `Holding ${shares(n)}, bought at ${usd(paid)}.`,
  inCash: (cash) => `Out of the market: ${usd(cash)} in cash, waiting for the next buy signal.`,
  neverBought: 'It has not bought yet: waiting for the first buy signal.',
  checked: (n, when) => `Checked on ${days(n)}. Next check: ${when}.`,
  shortRun: (n) => `It has run for ${days(n)}. A stretch this short says nothing about whether the rule is any good, win or lose.`,
  fewTrades: (n, m) => `It has run for ${days(n)} and made ${m === 0 ? 'no trades' : m === 1 ? 'only one trade' : `only ${m} trades`}. With so few trades, much of the result is still luck.`,
  stoppedOn: (day) => `Stopped on ${day}; the figures above are as of then.`,
  left: (n) => `Its ${shares(n)} ${n === 1 ? 'is' : 'are'} still in your account: sell ${n === 1 ? 'it' : 'them'} yourself if you want to.`,
  why: {
    stopped: 'You stopped this rule.',
    shares_missing: 'Some of the shares it bought were sold by hand, so its books no longer matched the account and the rule stopped.',
    no_prices: 'No price could be read for this stock on 10 trading days in a row, so the rule stopped.',
    idle: `Nobody opened this paper account for ${IDLE_DAYS} days, so the rule stopped by itself.`,
  },
  log: (n) => (n === 1 ? 'Record (one entry)' : `Record (${n} entries)`),
  line: {
    buy: (e) => `Bought ${shares(e.shares)} at ${usd(e.price)}${e.late ? '. A late buy: by the rule it was due earlier' : ''}${e.short ? `. The account was short of cash: ${shares(e.short)} fewer than the budget allows` : ''}`,
    sell: (e) => `Sold ${shares(e.shares)} at ${usd(e.price)}, ${e.pl < 0 ? 'a loss' : 'a gain'} of ${usd(Math.abs(e.pl))} on the trade${e.late ? '. A late sale: by the rule it was due earlier' : ''}`,
    no_cash: (e) => `A buy was due, but the account had only ${usd(e.have)} to spend, not enough for one share (${usd(e.price)}). It tries again each trading day`,
    rejected: (e) => `The ${e.side === 'sell' ? 'sale' : 'buy'} did not go through; it tries again on the next trading day`,
    missed: (e) => `${e.n === 1 ? 'One trading day was' : `${e.n} trading days were`} not checked before this (no price, or the server was under maintenance); made up today by the rule`,
    dividend: (e) => `Dividend of ${usd(e.amount)} received, added to the rule’s cash`,
    split: (e) => `Stock split: now ${shares(e.shares)}`,
    stopped: (e) => ({ stopped: 'Stopped', shares_missing: 'Stopped (some of its shares were sold by hand)', no_prices: 'Stopped (no price for 10 trading days in a row)', idle: `Stopped (the paper desk was not opened for ${IDLE_DAYS} days)` }[e.why] || 'Stopped'),
  },
  error: {
    us_only: 'Automatic rules run on US stocks only for now.',
    bad_rule: 'Something is wrong with this rule: check its conditions above.',
    no_price: 'No price for this stock right now. Please try again in a moment.',
    budget: `The smallest budget is ${usd(MIN_BUDGET, 0)}.`,
    no_cash: (d) => `Your US paper account has only ${usd(d.free, 0)} available (cash set aside for other rules not counted). Lower the budget.`,
    one_share: (d) => `One share costs ${usd(d.price)}: this budget cannot buy one.`,
    too_many: (d) => `At most ${d.limit} rules run at a time. Stop one on the paper desk first.`,
    same_stock: (d) => `A rule is already running on ${d.symbol}; a stock takes one rule at a time.`,
    no_history: 'This stock’s price history is too short for the rule’s indicators.',
    full: 'No room for more automatic rules right now. Please try again in a few days.',
    rate: 'Too many requests. Please wait a minute.',
    still_on: 'Stop a running rule before removing it.',
    not_found: 'This rule was not found; it may have been removed already.',
    sign_in: 'Your sign-in has expired. Please sign in again.',
    other: 'That did not work. Please try again in a moment.',
  },
}

export const TEXT = { zh, en }
export const textFor = (lang) => (lang === 'zh' ? zh : en)

/** What the server refused, as one sentence. `e` is the error thrown by rulesApi (status, detail {code, ...}). */
export function errorText(e, lang) {
  const L = textFor(lang).error
  const d = e && typeof e.detail === 'object' && e.detail ? e.detail : {}
  const code = e?.status === 401 ? 'sign_in' : e?.status === 429 ? 'rate' : d.code
  const say = L[code] || L.other
  return typeof say === 'function' ? say(d) : say
}

/** One entry of a rule's record: "12 月 8 日：买入 52 股，成交价 $191.20". */
export function logLine(entry, lang, thisYear) {
  const L = textFor(lang)
  const say = L.line[entry.what]
  const day = dayText(entry.day, lang, thisYear)
  return say ? `${day}${lang === 'zh' ? '：' : ': '}${say(entry)}` : day
}

/** When a running rule is checked next: the moment in the reader's own time, or (no moment sent) the session's date. */
export function nextWhen(r, lang, thisYear, timeZone) {
  const L = textFor(lang)
  const t = whenText(r.next_at, lang, timeZone)
  return t ? L.yourTime(t) : L.byClose(dayText(r.next || r.first, lang, thisYear))
}

/** The sentences under a rule's figures, in order: where it stands, how long it has run, what to make of it. */
export function standing(r, lang, thisYear, timeZone) {
  const L = textFor(lang)
  const day = (d) => dayText(d, lang, thisYear)
  const checks = r.checks || 0
  if (r.status !== 'on') {
    const out = [L.why[r.why] || L.why.stopped]
    if (r.stopped_day) out.push(L.stoppedOn(day(r.stopped_day)))
    // its books and the account disagree once shares were sold by hand: how many are left is not known here
    if (r.shares > 0 && r.why !== 'shares_missing') out.push(L.left(r.shares))
    return out
  }
  const when = nextWhen(r, lang, thisYear, timeZone)
  if (!r.base_day) return [L.waitFirst(when)]
  const out = [r.shares > 0 ? L.holding(r.shares, r.paid) : r.trades > 0 ? L.inCash(r.cash) : L.neverBought]
  out.push(L.checked(checks, when))
  const g = gap(r)
  if (g != null) out.push(L.ahead(g))
  if (checks < SHORT_RUN) out.push(L.shortRun(checks))
  else if ((r.trades || 0) < FEW_TRADES) out.push(L.fewTrades(checks, r.trades || 0))
  return out
}
