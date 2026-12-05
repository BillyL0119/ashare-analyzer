// Words for price alerts, moving-average alerts, earnings reminders and notifications (Chinese, and English for
// every other language).
// noteText() words a notification the same way the server words its browser notification (services/alerts.py).

const CUR = { us: '$', cn: '¥', hk: 'HK$', jp: '¥' }

export function money(market, p, decimals) {
  if (p == null || !Number.isFinite(Number(p))) return '—'
  const x = Number(p)
  const digits = decimals ?? (market === 'jp' && x >= 100 ? (Number.isInteger(x) ? 0 : 1) : x < 1 ? 4 : 2)
  return (CUR[market] || '') + x.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

/** Two amounts that are compared in one sentence ("closed at $5.02, above its average of $5.017"): written with as
 * many decimals, up to four, as it takes for them to read differently. Same rule as services/alerts.py money_apart. */
export function moneyApart(market, a, b) {
  let out = [money(market, a), money(market, b)]
  for (const digits of [3, 4]) {
    if (out[0] !== out[1] || a == null || b == null) break
    out = [money(market, a, digits), money(market, b, digits)]
  }
  return out
}

export const AL = {
  zh: {
    button: '提醒', title: '提醒', setFor: (s) => `${s} 的提醒`, close: '关闭',
    signIn: '登录后可以给股票设置价格提醒，自选股发财报前一天也会提醒你。在电脑和手机上都能看到。', signInBtn: '登录或注册',
    price: '价格到达', priceNow: (p) => `现价 ${p}`, willRise: (p) => `涨到 ${p} 时提醒你`, willFall: (p) => `跌到 ${p} 时提醒你`,
    move: '单日涨跌超过', save: '设置提醒', saving: '保存中…', saved: '已设置',
    ma: '均线',
    maOptions: { ma50: '收盘穿过 50 日线', ma200: '收盘穿过 200 日线', cross: '金叉或死叉' },
    maWhat: (n) => `收盘价向上或向下穿过 ${n} 日均线时通知。每个交易日收盘后判断一次，通知后继续有效。`,
    crossWhat: '50 日均线升到 200 日均线上方（金叉）或跌到下方（死叉）时通知。每个交易日收盘后判断一次，通知后继续有效。',
    maStand: ({ day, close, n, line, side }) => `${day}收盘 ${close}，${side > 0 ? `在 ${n} 日均线 ${line} 上方` : side < 0 ? `在 ${n} 日均线 ${line} 下方` : `正好在 ${n} 日均线 ${line} 上`}。`,
    maCount: (c) => (c === 0 ? '过去一年没有穿过这条线。' : `过去一年穿过这条线 ${c} 次。`),
    maNoLine: (n) => `这只股票的交易日还不到 ${n} 个，${n} 日均线还算不出来。提醒可以先设，均线有了才开始判断。`,
    crossStand: ({ a50, a200, trend }) => (trend > 0 ? `现在 50 日均线 ${a50} 在 200 日均线 ${a200} 上方。` : trend < 0 ? `现在 50 日均线 ${a50} 在 200 日均线 ${a200} 下方。` : `现在 50 日均线和 200 日均线都是 ${a50}。`),
    crossLast: ({ day, golden }) => `上一次交叉：${day}（${golden ? '金叉' : '死叉'}）。`,
    crossNever: '在我们有的数据里（最多十年）还没有交叉过。',
    maNoData: '这只股票的历史数据不够，暂时不能设均线提醒。',
    mine: '已设的提醒', none: '这只股票还没有提醒。',
    kinds: {
      above: (v) => `涨到 ${v}`, below: (v) => `跌到 ${v}`, move: (v) => `单日涨跌 ${v}% 以上`,
      ma: (n) => `收盘价穿过 ${n} 日均线`, cross: () => '金叉或死叉',
    },
    firedOn: (d) => `${d} 已触发`, lastFired: (d) => `上次通知 ${d}`, waiting: '等待中', remove: '删除', removeOne: (s) => `删除提醒：${s}`,
    errors: {
      at_price: '这就是现在的价格，换一个吧。', too_far: '离现价太远了。', no_price: '暂时拿不到现价，请稍后再试。',
      bad_value: '请输入一个有效的数字。', too_many: '提醒已经到上限了（最多 30 个），先删掉一些吧。',
      duplicate: '已经有一个一样的提醒了。', us_only: '均线提醒目前只支持美股。', failed: '没能保存，请稍后再试。',
    },
    pushAsk: '在这个浏览器里也收到通知？', pushOn: '开启通知', manage: '管理全部提醒',
    bell: '通知', bellEmpty: '还没有通知。给股票设个价格提醒，或者把美股加进自选，发财报前一天会提醒你。', bellUnread: (n) => `${n} 条新通知`,
    // the /alerts page
    pageTitle: '提醒',
    pageLead: '你关注的股票到了目标价、一天涨跌很大、收盘价穿过均线，或者第二天要发财报时，这里会通知你。通知出现在网站顶部的铃铛里；开启后也会出现在浏览器通知里。',
    browser: '这个浏览器的通知',
    pushStates: {
      none: '这个浏览器不支持网页通知。提醒仍会出现在网站顶部的铃铛里。',
      ios: 'iPhone 和 iPad 上的 Safari 不能显示这个网站的通知。提醒仍会出现在网站顶部的铃铛里。',
      denied: '浏览器设置里屏蔽了这个网站的通知。先在浏览器设置里允许，再回来开启。',
      off: '还没开启。开启后，提醒会像短信一样弹出来，网站没打开也能收到。',
      on: '已开启。',
    },
    pushEnable: '开启通知', pushDisable: '关闭', pushTest: '发一条测试通知', pushTestSent: '已发送，几秒内会弹出。',
    pushFailed: '没能开启，请稍后再试。', pushOther: (n) => `另外还有 ${n} 个浏览器开着通知。`,
    earnings: '财报提醒', earningsText: '自选股里的美股在下一个交易日发财报时，前一天美东时间下午 5 点左右（北京时间第二天清晨）提醒你。',
    earningsCount: (n) => (n ? `自选股里有 ${n} 只美股。` : '自选股里还没有美股。'),
    on: '开', off: '关',
    listTitle: '我的提醒', listEmpty: '还没有提醒。打开一只股票，点名称旁边的“提醒”就能设置。',
    inboxTitle: '最近的通知', inboxEmpty: '还没有通知。',
    signInTitle: '登录后使用提醒', loadFailed: '没能加载，请稍后再试。',
  },
  en: {
    button: 'Alert', title: 'Alerts', setFor: (s) => `Alerts for ${s}`, close: 'Close',
    signIn: 'Sign in to set price alerts on stocks and get a reminder the day before a stock in your watchlist reports earnings. They follow you to every device.', signInBtn: 'Sign in or create an account',
    price: 'Price reaches', priceNow: (p) => `Now ${p}`, willRise: (p) => `We’ll tell you when it rises to ${p}`, willFall: (p) => `We’ll tell you when it falls to ${p}`,
    move: 'Moves more than', save: 'Set alert', saving: 'Saving…', saved: 'Set',
    ma: 'Moving averages',
    maOptions: { ma50: 'Close vs 50-day', ma200: 'Close vs 200-day', cross: 'Golden / death cross' },
    maWhat: (n) => `Tells you when the close crosses the ${n}-day average, up or down. Checked after each close; stays on.`,
    crossWhat: 'Tells you when the 50-day average rises above the 200-day (golden cross) or falls below it (death cross). Checked after each close; stays on.',
    maStand: ({ day, close, n, line, side }) => `${day} close: ${close}, ${side > 0 ? `above the ${n}-day average (${line})` : side < 0 ? `below the ${n}-day average (${line})` : `exactly on the ${n}-day average (${line})`}.`,
    maCount: (c) => (c === 0 ? 'No cross in the past year.' : c === 1 ? 'Crossed once in the past year.' : `Crossed ${c} times in the past year.`),
    maNoLine: (n) => `Fewer than ${n} sessions of history, so there is no ${n}-day average yet. You can set the alert now; it starts watching once the average exists.`,
    crossStand: ({ a50, a200, trend }) => (trend > 0 ? `50-day average ${a50}, above the 200-day (${a200}).` : trend < 0 ? `50-day average ${a50}, below the 200-day (${a200}).` : `The 50-day and 200-day averages are both ${a50}.`),
    crossLast: ({ day, golden }) => `Last cross: ${day} (${golden ? 'golden' : 'death'}).`,
    crossNever: 'No cross in the data we have (up to ten years).',
    maNoData: 'There is not enough price history for this stock, so a moving-average alert cannot be set yet.',
    mine: 'Your alerts', none: 'No alerts on this stock yet.',
    kinds: {
      above: (v) => `Rises to ${v}`, below: (v) => `Falls to ${v}`, move: (v) => `Moves ${v}% or more in a day`,
      ma: (n) => `Close crosses ${n}-day average`, cross: () => 'Golden or death cross',
    },
    firedOn: (d) => `Triggered ${d}`, lastFired: (d) => `Last notified ${d}`, waiting: 'Waiting', remove: 'Remove', removeOne: (s) => `Remove alert: ${s}`,
    errors: {
      at_price: 'That is the price right now; pick another.', too_far: 'That is too far from the current price.',
      no_price: 'The current price is not available right now. Try again in a minute.', bad_value: 'Enter a valid number.',
      too_many: 'You have reached the limit of 30 alerts. Remove some first.', duplicate: 'You already have this alert.',
      us_only: 'Moving-average alerts are for US stocks only for now.', failed: 'Could not save. Try again later.',
    },
    pushAsk: 'Get them as notifications in this browser too?', pushOn: 'Turn on', manage: 'Manage all alerts',
    bell: 'Notifications', bellEmpty: 'No notifications yet. Set a price alert on a stock, or add US stocks to your watchlist to hear about earnings the day before.', bellUnread: (n) => `${n} new`,
    pageTitle: 'Alerts',
    pageLead: 'We tell you when a stock you follow reaches your price, makes a big move in a day, closes across a moving average, or reports earnings the next day. Alerts appear under the bell at the top of the site and, once you turn them on, as browser notifications.',
    browser: 'Notifications in this browser',
    pushStates: {
      none: 'This browser cannot show web notifications. Alerts still appear under the bell at the top of the site.',
      ios: 'Safari on iPhone and iPad cannot show notifications from this site. Alerts still appear under the bell at the top of the site.',
      denied: 'Notifications from this site are blocked in your browser settings. Allow them there, then come back and turn them on.',
      off: 'Off. Turn them on and alerts pop up like a text message, even when the site is closed.',
      on: 'On.',
    },
    pushEnable: 'Turn on notifications', pushDisable: 'Turn off', pushTest: 'Send a test', pushTestSent: 'Sent. It should appear in a few seconds.',
    pushFailed: 'Could not turn them on. Try again later.', pushOther: (n) => `${n} other ${n === 1 ? 'browser has' : 'browsers have'} notifications on too.`,
    earnings: 'Earnings reminders', earningsText: 'When a US stock in your watchlist reports on the next trading day, we remind you the evening before, around 5 pm New York time.',
    earningsCount: (n) => (n ? `${n} US ${n === 1 ? 'stock' : 'stocks'} in your watchlist.` : 'No US stocks in your watchlist yet.'),
    on: 'On', off: 'Off',
    listTitle: 'Your alerts', listEmpty: 'No alerts yet. Open a stock and press “Alert” next to its name.',
    inboxTitle: 'Recent notifications', inboxEmpty: 'No notifications yet.',
    signInTitle: 'Sign in to use alerts', loadFailed: 'Could not load. Try again later.',
  },
}

export const alertStrings = (lang) => AL[lang === 'zh' ? 'zh' : 'en']

const WEEKDAY = { zh: ['周日', '周一', '周二', '周三', '周四', '周五', '周六'], en: ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'] }
const TIMING = { zh: { before_open: '盘前', after_close: '盘后' }, en: { before_open: 'before the open', after_close: 'after the close' } }

function label(n) {
  return n.market === 'us' || !n.name || n.name === n.code ? n.code : `${n.name} (${n.code})`
}

/** {title, body, url} for one notification */
export function noteText(n, lang) {
  const zh = lang === 'zh'
  if (n.kind === 'earnings') {
    const day = new Date(`${n.day}T12:00:00Z`)
    // "tomorrow" as seen in New York when the reminder was made (en-CA dates read YYYY-MM-DD)
    const madeDay = new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date(n.ts))
    const next = new Date(`${madeDay}T12:00:00Z`)
    next.setUTCDate(next.getUTCDate() + 1)
    const isTomorrow = next.toISOString().slice(0, 10) === n.day
    const wd = WEEKDAY[zh ? 'zh' : 'en'][day.getUTCDay()]
    const when = isTomorrow ? (zh ? '明天' : 'tomorrow') : (zh ? wd : `on ${wd}`)
    const items = n.items || []
    const codes = items.map((i) => i.code)
    const shown = codes.slice(0, 4).join(zh ? '、' : ', ') + (codes.length > 4 ? (zh ? '等' : ' and more') : '')
    const tl = TIMING[zh ? 'zh' : 'en']
    const body = items.slice(0, 6).map((i) => `${i.code} ${tl[i.timing] || (zh ? '时间未定' : 'time not set')}`).join(zh ? '，' : ', ')
    return { title: zh ? `${when}发财报：${shown}` : `Earnings ${when}: ${shown}`, body: body + (zh ? '。' : '.'), url: '/alerts' }
  }
  const m = n.market
  if (n.kind === 'ma') {
    const up = n.dir === 'up', days = n.value
    const [close, line] = moneyApart(m, n.price, n.ma)
    return {
      title: zh ? `${label(n)} 收盘${up ? '站上' : '跌破'} ${days} 日均线` : `${label(n)} closed ${up ? 'above' : 'below'} its ${days}-day average`,
      body: zh ? `收盘 ${close}，${days} 日均线 ${line}。你设的提醒：收盘价穿过 ${days} 日均线。`
        : `Close ${close}, ${days}-day average ${line}. Your alert: the close crosses the ${days}-day average.`,
      url: `/stock/${m}/${n.code}?chart=k`,
    }
  }
  if (n.kind === 'cross') {
    const golden = n.dir === 'golden'
    const [a50, a200] = moneyApart(m, n.ma50, n.ma200)
    const close = money(m, n.price)
    return {
      title: zh ? `${label(n)} 出现${golden ? '金叉' : '死叉'}` : `${label(n)}: ${golden ? 'golden' : 'death'} cross`,
      body: zh ? `50 日均线（${a50}）${golden ? '升到了' : '跌到了'} 200 日均线（${a200}）${golden ? '上方' : '下方'}。收盘 ${close}。`
        : `The 50-day average (${a50}) ${golden ? 'rose above' : 'fell below'} the 200-day average (${a200}). Close ${close}.`,
      url: `/stock/${m}/${n.code}?chart=k`,
    }
  }
  const price = money(m, n.price), target = money(m, n.value)
  const pct = n.pct == null ? null : Number(n.pct)
  const today = pct == null ? '' : zh ? `今天 ${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%。` : ` Today ${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%.`
  const url = `/stock/${m}/${n.code}`
  if (n.kind === 'above') return { title: zh ? `${label(n)} 涨到了 ${price}` : `${label(n)} rose to ${price}`, body: (zh ? `你设的提醒：涨到 ${target}。${today}` : `Your alert: rises to ${target}.${today}`).trim(), url }
  if (n.kind === 'below') return { title: zh ? `${label(n)} 跌到了 ${price}` : `${label(n)} fell to ${price}`, body: (zh ? `你设的提醒：跌到 ${target}。${today}` : `Your alert: falls to ${target}.${today}`).trim(), url }
  const up = (pct || 0) >= 0
  const size = Math.abs(pct || 0).toFixed(1)
  return {
    title: zh ? `${label(n)} 今天${up ? '上涨' : '下跌'} ${size}%` : `${label(n)} is ${up ? 'up' : 'down'} ${size}% today`,
    body: zh ? `现价 ${price}。你设的提醒：单日涨跌 ${Number(n.value)}% 以上。` : `Now ${price}. Your alert: a move of ${Number(n.value)}% or more in a day.`,
    url,
  }
}

/** "5 min ago" / "3 小时前" / a date */
export function ago(ts, lang) {
  const zh = lang === 'zh'
  const s = Math.max(0, (Date.now() - new Date(ts).getTime()) / 1000)
  if (s < 60) return zh ? '刚刚' : 'just now'
  if (s < 3600) { const m = Math.round(s / 60); return zh ? `${m} 分钟前` : `${m} min ago` }
  if (s < 86400) { const h = Math.round(s / 3600); return zh ? `${h} 小时前` : `${h} h ago` }
  return new Date(ts).toLocaleDateString(zh ? 'zh-CN' : 'en-US', { month: 'short', day: 'numeric' })
}

export function alertLabel(a, lang) {
  const L = alertStrings(lang)
  if (a.kind === 'move' || a.kind === 'ma') return L.kinds[a.kind](Number(a.value))
  if (a.kind === 'cross') return L.kinds.cross()
  return (L.kinds[a.kind] || L.kinds.above)(money(a.market, a.value))
}

/** What the list says beside an alert: waiting, when it last spoke (alerts that keep watching), or when it fired */
export function alertState(a, lang) {
  const L = alertStrings(lang)
  if (!a.fired) return L.waiting
  const d = new Date(a.fired).toLocaleDateString(lang === 'zh' ? 'zh-CN' : 'en-US', { month: 'short', day: 'numeric' })
  return a.active ? L.lastFired(d) : L.firedOn(d)
}
