// Calls for automatic rules (/api/paper/rules/*, routers/paper_trading.py). The paper account is the signed-in
// user's, else this browser's (utils/paperAuth.js). A refusal is thrown with its status and the server's
// { code, ...figures }, which autoRulesText.errorText turns into a sentence.
import { paperHeaders, paperKey } from '../../utils/paperAuth'

async function post(path, body) {
  const r = await fetch(`/api/paper/${path}`, { method: 'POST', headers: paperHeaders(), body: JSON.stringify({ device_id: paperKey(), ...body }) })
  const d = await r.json().catch(() => ({}))
  if (!r.ok) {
    const e = new Error('refused')
    e.status = r.status
    e.detail = d.detail
    throw e
  }
  return d
}

export const fetchPaperAccount = (lang) => post('account', { lang })
export const startRule = (symbol, rule, budget) => post('rules/start', { symbol, rule, budget, market: 'us' })
export const stopRule = (id) => post('rules/stop', { rule_id: id })
export const removeRule = (id) => post('rules/remove', { rule_id: id })

/** Cash of the US paper account that a new rule could be given: its buying power less what running rules hold in cash. */
export function freeCash(account) {
  const bp = account?.markets?.us?.buying_power ?? 0
  const kept = (account?.auto_rules || []).filter((r) => r.status === 'on').reduce((sum, r) => sum + (r.cash || 0), 0)
  return Math.max(0, bp - kept)
}
