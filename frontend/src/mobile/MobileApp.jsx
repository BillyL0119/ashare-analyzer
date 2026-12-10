import { Suspense, useEffect, useState } from 'react'
import { NavLink, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import './mobile.css'
import { useT } from './i18n'
import { Icon } from './icons'
import Settings from './Settings'
import Market from './tabs/Market'
import Elsewhere from './Elsewhere'
import { lazyPage } from './lazyPage'
import { PageSkeleton } from './ui'
import { warm } from '../utils/lazyRetry'
import { trackFeature, trackVisit } from '../utils/analytics'
import useAuthStore from '../store/authStore'
import useLangStore from '../store/langStore'
import useAccountSync from '../hooks/useAccountSync'

// Each page downloads on demand, files first and with retries (lazyPage)
const StockDetail = lazyPage(() => import('./tabs/StockDetail'))
const Learning = lazyPage(() => import('./tabs/Learning'))
const AITeacher = lazyPage(() => import('./tabs/AITeacher'))
const Paper = lazyPage(() => import('./tabs/Paper'))
const TimeMachine = lazyPage(() => import('./tabs/TimeMachine'))
const Cases = lazyPage(() => import('./tabs/Cases'))
const Diagrams = lazyPage(() => import('./tabs/Diagrams'))
const Governor = lazyPage(() => import('./tabs/Governor'))
const Classes = lazyPage(() => import('./tabs/Classes'))
const Quant = lazyPage(() => import('./tabs/Quant'))   // admin-only research desk, simple mode
const JournalPage = lazyPage(() => import('../components/journal/JournalPage'))   // admin's own trades (same page as desktop)
const AlertsPage = lazyPage(() => import('../components/alerts/AlertsPage'))     // price alerts (same page as desktop)

// Once the first page has settled, the files of the pages most visitors open next are downloaded in the
// background: a stock page and its chart first (a tap on a stock is what the home page is for), then the other
// tabs. A tap then opens from the browser's cache. One file set at a time and at low priority, so the page's own
// requests are not held up. Not done when the phone asks for less data, reports a 2G connection, or needed more
// than 6 s to get this far (a poor connection: the pages then download when asked for, with retries).
const NEXT_PAGES = [
  () => warm(() => import('./tabs/StockDetail')),
  () => warm(() => import('../lib/echarts')),
  () => warm(() => import('./tabs/Paper')),
  () => warm(() => import('./tabs/Learning')),
  () => warm(() => import('./tabs/AITeacher')),
]
function useWarmNextPages() {
  useEffect(() => {
    const net = navigator.connection
    if (net?.saveData || /(^|-)2g$/.test(net?.effectiveType || '') || performance.now() > 6000) return undefined
    let stopped = false
    const timer = setTimeout(async () => {
      for (const job of NEXT_PAGES) {
        if (stopped || !(await job())) return        // a download failed: the connection is poor, leave it alone
      }
    }, 2500)
    return () => { stopped = true; clearTimeout(timer) }
  }, [])
}

// Tab titles, the same wording as the desktop site (a stock page sets its own)
const TITLES = {
  zh: {
    analysis: 'BestFriendStock | 免费美股A股分析 · AI智能投资 · 模拟炒股 · 经济学学习',
    study: 'BestFriendStock | 经济学学习中心 - A-Level IB AP IGCSE 与美股入门',
    paper_trading: 'BestFriendStock | 模拟炒股 - 用虚拟资金练习美股与A股交易',
    ai_tutor: 'BestFriendStock | AI经济学老师 - 免费AI经济学与股票辅导',
    time_machine: 'BestFriendStock | 历史穿越交易 - 回到2008金融危机、2020疫情暴跌、2015股灾做投资决定',
    cases: 'BestFriendStock | 经济学案例库 - IB、A-Level、AP 论文可用的真实新闻案例',
    diagrams: 'BestFriendStock | 经济学图表实验室 - 可拖动的供求、AD-AS、外部性、汇率、关税图',
    governor: 'BestFriendStock | 当一次美联储主席 - 回到2021通胀、1979沃尔克、2007金融危机决定利率',
    class: 'BestFriendStock | 班级 - 老师布置作业、查看全班模拟交易与学习进度',
  },
  en: {
    analysis: 'Best Friend Stock | Free US & China Stock Analysis, Paper Trading and Economics',
    study: 'Best Friend Stock | Economics Study Center: A-Level, IB, AP, IGCSE',
    paper_trading: 'Best Friend Stock | Paper Trading with US$100,000 of Virtual Cash',
    ai_tutor: 'Best Friend Stock | AI Economics Teacher',
    time_machine: 'Best Friend Stock | History Time Machine: Trade Through 2008, 2020 and 2022',
    cases: 'Best Friend Stock | Economics Case Library: Real-World Examples for IB, A-Level and AP Essays',
    diagrams: 'Best Friend Stock | Economics Diagram Lab: Interactive Supply and Demand, AD-AS and More',
    governor: 'Best Friend Stock | Be the Fed Chair: Set Interest Rates Through 2021, 1979 and 2007',
    class: 'Best Friend Stock | Classes: Assignments and Progress for Economics Teachers',
  },
}

function TabBar() {
  const t = useT()
  const tabs = [
    { to: '/', end: true, label: t('行情'), icon: Icon.chart },
    { to: '/study', label: t('学习中心'), icon: Icon.book },
    { to: '/ai-teacher', label: t('AI老师'), icon: Icon.spark },
    { to: '/paper', label: t('模拟盘'), icon: Icon.coin },
  ]
  return (
    <nav className="m-tabbar" role="tablist">
      {tabs.map((x) => (
        <NavLink key={x.to} to={x.to} end={x.end} className="m-tab" role="tab">{x.icon}<span>{x.label}</span></NavLink>
      ))}
    </nav>
  )
}

export default function MobileApp() {
  const [settings, setSettings] = useState(false)
  // Signed-in sessions (from either UI) carry over: paper trading uses the same account as the desktop site
  useEffect(() => {
    let cleanup
    useAuthStore.getState().init().then((fn) => { cleanup = fn })
    return () => { cleanup?.() }
  }, [])
  useWarmNextPages()
  const loc = useLocation()
  const inStock = loc.pathname.startsWith('/stock/')
  const fullScreen = inStock || /^\/study\/.+/.test(loc.pathname)

  useEffect(() => {
    document.documentElement.classList.add('m-root')
    trackVisit('home')
    return () => document.documentElement.classList.remove('m-root')
  }, [])

  // Same feature names the desktop site reports, so both UIs show up in one usage chart.
  const section = loc.pathname === '/' ? 'analysis' : loc.pathname.startsWith('/study') ? 'study' : loc.pathname === '/paper' ? 'paper_trading' : loc.pathname === '/time-machine' ? 'time_machine' : loc.pathname.startsWith('/cases') ? 'cases' : loc.pathname === '/diagrams' ? 'diagrams' : loc.pathname === '/governor' ? 'governor' : loc.pathname.startsWith('/class') ? 'class' : loc.pathname === '/ai-teacher' ? 'ai_tutor' : null
  useEffect(() => { if (section) trackFeature(section) }, [section])
  const lang = useLangStore((st) => st.lang)
  useAccountSync(lang)
  useEffect(() => {
    const open = () => setSettings(true)
    window.addEventListener('bfs:open-auth', open)
    return () => window.removeEventListener('bfs:open-auth', open)
  }, [])
  const casePage = /^\/cases\/./.test(loc.pathname)   // a case's own page sets its title (CasesPage)
  useEffect(() => {
    if (section && !casePage) document.title = (lang === 'zh' ? TITLES.zh : TITLES.en)[section]
  }, [section, lang, casePage])

  return (
    <div className="m-app">
      <Suspense fallback={<div className="m-scroll"><PageSkeleton /></div>}>
        <Routes>
          <Route path="/" element={<Page><Market onSettings={() => setSettings(true)} /></Page>} />
          <Route path="/stock/:market/:code" element={<Page bare><StockDetail frame={StockFrame} waiting={<StockFrame><PageSkeleton /></StockFrame>} /></Page>} />
          <Route path="/study/*" element={<Page bare={fullScreen}><Learning /></Page>} />
          <Route path="/ai-teacher" element={<AITeacher />} />
          <Route path="/paper" element={<Page><Paper /></Page>} />
          <Route path="/time-machine" element={<Page><TimeMachine /></Page>} />
          <Route path="/cases" element={<Page><Cases /></Page>} />
          <Route path="/cases/:id" element={<Page><Cases /></Page>} />
          <Route path="/diagrams" element={<Page><Diagrams /></Page>} />
          <Route path="/governor" element={<Page><Governor /></Page>} />
          <Route path="/class" element={<Page><Classes /></Page>} />
          <Route path="/class/:code" element={<Page><Classes /></Page>} />
          <Route path="/admin/quant" element={<Page><Quant /></Page>} />
          <Route path="/admin/journal" element={<Page><div className="m-journal"><JournalPage lang={lang} onOpenAuth={() => setSettings(true)} /></div></Page>} />
          <Route path="/alerts" element={<Page><AlertsPage lang={lang} phone /></Page>} />
          <Route path="*" element={<div className="m-scroll"><Elsewhere /></div>} />
        </Routes>
      </Suspense>
      {!inStock && <TabBar />}
      {settings && <Settings onClose={() => setSettings(false)} />}
    </div>
  )
}

// The stock page has no tab bar: while its files download, and if they do not arrive, the way back stays on screen
function StockFrame({ children }) {
  const nav = useNavigate()
  const t = useT()
  return (
    <>
      <div className="m-nav">
        <button className="m-iconbtn" onClick={() => (window.history.length > 1 ? nav(-1) : nav('/'))} aria-label={t('返回')}>{Icon.back}</button>
      </div>
      {children}
    </>
  )
}

function Page({ children, bare }) {
  return <div className={'m-scroll' + (bare ? ' m-no-tabbar' : '')} key={useLocation().pathname}>{children}</div>
}
