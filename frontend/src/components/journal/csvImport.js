// Reading a broker's transaction CSV for the journal import (JournalPage.jsx → /api/admin/journal/import).
//
// Brokers name their columns differently, so the header row is found by its words (date, action, symbol, quantity,
// price, fees, amount; English and Chinese) and each row's action is read from its text ("Buy", "Sold",
// "Qualified Dividend", "ACH deposit", "买入", "股息" ...). Rows that are not trades, dividends or cash moves
// (interest, fees, journal entries between sub-accounts) are listed as skipped. The journal's own export reads
// back the same way. Everything is checked again on the server.

/** RFC 4180-ish CSV: quoted fields, doubled quotes, commas and newlines inside quotes. */
export function parseCsv(text) {
  const rows = []
  let row = [], field = '', quoted = false
  const s = text.replace(/^\uFEFF/, '')
  for (let i = 0; i < s.length; i++) {
    const ch = s[i]
    if (quoted) {
      if (ch === '"' && s[i + 1] === '"') { field += '"'; i++ }
      else if (ch === '"') quoted = false
      else field += ch
    } else if (ch === '"') quoted = true
    else if (ch === ',') { row.push(field); field = '' }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && s[i + 1] === '\n') i++
      row.push(field); rows.push(row); row = []; field = ''
    } else field += ch
  }
  if (field !== '' || row.length) { row.push(field); rows.push(row) }
  return rows.map((r) => r.map((c) => c.trim())).filter((r) => r.some((c) => c !== ''))
}

const COLUMNS = {
  date: [/^(trade ?date|transaction ?date|activity ?date|run ?date|date|成交日期|交易日期|日期)$/i, /date|日期/i],
  action: [/^(action|transaction ?type|type|side|activity|trans ?code|交易类型|方向|买卖方向|类型)$/i, /action|type|activity|description|类型|方向/i],
  symbol: [/^(symbol|ticker|代码|股票代码)$/i, /symbol|ticker|代码/i],
  quantity: [/^(quantity|qty|shares|数量|成交数量)$/i, /quantity|qty|shares|数量/i],
  price: [/^(price|price ?\(\$\)|trade ?price|unit[ _]?price|成交价|成交价格|价格)$/i, /^price|unit[ _]?price|成交价/i],
  fee: [/^(fees?|commission|fees ?& ?comm|commissions? ?(and|&) ?fees|手续费|佣金)$/i, /fee|commission|手续费|佣金/i],
  amount: [/^(amount|net ?amount|amount ?\(\$\)|proceeds|金额|成交金额|发生金额)$/i, /amount|proceeds|金额/i],
  reason: [/^(reason|note|notes|理由|备注)$/i],
  tag: [/^tag$/i],
}

function findHeader(rows) {
  for (let i = 0; i < Math.min(rows.length, 30); i++) {
    const map = mapColumns(rows[i])
    const known = ['date', 'action', 'symbol', 'quantity', 'amount'].filter((k) => map[k] != null).length
    if (map.date != null && known >= 3) return { index: i, map }
  }
  return null
}

export function mapColumns(header) {
  const map = {}
  for (const [key, patterns] of Object.entries(COLUMNS)) {
    for (const re of patterns) {
      const j = header.findIndex((h, idx) => re.test(h) && !Object.values(map).includes(idx))
      if (j >= 0) { map[key] = j; break }
    }
  }
  return map
}

const num = (v) => {
  if (v == null) return null
  let s = String(v).replace(/[$,\s¥￥]/g, '')
  const neg = /^\(.*\)$/.test(s) || s.startsWith('-')
  s = s.replace(/[()-]/g, '')
  if (s === '' || isNaN(Number(s))) return null
  return neg ? -Number(s) : Number(s)
}

export function toIsoDate(v) {
  const s = String(v || '')
  let m = s.match(/(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})/)
  if (m) return `${m[1]}-${m[2].padStart(2, '0')}-${m[3].padStart(2, '0')}`
  m = s.match(/(\d{1,2})\/(\d{1,2})\/(\d{2,4})/)                 // US style: month/day/year (first date wins)
  if (m) return `${m[3].length === 2 ? '20' + m[3] : m[3]}-${m[1].padStart(2, '0')}-${m[2].padStart(2, '0')}`
  return null
}

