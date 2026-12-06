import test from 'node:test'
import assert from 'node:assert/strict'
import { TEXT, drop, fewStocks, goodYears, lineOf, mostStocks, pct, points, share, tally } from './classicText.js'
import { sampleSays } from './sampleText.js'

const IDS = ['ma_5_20', 'ma_10_50', 'ma_20_60', 'ma_50_200', 'above_200', 'macd', 'breakout', 'rsi', 'boll']
const line = (beat, steady, dd = [30, 20, 45]) => ({ n: 600, time: 50, beat, beat_steady: steady, median: [10, 30, 40], median_dd: dd })
/** A card where `won` rules beat holding and `wonSteady` beat the same share, in each of the two windows. */
const card = ({ five = [0, 0], all = [0, 0], dd, years = [] } = {}) => {
  const rows = ([hold, steady]) => Object.fromEntries(IDS.map((id, i) => [id, line(i < hold ? 60 : 30, i < steady ? 60 : 30, dd)]))
  return { rules: IDS.map((id) => ({ id, family: id === 'rsi' || id === 'boll' ? 'reversal' : 'trend' })),
    windows: { '5y': { from: '2021-11-29', to: '2026-12-04', n: 660, rows: rows(five) }, all: { from: '2017-09-28', to: '2026-12-04', n: 615, rows: rows(all) } }, years }
}
const year = (y, hold, ahead) => ({ year: String(y), from: `${y}-01-02`, to: `${y}-12-31`, days: 251, partial: false, hold,
  gap: Object.fromEntries(IDS.map((id, i) => [id, i < ahead ? 2.5 : i === ahead ? 0 : -6.1])) })

test('figures are written the way the tables show them', () => {
  assert.deepEqual([pct(13.8), pct(-4.4), pct(0.2), pct(null)], ['+14%', '−4%', '0%', '—'])
  assert.deepEqual([share(52.6), drop(37.6), points(2.1), points(-16.6), points(0)], ['53%', '−38%', '+2.1', '−16.6', '0.0'])
  // judged on the whole number that is printed: 49.6% and 50.4% both read "50%", neither a win nor a loss
  assert.deepEqual([49.4, 49.6, 50.4, 50.6].map(mostStocks), [false, false, false, true])
  assert.deepEqual([49.4, 49.6, 50.4, 50.6].map(fewStocks), [true, false, false, false])
})

test('the line of the strategy on screen', () => {
  assert.equal(lineOf('ma', [50, 200]), 'ma_50_200')
  assert.equal(lineOf('rsi', [5, 20]), 'rsi')
  for (const lang of ['zh', 'en']) {
    for (const id of IDS) {
      assert.ok(TEXT[lang].name(id) && TEXT[lang].name(id) !== id, `${lang} ${id}`)
      assert.ok(TEXT[lang].says(id), `${lang} ${id}`)
    }
    assert.ok(TEXT[lang].family.trend && TEXT[lang].family.reversal)
  }
  assert.equal(TEXT.zh.name('ma_10_50'), '均线 10 / 50 日')
})

test('the counts behind the sentences', () => {
  const t = tally(card({ five: [2, 3], all: [0, 1] }))
  assert.deepEqual([t.k, t.hold, t.steady], [9, { five: 2, all: 0 }, { five: 3, all: 1 }])
  assert.deepEqual([t.lines, t.shallowerThanHold, t.shallowerThanSteady], [18, 18, 0])
  const mixed = tally(card({ dd: [30, 35, 28] }))
  assert.deepEqual([mixed.shallowerThanHold, mixed.shallowerThanSteady], [0, 18])
})

test('sentences read right for none, one, some and all', () => {
  const none = tally(card()), one = tally(card({ five: [1, 1], all: [1, 1] })), all = tally(card({ five: [9, 9], all: [9, 9] }))
  const some = tally(card({ five: [2, 2], all: [0, 1] }))
  assert.equal(TEXT.zh.vsHold(some), '和“一直拿着”比：最近五年，9 条规则里有 2 条在一半以上的股票上赢了；看全部历史，一条也没有。')
  assert.equal(TEXT.zh.vsHold(none), '和“一直拿着”比：最近五年，9 条规则里没有一条在一半以上的股票上赢；看全部历史，一条也没有。')
  assert.match(TEXT.zh.vsSteady(some), /最近五年有 2 条在一半以上的股票上赢了，全部历史有 1 条。输给它的那些规则/)
  assert.doesNotMatch(TEXT.zh.vsSteady(all), /输给它的那些规则/)
  assert.equal(TEXT.en.vsHold(some), 'Against buying and holding: over the last five years, 2 of the 9 rules did better on more than half of the stocks; over the whole history, none did.')
  assert.match(TEXT.en.vsHold(one), /one of the 9 rules did better .* over the whole history, one did\./)
  assert.match(TEXT.en.vsHold(all), /all 9 rules did better .* over the whole history, all of them did\./)
  assert.match(TEXT.en.vsHold(none), /none of the 9 rules did better .* over the whole history, none did\./)
  assert.match(TEXT.en.vsSteady(some), /2 of the 9 rules did better .* whole history, one did\. For the rules that lost to it/)
  assert.doesNotMatch(TEXT.en.vsSteady(all), /lost to it/)
  for (const lang of ['zh', 'en']) {
    assert.match(TEXT[lang].drops(none), lang === 'zh' ? /每条规则都比“一直拿着”浅，但都比“同样仓位”深/ : /every rule fell less than buying and holding, and every rule fell more than the same share/)
    assert.match(TEXT[lang].drops(tally(card({ dd: [30, 35, 45] }))), lang === 'zh' ? /共 18 行，18 行比“一直拿着”浅，18 行比“同样仓位”浅/ : /of the 18 lines in the two tables, 18 are shallower than buying and holding and 18 are shallower than the same share/)
  }
})

