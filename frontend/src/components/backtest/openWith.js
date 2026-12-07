// A one-off hand-over to the back-test tab: another page (the paper desk's "build a rule" link) says which strategy
// the tab should open on, then navigates to a stock's back-test. Read, not consumed: React may run an initialiser
// twice, so the note simply expires after a few seconds.
let note = null

export const openBacktestWith = (strategy) => { note = { strategy, at: Date.now() } }
export const backtestOpensWith = () => (note && Date.now() - note.at < 5000 ? note.strategy : null)
