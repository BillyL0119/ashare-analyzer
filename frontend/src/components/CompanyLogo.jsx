import { useEffect, useState } from 'react'
import './companyLogo.css'

// A company's logo in a small light square, next to its ticker. US stocks only for now: the logos are free-licence
// files from Wikimedia Commons, built by backend/tools/build_logos.py into /logos/us/<TICKER>.png. The lists of
// tickers that have one (/logos/us/index.json: `tickers` square, `wide` word marks) are fetched once.
//   wide         where there is room (the quote page header): show the company's word mark when it has no square logo
//   placeholder  false: show nothing when there is no logo (default: the first letter, so list rows keep their shape)

let known = null            // { square: Set, wide: Set } once loaded
let loading = null

function loadIndex() {
  if (!loading) {
    loading = fetch('/logos/us/index.json')
      .then((r) => (r.ok ? r.json() : {}))
      .then((j) => { known = { square: new Set(j.tickers || []), wide: new Set(j.wide || []) }; return known })
      .catch(() => { known = { square: new Set(), wide: new Set() }; return known })
  }
  return loading
}

export default function CompanyLogo({ symbol, market = 'us', size = 22, className = '', wide = false, placeholder = true }) {
  const [, setReady] = useState(known != null)
  const [broken, setBroken] = useState(false)
  useEffect(() => {
    if (known == null) {
      let live = true
      loadIndex().then(() => { if (live) setReady(true) })
      return () => { live = false }
    }
    return undefined
  }, [])
  const sym = String(symbol || '').toUpperCase()
  const style = { width: size, height: size, fontSize: Math.round(size * 0.5) }
  if (market === 'us' && known && !broken) {
    if (known.square.has(sym)) {
      return (
        <img className={`co-logo ${className}`} src={`/logos/us/${encodeURIComponent(sym)}.png`} alt="" width={size} height={size}
          loading="lazy" decoding="async" style={style} onError={() => setBroken(true)} />
      )
    }
    if (wide && known.wide.has(sym)) {
      const h = Math.round(size * 0.78)
      return (
        <img className={`co-logo-wide ${className}`} src={`/logos/us/wide/${encodeURIComponent(sym)}.png`} alt="" height={h}
          loading="lazy" decoding="async" style={{ height: h, maxWidth: size * 6 }} onError={() => setBroken(true)} />
      )
    }
  }
  if (!placeholder) return null
  if (market === 'us' && known == null) return <span className={`co-logo is-blank ${className}`} style={style} aria-hidden="true" />
  return <span className={`co-logo is-letter ${className}`} style={style} aria-hidden="true">{sym.replace(/[^A-Z0-9]/g, '').charAt(0) || '·'}</span>
}
