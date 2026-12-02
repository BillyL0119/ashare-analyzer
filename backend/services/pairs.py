"""
Pairs trading lab (routers/pairs.py): the statistical-arbitrage idea worked through on two real stocks, the way it
is done in the classic study (Gatev, Goetzmann and Rouwenhorst, 2006): learn on a year, trade the next half year,
then learn again.

  1. The history is cut into trading periods of half a calendar year: a new one begins on the first trading day of
     each January and each July. Before each one comes its LEARNING WINDOW, the year of prices just before it.
     Nothing inside a trading period is used to set anything for that period. (The periods follow the calendar, not
     a count of days from the oldest price, so a past half-year's test and trades do not move when a new day of
     prices arrives.)
  2. On each learning window: least squares of log price A on log price B gives the hedge ratio (beta) and the
     "spread", what is left of A after B's part. An Engle-Granger test (an augmented Dickey-Fuller regression on the
     spread) asks whether the spread kept returning to its average over that year (the two prices were
     "cointegrated") or wandered off. Its half-life says how long a gap took to halve.
  3. In the trading period, z = the spread in units of the learning window's standard deviation, with that window's
     hedge ratio and average kept frozen for the six months.
  4. The classic rule: when z goes beyond +-2 bet on the gap closing (buy the cheap one, sell the dear one short, in
     the hedge ratio's proportions); close when z is back at 0; give up when it passes +-4 (the relationship broke);
     close whatever is open when the trading period ends. A decision made on a day's close is traded at the NEXT
     day's close, every switch pays a cost on both legs, and the leg sold short pays a borrowing fee for every day
     it is open. Prices are total-return prices, so the dividends a short seller owes are in the result too. Where
     the caller passes what cash earns (US: the Treasury bill rate), the account's cash earns it, as in the single-stock
     back-test: all of it while there is no position, and what is left after paying for the long leg plus the
     proceeds of the short sale while there is one.
  5. Two ways of following it are reported side by side: trading every period, and the disciplined way, trading only
     the periods whose learning window passed the test at the 5% level.

Until 2026-12-02 the lab learned on the first half of the history and tested on the second with nothing re-fitted:
over five years the relationship drifts and nearly every pair hit the give-up line, which says more about never
re-estimating than about pairs trading.

What the page must say with the result: it needs short selling (most student and retail accounts cannot do it; the
borrowing fee here is an assumption, hard-to-borrow shares cost far more); one pair is an anecdote, not evidence
(services/strategy_evidence.py runs hundreds); and pairs that looked cointegrated often stop being so.
The 5% bar was checked on this exact statistic (one lag, a year of days): of 20,000 pairs of unrelated random
walks 4.7% passed, so about one learning window in twenty passes by luck alone.
Pure numpy; prices in, numbers out.
"""
from math import log, sqrt

import numpy as np

ENTRY, EXIT, STOP = 2.0, 0.0, 4.0
COST = 0.001                      # 10 bp of the traded value on each leg, each time a position is opened or closed
BORROW = 0.01                     # a year, on the value of the leg sold short, for as long as the position is open
FORMATION = 252                   # trading days in a learning window (a year)
TRADING = 126                     # trading days in a trading period, about: half a calendar year
MIN_DAYS = FORMATION + TRADING    # common trading days needed: one learning window and one trading period
MIN_TRADED = 20                   # days that must be left to trade after the first learning window
# Engle-Granger critical values for two series with a constant (MacKinnon 2010, large-sample)
EG_CRIT = {"1": -3.90, "5": -3.34, "10": -3.04}


class PairError(ValueError):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def align(rows_a: list, rows_b: list):
    """Common days of two histories [{"date", "close"}, ...]: (dates, closes A, closes B)."""
    b = {r["date"]: r["close"] for r in rows_b if r.get("close") and r["close"] > 0}
    days, pa, pb = [], [], []
    for r in rows_a:
        c = r.get("close")
        if c and c > 0 and r["date"] in b:
            days.append(r["date"])
            pa.append(float(c))
            pb.append(float(b[r["date"]]))
    return days, np.array(pa), np.array(pb)


def ols(x: np.ndarray, y: np.ndarray):
    """y = alpha + beta * x by least squares."""
    xm, ym = x - x.mean(), y - y.mean()
    beta = float(xm @ ym / (xm @ xm))
    return float(y.mean() - beta * x.mean()), beta


