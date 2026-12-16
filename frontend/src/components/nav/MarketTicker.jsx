import useQuoteApi from '../quotepage/useQuoteApi'
import { LOCALE, isNum, fmtPrice, fmtSignedPct } from '../quotepage/format'

// The US index levels in the right of the desktop nav row, on every page except the home page (which shows
// them large). A dot marks whether the regular session is open.
const STATE_LABEL = {
  regular: { en: 'Market open', zh: '美股交易中', ja: '米国株 取引中', ko: '미국 증시 거래 중', fr: 'Marché américain ouvert' },
  pre: { en: 'Pre-market', zh: '盘前', ja: 'プレマーケット', ko: '프리마켓', fr: 'Pré-ouverture' },
  post: { en: 'After hours', zh: '盘后', ja: '時間外取引', ko: '애프터마켓', fr: 'Après-clôture' },
  closed: { en: 'Market closed', zh: '美股休市', ja: '米国株 休場', ko: '미국 증시 휴장', fr: 'Marché américain fermé' },
}

// Whole indices only: the ones that do not fit drop out from the end (nav.css), so the dot travels with the first
export default function MarketTicker({ lang }) {
  const { data } = useQuoteApi('/api/us/market/overview', { ttl: 60_000, poll: 60_000 })
  const idx = data?.indices
  if (!idx?.length) return <div className="bfs-site-nav-ticker" aria-hidden="true" />
  const state = data.session?.state || 'closed'
  const labels = STATE_LABEL[state] || STATE_LABEL.closed
  const label = labels[lang] || labels.en
  return (
    <div className="bfs-site-nav-ticker" role="group" aria-label={label}>
      {idx.slice(0, 4).map((i, k) => {
        const color = !isNum(i.pct) || i.pct === 0 ? 'var(--text-muted)' : i.pct > 0 ? 'var(--green-bright)' : 'var(--red-bright)'      // the nav bar is navy in both themes: its own tokens
        return (
          <span key={i.symbol} className="bfs-tick">
            {k === 0 && <span className={`bfs-tick-dot${state === 'regular' ? ' is-live' : ''}`} title={label} />}
            <span className="n">{lang === 'zh' ? i.name_zh || i.name : i.name}</span>
            <span className="p">{fmtPrice(i.price, lang)}</span>
            <span className="c" style={{ color }}>{fmtSignedPct(i.pct, lang)}</span>
          </span>
        )
      })}
    </div>
  )
}