export function actionOf(text) {
  const t = String(text || '').toLowerCase()
  if (/reinvest(ment)? shares|\bbuy\b|bought|purchase|买入|买/.test(t)) return 'buy'
  if (/\bsell\b|\bsold\b|卖出|卖/.test(t)) return 'sell'
  if (/div|股息|分红|派息/.test(t)) return 'dividend'
  if (/withdraw|transfer out|ach out|wire out|disbursement|出金|取出|转出/.test(t)) return 'withdraw'
  if (/deposit|transfer in|ach in|wire in|contribution|funds received|入金|存入|转入/.test(t)) return 'deposit'
  return null
}

const TRANSFER = /transfer|moneylink|funds received|\beft\b|\bach\b|\bwire\b|journaled cash|转账|资金/i
const TAX = /withholding|non[- ]?resident|\bnrt\b|foreign tax|预扣|代扣/i

// ── Wealthsimple (Billy's broker from Jan 2027) ─────────────────────────────────────────────────────────────────
// Two exports exist and neither is documented publicly, so both readers are written from the column names third
// parties describe and are tolerant: the import is always a dry run first, and a file that is not recognised falls
// back to the general reader above.
//   activities export  transaction_date, ..., activity_type, activity_sub_type, direction, symbol, ..., currency,
//                      quantity, unit_price, commission, net_cash_amount
//   monthly statement  date, transaction (BUY, SELL, DIV, NRT, CONT, ...), description, amount, balance[, currency];
//                      a trade's description reads "THC - Tenet Healthcare Corp: Bought 0.4260 shares (executed at
//                      2027-01-05), FX Rate: 1.3712"
// The journal counts in US dollars. A trade paid from a CAD account (currency CAD) is recorded in US dollars with the
// 1.5% conversion fee added to its fee, plus an equal deposit (buy) or withdrawal (sell) on the same day, because the
// CAD cash itself cannot be kept in a US-dollar journal. Dividends are recorded net of the US tax withheld.
const WS_FX_FEE = 0.015
const norm = (h) => String(h || '').toLowerCase().replace(/[^a-z]/g, '')

function wsColumns(header) {
  const idx = Object.fromEntries(header.map((h, j) => [norm(h), j]))
  const pick = (...names) => names.map((n) => idx[n]).find((j) => j != null)
  if (pick('activitytype') != null && pick('netcashamount', 'amount') != null) {
    return { kind: 'activities', date: pick('transactiondate', 'date', 'tradedate'), type: pick('activitytype'),
      sub: pick('activitysubtype'), direction: pick('direction'), symbol: pick('symbol'), currency: pick('currency'),
      quantity: pick('quantity'), price: pick('unitprice', 'price'), fee: pick('commission', 'fees'),
      amount: pick('netcashamount', 'amount'), description: pick('description', 'name') }
  }
  if (pick('transaction') != null && pick('description') != null && pick('amount') != null && pick('date') != null) {
    return { kind: 'statement', date: pick('date'), code: pick('transaction'), description: pick('description'),
      amount: pick('amount'), currency: pick('currency') }
  }
  return null
}

function wsTrade(out, { date, type, sym, shares, usdPrice, fee, cad, label }) {
  if (!sym || !(shares > 0) || !(usdPrice > 0)) return false
  const value = shares * usdPrice
  const fxFee = cad ? value * WS_FX_FEE : 0
  const trade = { date, type, ticker: sym, shares, price: Number(usdPrice.toFixed(6)), fee: Number((fee + fxFee).toFixed(2)) }
  if (cad) {
    // the CAD account paid (or received) the dollars: an equal cash move keeps the journal's US-dollar cash right
    const cash = type === 'buy' ? value + trade.fee : value - trade.fee
    const move = { date, type: type === 'buy' ? 'deposit' : 'withdraw', amount: Number(cash.toFixed(2)), reason: label }
    if (type === 'buy') out.push(move, trade); else out.push(trade, move)
  } else out.push(trade)
  return true
}

function netDividends(rows, taxes, skipped) {
  for (const t of taxes) {
    const near = (d) => Math.abs(Date.parse(d.date) - Date.parse(t.date)) <= 5 * 86400000
    const div = rows.find((r) => r.type === 'dividend' && r.ticker === t.ticker && r.date === t.date)
      || rows.find((r) => r.type === 'dividend' && r.ticker === t.ticker && near(r))
    if (div && div.amount > t.amount) div.amount = Number((div.amount - t.amount).toFixed(2))
    else skipped.push({ line: t.line, text: `${t.date} ${t.ticker} tax ${t.amount}` })
  }
  return rows
}

