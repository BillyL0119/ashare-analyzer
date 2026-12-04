// node --test frontend/src/components/train/trainStats.test.js
import test from 'node:test'
import assert from 'node:assert/strict'
import { axisRange, cleanRounds, leadAverages, matchLuck, roundLuck, share, summarize, KEEP } from './trainStats.js'

const round = (g, u, extra = {}) => ({ t: 1, s: 'AAPL', d: '2022-03-14', h: 20, g, u, r: u ? 3.2 : -1.5, ...extra })
const near = (a, b, eps = 1e-9) => assert.ok(Math.abs(a - b) < eps, `${a} is not ${b}`)

test('stored rounds: anything malformed is dropped, only the newest are kept', () => {
  assert.deepEqual(cleanRounds(null), [])
  assert.deepEqual(cleanRounds({ length: 3 }), [])
  const ok = round('u', 1)
  const bad = [null, 'x', { ...ok, g: 'x' }, { ...ok, u: 2 }, { ...ok, h: 7 }, { ...ok, s: '<b>' }, { ...ok, d: 'yesterday' }, { ...ok, r: NaN }, { ...ok, t: '1' }]
  assert.deepEqual(cleanRounds([ok, ...bad]), [ok])
  const many = Array.from({ length: KEEP + 20 }, (_, i) => round('d', 0, { t: i }))
  const kept = cleanRounds(many)
  assert.equal(kept.length, KEEP)
  assert.equal(kept[0].t, 20)
})

test('summary counts answers, right answers and the two kinds of answer', () => {
  //            said higher: 3 (2 right)   said lower: 2 (1 right)
  const s = summarize([round('u', 1), round('u', 1), round('u', 0), round('d', 0), round('d', 1)])
  assert.deepEqual(s, { n: 5, right: 3, ups: 3, guessUps: 3, bothUp: 2, guessDowns: 2, bothDown: 1 })
  assert.equal(summarize([]).n, 0)
  assert.equal('luck' in s, false)            // nothing about luck before ten answers
})

test('luck: the textbook 2 x 2 table (Fisher, one side)', () => {
  // 8 cups, 4 of each kind, all 4 named correctly: 1 / C(8,4)
  near(matchLuck(8, 4, 4, 4), 1 / 70)
  // 3 or more of the 4: (C(4,3) C(4,1) + 1) / 70
  near(matchLuck(8, 4, 4, 3), 17 / 70)
  near(matchLuck(8, 4, 4, 0), 1)
})

test('luck: always saying "higher" earns nothing, however often stocks rose', () => {
  assert.equal(matchLuck(100, 60, 100, 60), null)
  assert.equal(matchLuck(100, 60, 0, 0), null)
  assert.equal(matchLuck(100, 100, 50, 50), null)      // every stretch ended higher
  assert.equal(matchLuck(0, 0, 0, 0), null)
  // nearly always "higher", and the few "lower" answers were all wrong: no worse score is possible, so luck always does as well
  near(matchLuck(100, 60, 98, 58), 1)
})

test('luck: probabilities stay sound for large counts and sum to one', () => {
  let total = 0
  const n = 400, ups = 230, g = 190
  for (let x = Math.max(0, g + ups - n); x <= Math.min(g, ups); x++) {
    total += matchLuck(n, ups, g, x) - (x < Math.min(g, ups) ? matchLuck(n, ups, g, x + 1) : 0)
  }
  near(total, 1, 1e-9)
  assert.ok(matchLuck(n, ups, g, 130) < 0.001)         // far more matches than chance gives (about 109)
  assert.ok(matchLuck(n, ups, g, 109) > 0.4 && matchLuck(n, ups, g, 109) < 0.6)
})

test('summary carries the luck once there are ten answers', () => {
  const rounds = [...Array(6).fill(round('u', 1)), ...Array(4).fill(round('d', 0))]      // ten out of ten
  const s = summarize(rounds)
  assert.equal(s.right, 10)
  near(s.luck, 1 / 210)                                 // 1 / C(10,6)
  const same = summarize(Array(12).fill(round('u', 1)))
  assert.equal(same.luck, null)
})

test('shares and the wording of a probability', () => {
  assert.equal(share(7, 12), 58)
  assert.equal(share(0, 0), null)
  assert.deepEqual(roundLuck(0.004), { kind: 'under', pct: 1 })
  assert.deepEqual(roundLuck(0.123), { kind: 'about', pct: 12 })
  assert.deepEqual(roundLuck(0.999), { kind: 'over', pct: 99 })
})

test('averages use the closes before the first candle', () => {
  const lead = [1, 2, 3, 4]
  const closes = [5, 6, 7]
  const ma = leadAverages(lead, closes, [2, 5, 8])
  assert.deepEqual(ma[2], [4.5, 5.5, 6.5])
  assert.deepEqual(ma[5], [3, 4, 5])
  assert.deepEqual(ma[8], [null, null, null])          // seven closes in all: an eight-bar average never exists
  assert.deepEqual(leadAverages([], [2, 4], [2])[2], [null, 3])
})

test('axis range is tidy and holds every value', () => {
  assert.deepEqual(axisRange([92.3, 100, 107.9]), [90, 110])          // steps of 5
  assert.deepEqual(axisRange([99.2, 100.4]), [99, 100.5])
  const [lo, hi] = axisRange([61.37, null, 143.2, undefined])
  assert.ok(lo <= 61.37 && hi >= 143.2 && lo >= 40 && hi <= 160)
  assert.deepEqual(axisRange([100, 100]), [99, 101])
  assert.deepEqual(axisRange([]), [0, 1])
})
