// The indicators picked for the desk's chart: which ones, with what parameters, and the colour slot of each
// one drawn on the candles. Pure functions (tested in deskPicks.test.js); a "spec" is one entry of the
// indicator list the server sends (backend/services/indicator_lib.py).

export const MAX_OVERLAYS = 5        // one validated line colour each (deskChartOption.js slotColors)
export const MAX_PANES = 3
export const DEFAULT_PICKS = [
  { id: 'sma', params: [50], slot: 0 },
  { id: 'sma', params: [200], slot: 1 },
  { id: 'rsi', params: [14] },
]

const isOverlay = (spec) => spec.pane === 'price'
const isPane = (pick) => pick.slot === undefined

// 'macd:12,26,9', 'obv': the same spelling the server answers with (indicator_lib.key_of)
export const keyOf = (id, params) => id + (params.length ? `:${params.map((p) => String(Number(p))).join(',')}` : '')
export const pickKey = (pick) => keyOf(pick.id, pick.params)
export const requestOf = (picks) => picks.map(pickKey).join(';')

// The parameters to use: what was typed, brought inside the bounds; the default where nothing usable was typed
export function cleanParams(spec, given = []) {
  return spec.params.map((p, i) => {
    const raw = given[i]
    let v = raw === '' || raw === null || raw === undefined ? NaN : Number(raw)
    if (!Number.isFinite(v)) v = p.default
    v = Math.min(p.max, Math.max(p.min, v))
    return p.int ? Math.round(v) : Math.round(v * 1e4) / 1e4
  })
}

export function freeSlot(picks) {
  for (let s = 0; s < MAX_OVERLAYS; s += 1) if (!picks.some((p) => p.slot === s)) return s
  return -1
}

// Why an indicator cannot be added right now: 'overlays' | 'panes' | null
export function fullFor(picks, spec) {
  if (isOverlay(spec)) return freeSlot(picks) < 0 ? 'overlays' : null
  return picks.filter(isPane).length >= MAX_PANES ? 'panes' : null
}

// { picks, key } with the indicator added, or { picks, error } unchanged: 'same' | 'overlays' | 'panes'
export function addPick(picks, spec, params) {
  const clean = cleanParams(spec, params)
  const key = keyOf(spec.id, clean)
  if (picks.some((p) => pickKey(p) === key)) return { picks, key, error: 'same' }
  const full = fullFor(picks, spec)
  if (full) return { picks, error: full }
  const pick = isOverlay(spec) ? { id: spec.id, params: clean, slot: freeSlot(picks) } : { id: spec.id, params: clean }
  return { picks: [...picks, pick], key }
}

// The parameters a fresh copy from the library starts with: the defaults, or, when that exact copy is on the
// chart already, the first length of a short ladder that is not (a second average comes in as 50, a third as
// 200). null when no other copy is possible (an indicator without parameters that is already there).
const LADDER = [50, 200, 5, 10, 100, 30, 60, 120]
export function nextParams(picks, spec) {
  const base = cleanParams(spec)
  const taken = (params) => picks.some((p) => pickKey(p) === keyOf(spec.id, params))
  if (!taken(base)) return base
  const at = spec.params.findIndex((p) => p.int)
  if (at < 0) return null
  for (const n of LADDER) {
    const params = cleanParams(spec, base.map((v, i) => (i === at ? n : v)))
    if (!taken(params)) return params
  }
  return null
}

export const removePick = (picks, key) => picks.filter((p) => pickKey(p) !== key)

// New parameters for the pick now spelled `key`. It keeps its place and its colour.
export function changeParams(picks, key, spec, params) {
  const clean = cleanParams(spec, params)
  const next = keyOf(spec.id, clean)
  if (next === key) return { picks, key }
  if (picks.some((p) => pickKey(p) === next)) return { picks, key, error: 'same' }
  return { picks: picks.map((p) => (pickKey(p) === key ? { ...p, params: clean } : p)), key: next }
}

// What was saved in the browser, made valid against today's indicator list: unknown ones dropped, parameters
// brought inside their bounds, one colour slot per overlay, the limits kept.
export function sanitize(saved, byId) {
  let picks = []
  for (const s of Array.isArray(saved) ? saved : []) {
    const spec = s && typeof s.id === 'string' ? byId[s.id] : null
    if (!spec) continue
    const pick = { id: spec.id, params: cleanParams(spec, Array.isArray(s.params) ? s.params : []) }
    if (picks.some((p) => pickKey(p) === pickKey(pick)) || fullFor(picks, spec)) continue
    if (isOverlay(spec)) {
      const wanted = Number.isInteger(s.slot) && s.slot >= 0 && s.slot < MAX_OVERLAYS && !picks.some((p) => p.slot === s.slot)
      pick.slot = wanted ? s.slot : freeSlot(picks)
    }
    picks = [...picks, pick]
  }
  return picks
}

// The picks in the order they are shown: the ones on the candles, then the panes under them
export const overlaysOf = (picks) => picks.filter((p) => !isPane(p))
export const panesOf = (picks) => picks.filter(isPane)

// 'SMA (50)', 'MACD (12, 26, 9)', 'OBV'
export function pickLabel(pick, spec, zh) {
  const name = spec ? (zh ? spec.short_zh : spec.short_en) : pick.id.toUpperCase()
  return pick.params.length ? `${name} (${pick.params.map((p) => String(Number(p))).join(', ')})` : name
}

// 'us:AAPL' | 'fut:GC' | 'crypto:BTC', or null when the text is not shaped like one (the server checks the rest)
export function cleanInst(text) {
  const m = /^(us|fut|crypto):([A-Za-z][A-Za-z0-9.-]{0,9})$/.exec(String(text || '').trim())
  if (!m) return null
  return `${m[1]}:${m[2].toUpperCase().replace(/-/g, '.')}`
}