function readWealthsimple(table) {
  for (let h = 0; h < Math.min(table.length, 10); h++) {
    const c = wsColumns(table[h])
    if (!c) continue
    const rows = [], skipped = [], taxes = []
    const label = 'Wealthsimple 加元账户换汇（导入时自动记的，让美元现金对得上）'
    for (let i = h + 1; i < table.length; i++) {
      const r = table[i]
      const at = (j) => (j != null ? r[j] : '')
      const date = toIsoDate(at(c.date))
      const amount = num(at(c.amount))
      const cur = String(at(c.currency) || '').toUpperCase()
      const skip = () => skipped.push({ line: i + 1, text: r.join(', ').slice(0, 120) })
      if (!date) { skip(); continue }
      if (c.kind === 'activities') {
        const kind = `${at(c.type)} ${at(c.sub)}`.toLowerCase()
        const sym = String(at(c.symbol) || '').trim().toUpperCase()
        if (TAX.test(kind)) { if (sym && amount) taxes.push({ date, ticker: sym, amount: Math.abs(amount), line: i + 1 }); else skip(); continue }
        if (/dividend|\bdiv\b/.test(kind)) {
          if (cur === 'CAD' || !sym || !amount) { skip(); continue }
          rows.push({ date, type: 'dividend', ticker: sym, amount: Math.abs(amount) })
          continue
        }
        if (/trade|\bbuy\b|\bsell\b/.test(kind)) {
          const dir = `${at(c.sub)} ${at(c.direction)}`.toLowerCase()
          const qty = num(at(c.quantity))
          const type = /sell|sold/.test(dir) ? 'sell' : /buy|bought|purchase/.test(dir) ? 'buy' : qty < 0 ? 'sell' : 'buy'
          const shares = Math.abs(qty ?? 0)
          const fee = Math.abs(num(at(c.fee)) ?? 0)
          let price = Math.abs(num(at(c.price)) ?? 0)
          if (!price && shares && amount && cur !== 'CAD') price = Math.abs(amount) / shares
          if (!wsTrade(rows, { date, type, sym, shares, usdPrice: price, fee, cad: cur === 'CAD', label })) skip()
          continue
        }
        if (/deposit|contribution|withdraw|transfer|money ?movement|internal|conversion|exchange|\bfx\b/.test(kind) && amount && cur !== 'CAD') {
          rows.push({ date, type: amount > 0 ? 'deposit' : 'withdraw', amount: Math.abs(amount) })
          continue
        }
        skip()
        continue
      }
      // monthly statement
      const code = String(at(c.code) || '').toUpperCase()
      const desc = String(at(c.description) || '')
      const sym = (desc.match(/^\s*([A-Z][A-Z0-9.-]{0,9})\s+-\s/) || [])[1]
      const m = desc.match(/\b(Bought|Sold)\s+([\d.,]+)\s+shares?/i)
      const fx = num((desc.match(/FX Rate:?\s*([\d.]+)/i) || [])[1])
      if (TAX.test(desc) || code === 'NRT') { if (sym && amount) taxes.push({ date, ticker: sym, amount: Math.abs(amount), line: i + 1 }); else skip(); continue }
      if (m || code === 'BUY' || code === 'SELL') {
        const shares = num(m?.[2]) ?? 0
        const type = /sold/i.test(m?.[1] || '') || code === 'SELL' ? 'sell' : 'buy'
        const cad = cur === 'CAD' || (fx != null && fx > 1.0001)
        // the amount is in the account's currency; a CAD amount is turned into US dollars with the fill's FX rate
        // (which already includes the 1.5% fee, so the US-dollar value is the shares' worth before the fee)
        const usd = amount == null ? null : Math.abs(amount) / (cad && fx ? fx : 1)
        const price = shares ? (usd ?? 0) / shares : 0
        if (cad && !fx) { skip(); continue }
        if (!wsTrade(rows, { date, type, sym, shares, usdPrice: price, fee: 0, cad, label })) skip()
        continue
      }
      if (code === 'DIV' || /dividend/i.test(desc)) {
        if (cur === 'CAD' || !sym || !amount) { skip(); continue }
        rows.push({ date, type: 'dividend', ticker: sym, amount: Math.abs(amount) })
        continue
      }
      if (['CONT', 'DEP', 'DEPOSIT', 'TRFIN', 'EFTIN'].includes(code) || /contribution|deposit/i.test(desc)) {
        if (cur === 'CAD' || !amount) { skip(); continue }
        rows.push({ date, type: 'deposit', amount: Math.abs(amount) })
        continue
      }
      if (['WD', 'WITHDRAWAL', 'TRFOUT', 'EFTOUT'].includes(code) || /withdrawal/i.test(desc)) {
        if (cur === 'CAD' || !amount) { skip(); continue }
        rows.push({ date, type: 'withdraw', amount: Math.abs(amount) })
        continue
      }
      if (/FXCONV|CONVERSION|EXCHANGE/.test(code) || /currency conversion|converted/i.test(desc)) {
        if (cur === 'CAD' || !amount) { skip(); continue }
        rows.push({ date, type: amount > 0 ? 'deposit' : 'withdraw', amount: Math.abs(amount) })
        continue
      }
      skip()
    }
    if (!rows.length && !taxes.length) return null
    const columns = { broker: 'Wealthsimple', format: c.kind === 'activities' ? 'activities export' : 'monthly statement' }
    return { rows: netDividends(rows, taxes, skipped), skipped, columns }
  }
  return null
}

