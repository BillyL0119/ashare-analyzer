import { T } from '../../i18n/translations'
import tmStrings from '../timemachine/tmStrings'
import casesStrings from '../cases/casesStrings'
import diagramNav from '../diagrams/diagramNav'
import governorStrings from '../governor/governorStrings'
import classStrings from '../classes/classStrings'
import factorStrings from '../factors/factorStrings'
import trainStrings from '../train/trainStrings'

// The desktop site's sections, split the same way as the phone tabs (行情 / 学习 / AI老师 / 模拟盘):
// the Fed chair game sits with economics, the time machine with trading. Classes get their own entry
// for teachers, and universities and careers theirs. Items are App.jsx tab keys (see TAB_PATHS).
export const SECTIONS = [
  { key: 'markets',  items: ['analysis', 'screener', 'heatmap', 'news', 'macro', 'factors', 'bank_views'] },
  { key: 'practice', items: ['paper', 'time_machine', 'kline_training'] },
  { key: 'learn',    items: ['study', 'cases', 'diagrams', 'governor', 'ai_teacher'] },
  { key: 'class',    items: ['class'] },
  { key: 'future',   items: ['universities', 'career'] },
]

// Line icon for each page (components/Icon.jsx)
export const ICONS = {
  analysis: 'chart', screener: 'filter', heatmap: 'grid', news: 'news', macro: 'calendar', factors: 'curves', bank_views: 'quote',
  paper: 'cash', time_machine: 'clock', kline_training: 'candles', study: 'book', cases: 'file', diagrams: 'curves', governor: 'landmark',
  ai_teacher: 'tutor', class: 'users', universities: 'globe', career: 'briefcase',
}

// Each page keeps the name it already has in its own strings
export function itemLabel(key, lang) {
  const t = T[lang] || T.en
  switch (key) {
    case 'analysis':     return t.tabAnalysis
    case 'screener':     return t.tabScreener
    case 'heatmap':      return t.tabHeatmap
    case 'news':         return t.tabNews
    case 'macro':        return t.tabMacro
    case 'factors':      return factorStrings(lang).nav
    case 'bank_views':   return t.tabBankViews
    case 'paper':        return t.tabPaper
    case 'time_machine': return tmStrings(lang).nav
    case 'kline_training': return trainStrings(lang).nav
    case 'study':        return t.tabStudy
    case 'cases':        return casesStrings(lang).nav
    case 'diagrams':     return diagramNav(lang).nav
    case 'governor':     return governorStrings(lang).nav
    case 'ai_teacher':   return t.navAITutor
    case 'class':        return classStrings(lang).nav
    case 'universities': return t.tabUniversities
    case 'career':       return t.tabCareer
    default:             return key
  }
}

export function sectionOf(tab) {
  return SECTIONS.find((s) => s.items.includes(tab))?.key || null
}
