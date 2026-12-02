"""
Pairs trading lab (routers/pairs.py): the statistical-arbitrage idea worked through on two real stocks, the way a
careful student would test it.

  1. The history is cut in two. The FIRST half is for learning the relationship, the SECOND half for testing it:
     nothing measured on the second half is used to set anything.
  2. On the first half: least squares of log price A on log price B gives the hedge ratio (beta) and the "spread",
     what is left of A after B's part. An Engle-Granger test (an augmented Dickey-Fuller regression on the spread)
     asks whether the spread keeps returning to its average (the two prices are "cointegrated") or wanders off.
     Its half-life says how long a gap usually takes to halve.
  3. z = today's spread in units of its first-half standard deviation, with the first half's hedge ratio and average
     kept frozen through the second half.
  4. The classic rule on the second half only: when z goes beyond +-2 bet on the gap closing (buy the cheap one, sell
     the dear one short, in the hedge ratio's proportions); close when z is back at 0; give up when it passes +-4 (the
     relationship broke). A decision made on a day's close is traded at the NEXT day's close, every switch pays a
     cost on both legs, and the leg sold short pays a borrowing fee for every day it is open. Prices are total-
     return prices, so the dividends a short seller owes are in the result too.

What the page must say with the result: it needs short selling (most student and retail accounts cannot do it; the
borrowing fee here is an assumption, hard-to-borrow shares cost far more); one pair over a few years is an anecdote, not evidence; and pairs
that looked cointegrated often stop being so, which is exactly what the second half shows.
Pure numpy; prices in, numbers out.
"""
from math import log, sqrt

import numpy as np

ENTRY, EXIT, STOP = 2.0, 0.0, 4.0
COST = 0.001                      # 10 bp of the traded value on each leg, each time a position is opened or closed
BORROW = 0.01                     # a year, on the value of the leg sold short, for as long as the position is open
MIN_DAYS = 250                    # common trading days needed (about a year)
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
    cov = s2 * np.linalg.inv(X.T @ X)
    se = sqrt(cov[1, 1])
    return float(coef[1] / se) if se > 0 else float("nan")


def half_life(e: np.ndarray):
    """Days for a gap in the spread to halve (AR(1) fit); None when the spread shows no pull back."""
    _, b = ols(e[:-1], np.diff(e))
    return None if b >= 0 or b <= -1 else float(-log(2) / log(1 + b))


def _verdict(t: float) -> str:
    if not np.isfinite(t):
        return "unknown"
    return "strong" if t <= EG_CRIT["1"] else "yes" if t <= EG_CRIT["5"] else "weak" if t <= EG_CRIT["10"] else "no"


