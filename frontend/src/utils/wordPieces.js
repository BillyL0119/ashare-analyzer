// Chinese is written without spaces, so a browser may end a line anywhere, also inside a word (了|解, 分|散).
// For a line set large, like the day's quote, that reads badly. wordPieces() cuts the text into pieces that belong
// together; the caller draws each piece as a run that cannot be split (white-space: nowrap), so a line can only
// end between pieces. Gluing more than needed never splits a word, it only makes lines end less evenly, so when
// in doubt the rules below glue.
//   - Words come from the browser's own dictionary (Intl.Segmenter).
//   - Punctuation stays with its word, as Chinese typesetting wants: closing marks with the word before, opening
//     marks with the word after. A number keeps its unit (10年, 20%).
//   - The dictionary leaves some words as single characters (买|入, 仓|位, 美联|储): characters that stand alone
//     next to each other stay together, and a lone character joins a neighbour. Words like 的 了 者 lean on what
//     came before, words like 不 在 把 on what follows; any other lone character joins both neighbouring words when
//     the piece stays short, else the shorter one (如果我|失败了).
//   - Spaces come back as pieces of their own (a space inside an unbreakable run would stop a line ending there).
// A browser without Intl.Segmenter (Safari before 14.1, Firefox before 125) gets the text back whole: as before.
const OPENING = /^[“‘（「『《〈【〔［｛([{]+$/
const STRAIGHT = /^['"]+$/
const SPACE = /^\s+$/
const HAN = /^\p{Script=Han}$/u
const NUMBER = /^[\p{N}][\p{N}.,]*$/u
const FORWARD = new Set([...'不没未无非别很最更太就才都也还再又只将会能要被把从向对在于与和或但而若当到这那每第两一是'])
const BACK = new Set([...'的地得了着过者们性化家员率度式型感界线时后前中里内外上下吧吗呢啊年月日个次倍元岁'])
// a word that completes the verb before it (跨|过去, 站|起来): a lone verb goes with it
const COMPLEMENT = /^(过去|过来|起来|下去|下来|出来|出去|进来|进去|上来|上去|回来|回去|到了|完了|好了|掉了|住了|下了)/
const MAX = 5              // a piece made by the "lone character" rules does not grow past this many characters
// Words the dictionary cuts wrongly next to certain neighbours (和美|联|储 reads "harmonious" + two characters;
// 是次|要 reads the Cantonese "this time"; 都始|于, 另一|个人): found by printing every daily quote's pieces
const NAMES = ['美联储', '美股', '美元', '标普', '道琼斯', '纳斯达克', '华尔街', '巴菲特', '伯克希尔', '芒格', '市盈率',
  '次要', '始于', '多于', '另一个', '远胜于', '意识到', '行动', '始终如一', '绰绰有余']
let segmenter

const len = (s) => [...s].length

function kinds(text) {
  const out = []
  let quoteOpen = false
  for (const { segment: t, isWordLike } of segmenter.segment(text)) {
    let kind
    if (SPACE.test(t)) kind = 'space'
    else if (isWordLike) kind = HAN.test(t) ? 'one' : NUMBER.test(t) ? 'number' : 'word'
    else if (STRAIGHT.test(t)) { kind = quoteOpen ? 'close' : 'open'; quoteOpen = !quoteOpen }
    else kind = OPENING.test(t) ? 'open' : 'close'
    out.push({ t, kind })
  }
  return out
}

export function wordPieces(text) {
  if (typeof text !== 'string' || !text) return []
  if (segmenter === undefined) {
    try { segmenter = new Intl.Segmenter('zh', { granularity: 'word' }) } catch { segmenter = null }
  }
  if (!segmenter) return [text]
  const seg = kinds(text)
  const n = seg.length
  // join[i]: may a line NOT end between seg[i] and seg[i + 1]? 'hard' = never, 'soft' = glued by a guess
  const join = new Array(Math.max(n - 1, 0)).fill(null)
  const wordy = (s) => s && (s.kind === 'word' || s.kind === 'number')
  for (let i = 0; i < n - 1; i++) {
    const a = seg[i], b = seg[i + 1]
    if (a.kind === 'space' || b.kind === 'space') join[i] = false
    else if (b.kind === 'close' || a.kind === 'open') join[i] = 'hard'
    else if (b.kind === 'open' || a.kind === 'close') join[i] = false
    else if (a.kind === 'number' && (b.kind === 'one' || (b.kind === 'word' && HAN.test(b.t[0])))) join[i] = 'hard'   // 10年, 7英尺
    // two characters standing alone side by side are probably one word the dictionary did not know (买|入, 仓|位),
    // unless one of them is a little word that leans away (是|将, 钱|从, 的|人)
    else if (a.kind === 'one' && b.kind === 'one') join[i] = FORWARD.has(b.t) || BACK.has(a.t) ? null : 'hard'
    else if (a.kind !== 'one' && b.kind !== 'one') join[i] = false                    // two words
    // else: a lone character next to a word, decided below
  }
  // a known name is never cut
  const endsAt = []
  for (let i = 0, at = 0; i < n; i++) endsAt.push((at += seg[i].t.length))
  for (const name of NAMES) {
    for (let from = text.indexOf(name); from >= 0; from = text.indexOf(name, from + 1)) {
      for (let i = 0; i < n - 1; i++) if (endsAt[i] > from && endsAt[i] < from + name.length) join[i] = 'hard'
    }
  }
  // Each run of lone characters held together above: lean back, lean forward, or join a neighbour
  for (let i = 0; i < n; ) {
    if (seg[i].kind !== 'one') { i++; continue }
    let j = i
    while (j + 1 < n && seg[j + 1].kind === 'one' && join[j] === 'hard') j++
    const run = seg.slice(i, j + 1).map((s) => s.t).join('')
    const left = i > 0 && join[i - 1] === null ? i - 1 : -1          // the boundary before the run, if undecided
    const right = j < n - 1 && join[j] === null ? j : -1             // the boundary after it
    let glued = false
    if (left >= 0 && BACK.has(run[0])) { join[left] = 'soft'; glued = true }
    if (right >= 0 && FORWARD.has(run[run.length - 1])) { join[right] = 'soft'; glued = true }
    if (right >= 0 && COMPLEMENT.test(seg[j + 1].t)) {
      join[right] = 'soft'; glued = true
      if (j - i >= 2) join[j - 1] = false         // only the verb goes with it: 横杆|跨过去, not 横杆跨过去
    }
    if (!glued && run.length === 1) {
      // the length of the neighbour it may join: a word counts its characters, a lone character 1, none: never
      const before = left < 0 ? Infinity : wordy(seg[i - 1]) ? len(seg[i - 1].t) : 1
      const after = right < 0 ? Infinity : wordy(seg[j + 1]) ? len(seg[j + 1].t) : 1
      if (wordy(seg[i - 1]) && wordy(seg[j + 1]) && before + 1 + after <= MAX - 1) { join[left] = 'soft'; join[right] = 'soft' }
      else if (before <= after && before < Infinity) join[left] = 'soft'       // also before a comma: 最好的事，
      else if (after < Infinity) join[right] = 'soft'
    }
    i = j + 1
  }
  // Pieces; a guessed join that would make a piece too long is dropped (a hard one never is)
  const out = []
  const hanCount = (s) => [...s].filter((c) => HAN.test(c) || /\p{N}/u.test(c)).length
  let cur = seg.length ? seg[0].t : ''
  let softAt = -1                                   // where in `cur` the last guessed join happened
  for (let i = 0; i < n - 1; i++) {
    const next = seg[i + 1].t
    if (join[i] === 'hard') { cur += next; continue }
    if (join[i] === 'soft') {
      if (hanCount(cur) + hanCount(next) <= MAX) { softAt = cur.length; cur += next; continue }
      // too long, and a lone character (的, 了) would start a line on its own: it takes the part after the
      // last guessed join instead (都始于|尝试的|决定, not 都始于尝试|的|决定)
      if (seg[i + 1].kind === 'one' && softAt > 0 && hanCount(cur.slice(softAt)) + hanCount(next) <= MAX) {
        out.push(cur.slice(0, softAt)); cur = cur.slice(softAt) + next; softAt = -1; continue
      }
    }
    out.push(cur); cur = next; softAt = -1
  }
  if (cur) out.push(cur)
  return out
}

/** Is this piece short enough to be kept on one line? Six characters fit the narrowest quote column there is (the
 *  memorial block on a 320px phone holds about six); anything longer may still wrap inside. */
export const keepsTogether = (piece) => !SPACE.test(piece) && len(piece) <= 6