test('year by year: which years most rules were ahead in, and what is said about them', () => {
  const falling = goodYears(card({ years: [year(2018, -4, 7), year(2019, 32, 0), year(2022, -8, 6), year(2023, 20, 1)] }))
  assert.deepEqual([falling.good.map((y) => y.year), falling.whenFalling, falling.restBehind], [['2018', '2022'], true, true])
  assert.equal(TEXT.zh.years(falling), '逐年看，多数规则赢过“一直拿着”的年份是 2018 年（股票平均 −4%）、2022 年（−8%）。这些正是股票平均在跌的年份；其余年份，多数规则都落在后面。')
  assert.equal(TEXT.en.years(falling), 'Year by year, most of the rules were ahead of buying and holding in 2018 (stocks averaged −4%) and 2022 (−8%). Those are exactly the years in which stocks fell on average; in every other year most of the rules were behind.')
  const one = goodYears(card({ years: [year(2018, -4, 7), year(2019, 32, 0)] }))
  assert.match(TEXT.zh.years(one), /年份是 2018 年（股票平均 −4%）。这正是股票平均在跌的那一年；其余年份/)
  assert.match(TEXT.en.years(one), /in 2018 \(stocks averaged −4%\)\. That is exactly the year in which stocks fell on average; in every other year/)
  // a rising year in which most rules were ahead, and a falling year in which they were not: nothing is said about falling years
  const mixed = goodYears(card({ years: [year(2018, -4, 2), year(2020, 19, 6), year(2021, 30, 4)] }))
  assert.deepEqual([mixed.good.map((y) => y.year), mixed.whenFalling, mixed.restBehind], [['2020'], false, false])   // 2021: four ahead, one level, four behind
  assert.equal(TEXT.zh.years(mixed), '逐年看，多数规则赢过“一直拿着”的年份是 2020 年（股票平均 +19%）。')
  assert.equal(TEXT.en.years(mixed), 'Year by year, most of the rules were ahead of buying and holding in 2020 (stocks averaged +19%).')
  const behind = goodYears(card({ years: [year(2018, -4, 2), year(2020, 19, 6)] }))
  assert.equal(TEXT.en.years(behind), 'Year by year, most of the rules were ahead of buying and holding in 2020 (stocks averaged +19%). In every other year most of the rules were behind.')
  const never = goodYears(card({ years: [year(2019, 32, 0), year(2021, 30, 1)] }))
  assert.equal(TEXT.zh.years(never), '逐年看，没有哪一年是多数规则赢过“一直拿着”的。')
  assert.match(TEXT.en.years(never), /no year in which most of the rules were ahead/)
})

test('the sample is described as what it is', () => {
  const u = { sample: { members: 482, past: 92, others: 86 }, as_of: '2026-12-04' }
  assert.equal(sampleSays.zh(u), '样本：今天的标普 500 成分股 482 只，已经离开指数但还在上市的 92 只，另有在美上市的其他大公司 86 只（多数是外国公司）。')
  assert.equal(sampleSays.en(u), 'Sample: 482 of today’s S&P 500 members, 92 that left the index but are still listed, and 86 other large companies listed in the US, most of them foreign.')
  assert.equal(sampleSays.en({ sample: { members: 5, past: 1, others: 1 } }), 'Sample: 5 of today’s S&P 500 members, 1 that left the index but is still listed, and 1 other large company listed in the US.')
  assert.match(sampleSays.zh({}), /^样本：标普 500 现在和过去的成分股，加上在美上市的其他大公司。$/)   // an older file without the count
  assert.match(TEXT.zh.caveat(u), /^样本（最近五年那张表）：今天的标普 500 成分股 482 只.*数据截至 2026-12-04，每周更新。$/)
  assert.match(TEXT.en.caveat(u), /^Sample \(the five-year table\): 482 of today’s S&P 500 members.* Data to 2026-12-04, rebuilt weekly\.$/)
  assert.doesNotMatch(TEXT.zh.title(9, 660) + TEXT.en.title(9, 660), /标普|S&P/)
})

test('no exclamation marks, and Chinese text keeps a space before figures', () => {
  const d = card({ five: [2, 2], all: [0, 1], years: [year(2018, -4, 7), year(2019, 32, 0)] })
  const t = tally(d), g = goodYears(d)
  for (const lang of ['zh', 'en']) {
    const L = TEXT[lang]
    const all = [L.title(9, 660), L.sub, L.span(L.caption['5y'], d.windows['5y'], '+43%', '−45%'), L.steadyNote, L.yearsTitle, L.yearsSub, L.yearsHold,
      L.partial({ year: '2026', to: '2026-12-04' }), L.mine('KO', L.name('rsi'), { rule: 30, steady: 55, percentile: 18 }, 104, 660), L.vsHold(t), L.vsSteady(t), L.drops(t),
      L.years(g), L.chance(9), L.more, L.notReady, ...Object.values(L.cols), ...IDS.map(L.name), ...IDS.map(L.says)].join('\n')
    assert.doesNotMatch(all, /[!！]/, lang)
    assert.doesNotMatch(all, /undefined|NaN|\[object/, lang)
    if (lang === 'zh') assert.doesNotMatch(all, /[一-鿿][0-9A-Za-z+−]|[0-9A-Za-z%][一-鿿]/u, all.match(/.{0,8}([一-鿿][0-9A-Za-z+−]|[0-9A-Za-z%][一-鿿]).{0,8}/u)?.[0])
  }
})
