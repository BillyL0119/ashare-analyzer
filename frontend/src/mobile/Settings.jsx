import useLangStore, { rememberLang } from '../store/langStore'
import useThemeStore from '../store/themeStore'
import { setUIOverride, inAppName } from '../utils/device'
import { freshLoad } from '../utils/chunkReload'
import { useT, SUPPORTED_LANGS } from './i18n'
import { Segment } from './ui'
import { useState } from 'react'
import useAuthStore from '../store/authStore'
import AuthModal from '../components/AuthModal'
import { useNavigate } from 'react-router-dom'

// A signed-in reader's language is kept in the account and in this cookie, which the next page load reads before a
// saved choice (store/langStore.js); the full site writes it the same way (App.jsx).
const writeLangHint = (code) => { try { document.cookie = `bfs_lang_hint=${code}; path=/; max-age=31536000; SameSite=Lax` } catch { /* no cookies */ } }
const clearLangHint = () => { try { document.cookie = 'bfs_lang_hint=; path=/; max-age=0; SameSite=Lax' } catch { /* no cookies */ } }

// After a language pick: signed in, the account and the cookie follow it, as on the full site; before, the cookie
// still held the account's old language and the next page came back in it. Signed out, a cookie left behind (by a
// sign-out before the phone cleared it, or a session that ran out) would do the same, so it goes. A pick made while
// the sign-in is still loading is applied once it has loaded, with the language picked last.
let waitingForAuth = false
function followPick() {
  const auth = useAuthStore.getState()
  if (auth.loading) {
    if (!waitingForAuth) {
      waitingForAuth = true
      const stop = useAuthStore.subscribe((s) => { if (!s.loading) { stop(); waitingForAuth = false; followPick() } })
    }
    return
  }
  const code = useLangStore.getState().lang
  if (auth.user) { auth.setLangPreference(code); writeLangHint(code) } else clearLangHint()
}

export default function Settings({ onClose }) {
  const t = useT()
  const { lang, setLang } = useLangStore()
  const { choice, setTheme } = useThemeStore()
  const { user, setThemePreference } = useAuthStore()
  const inApp = inAppName()
  // like the full site's switch: a signed-in reader's choice goes to the account too, so the two never disagree
  const changeTheme = (next) => { setTheme(next); if (user) setThemePreference(next) }

  const changeLang = (code) => { setLang(code); rememberLang(code); followPick() }
  const desktop = () => { setUIOverride('desktop'); freshLoad() }

  return (
    <div className="m-sheet-back" onClick={onClose}>
      <div className="m-sheet" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
        <div className="m-grabber" />
        <div className="m-stack" style={{ gap: 20 }}>
          <div style={{ textAlign: 'center' }}>
            <b style={{ fontSize: 20 }}>Best Friend Stock</b>
            <div className="m-label" style={{ marginTop: 4 }}>{t('Best Friend Stock · 版本 1.0')}</div>
          </div>
          <div>
            <div className="m-sec"><span>{t('外观')}</span></div>
            <Segment full value={choice} onChange={changeTheme}
              options={[{ value: 'system', label: t('跟随系统') }, { value: 'light', label: t('浅色') }, { value: 'dark', label: t('深色') }]} />
          </div>
          <div>
            <div className="m-sec"><span>{t('语言')}</span></div>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: 8 }}>
              {SUPPORTED_LANGS.map((l) => (
                <button key={l.code} aria-pressed={lang === l.code} onClick={() => changeLang(l.code)}
                  style={{ padding: '10px 4px', borderRadius: 999, fontWeight: 600, fontSize: 14,
                    background: lang === l.code ? 'var(--accent-fill)' : 'var(--surface-hi)', color: lang === l.code ? '#fff' : 'var(--text)' }}>{l.label}</button>
              ))}
            </div>
          </div>
          <Account lang={lang} onClose={onClose} />
          {inApp && <div className="m-tile m-muted" style={{ fontSize: 12.5 }}>{t('在 App 内置浏览器中打开')} · {t('用系统浏览器打开')} ↗</div>}
          <button className="m-btn ghost" onClick={desktop}>{t('切换到电脑版')}</button>
          <div className="m-card">
            <b style={{ fontSize: 14 }}>{t('免责声明')}</b>
            <p className="m-muted" style={{ fontSize: 12.5, margin: '6px 0 0' }}>{t('本应用仅供学习和教育目的，不构成投资、财务、税务或法律建议，也不是买卖任何证券的推荐。开发者不是持牌投资顾问，可能持有 App 中出现的股票。评分、信号和区间都是程序按公开数据算出来的，对所有人都一样，没有考虑你的个人情况。行情数据可能有延迟或错误。AI 内容由 AI 生成，可能出错。投资有风险，可能亏掉本金。')}</p>
          </div>
          <button className="m-btn" onClick={onClose}>{t('关闭')}</button>
        </div>
      </div>
    </div>
  )
}

// Sign in to share the paper trading account (and saved settings) with the desktop site
function Account({ lang, onClose }) {
  const t = useT()
  const { user, role, signOut } = useAuthStore()
  const navigate = useNavigate()
  const [open, setOpen] = useState(false)
  return (
    <div>
      <div className="m-sec"><span>{t('账户')}</span></div>
      <div className="m-card" style={{ display: 'grid', gap: 10 }}>
        {user ? (
          <>
            <span style={{ fontSize: 14, overflow: 'hidden', textOverflow: 'ellipsis' }}>{user.email}</span>
            {role === 'admin' && (
              <button className="m-btn" onClick={() => { onClose(); navigate('/admin/quant') }}>
                {lang === 'zh' ? '量化研究台（管理员）' : 'Quant desk (admin)'}
              </button>
            )}
            {role === 'admin' && (
              // not a phone-UI page: a full load lets the site open it in its responsive desktop layout
              <button className="m-btn ghost" onClick={() => { onClose(); navigate('/admin/journal') }}>
                {lang === 'zh' ? '我的投资记录（管理员）' : 'My investing journal (admin)'}
              </button>
            )}
            {/* the account's language goes with it, as on the full site (App.jsx) */}
            <button className="m-btn ghost" onClick={() => { clearLangHint(); signOut() }}>{t('退出登录')}</button>
          </>
        ) : (
          <>
            <span className="m-muted" style={{ fontSize: 13, lineHeight: 1.5 }}>{t('登录后，模拟盘账户在手机和电脑上同步。')}</span>
            <button className="m-btn" onClick={() => setOpen(true)}>{t('登录 / 注册')}</button>
          </>
        )}
      </div>
      <AuthModal open={open} onClose={() => setOpen(false)} lang={lang} />
    </div>
  )
}
