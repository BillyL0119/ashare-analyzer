"""
The risk card of the desk's model portfolio (signals.json -> portfolio_risk), built weekly by research/signals.py:

  simulation   services/portfolio_mc.py on the current top 50, equal weight: fully invested, with the trend rule's
               cash share as it stands today, and the cap-weighted large-cap index on its own for comparison. Each
               stock's market part is floored at its crisis beta (portfolio_mc.crisis_fit)
  stress       the same 50 stocks (those that traded then) put back into 2008, the 2020 crash and 2022: the deepest
               drop of a buy-and-hold equal-weight portfolio inside each window, next to the index's. Model-free, and
               the answer to the simulation's blind spot: three calm years cannot imagine a crisis
               (research/portfolio_mc_study.py). Today's 50 are companies that survived those years, so the replay
               is, if anything, too kind.
  holdings     each stock's share of the loss in the worst 5% of simulated years (they add up to 100%)
"""
import numpy as np

from services import portfolio_mc as pmc

PATHS = 6000
STRESS = (                                       # peak to trough of the S&P 500 in each episode
    ("gfc_2008", 20071009, 20090309),
    ("covid_2020", 20200219, 20200323),
    ("bear_2022", 20220103, 20221012),
)


_pct, _slim, _deepest_drop = pmc.pct, pmc.summary, pmc.deepest_drop


def stress_replay(adj, dates, cols, level):
    out = []
    for name, start, end in STRESS:
        a, b = int(np.searchsorted(dates, start)), int(np.searchsorted(dates, end, side="right")) - 1
        if a >= b:
            continue
        have = [c for c in cols if np.isfinite(adj[a, c]) and adj[a, c] > 0]
        row = {"name": name, "from": int(dates[a]), "to": int(dates[b]), "stocks": len(have), "of": len(cols),
               "index": _pct(_deepest_drop(level[a: b + 1]))}
        if len(have) >= 10:
            row["portfolio"] = _pct(_deepest_drop(pmc.hold_values(adj[a: b + 1, have])))
        out.append(row)
    return out


def build(P, cols, level, invested_share=1.0, cash_rate=0.0):
    """cols: column indexes of the model portfolio in P.adj (rank order); level: the daily cap-weighted index."""
    adj, i = P.adj, len(P.dates) - 1
    cols = [int(c) for c in cols]
    n = len(cols)
    R = pmc.log_return_matrix(adj[i - pmc.WINDOW: i + 1, cols])
    seed = int(P.dates[i])
    first = max(0, int(np.argmax(level != level[0])) - 1)   # the index starts moving when valuations begin (1998)
    with np.errstate(all="ignore"):
        long = np.diff(np.log(level[first: i + 1]))          # the market's whole past: earlier crashes stay possible
    fits = pmc.fit(R, "us", None, seed, market_long=long)
    lo = max(first, i - pmc.CRISIS_HISTORY)                  # crisis betas: the market's worst days of the last ten years
    with np.errstate(all="ignore"):
        ten = np.diff(np.log(level[lo: i + 1]))
    fits = pmc.crisis_fit(fits, pmc.log_return_matrix(adj[lo: i + 1, cols]), ten)
    w = np.full(n, 1.0 / n)
    full = pmc.simulate(R, w, n=PATHS, seed=seed, fits=fits)
    out = {"as_of": int(P.dates[i]), "stocks": n, "paths": PATHS, "window_days": full["window"], "full": _slim(full)}
    if invested_share < 0.999:
        now = pmc.simulate(R, w * invested_share, cash=1 - invested_share, cash_rate=cash_rate, n=PATHS, seed=seed, fits=fits)
        out["now"] = _slim(now)
    out["index"] = _slim(pmc.simulate(long[:, None], [1.0], n=PATHS, seed=seed, window=len(long)))
    out["market_history_from"] = int(P.dates[first])
    out["spread"] = {"average_stock_vol": _pct(full["weighted_vol"]), "portfolio_vol": _pct(full["portfolio_vol"]),
                     "average_correlation": None if full["avg_correlation"] is None else round(full["avg_correlation"], 2)}
    out["holdings"] = sorted(({"ticker": str(P.tickers[c]), "tail_share": _pct(h["tail_share"]), "vol": _pct(h["vol"], 0), "beta": round(h["beta"], 2),
                               "short_history": h["proxy"]} for c, h in zip(cols, full["holdings"])),
                             key=lambda x: -(x["tail_share"] or 0))
    out["stress"] = stress_replay(adj, P.dates, cols, level)
    return out
