// node --test src/components/paper/autoRulesText.test.js
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { FEW_TRADES, SHORT_RUN, TEXT, dayText, errorText, gap, logLine, nextWhen, pct, standing, textFor, usd, whenText } from './autoRulesText.js'

// 15:50 in New York on Dec 10 (ten minutes before the close) is 04:50 on Dec 11 in Beijing
const running = { status: 'on', budget: 10000, cash: 120.5, shares: 52, paid: 190, value: 10034.2, return_pct: 0.34, hold: 10120,
  hold_pct: 1.2, first: '2026-12-07', base_day: '2026-12-07', last_day: '2026-12-09', next: '2026-12-10',
  next_at: '2026-12-10T20:50:00+00:00', trades: 1, checks: 3 }
const BJ = 'Asia/Shanghai', NY = 'America/New_York'

test('money, percentages and dates read the same in every sentence', () => {
  assert.equal(usd(10034.2), '$10,034.20')
  assert.equal(usd(-12.5), '−$12.50')
  assert.equal(usd(100000, 0), '$100,000')
  assert.equal(usd(null), '—')
  assert.equal(pct(0.34), '+0.34%')
  assert.equal(pct(-19.91), '−19.91%')
  assert.equal(pct(0), '0.00%')
  assert.equal(pct(null), '—')
  assert.equal(dayText('2026-12-08', 'zh', 2026), '12 月 8 日')
  assert.equal(dayText('2026-12-08', 'en', 2026), 'Dec 8')
  assert.equal(dayText('2026-12-08', 'zh', 2027), '2026 年 12 月 8 日')
  assert.equal(dayText('2026-12-08', 'en', 2027), 'Dec 8, 2026')
  assert.equal(dayText(null, 'en'), '')
})

test('a moment is written in the reader’s own time zone', () => {
  const at = '2026-12-07T20:50:00+00:00'
  assert.equal(whenText(at, 'zh', BJ), '12 月 8 日 04:50')
  assert.equal(whenText(at, 'en', NY), 'Dec 7, 15:50')
  assert.equal(whenText(at, 'en', 'Europe/London'), 'Dec 7, 20:50')
  assert.equal(whenText('2026-07-06T19:50:00+00:00', 'zh', BJ), '7 月 7 日 03:50')          // summer time in New York
  assert.equal(whenText('2026-12-07T00:05:00+00:00', 'en', 'UTC'), 'Dec 7, 00:05')          // midnight is 00, not 24
  assert.equal(whenText(null, 'zh'), '')
  assert.equal(whenText('not a date', 'en'), '')
  assert.match(whenText(at, 'zh'), /^12 月 [78] 日 \d\d:\d\d$/)                             // no zone given: the machine’s own
  assert.equal(nextWhen(running, 'zh', 2026, BJ), '12 月 11 日 04:50（你这里的时间）')
  assert.equal(nextWhen(running, 'en', 2026, NY), 'Dec 10, 15:50 your time')
  // no moment from the server: the session’s date, said to be New York’s
  assert.equal(nextWhen({ ...running, next_at: null }, 'zh', 2026), '12 月 10 日收盘前（美东时间）')
  assert.equal(nextWhen({ first: '2026-12-08' }, 'en', 2026), 'just before the close on Dec 8 (New York time)')
})

test('the gap is the rule less buying and holding, and unknown before the first check', () => {
  assert.equal(gap(running), -0.86)
  assert.equal(gap({ return_pct: 0, hold_pct: null }), null)
  assert.equal(gap({ return_pct: 2.5, hold_pct: 2.5 }), 0)
})

