import { useEffect, useState } from 'react'
import './companyLogo.css'

// A company's logo in a small light square, next to its ticker. US stocks only for now: the logos are free-licence
// files from Wikimedia Commons, built by backend/tools/build_logos.py into /logos/us/<TICKER>.png. The list of
// tickers that have one (/logos/us/index.json) is fetched once; a ticker without a logo shows its first letter, so
// rows keep the same shape either way.

let known = null            // Set of tickers with a logo, once loaded
let loading = null

function loadIndex() {
  if (!loading) {
    loading = fetch('/logos/us/index.json')
      .then((r) => (r.ok ? r.json() : { tickers: [] }))
      .then((j) => { known = new Set(j.tickers || []); return known })
      .catch(() => { known = new Set(); return known })
  }
  return loading
}

export default function CompanyLogo({ symbol, market = 'us', size = 22, className = '' }) {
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
  if (market === 'us' && known?.has(sym) && !broken) {
    return (
      <img className={`co-logo ${className}`} src={`/logos/us/${encodeURIComponent(sym)}.png`} alt="" width={size} height={size}
        loading="lazy" decoding="async" style={style} onError={() => setBroken(true)} />
    )
  }
  return <span className={`co-logo is-letter ${className}`} style={style} aria-hidden="true">{sym.replace(/[^A-Z0-9]/g, '').charAt(0) || '·'}</span>
}
