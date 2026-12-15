import { create } from 'zustand'
import { readChoice, writeChoice, themeFor } from '../utils/themeChoice'

// The device's own light/dark setting: what "follow the system" shows (a phone's default, see utils/themeChoice.js).
const device = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(prefers-color-scheme: light)') : null
const deviceIsLight = () => !!(device && device.matches)

function show(theme) {
  const doc = document.documentElement
  if (doc.getAttribute('data-theme') === theme) return
  doc.setAttribute('data-theme', theme)
  window.dispatchEvent(new Event('themechange'))     // charts that draw with theme colours listen for this
}

// With site data blocked (Safari's "Block All Cookies"), even reading window.localStorage throws
const storage = (() => { try { return window.localStorage } catch { return null } })()

// index.html has already set the theme before the first paint, by the same rule; this is the same answer again
const firstChoice = readChoice(storage, navigator.userAgent)
const firstTheme = themeFor(firstChoice, deviceIsLight())
show(firstTheme)

const useThemeStore = create((set, get) => ({
  theme: firstTheme,       // what is on screen: 'dark' | 'light'
  choice: firstChoice,     // what applies: 'system' (follow the device) | 'dark' | 'light'
  // The reader chooses; it is remembered on this device. (Also used when a signed-in account brings its choice.)
  setTheme: (next) => {
    const choice = writeChoice(storage, next)
    const theme = themeFor(choice, deviceIsLight())
    show(theme)
    set({ choice, theme })
  },
  toggleTheme: () => get().setTheme(get().theme === 'dark' ? 'light' : 'dark'),
}))

// The device switched (sunset, Control Centre): follow it when the choice is "system"
function deviceChanged() {
  if (useThemeStore.getState().choice !== 'system') return
  const theme = themeFor('system', deviceIsLight())
  show(theme)
  useThemeStore.setState({ theme })
}
if (device) {
  if (device.addEventListener) device.addEventListener('change', deviceChanged)
  else if (device.addListener) device.addListener(deviceChanged)     // Safari before 14
}

export default useThemeStore
