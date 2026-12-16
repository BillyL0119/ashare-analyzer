import { useMobile } from '../hooks/useMobile'

// The credits and the data sources, in the reader's language (Japanese, Korean and French readers used to get English)
const CREDITS = {
  zh: ['由两名高中生 Billy 和 Frank 合作开发 · 仅供学习用途', '数据来源：腾讯财经 · 纳斯达克 · 新浪财经 · AkShare'],
  en: ['Built by two high school students, Billy and Frank · For educational use only', 'Data: Tencent Finance · Nasdaq · Sina Finance · AkShare'],
  ja: ['高校生の Billy と Frank の2人が開発 · 学習用です', 'データ: Tencent Finance · Nasdaq · Sina Finance · AkShare'],
  ko: ['고등학생 Billy와 Frank 두 사람이 만들었습니다 · 학습용입니다', '데이터: Tencent Finance · Nasdaq · Sina Finance · AkShare'],
  fr: ['Créé par deux lycéens, Billy et Frank · Usage pédagogique uniquement', 'Données: Tencent Finance · Nasdaq · Sina Finance · AkShare'],
}

// Bottom of the home page. The site introduces itself once, at the top (nav/StartHere); down here
// only the credits and data sources.
export default function MarketOverview({ lang }) {
  const [made, data] = CREDITS[lang] || CREDITS.en
  const isMobile = useMobile()
  return (
    <p style={{ fontSize: 13, color: 'var(--text-muted)', lineHeight: 1.7, margin: 0, padding: isMobile ? '24px 0' : '32px 0' }}>
      {made}
      <br />
      {data}
    </p>
  )
}