/** text -> {rows: [form-shaped rows], skipped: [{line, text}], columns: {key: header name}} or {error} */
export function readBrokerCsv(text) {
  const table = parseCsv(text)
  const ws = readWealthsimple(table)
  if (ws) return ws
  const head = findHeader(table)
  if (!head) return { error: 'header' }
  const { index, map } = head
  const header = table[index]
  const feeCols = header.map((h, j) => (/fee|commission|手续费|佣金|规费/i.test(h) ? j : -1)).filter((j) => j >= 0)
  const rows = [], skipped = [], taxes = []
  for (let i = index + 1; i < table.length; i++) {
    const r = table[i]
    const cell = (k) => (map[k] != null ? r[map[k]] : undefined)
    const date = toIsoDate(cell('date'))
    const taxSym = String(cell('symbol') || '').trim().toUpperCase()
    if (date && taxSym && num(cell('amount')) && TAX.test(`${cell('action') || ''} ${r.join(' ')}`)) {
      taxes.push({ date, ticker: taxSym, amount: Math.abs(num(cell('amount'))), line: i + 1 })
      continue
    }
    // the action may be in its own column, or only in a description column; a plain cash transfer is a deposit or a
    // withdrawal by the sign of its amount
    const signed = num(cell('amount'))
    // tax withheld on a dividend is not a dividend (it would be counted as income): left out here
    const type = TAX.test(`${cell('action') || ''} ${r.join(' ')}`) ? null : actionOf(cell('action')) || actionOf(r.join(' '))
      || (TRANSFER.test(r.join(' ')) && signed ? (signed > 0 ? 'deposit' : 'withdraw') : null)
    if (!date || !type) { skipped.push({ line: i + 1, text: r.join(', ').slice(0, 120) }); continue }
    const qty = Math.abs(num(cell('quantity')) ?? 0)
    const amount = Math.abs(num(cell('amount')) ?? 0)
    const fee = feeCols.reduce((a, j) => a + Math.abs(num(r[j]) ?? 0), 0)
    let price = Math.abs(num(cell('price')) ?? 0)
    if (!price && qty && amount) price = Math.max(0, (type === 'buy' ? amount - fee : amount + fee)) / qty
    const sym = String(cell('symbol') || '').trim().toUpperCase().replace(/\s+/g, '')
    const out = { date, type }
    if (type === 'buy' || type === 'sell') Object.assign(out, { ticker: sym, shares: qty, price: Number(price.toFixed(6)), fee })
    else out.amount = amount
    if (type === 'dividend') out.ticker = sym
    if (cell('reason')) out.reason = cell('reason')
    if (cell('tag')) out.tag = cell('tag')
    rows.push(out)
  }
  const columns = Object.fromEntries(Object.entries(map).map(([k, j]) => [k, header[j]]))
  return { rows: netDividends(rows, taxes, skipped), skipped, columns }
}
