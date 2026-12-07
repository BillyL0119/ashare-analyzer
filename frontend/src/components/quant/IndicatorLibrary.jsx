import { useMemo, useState } from 'react'
import { fullFor, nextParams } from './deskPicks'

// The list of every indicator beside the chart: search, pick a family, read what each one measures, add it.
// `can` says whether the instrument on the chart has volume and whether that volume is money.

export default function IndicatorLibrary({ T, zh, catalogue, categories, picks, can, onAdd }) {
  const [query, setQuery] = useState('')
  const [cat, setCat] = useState('all')
  const q = query.trim().toLowerCase()
  const counts = useMemo(() => {
    const n = {}
    for (const s of catalogue) n[s.cat] = (n[s.cat] || 0) + 1
    return n
  }, [catalogue])
  const shown = useMemo(() => catalogue.filter((s) => {
    if (cat !== 'all' && s.cat !== cat) return false
    if (!q) return true
    return [s.id, s.zh, s.en, s.short_zh, s.short_en].some((t) => String(t).toLowerCase().includes(q))
  }), [catalogue, cat, q])
  const onChart = useMemo(() => new Set(picks.map((p) => p.id)), [picks])
  const full = { price: fullFor(picks, { pane: 'price' }), sub: fullFor(picks, { pane: 'sub' }) }

  return (
    <section className="qp-card dc-lib" aria-labelledby="dc-lib-title">
      <div className="qp-head">
        <h3 className="qp-h" id="dc-lib-title">{T.lib}</h3>
        <span className="qp-sub">{T.libCount(catalogue.length)}</span>
      </div>
      <div className="dc-lib-find">
        <label>
          <span className="sr-only">{T.libSearch}</span>
          <input id="dc-lib-search" type="search" value={query} placeholder={T.libSearchPh} autoComplete="off" onChange={(e) => setQuery(e.target.value.slice(0, 40))} />
        </label>
        <select value={cat} aria-label={T.lib} onChange={(e) => setCat(e.target.value)}>
          <option value="all">{T.all} ({catalogue.length})</option>
          {categories.map((c) => <option key={c.id} value={c.id}>{zh ? c.zh : c.en} ({counts[c.id] || 0})</option>)}
        </select>
      </div>
      <p className="dc-lib-limits">{T.libLimits}</p>
      {(full.price || full.sub) && <p className="dc-lib-full" role="status">{[full.price && T.libFull.overlays, full.sub && T.libFull.panes].filter(Boolean).join(zh ? '' : ' ')}</p>}
      {shown.length === 0 ? <p className="dc-lib-none">{T.libNone}</p> : (
        <ul className="dc-lib-list">
          {shown.map((s) => {
            const missing = s.volume && !can.volume ? T.libNeedVolume : s.money && !can.money ? T.libNeedMoney : null
            const params = missing ? null : nextParams(picks, s)
            const blocked = Boolean(missing) || params === null || Boolean(full[s.pane])
            return (
              <li key={s.id} data-id={s.id} className={missing ? 'is-off' : undefined}>
                <div className="top">
                  <span className="name">{zh ? s.zh : s.en}</span>
                  <button type="button" className="dc-add" disabled={blocked} onClick={() => onAdd(s, params)}
                    aria-label={`${T.libAdd} ${zh ? s.zh : s.en}`}>
                    {params === null && !missing ? T.libOn : T.libAdd}
                  </button>
                </div>
                <p className="meta">
                  <span>{T.where[s.pane]}</span>
                  {onChart.has(s.id) && <span className="on">{T.libOn}</span>}
                  {missing && <span className="off">{missing}</span>}
                </p>
                <p className="desc">{zh ? s.zh_d : s.en_d}</p>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
