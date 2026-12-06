import { Fragment, useEffect, useState } from 'react'
import { getClassicEvidence } from '../../api/stockApi'
import { TEXT, drop, fewStocks, goodYears, lineOf, mostStocks, pct, points, share, tally } from './classicText'
import './maGrid.css'

// Under a built-in strategy's result (US stocks): the report card of the classic rules. Every rule the textbooks
// teach, with its usual numbers, on every large US-listed stock with prices (backend/services/strategy_evidence.py,
// rebuilt weekly), set against buying and holding and against the same share held without any timing. One stock's
// back-test is an anecdote; a board of the best returns is an advertisement; this is the whole count.

const WINDOWS = ['5y', 'all']
const tint = (v) => (mostStocks(v) ? 'is-beat' : fewStocks(v) ? 'is-behind' : '')
// The card is the same under every built-in strategy: the last answer is kept for the visit, so switching from
// one strategy to another shows it at once instead of asking again.
let kept = { sym: '', data: null }

export default function ClassicReport({ symbol, lang, strategy, ma }) {
  const L = TEXT[lang === 'zh' ? 'zh' : 'en']
  const [res, setRes] = useState(kept)
  useEffect(() => {
    if (kept.sym === symbol && kept.data?.ready) return undefined
    let live = true
    getClassicEvidence(symbol)
      .then((r) => { if (r.data?.ready) kept = { sym: symbol, data: r.data }; if (live) setRes({ sym: symbol, data: r.data }) })
      .catch(() => { if (live) setRes({ sym: symbol, data: { ready: false } }) })
    return () => { live = false }
  }, [symbol])
  const d = res.sym === symbol ? res.data : null
  if (!d) return null
  if (!d.ready) return <p className="mg-note" role="status">{L.notReady}</p>
  const shown = WINDOWS.filter((w) => d.windows[w])
  if (!shown.length) return <p className="mg-note" role="status">{L.notReady}</p>
  const onScreen = lineOf(strategy, ma)
  const families = [...new Set(d.rules.map((r) => r.family))]
  const five = d.windows['5y']
  const title = L.title(d.rules.length, d.windows[shown[0]].n)
  const mine = d.stock?.['5y']?.rows?.[onScreen]
  const both = shown.length === WINDOWS.length
  const partial = d.years.filter((y) => y.partial)
  const counted = tally(d)
  const C = L.cols
  return (
    <section className="mg" aria-label={title}>
      <h3 className="mg-h">{title}</h3>
      <p className="mg-sub">{L.sub}</p>
      {shown.map((w) => {
        const win = d.windows[w]
        const any = win.rows[d.rules[0].id]
        return (
          <Fragment key={w}>
          {/* the window's line sits outside the table: inside it, it would scroll sideways with the figures on a phone */}
          <p className="cr-span" id={`cr-span-${w}`}>{L.span(L.caption[w], win, pct(any.median[2]), drop(any.median_dd[2]))}</p>
          <div className="mg-wrap">
            <table className="cr-table" aria-labelledby={`cr-span-${w}`}>
              <thead>
                <tr>
                  <th scope="col" rowSpan={2}>{C.rule}</th>
                  <th scope="col" rowSpan={2} className="cr-says">{C.says}</th>
                  <th scope="col" rowSpan={2}>{C.time}</th>
                  <th scope="colgroup" colSpan={2}>{C.ret}</th>
                  <th scope="colgroup" colSpan={2}>{C.won}</th>
                  <th scope="colgroup" colSpan={2}>{C.dd}</th>
                </tr>
                <tr>
                  <th scope="col">{C.self}</th><th scope="col">{C.steady}</th>
                  <th scope="col">{C.vsHold}</th><th scope="col">{C.vsSteady}</th>
                  <th scope="col">{C.self}</th><th scope="col">{C.steady}</th>
                </tr>
              </thead>
              {families.map((family) => (
                <tbody key={family}>
                  <tr className="cr-family"><th scope="rowgroup" colSpan={9}>{L.family[family] || family}</th></tr>
                  {d.rules.filter((r) => r.family === family).map(({ id }) => {
                    const s = win.rows[id]
                    return (
                      <tr key={id} className={id === onScreen ? 'is-mine' : ''}>
                        <th scope="row"><span className="cr-name">{L.name(id)}</span>{id === onScreen && <span className="cr-here">{L.onScreen}</span>}<span className="cr-what">{L.says(id)}</span></th>
                        <td className="cr-says">{L.says(id)}</td>
                        <td>{share(s.time)}</td>
                        <td>{pct(s.median[0])}</td>
                        <td>{pct(s.median[1])}</td>
                        <td className={tint(s.beat)}>{share(s.beat)}</td>
                        <td className={tint(s.beat_steady)}>{share(s.beat_steady)}</td>
                        <td>{drop(s.median_dd[0])}</td>
                        <td>{drop(s.median_dd[1])}</td>
                      </tr>
                    )
                  })}
                </tbody>
              ))}
            </table>
          </div>
          </Fragment>
        )
      })}
      <p className="mg-note">{L.steadyNote}</p>
      {mine && five && <p className="mg-text mg-lesson">{L.mine(symbol, L.name(onScreen), mine, d.stock['5y'].hold, five.n)}</p>}

      {d.years.length > 0 && (
        <>
          <h4 className="mg-h4" id="cr-years-title">{L.yearsTitle}</h4>
          <p className="mg-sub">{L.yearsSub}{partial.map((y) => `${L.gap}${L.partial(y)}`).join('')}</p>
          <div className="mg-wrap">
            <table className="cr-table cr-years" aria-labelledby="cr-years-title">
              <thead>
                <tr><th scope="col">{C.rule}</th>{d.years.map((y) => <th key={y.year} scope="col">{y.year}</th>)}</tr>
              </thead>
              <tbody>
                <tr className="cr-hold"><th scope="row">{L.yearsHold}</th>{d.years.map((y) => <td key={y.year}>{pct(y.hold)}</td>)}</tr>
              </tbody>
              {families.map((family) => (
                <tbody key={family}>
                  <tr className="cr-family"><th scope="rowgroup" colSpan={d.years.length + 1}>{L.family[family] || family}</th></tr>
                  {d.rules.filter((r) => r.family === family).map(({ id }) => (
                    <tr key={id} className={id === onScreen ? 'is-mine' : ''}>
                      <th scope="row"><span className="cr-name">{L.name(id)}</span></th>
                      {d.years.map((y) => <td key={y.year} className={y.gap[id] > 0 ? 'is-beat' : y.gap[id] < 0 ? 'is-behind' : ''}>{points(y.gap[id])}</td>)}
                    </tr>
                  ))}
                </tbody>
              ))}
            </table>
          </div>
        </>
      )}

      {both && (
        <>
          <h4 className="mg-h4">{L.read}</h4>
          <ul className="cr-read">
            <li>{L.vsHold(counted)}</li>
            <li>{L.vsSteady(counted)}</li>
            <li>{L.drops(counted)}</li>
            {d.years.length > 0 && <li>{L.years(goodYears(d))}</li>}
            <li>{L.chance(d.rules.length)}</li>
          </ul>
        </>
      )}
      <p className="mg-note">{L.caveat({ ...d.universe, as_of: d.as_of })}</p>
      <p className="mg-note">{L.more}</p>
    </section>
  )
}
