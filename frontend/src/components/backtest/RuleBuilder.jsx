import { useRef, useState } from 'react'
import { postRuleFromText } from '../../api/stockApi'
import {
  GROUPS, KINDS, MAX_CONDS, STARTERS, choiceOf, choicesFor, clamp, describeRule, errorText, fromChoice, parts, ruleKey, ruleProblem,
} from './ruleKinds'
import './ruleBuilder.css'

// "Build your own" on the back-test page: a rule put together from a fixed list of conditions, or from one sentence
// that AI turns into conditions of that list (POST /api/rules/from-text: backend/services/rule_text.py). Nothing
// here is run as typed: the page sends the list of conditions, and the server looks each one up in its own list.
// The parent owns the rule and decides when it is tested; this component only edits it.

const S = {
  zh: {
    title: '自己搭一条规则',
    intro: '从下面的条件里选。每个条件都按当天的收盘价判断，信号出现后在第二天收盘成交。',
    starters: '从一条现成的开始',
    buy: '买入', buySub: '没有持仓时看这些条件',
    sell: '卖出', sellSub: '持仓时看这些条件',
    all: '全部满足', any: '满足一个就行', modeLabel: (side) => `${side}条件之间的关系`,
    add: '加一个条件', swap: '换一个', remove: '删除',
    pick: (side) => `给${side}加一个条件`, change: (n) => `更换第 ${n} 个条件`, del: (n) => `删除第 ${n} 个条件`,
    num: { fast: '快线天数', slow: '慢线天数', level: 'RSI 数值', n: '天数', pct: '百分比' },
    full: `每一边最多 ${MAX_CONDS} 个条件。`,
    reads: '这条规则读作',
    aiLabel: '或者用一句话说',
    aiHint: '例如：站上 200 日均线而且 RSI 低于 30 时买入，涨 15% 或者跌 8% 就卖出',
    aiBtn: '转成条件', aiBusy: '正在转…',
    aiNote: 'AI 只把这句话转成上面列表里的条件，不评价这条规则，也不给买卖建议。转完请逐条核对，数字都可以改。',
    aiDone: '已按这句话填好上面的条件，请核对后再回测。',
    aiOneSide: { buy: '这句话只说了买入，卖出条件没有改动。', sell: '这句话只说了卖出，买入条件没有改动。' },
    aiNone: '这句话里没有找到能转成条件的内容。可以直接在上面选。',
    aiMissed: (list) => `这几处在列表里没有对应的条件，没有转：${list.map((x) => `“${x}”`).join('、')}。`,
    aiMissedMore: '还有一部分内容没能转成条件。',
    aiDropped: (n) => `AI 给出的条件里有 ${n} 个不在列表里或数字超出范围，已经去掉。`,
    aiAssumed: '带下划线的数字不是你句子里写的：有的是常用的默认值，有的是从“两周”“一年”这类说法换算来的。请核对。',
    aiBusyErr: '请求太频繁了，请稍后再试。',
    aiDown: 'AI 现在用不了。可以直接在上面选条件。',
    aiShort: '请写 4 到 300 个字。',
  },
  en: {
    title: 'Build a rule of your own',
    intro: 'Pick from the conditions below. Each one is read from a day’s close, and a signal trades at the next day’s close.',
    starters: 'Start from a ready one',
    buy: 'Buy', buySub: 'checked while you hold nothing',
    sell: 'Sell', sellSub: 'checked while you hold the stock',
    all: 'All of them', any: 'Any one of them', modeLabel: (side) => `How the ${side.toLowerCase()} conditions combine`,
    add: 'Add a condition', swap: 'Change', remove: 'Remove',
    pick: (side) => `Add a ${side.toLowerCase()} condition`, change: (n) => `Change condition ${n}`, del: (n) => `Remove condition ${n}`,
    num: { fast: 'Days of the fast average', slow: 'Days of the slow average', level: 'RSI level', n: 'Days', pct: 'Percent' },
    full: `A side takes at most ${MAX_CONDS} conditions.`,
    reads: 'The rule reads',
    aiLabel: 'Or say it in one sentence',
    aiHint: 'For example: buy when the price is above its 200-day average and RSI is under 30, sell after a 15% gain or an 8% loss',
    aiBtn: 'Turn into conditions', aiBusy: 'Working…',
    aiNote: 'AI only turns the sentence into conditions from the list above. It does not judge the rule or give advice. Check each condition afterwards; every number can be changed.',
    aiDone: 'The conditions above were filled in from your sentence. Check them before testing.',
    aiOneSide: { buy: 'The sentence only says when to buy; the sell conditions were left as they were.', sell: 'The sentence only says when to sell; the buy conditions were left as they were.' },
    aiNone: 'Nothing in this sentence could be turned into a condition. You can pick from the list above.',
    aiMissed: (list) => `No condition in the list matches these parts, so they were left out: ${list.map((x) => `“${x}”`).join(', ')}.`,
    aiMissedMore: 'Another part of the sentence could not be turned into a condition.',
    aiDropped: (n) => (n === 1 ? 'One condition the AI wrote was not on the list or out of range, and was removed.' : `${n} conditions the AI wrote were not on the list or out of range, and were removed.`),
    aiAssumed: 'The underlined numbers are not written in your sentence: some are the usual defaults, some are worked out from words like “two weeks” or “a year”. Check them.',
    aiBusyErr: 'Too many requests. Try again in a moment.',
    aiDown: 'AI is not available right now. You can pick conditions from the list above.',
    aiShort: 'Write 4 to 300 characters.',
  },
}