def adf_t(e: np.ndarray, lags: int = 1) -> float:
    """t-statistic of rho in  d e_t = c + rho * e_(t-1) + sum phi_i * d e_(t-i) + u_t  (the more negative, the
    stronger the pull back to the average)."""
    e = np.asarray(e, dtype=float)
    de = np.diff(e)
    n = len(de) - lags
    if n < 30:
        return float("nan")
    Y = de[lags:]
    cols = [np.ones(n), e[lags:-1]] + [de[lags - i: len(de) - i] for i in range(1, lags + 1)]
    X = np.column_stack(cols)
    coef, *_ = np.linalg.lstsq(X, Y, rcond=None)
    resid = Y - X @ coef
    s2 = float(resid @ resid) / (n - X.shape[1])
    try:
        cov = s2 * np.linalg.inv(X.T @ X)
    except np.linalg.LinAlgError:
        return float("nan")
    se = sqrt(cov[1, 1]) if cov[1, 1] > 0 else 0.0
    return float(coef[1] / se) if se > 0 else float("nan")


def half_life(e: np.ndarray):
    """Days for a gap in the spread to halve (AR(1) fit); None when the spread shows no pull back."""
    _, b = ols(e[:-1], np.diff(e))
    return None if b >= 0 or b <= -1 else float(-log(2) / log(1 + b))


def verdict(t: float) -> str:
    if not np.isfinite(t):
        return "unknown"
    return "strong" if t <= EG_CRIT["1"] else "yes" if t <= EG_CRIT["5"] else "weak" if t <= EG_CRIT["10"] else "no"


def passes(v: str) -> bool:
    """The cointegration test at the 5% level."""
    return v in ("yes", "strong")


def fit_window(y: np.ndarray, x: np.ndarray) -> dict:
    """One learning window of log prices: hedge ratio, the spread's size, the test and the half-life."""
    alpha, beta = ols(x, y)
    resid = y - alpha - beta * x
    t = adf_t(resid)
    hl = half_life(resid)
    return {"alpha": alpha, "beta": beta, "sd": float(resid.std()), "adf_t": t, "verdict": verdict(t),
            "half_life": hl, "z_last": float(resid[-1] / resid.std()) if resid.std() > 0 else 0.0}


def half_year_starts(dates: list, earliest: int) -> list:
    """Indexes of the first trading day of each calendar half-year (January, July) at or after index `earliest`."""
    out = []
    for i in range(max(1, earliest), len(dates)):
        a, b = dates[i - 1], dates[i]
        if a[:4] != b[:4] or (a[5:7] <= "06") != (b[5:7] <= "06"):
            out.append(i)
    return out