test('a running rule says where it stands, when it is checked next, and that a short run proves nothing', () => {
  const zh = standing(running, 'zh', 2026, BJ)
  assert.deepEqual(zh, [
    '现在持有 52 股，买入价 $190.00。',
    '已检查 3 个交易日，下次检查在 12 月 11 日 04:50（你这里的时间）。',
    '到现在，规则比“一直拿着”少 0.86 个百分点。',
    '才跑了 3 个交易日。这么短的一段，赢了输了都说明不了这条规则好不好。',
  ])
  const en = standing(running, 'en', 2026, NY)
  assert.equal(en[0], 'Holding 52 shares, bought at $190.00.')
  assert.equal(en[1], 'Checked on 3 trading days. Next check: Dec 10, 15:50 your time.')
  assert.equal(en[2], 'So far the rule is 0.86 percentage points behind buying and holding.')
  assert.match(en[3], /^It has run for 3 trading days\./)
  // ahead, and level
  assert.match(standing({ ...running, return_pct: 3, hold_pct: 1 }, 'zh', 2026, BJ)[2], /多 2\.00 个百分点/)
  assert.equal(standing({ ...running, return_pct: 1, hold_pct: 1 }, 'en', 2026, NY)[2], 'So far the rule and buying and holding are level.')
})

test('a quarter in, the caution is about how few trades there were, and it goes once there are enough', () => {
  assert.equal(SHORT_RUN, 60)
  assert.match(standing({ ...running, checks: SHORT_RUN - 1, trades: 40 }, 'zh', 2026, BJ)[3], /^才跑了 59 个交易日。/)
  assert.equal(standing({ ...running, checks: SHORT_RUN, trades: 3 }, 'zh', 2026, BJ)[3], '跑了 60 个交易日，只成交了 3 次。买卖这么少，结果里运气的成分还很大。')
  assert.equal(standing({ ...running, checks: 80, trades: 0, shares: 0 }, 'zh', 2026, BJ)[3], '跑了 80 个交易日，还没有成交过。买卖这么少，结果里运气的成分还很大。')
  assert.equal(standing({ ...running, checks: 80, trades: 1 }, 'en', 2026, NY)[3],
    'It has run for 80 trading days and made only one trade. With so few trades, much of the result is still luck.')
  assert.equal(standing({ ...running, checks: 80, trades: 0, shares: 0 }, 'en', 2026, NY)[3],
    'It has run for 80 trading days and made no trades. With so few trades, much of the result is still luck.')
  assert.equal(standing({ ...running, checks: 80, trades: FEW_TRADES - 1 }, 'en', 2026, NY)[3],
    'It has run for 80 trading days and made only 9 trades. With so few trades, much of the result is still luck.')
  assert.equal(standing({ ...running, checks: SHORT_RUN, trades: FEW_TRADES }, 'en', 2026, NY).length, 3)
})

test('a count of one reads right', () => {
  const one = { ...running, shares: 1, checks: 1 }
  const en = standing(one, 'en', 2026, NY)
  assert.equal(en[0], 'Holding one share, bought at $190.00.')
  assert.equal(en[1], 'Checked on one trading day. Next check: Dec 10, 15:50 your time.')
  assert.match(en[3], /^It has run for one trading day\./)
  assert.equal(TEXT.en.left(1), 'Its one share is still in your account: sell it yourself if you want to.')
  assert.equal(TEXT.en.left(3), 'Its 3 shares are still in your account: sell them yourself if you want to.')
  assert.equal(TEXT.en.log(1), 'Record (one entry)')
  assert.equal(TEXT.en.stopAsk(1), 'Once stopped it places no more orders; its one share stays in the account.')
  assert.equal(TEXT.en.stopAsk(52), 'Once stopped it places no more orders; its 52 shares stay in the account.')
  assert.equal(TEXT.en.stopAsk(0), 'Once stopped it places no more orders.')
  assert.equal(TEXT.zh.stopAsk(52), '停止后它不再下单，买的 52 股会留在账户里。')
  assert.equal(logLine({ day: '2026-12-08', what: 'missed', n: 1 }, 'en', 2026),
    'Dec 8: One trading day was not checked before this (no price, or the server was under maintenance); made up today by the rule')
})