const label = (choice, zh) => (zh ? choice.zh : choice.en).replace(/\{\w+\}/g, '…')

// A menu that looks like a quiet text button: the native select lies over the words, so the phone's own picker opens.
function Menu({ side, text, aria, zh, onPick }) {
  const list = choicesFor(side)
  return (
    <span className="rb-menu">
      <span aria-hidden="true">{text}</span>
      <select aria-label={aria} value="" onChange={(e) => { if (e.target.value) onPick(e.target.value) }}>
        <option value="" disabled>{text}</option>
        {GROUPS.filter((g) => list.some((c) => c.group === g.id)).map((g) => (
          <optgroup key={g.id} label={zh ? g.zh : g.en}>
            {list.filter((c) => c.group === g.id).map((c) => <option key={c.id} value={c.id}>{label(c, zh)}</option>)}
          </optgroup>
        ))}
      </select>
    </span>
  )
}

export default function RuleBuilder({ rule, onChange, lang }) {
  const zh = lang === 'zh'
  const L = S[zh ? 'zh' : 'en']
  const [text, setText] = useState('')
  const [ai, setAi] = useState(null)                // { busy } | { error } | { done: the server's answer, for: rule key }
  const asked = useRef(0)

  const setSide = (side, next) => onChange({ ...rule, [side]: { ...rule[side], ...next } })
  const setCond = (side, i, cond) => setSide(side, { when: rule[side].when.map((c, k) => (k === i ? cond : c)) })
  // An underline marks a number the sentence did not say; it goes once the reader has touched that number
  const marks = ai?.done?.assumed || []
  const isAssumed = (side, i, name) => marks.some(([s, k, n]) => s === side && k === i && n === name)
  const unmark = (side, i, name) => {
    if (!ai?.done) return
    setAi({ ...ai, done: { ...ai.done, assumed: marks.filter(([s, k, n]) => !(s === side && k === i && (name == null || n === name))) } })
  }

  const translate = async () => {
    const sentence = text.trim()
    if (sentence.length < 4) { setAi({ error: 'short' }); return }
    const id = ++asked.current
    setAi({ busy: true })
    let next
    try {
      const r = await postRuleFromText(sentence)
      next = { done: r.data }
    } catch (e) {
      const status = e.response?.status
      next = { error: status === 429 ? 'busy' : status === 400 ? 'short' : 'down' }
    }
    if (id !== asked.current) return
    if (next.done) {
      const d = next.done
      if (d.buy || d.sell) onChange({ ...rule, ...(d.buy ? { buy: d.buy } : {}), ...(d.sell ? { sell: d.sell } : {}) })
    }
    setAi(next)
  }

  const bad = ruleProblem(rule)
  const told = bad ? null : describeRule(rule, lang)
  const d = ai?.done

  return (
    <section className="rb" aria-label={L.title}>
      <h3 className="rb-h">{L.title}</h3>
      <p className="rb-sub">{L.intro}</p>

      <div className="rb-starters">
        <span className="rb-lab">{L.starters}</span>
        {STARTERS.map((s) => (
          <button key={s.id} type="button" className="rb-chip" aria-pressed={ruleKey(s.rule) === (bad ? '' : ruleKey(rule))}
            onClick={() => { onChange(JSON.parse(JSON.stringify(s.rule))); setAi(null) }}>
            {zh ? s.zh : s.en}
          </button>
        ))}
      </div>

      {['buy', 'sell'].map((side) => {
        const { all, when } = rule[side]
        const name = L[side]
        return (
          <div key={side} className="rb-side">
            <div className="rb-side-top">
              <h4>{name}<span>{L[`${side}Sub`]}</span></h4>
              {when.length > 1 && (
                <div className="rb-mode" role="group" aria-label={L.modeLabel(name)}>
                  <button type="button" aria-pressed={all} onClick={() => setSide(side, { all: true })}>{L.all}</button>
                  <button type="button" aria-pressed={!all} onClick={() => setSide(side, { all: false })}>{L.any}</button>
                </div>
              )}
            </div>
            <ol className="rb-list">
              {when.map((cond, i) => (
                <li key={`${side}-${i}-${choiceOf(cond)?.id}`} className={bad && bad.side === side && bad.at === i ? 'is-bad' : ''}>
                  <span className="rb-says">
                    {parts(cond, lang).map((p, k, all) => (typeof p === 'string' ? <span key={k}>{p}</span> : (
                      <input key={p.name} type="number" inputMode="decimal" aria-label={L.num[p.name]}
                        className={[isAssumed(side, i, p.name) && 'is-assumed', /^[-%]/.test(typeof all[k + 1] === 'string' ? all[k + 1] : '') && 'is-tight'].filter(Boolean).join(' ')}
                        min={KINDS[cond.k][p.name][0]} max={KINDS[cond.k][p.name][1]} step={p.name === 'pct' ? 0.5 : 1}
                        value={Number.isFinite(p.value) ? p.value : ''}
                        onChange={(e) => { setCond(side, i, { ...cond, [p.name]: e.target.value === '' ? NaN : Number(e.target.value) }); unmark(side, i, p.name) }}
                        onBlur={() => setCond(side, i, { ...cond, [p.name]: clamp(cond.k, p.name, cond[p.name]) })} />
                    )))}
                  </span>
                  <span className="rb-acts">
                    <Menu side={side} zh={zh} text={L.swap} aria={L.change(i + 1)}
                      onPick={(id) => { setCond(side, i, fromChoice(id, cond)); unmark(side, i) }} />
                    {when.length > 1 && (
                      <button type="button" className="rb-link" aria-label={L.del(i + 1)}
                        onClick={() => { setSide(side, { when: when.filter((_, k) => k !== i) }); setAi(ai?.done ? { ...ai, done: { ...ai.done, assumed: [] } } : ai) }}>
                        {L.remove}
                      </button>
                    )}
                  </span>
                </li>
              ))}
            </ol>
            {when.length < MAX_CONDS
              ? <Menu side={side} zh={zh} text={`+ ${L.add}`} aria={L.pick(name)} onPick={(id) => setSide(side, { when: [...when, fromChoice(id)] })} />
              : <p className="rb-note">{L.full}</p>}
          </div>
        )
      })}

      {bad && <p className="rb-bad" role="alert">{errorText(bad, lang)}</p>}
      {told && (
        <div className="rb-reads">
          <h4>{L.reads}</h4>
          <p>{told.buy}</p>
          <p>{told.sell}</p>
        </div>
      )}

      <div className="rb-ai">
        <label htmlFor="rb-sentence">{L.aiLabel}</label>
        <div className="rb-ai-row">
          {/* Enter sends it, unless the key is only confirming a word in a Chinese or Japanese input method */}
          <textarea id="rb-sentence" rows={2} maxLength={300} value={text} placeholder={L.aiHint} autoComplete="off"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing || e.keyCode === 229) return
              e.preventDefault()
              if (!ai?.busy && text.trim()) translate()
            }} />
          <button type="button" disabled={Boolean(ai?.busy) || !text.trim()} onClick={translate}>{ai?.busy ? L.aiBusy : L.aiBtn}</button>
        </div>
        <div aria-live="polite">
          {ai?.error && <p className="rb-note">{{ busy: L.aiBusyErr, short: L.aiShort, down: L.aiDown }[ai.error]}</p>}
          {d && (
            <ul className="rb-said">
              {d.buy || d.sell ? <li>{L.aiDone}</li> : <li>{L.aiNone}</li>}
              {d.buy && !d.sell && <li>{L.aiOneSide.buy}</li>}
              {d.sell && !d.buy && <li>{L.aiOneSide.sell}</li>}
              {d.missed?.length > 0 && <li>{L.aiMissed(d.missed)}</li>}
              {d.missed_more && <li>{L.aiMissedMore}</li>}
              {d.dropped > 0 && <li>{L.aiDropped(d.dropped)}</li>}
              {marks.length > 0 && <li>{L.aiAssumed}</li>}
            </ul>
          )}
        </div>
        <p className="rb-note">{L.aiNote}</p>
      </div>
    </section>
  )
}
