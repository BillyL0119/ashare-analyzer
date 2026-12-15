import test from 'node:test'
import assert from 'node:assert/strict'
import { wordPieces, keepsTogether } from './wordPieces.js'

test('the pieces put together are the text, unchanged', () => {
  for (const q of [
    '只有当投资者不了解自己在做什么时，才需要广泛分散投资。',
    '别人贪婪时我恐惧，别人恐惧时我贪婪。',
    '他说：“价格是你付出的，价值是你得到的。”',
    '我们的 CEO 说 2026 年会更好……但愿如此——拭目以待！',
    'Risk comes from not knowing what you are doing.',
    '',
  ]) assert.equal(wordPieces(q).join(''), q)
})

// the places where a line may end: after each piece
const ends = (pieces) => { const at = new Set(); let n = 0; for (const p of pieces) at.add((n += p.length)); return at }
const whole = (text, word) => { const i = text.indexOf(word); const at = ends(wordPieces(text)); return [...word].every((_, k) => k === 0 || !at.has(i + k)) }

test('words stay whole: the two breaks that looked wrong on the home page cannot happen', () => {
  const q = '只有当投资者不了解自己在做什么时，才需要广泛分散投资。'
  for (const w of ['了解', '分散', '什么', '投资者', '投资。']) assert.ok(whole(q, w), `${w}: ${wordPieces(q).join('|')}`)
})

test('words the dictionary leaves in single characters stay whole too', () => {
  for (const [q, w] of [['以合理的价格买入一家出色的公司', '买入'], ['既能判断正确又能坚守仓位的人是罕见的。', '仓位'],
    ['付出多于索取，你就会永远绰绰有余。', '绰绰'], ['短期内，市场是一台投票机；长期来看，它是一台称重机。', '称重机'],
    ['不要和美联储对抗。', '美联储'], ['我不会去跨越7英尺高的横杆，我会找那些1英尺高的横杆跨过去。', '7英尺'],
    ['我不会去跨越7英尺高的横杆，我会找那些1英尺高的横杆跨过去。', '跨过去'],
    // words the dictionary itself cuts wrongly next to these neighbours (found by printing every daily quote's pieces)
    ['以合理的价格买入一家出色的公司，远胜于以出色的价格买入一家平庸的公司。', '远胜于'],
    ['个人投资者应始终如一地作为投资者而非投机者行事。', '始终如一'],
    ['成功交易者的目标是做出最好的交易，金钱是次要的。', '次要'],
    ['每一项成就都始于尝试的决定。', '始于'],
    ['今天有人坐在树荫下，是因为很久以前有人种下了一棵树。', '种下'],
    ['人类所能做的最好的事，就是帮助另一个人了解更多。', '另一个']]) {
    assert.ok(whole(q, w), `${w}: ${wordPieces(q).join('|')}`)
  }
})

test('pieces stay short, and no line starts with a closing mark', () => {
  for (const q of ['只有当投资者不了解自己在做什么时，才需要广泛分散投资。', '我知道如果我失败了，我不会后悔，但我知道我唯一可能后悔的是没有尝试。',
    '十月，这是炒股特别危险的月份之一，其他月份还有七月、一月、九月、四月、十一月、五月……实际上每个月都危险。']) {
    const p = wordPieces(q)
    assert.ok(p.every((w) => [...w.replace(/[^\p{L}\p{N}]/gu, '')].length <= 6), p.join('|'))
    assert.ok(!p.some((w) => /^[，。、；：！？…”）]/.test(w)), p.join('|'))
  }
})

test('closing marks stay with the word before, opening marks with the word after', () => {
  const p = wordPieces('他说：“价格是你付出的，价值是你得到的。”')
  assert.ok(!p.some((w) => /^[，。：”]/.test(w)), `no piece starts with a closing mark: ${p.join('|')}`)
  assert.ok(!p.some((w) => /[“（]$/.test(w)), `no piece ends with an opening mark: ${p.join('|')}`)
})

test('spaces are pieces of their own, so a line may still end there', () => {
  const p = wordPieces('我们的 CEO 说')
  assert.ok(p.includes(' '), p.join('|'))
  assert.ok(!p.some((w) => w !== ' ' && /\s/.test(w)), p.join('|'))
  assert.equal(keepsTogether(' '), false)
})

test('a long piece is allowed to wrap', () => {
  assert.equal(keepsTogether('了解'), true)
  assert.equal(keepsTogether('血流成河时，'), true)
  assert.equal(keepsTogether('是先行动起来。'), false)   // seven: wider than the memorial's column on a 320px phone
  assert.equal(keepsTogether('伯克希尔·哈撒韦公司董事长'), false)
})

test('a lone particle never stands alone when the piece before it is full', () => {
  // 都始于 + 尝试 filled the piece; 的 used to be left alone at the start of a line
  const p = wordPieces('每一项成就都始于尝试的决定。')
  assert.ok(!p.some((w) => /^[的了着过]$/.test(w.replace(/[，。]/g, ''))), p.join('|'))
})