test('before its first check a rule only says when that is; out of the market it says what it waits for', () => {
  const fresh = { status: 'on', budget: 5000, cash: 5000, shares: 0, first: '2026-12-08', base_day: null, next: '2026-12-08',
    next_at: '2026-12-08T20:50:00+00:00', trades: 0, checks: 0 }
  assert.deepEqual(standing(fresh, 'zh', 2026, BJ), ['第一次检查在 12 月 9 日 04:50（你这里的时间）。在那之前什么都不会发生。'])
  assert.deepEqual(standing(fresh, 'en', 2026, NY), ['First check: Dec 8, 15:50 your time. Nothing happens before then.'])
  assert.deepEqual(standing({ ...fresh, next_at: null }, 'zh', 2026), ['第一次检查在 12 月 8 日收盘前（美东时间）。在那之前什么都不会发生。'])
  assert.equal(TEXT.zh.started(nextWhen(fresh, 'zh', 2026, BJ)), '已经存好。第一次检查在 12 月 9 日 04:50（你这里的时间），在那之前什么都不会发生。')
  assert.equal(TEXT.en.started(nextWhen(fresh, 'en', 2026, NY)), 'Saved. First check: Dec 8, 15:50 your time. Nothing happens before then.')
  const waiting = { ...running, shares: 0, paid: null, trades: 0, cash: 10000 }
  assert.equal(standing(waiting, 'zh', 2026, BJ)[0], '还没有买入过，在等第一个买入信号。')
  assert.equal(standing({ ...waiting, trades: 2, cash: 10250.4 }, 'zh', 2026, BJ)[0], '现在空仓，$10,250.40 是现金，在等下一个买入信号。')
  assert.equal(standing({ ...waiting, trades: 2, cash: 10250.4 }, 'en', 2026, NY)[0], 'Out of the market: $10,250.40 in cash, waiting for the next buy signal.')
})

test('a stopped rule says why, when, and what is left in the account', () => {
  const off = { ...running, status: 'off', why: 'stopped', stopped_day: '2026-12-09', next: null, next_at: null }
  assert.deepEqual(standing(off, 'zh', 2026), [
    '你停止了这条规则。',
    '12 月 9 日停止，上面是停止时的数字。',
    '它买的 52 股还在你的账户里，要卖请自己下单。',
  ])
  // sold by hand: its count of shares is no longer what the account holds, so it is not repeated
  assert.deepEqual(standing({ ...off, why: 'shares_missing' }, 'zh', 2026), [
    '它买的股票有一部分被手动卖出了，账目对不上，规则停下了。',
    '12 月 9 日停止，上面是停止时的数字。',
  ])
  assert.equal(standing({ ...off, why: 'stopped', shares: 0 }, 'en', 2026).join(' '),
    'You stopped this rule. Stopped on Dec 9; the figures above are as of then.')
  assert.equal(standing({ ...off, why: 'something_new', shares: 0 }, 'en', 2026)[0], 'You stopped this rule.')
  // an account nobody opened: the rule stopped by itself, and what it holds is still said
  assert.deepEqual(standing({ ...off, why: 'idle' }, 'zh', 2026), [
    '连续 60 天没有人打开这个模拟账户，规则自动停下了。',
    '12 月 9 日停止，上面是停止时的数字。',
    '它买的 52 股还在你的账户里，要卖请自己下单。',
  ])
  assert.equal(standing({ ...off, why: 'idle', shares: 0 }, 'en', 2026)[0], 'Nobody opened this paper account for 60 days, so the rule stopped by itself.')
})

