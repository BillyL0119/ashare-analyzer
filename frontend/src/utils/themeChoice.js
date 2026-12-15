// Which theme to show.
//   A reader who picked one keeps it (localStorage bfs_theme_choice: 'dark', 'light', or 'system' = follow this
//   device).
//   A reader who never picked: on a phone the device's own light/dark setting decides, as in the iOS app, and the
//   page follows when that setting changes (the switch at sunset); on a computer or tablet it is dark, the look
//   the site was designed in first.
// The same rule is written out once more in index.html, where it runs before the first paint: keep the two alike
// (themeChoice.test.js runs that copy against this one).
import { parseUserAgent } from './device.js'

export const THEME_KEY = 'bfs_theme_choice'
// Until 2026-12-14 the theme was kept under 'bfs_theme' and written there on EVERY visit, 'dark' unless the reader
// had switched: a 'dark' found there says nothing about the reader, so it is not read. A 'light' there was always
// switched to by hand (the default was dark) and still counts as the reader's choice.
export const OLD_KEY = 'bfs_theme'
const CHOICES = ['system', 'light', 'dark']

/** Phones follow the device until the reader chooses; everything else starts dark. */
export const defaultChoice = (ua = '') => (parseUserAgent(ua).phone ? 'system' : 'dark')

/** What applies now: the saved choice, else the default for this kind of device. */
export function readChoice(storage, ua = '') {
  let saved = null, old = null
  try { saved = storage.getItem(THEME_KEY); old = storage.getItem(OLD_KEY) } catch { /* storage blocked */ }
  if (CHOICES.includes(saved)) return saved
  return old === 'light' ? 'light' : defaultChoice(ua)
}

/** Remember a choice on this device. Returns the choice as kept ('system' | 'light' | 'dark'). */
export function writeChoice(storage, choice) {
  const kept = CHOICES.includes(choice) ? choice : 'system'
  try { storage.setItem(THEME_KEY, kept) } catch { /* storage blocked: the choice lasts for this visit */ }
  return kept
}

/** The theme on screen for a choice. A browser that reports no setting counts as dark. */
export const themeFor = (choice, deviceIsLight) => (choice === 'light' || choice === 'dark' ? choice : deviceIsLight ? 'light' : 'dark')