def analyse(dates: list, pa: np.ndarray, pb: np.ndarray, *, entry: float = ENTRY, exit_: float = EXIT, stop: float = STOP,
            cost: float = COST, borrow: float = BORROW, series: bool = True) -> dict:
    n = len(dates)
    if n < MIN_DAYS:
        raise PairError("too_short")
    cut = n // 2                                   # first index of the test half
    y, x = np.log(pa), np.log(pb)
    alpha, beta = ols(x[:cut], y[:cut])
    spread = y - alpha - beta * x
    sd = float(spread[:cut].std())
    if sd <= 0:
        raise PairError("flat")
    z = spread / sd
    ra, rb = np.diff(pa) / pa[:-1], np.diff(pb) / pb[:-1]
    t_form, t_test = adf_t(spread[:cut]), adf_t(spread[cut:])
    out = {
        "days": n, "from": dates[0], "to": dates[-1], "split": dates[cut], "split_index": cut,
        "beta": round(beta, 3), "correlation": round(float(np.corrcoef(ra[:cut - 1], rb[:cut - 1])[0, 1]), 2),
        "learn": {"adf_t": round(t_form, 2), "verdict": _verdict(t_form),
                  "half_life": None if half_life(spread[:cut]) is None else round(half_life(spread[:cut]), 1)},
        "test": {"adf_t": round(t_test, 2), "verdict": _verdict(t_test),
                 "half_life": None if half_life(spread[cut:]) is None else round(half_life(spread[cut:]), 1)},
        "critical": EG_CRIT, "rule": {"entry": entry, "exit": exit_, "stop": stop, "cost_bp": round(cost * 1e4),
                                       "borrow_pct": round(borrow * 100, 2)},
        "z_now": round(float(z[-1]), 2),
    }

    # ── the rule, second half only ──
    tradable = beta > 0
    wa, wb = (1 / (1 + beta), beta / (1 + beta)) if tradable else (0.5, 0.5)       # dollars in A and in B per dollar traded
    pos = np.zeros(n)                              # +1: long A / short B (the spread was low); -1: the reverse
    want, blocked = 0, False
    trades, open_trade = [], None
    equity = np.ones(n)
    for t in range(cut, n):
        # the position held over day t was decided at the close of t-1
        if t > cut:
            held = pos[t - 1]
            r = held * (wa * ra[t - 1] - wb * rb[t - 1])
            if held:                                # the borrowed leg: B when long A, A when short A
                r -= borrow / 252 * (wb if held > 0 else wa)
            switch = abs(want - held)
            pos[t] = want
            equity[t] = equity[t - 1] * (1 + r) * (1 - cost * switch)
            if switch and open_trade and want == 0:
                open_trade.update(exit=dates[t], exit_i=t, pnl=round((equity[t] / open_trade["_eq"] - 1) * 100, 2),
                                  days=t - open_trade["entry_i"])
                trades.append(open_trade)
                open_trade = None
            if switch and want != 0:
                open_trade = {"side": "long_a" if want > 0 else "short_a", "entry": dates[t], "entry_i": t,
                              "entry_z": round(float(z[t - 1]), 2), "_eq": equity[t - 1], "reason": None}
        if not tradable:
            continue
        zt, cur = z[t], want
        if blocked and abs(zt) < entry:
            blocked = False
        if cur == 0 and not blocked:
            want = 1 if zt <= -entry else -1 if zt >= entry else 0
        elif cur != 0:
            if abs(zt) >= stop:
                want, blocked = 0, True
                if open_trade:
                    open_trade["reason"] = "stopped"
            elif (cur > 0 and zt >= -exit_) or (cur < 0 and zt <= exit_):
                want = 0
                if open_trade:
                    open_trade["reason"] = "converged"
    if open_trade:
        open_trade.update(exit=None, exit_i=None, pnl=round((equity[-1] / open_trade["_eq"] - 1) * 100, 2),
                          days=n - 1 - open_trade["entry_i"], reason="open")
        trades.append(open_trade)
    for tr in trades:
        tr.pop("_eq", None)
    eq = equity[cut:]
    years = (n - cut) / 252
    closed = [tr for tr in trades if tr["reason"] != "open"]
    hold = 0.5 * pa[cut:] / pa[cut] + 0.5 * pb[cut:] / pb[cut]                  # half the money in each, held
    out["backtest"] = {
        "tradable": bool(tradable), "from": dates[cut], "to": dates[-1], "years": round(years, 2),
        "total_return": round((eq[-1] - 1) * 100, 2),
        "annual_return": round((eq[-1] ** (1 / years) - 1) * 100, 2) if years > 0 and eq[-1] > 0 else None,
        "max_drawdown": round(float(np.min(eq / np.maximum.accumulate(eq) - 1)) * 100, 2),
        "trades": len(trades), "closed": len(closed),
        "wins": sum(1 for tr in closed if tr["pnl"] > 0),
        "stopped": sum(1 for tr in closed if tr["reason"] == "stopped"),
        "avg_days": round(float(np.mean([tr["days"] for tr in closed])), 1) if closed else None,
        "time_in_market": round(float(np.mean(pos[cut:] != 0)) * 100, 1),
        "hold_both_return": round((hold[-1] - 1) * 100, 2),
        "hold_both_drawdown": round(float(np.min(hold / np.maximum.accumulate(hold) - 1)) * 100, 2),
        "list": trades[-40:],
    }
    if not series:
        return out
    out["series"] = {
        "dates": dates, "a": [round(float(v), 2) for v in pa / pa[0] * 100], "b": [round(float(v), 2) for v in pb / pb[0] * 100],
        "z": [round(float(v), 3) for v in z],
        "equity": [None] * cut + [round(float(v) * 100, 2) for v in eq],
        "hold": [None] * cut + [round(float(v) * 100, 2) for v in hold],
    }
    return out