test('every entry of a record has a line in both languages', () => {
  const entries = [
    { day: '2026-12-08', what: 'buy', shares: 52, price: 191.2 },
    { day: '2026-12-08', what: 'buy', shares: 20, price: 191.2, late: true, short: 32 },
    { day: '2026-12-09', what: 'sell', shares: 52, price: 195.1, pl: 202.8 },
    { day: '2026-12-09', what: 'sell', shares: 52, price: 185, pl: -322.4, late: true },
    { day: '2026-12-09', what: 'no_cash', price: 191.2, have: 20 },
    { day: '2026-12-09', what: 'rejected', side: 'sell', why: 'Insufficient shares' },
    { day: '2026-12-09', what: 'missed', n: 2 },
    { day: '2026-12-10', what: 'dividend', amount: 26.52 },
    { day: '2026-12-11', what: 'split', shares: 104 },
    { day: '2026-12-12', what: 'stopped', why: 'no_prices' },
  ]
  for (const lang of ['zh', 'en']) {
    for (const e of entries) {
      const line = logLine(e, lang, 2026)
      assert.ok(line.length > 12 && !/undefined|NaN|\[object/.test(line), `${lang} ${e.what}: ${line}`)
    }
  }
  assert.equal(logLine(entries[0], 'zh', 2026), '12 月 8 日：买入 52 股，成交价 $191.20')
  assert.equal(logLine(entries[1], 'zh', 2026), '12 月 8 日：买入 20 股，成交价 $191.20。这是补买：按规则本该更早买入。账户现金不够，少买了 32 股')
  assert.equal(logLine(entries[2], 'en', 2026), 'Dec 9: Sold 52 shares at $195.10, a gain of $202.80 on the trade')
  assert.equal(logLine(entries[3], 'zh', 2026), '12 月 9 日：卖出 52 股，成交价 $185.00，这一笔亏 $322.40。这是补卖：按规则本该更早卖出')
  assert.equal(logLine(entries[5], 'zh', 2026), '12 月 9 日：卖出没有成交，下个交易日再试')            // the engine's English reason is not shown
  assert.equal(logLine({ day: '2026-12-09', what: 'new_kind' }, 'en', 2026), 'Dec 9')                 // an entry this build does not know
  // why a rule stopped, in the record
  assert.equal(logLine({ day: '2026-12-12', what: 'stopped', why: 'stopped' }, 'zh', 2026), '12 月 12 日：停止')
  assert.equal(logLine({ day: '2026-12-12', what: 'stopped', why: 'shares_missing' }, 'zh', 2026), '12 月 12 日：停止（它买的股票被手动卖出了一部分）')
  assert.equal(logLine({ day: '2026-12-12', what: 'stopped', why: 'no_prices' }, 'en', 2026), 'Dec 12: Stopped (no price for 10 trading days in a row)')
  assert.equal(logLine({ day: '2026-12-12', what: 'stopped', why: 'idle' }, 'zh', 2026), '12 月 12 日：停止（连续 60 天没有打开模拟盘）')
  assert.equal(logLine({ day: '2026-12-12', what: 'stopped', why: 'idle' }, 'en', 2026), 'Dec 12: Stopped (the paper desk was not opened for 60 days)')
  assert.equal(logLine({ day: '2026-12-12', what: 'stopped', why: 'later_reason' }, 'en', 2026), 'Dec 12: Stopped')
})

test('every refusal of the server has a sentence, with its figures', () => {
  const codes = ['us_only', 'bad_rule', 'no_price', 'budget', 'no_cash', 'one_share', 'too_many', 'same_stock', 'no_history', 'full', 'rate', 'still_on', 'not_found']
  const detail = { free: 2500, price: 6000, limit: 3, symbol: 'KO' }
  for (const lang of ['zh', 'en']) {
    for (const code of codes) {
      const text = errorText({ status: 400, detail: { code, ...detail } }, lang)
      assert.ok(text && text !== textFor(lang).error.other && !/undefined|NaN/.test(text), `${lang} ${code}: ${text}`)
    }
  }
  assert.equal(errorText({ status: 400, detail: { code: 'no_cash', free: 2500 } }, 'zh'), '美股模拟账户里现在能用的现金只有 $2,500（已经留给其他规则的不算）。请把本金调低。')
  assert.equal(errorText({ status: 400, detail: { code: 'too_many', limit: 3 } }, 'en'), 'At most 3 rules run at a time. Stop one on the paper desk first.')
  assert.equal(errorText({ status: 401, detail: 'Please sign in again to use this account' }, 'en'), TEXT.en.error.sign_in)
  assert.equal(errorText({ status: 429, detail: 'Too many requests' }, 'zh'), TEXT.zh.error.rate)
  assert.equal(errorText({ status: 500 }, 'en'), TEXT.en.error.other)
  assert.equal(errorText(new Error('network'), 'zh'), TEXT.zh.error.other)
})

test('the two languages have the same keys', () => {
  const keys = (o) => Object.keys(o).sort().join(',')
  assert.equal(keys(TEXT.zh), keys(TEXT.en))
  for (const part of ['line', 'error', 'why', 'cols']) assert.equal(keys(TEXT.zh[part]), keys(TEXT.en[part]), part)
  assert.equal(TEXT.zh.notes.length, TEXT.en.notes.length)
})