def _trade(dates, z, ra, rb, wa, wb, allowed, last_of_period, first, entry, exit_, stop, cost, borrow, cash) -> dict:
    """The rule over days first..n-1. allowed[t]: a position may be opened or kept on day t's signal.
    cash[t]: what a dollar of cash earns on day t."""
    n = len(dates)
    pos = np.zeros(n)                              # +1: long A / short B (the spread was low); -1: the reverse
    equity = np.ones(n)
    want, blocked = 0, False
    cur_wa = cur_wb = 0.0                          # dollars in A and in B per dollar traded, fixed when a position opens
    trades, open_trade = [], None

    def leave(reason):
        nonlocal want
        want = 0
        if open_trade and open_trade["reason"] is None:
            open_trade["reason"] = reason

    for t in range(first, n):
        if t > first:                              # the position held over day t was decided at the close of t-1
            held = pos[t - 1]
            r = held * (cur_wa * ra[t - 1] - cur_wb * rb[t - 1])
            if held:                               # the borrowed leg: B when long A, A when short A
                short_w = cur_wb if held > 0 else cur_wa
                r -= borrow / 252 * short_w
                r += cash[t] * 2 * short_w         # cash in the account: 1 - the long leg + the short sale's proceeds
            else:
                r += cash[t]
            switch = abs(want - held)
            pos[t] = want
            equity[t] = equity[t - 1] * (1 + r) * (1 - cost * switch)
            if switch and open_trade and want == 0:
                open_trade.update(exit=dates[t], exit_i=t, pnl=round((equity[t] / open_trade["_eq"] - 1) * 100, 2),
                                  days=t - open_trade["entry_i"])
                trades.append(open_trade)
                open_trade = None
            if switch and want != 0:
                cur_wa, cur_wb = wa[t - 1], wb[t - 1]
                open_trade = {"side": "long_a" if want > 0 else "short_a", "entry": dates[t], "entry_i": t,
                              "entry_z": round(float(z[t - 1]), 2), "_eq": equity[t - 1], "reason": None}
        if not allowed[t] or not np.isfinite(z[t]):
            leave("period_end")
            blocked = False
            continue
        if last_of_period[t]:                      # the parameters change tomorrow: close, and let the new window decide
            leave("period_end")
            blocked = False
            continue
        zt, cur = z[t], want
        if blocked and abs(zt) < entry:
            blocked = False
        if cur == 0 and not blocked and not (t + 1 < n and last_of_period[t + 1]):   # nothing new the day before the close-out
            want = 1 if zt <= -entry else -1 if zt >= entry else 0
        elif cur != 0:
            if abs(zt) >= stop:
                leave("stopped")
                blocked = True
            elif (cur > 0 and zt >= -exit_) or (cur < 0 and zt <= exit_):
                leave("converged")
    if open_trade:
        open_trade.update(exit=None, exit_i=None, pnl=round((equity[-1] / open_trade["_eq"] - 1) * 100, 2),
                          days=n - 1 - open_trade["entry_i"], reason="open")
        trades.append(open_trade)
    for tr in trades:
        tr.pop("_eq", None)
    eq = equity[first:]
    years = (n - first) / 252
    closed = [tr for tr in trades if tr["reason"] != "open"]
    return {
        "equity": equity, "pos": pos, "trades": trades,
        "stats": {
            "total_return": round(float(eq[-1] - 1) * 100, 2),
            "annual_return": round(float(eq[-1] ** (1 / years) - 1) * 100, 2) if years > 0 and eq[-1] > 0 else None,
            "max_drawdown": round(float(np.min(eq / np.maximum.accumulate(eq) - 1)) * 100, 2),
            "trades": len(trades), "closed": len(closed),
            "wins": sum(1 for tr in closed if tr["pnl"] > 0),
            "stopped": sum(1 for tr in closed if tr["reason"] == "stopped"),
            "period_end": sum(1 for tr in closed if tr["reason"] == "period_end"),
            "avg_days": round(float(np.mean([tr["days"] for tr in closed])), 1) if closed else None,
            "time_in_market": round(float(np.mean(pos[first:] != 0)) * 100, 1),
            "list": trades[-40:],
        },
    }


