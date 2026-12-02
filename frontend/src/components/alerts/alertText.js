// Words for price alerts, earnings reminders and notifications (Chinese, and English for every other language).
// noteText() words a notification the same way the server words its browser notification (services/alerts.py).

const CUR = { us: '$', cn: '¥', hk: 'HK$', jp: '¥' }

export function money(market, p) {
  if (p == null || !Number.isFinite(Number(p))) return '—'
  const x = Number(p)
  const digits = market === 'jp' && x >= 100 ? (Number.isInteger(x) ? 0 : 1) : x < 1 ? 4 : 2
  return (CUR[market] || '') + x.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

export const AL = {
  zh: {
    button: '提醒', title: '提醒', setFor: (s) => `${s} 的提醒`, close: '关闭',
    signIn: '登录后可以给股票设置价格提醒，自选股发财报前一天也会提醒你。在电脑和手机上都能看到。', signInBtn: '登录或注册',
    price: '价格到达', priceNow: (p) => `现价 ${p}`, willRise: (p) => `涨到 ${p} 时提醒你`, willFall: (p) => `跌到 ${p} 时提醒你`,
    move: '单日涨跌超过', save: '设置提醒', saving: '保存中…', saved: '已设置',
    mine: '已设的提醒', none: '这只股票还没有提醒。',
    kinds: { above: (v) => `涨到 ${v}`, below: (v) => `跌到 ${v}`, move: (v) => `单日涨跌 ${v}% 以上` },
    firedOn: (d) => `${d} 已触发`, waiting: '等待中', remove: '删除', removeOne: (s) => `删除提醒：${s}`,
    errors: {
      at_price: '这就是现在的价格，换一个吧。', too_far: '离现价太远了。', no_price: '暂时拿不到现价，请稍后再试。',
      bad_value: '请输入一个有效的数字。', too_many: '提醒已经到上限了（最多 30 个），先删掉一些吧。',
      duplicate: '已经有一个一样的提醒了。', failed: '没能保存，请稍后再试。',
    },
    pushAsk: '在这个浏览器里也收到通知？', pushOn: '开启通知', manage: '管理全部提醒',
    bell: '通知', bellEmpty: '还没有通知。给股票设个价格提醒，或者把美股加进自选，发财报前一天会提醒你。', bellUnread: (n) => `${n} 条新通知`,
    // the /alerts page
    pageTitle: '提醒',
    pageLead: '你关注的股票到了目标价、一天涨跌很大，或者第二天要发财报时，这里会通知你。通知出现在网站顶部的铃铛里；开启后也会出现在浏览器通知里。',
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
    mine: 'Your alerts', none: 'No alerts on this stock yet.',
    kinds: { above: (v) => `Rises to ${v}`, below: (v) => `Falls to ${v}`, move: (v) => `Moves ${v}% or more in a day` },
    firedOn: (d) => `Triggered ${d}`, waiting: 'Waiting', remove: 'Remove', removeOne: (s) => `Remove alert: ${s}`,
    errors: {
      at_price: 'That is the price right now; pick another.', too_far: 'That is too far from the current price.',
      no_price: 'The current price is not available right now. Try again in a minute.', bad_value: 'Enter a valid number.',
      too_many: 'You have reached the limit of 30 alerts. Remove some first.', duplicate: 'You already have this alert.',
      failed: 'Could not save. Try again later.',
    },
    pushAsk: 'Get them as notifications in this browser too?', pushOn: 'Turn on', manage: 'Manage all alerts',
    bell: 'Notifications', bellEmpty: 'No notifications yet. Set a price alert on a stock, or add US stocks to your watchlist to hear about earnings the day before.', bellUnread: (n) => `${n} new`,
    pageTitle: 'Alerts',
    pageLead: 'We tell you when a stock you follow reaches your price, makes a big move in a day, or reports earnings the next day. Alerts appear under the bell at the top of the site and, once you turn them on, as browser notifications.',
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
  return a.kind === 'move' ? L.kinds.move(Number(a.value)) : L.kinds[a.kind](money(a.market, a.value))
}