def analyse(dates: list, pa: np.ndarray, pb: np.ndarray, *, entry: float = ENTRY, exit_: float = EXIT, stop: float = STOP,
            cost: float = COST, borrow: float = BORROW, formation: int = FORMATION,
            start: int = None, cash_daily=None, series: bool = True) -> dict:
    """dates: 'YYYY-MM-DD', oldest first. start: no trading period begins before this index (default: as soon as a
    learning window fits). Used by the many-pair study, which picks its pairs on the first half of the history and
    trades only the second. cash_daily: what cash earns on each date (aligned with dates); None = nothing."""
    n = len(dates)
    starts = half_year_starts(dates, formation if start is None else max(formation, int(start)))
    if not starts or n - starts[0] < MIN_TRADED:
        raise PairError("too_short")
    first = starts[0]
    y, x = np.log(pa), np.log(pb)
    ra, rb = np.diff(pa) / pa[:-1], np.diff(pb) / pb[:-1]
    cash = np.zeros(n) if cash_daily is None else np.asarray(cash_daily, dtype=float)
    z = np.full(n, np.nan)
    wa, wb = np.zeros(n), np.zeros(n)
    tradable, passed, last = np.zeros(n, bool), np.zeros(n, bool), np.zeros(n, bool)
    period_of = np.zeros(n, int)
    periods = []
    for s, e in zip(starts, starts[1:] + [n]):     # the last period is the half-year still running
        w = fit_window(y[s - formation: s], x[s - formation: s])
        ok = w["beta"] > 0 and w["sd"] > 0
        if w["sd"] > 0:
            z[s:e] = (y[s:e] - w["alpha"] - w["beta"] * x[s:e]) / w["sd"]
        tradable[s:e] = ok
        passed[s:e] = ok and passes(w["verdict"])
        if ok:
            wa[s:e], wb[s:e] = 1 / (1 + w["beta"]), w["beta"] / (1 + w["beta"])
        last[e - 1] = e < n                        # the very last day of the data is not a period end: it is just today
        period_of[s:e] = len(periods)
        periods.append({"learn_from": dates[s - formation], "from": dates[s], "to": dates[e - 1], "s": s, "e": e,
                        "beta": round(w["beta"], 3), "adf_t": round(w["adf_t"], 2) if np.isfinite(w["adf_t"]) else None,
                        "verdict": w["verdict"], "passed": bool(ok and passes(w["verdict"])), "tradable": bool(ok),
                        "half_life": None if w["half_life"] is None else round(w["half_life"], 1)})
    every = _trade(dates, z, ra, rb, wa, wb, tradable, last, first, entry, exit_, stop, cost, borrow, cash)
    strict = _trade(dates, z, ra, rb, wa, wb, passed, last, first, entry, exit_, stop, cost, borrow, cash)
    for p in periods:
        # A period's positions earn from its first close to the next period's first close, where the last one is
        # closed out (and its cost paid); the new period's first trade comes a day after that.
        a, b = p["s"], min(p["e"], n - 1)
        p["return_every"] = round(float(every["equity"][b] / every["equity"][a] - 1) * 100, 2)
        p["return_strict"] = round(float(strict["equity"][b] / strict["equity"][a] - 1) * 100, 2)
        p["return_hold"] = round(float(0.5 * pa[b] / pa[a] + 0.5 * pb[b] / pb[a] - 1) * 100, 2)
        p["cash"] = round(float(np.prod(1 + cash[a + 1: b + 1]) - 1) * 100, 3)
        p["trades"] = p["stopped"] = 0
        del p["s"], p["e"]
    for tr in every["trades"]:                     # a trade belongs to the period whose signal opened it
        p = periods[period_of[tr["entry_i"] - 1]]
        p["trades"] += 1
        p["stopped"] += tr["reason"] == "stopped"
    hold = 0.5 * pa[first:] / pa[first] + 0.5 * pb[first:] / pb[first]              # half the money in each, held
    now = fit_window(y[-formation:], x[-formation:])                                  # the latest year, as of today
    n_pass = sum(1 for p in periods if p["passed"])
    out = {
        "days": n, "from": dates[0], "to": dates[-1], "trade_from": dates[first], "trade_index": first,
        "years": round((n - first) / 252, 2),
        "correlation": round(float(np.corrcoef(ra[-formation:], rb[-formation:])[0, 1]), 2),
        "now": {"beta": round(now["beta"], 3), "adf_t": round(now["adf_t"], 2) if np.isfinite(now["adf_t"]) else None,
                "verdict": now["verdict"], "half_life": None if now["half_life"] is None else round(now["half_life"], 1),
                "z": round(now["z_last"], 2), "from": dates[-formation], "tradable": bool(now["beta"] > 0)},
        "z_now": None if not np.isfinite(z[-1]) else round(float(z[-1]), 2),          # in the current period's frozen units
        "periods": periods, "periods_passed": n_pass, "periods_total": len(periods),
        "critical": EG_CRIT,
        "rule": {"entry": entry, "exit": exit_, "stop": stop, "cost_bp": round(cost * 1e4), "borrow_pct": round(borrow * 100, 2),
                 "learn_days": formation, "trade_days": TRADING},
        "backtest": {"every": every["stats"], "strict": strict["stats"],
                     "cash_return": None if cash_daily is None else round(float(np.prod(1 + cash[first + 1:]) - 1) * 100, 2),
                     "hold_both_return": round(float(hold[-1] - 1) * 100, 2),
                     "hold_both_drawdown": round(float(np.min(hold / np.maximum.accumulate(hold) - 1)) * 100, 2)},
    }
    if not series:
        return out
    pad = [None] * first
    out["series"] = {
        "dates": dates, "a": [round(float(v), 2) for v in pa / pa[0] * 100], "b": [round(float(v), 2) for v in pb / pb[0] * 100],
        "z": [None if not np.isfinite(v) else round(float(v), 3) for v in z],
        "every": pad + [round(float(v) * 100, 2) for v in every["equity"][first:]],
        "strict": pad + [round(float(v) * 100, 2) for v in strict["equity"][first:]],
        "hold": pad + [round(float(v) * 100, 2) for v in hold],
        "period_starts": [p["from"] for p in periods],
    }
    return out
