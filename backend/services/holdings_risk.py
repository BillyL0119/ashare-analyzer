"""
Risk of the journal's real holdings (routers/journal.py): the portfolio Monte Carlo of services/portfolio_mc.py on
the stocks actually held, at their current weights, with SPY as the market.

  analyse()   ranges for 1-12 months, the worst drop inside a year, each holding's share of the bad cases, SPY alone
              for comparison, a replay of the 2020 crash and the 2022 bear market with today's holdings, and an
              estimate for 2008 (the price history here goes back ten years only) with the error such an estimate
              had on the real 2008.
  compare()   before a buy: the bad case with and without it, on the same simulated days, so the difference is the
              trade alone.

`history(symbol)` returns [{"date": "YYYY-MM-DD", "close": float}, ...] oldest first (services.nasdaq.daily_history:
split-adjusted, ten years). Cash is counted at no return: uninvested brokerage cash earns close to nothing.
"""
import numpy as np

from services import market_history
from services import portfolio_mc as pmc

MARKET = "SPY"
STRESS = (("covid_2020", "2020-02-19", "2020-03-23"), ("bear_2022", "2022-01-03", "2022-10-12"))
# 2008 is older than the price history, so it is estimated: the S&P 500 fell about 55% from 2007-10-09 to 2009-03-09
# (dividends included), and a portfolio that moves beta times as much as the market is scaled from that, compounding
# (beta 1: -55%, beta 1.5: -70%, beta 0.5: -33%). The beta is the crisis one the simulation also runs on
# (portfolio_mc.crisis_betas: how hard each holding fell on the market's worst days, never less than its three-year
# beta). The three-year beta alone made a drinks maker and an oil major look as if 2008 would hardly have touched them.
GFC_INDEX_DROP = -0.55
# How far off such an estimate was on the real 2008 (research/crisis_beta_study.py, 2026-12-02: large caps of
# 2007-10-09, random portfolios with uneven weights, betas from prices up to that day), by how concentrated the money
# is. Effective number of holdings = 1 / sum(weight^2): (below this, mean error in points, and one time in ten the
# real drop was deeper than the estimate by this many points).
GFC_ERROR = ((1.5, 16, 30), (2.5, 12, 21), (4.0, 10, 15), (7.0, 8, 11), (12.0, 7, 7), (float("inf"), 6, 3))
MAX_HOLDINGS = 60
# The market part remembers back to here, as in the replays whose calibration the card quotes
# (research/portfolio_mc_study.py, small_portfolio_mc_study.py). SPY's prices cover ten years; the years before them
# come from services/market_history.py. Until 2026-12-02 the journal ran on the ten years alone, a setting nobody had
# replayed: when it was, the deepest drop went beyond the bad case 6.5% of the time against 5.2% with this memory.
MEMORY_FROM = "1998-12-31"
PATHS = 4000


class RiskError(ValueError):
    pass


def _matrix(symbols, history):
    """(days, prices: len(days) x len(symbols) with NaN where a stock has no bar, market closes) on SPY's days."""
    mkt = history(MARKET) or []
    if len(mkt) < pmc.MIN_OBS + 1:
        raise RiskError("no market history")
    days = [r["date"] for r in mkt]
    row = {d: k for k, d in enumerate(days)}
    P = np.full((len(days), len(symbols)), np.nan)
    for j, s in enumerate(symbols):
        for r in history(s) or []:
            k = row.get(r["date"])
            if k is not None and r.get("close"):
                P[k, j] = r["close"]
    return days, P, np.array([r["close"] for r in mkt], dtype=float)


def _fit(symbols, history):
    days, P, m = _matrix(symbols, history)
    R = pmc.log_return_matrix(P[-(pmc.WINDOW + 1):])
    Rm = pmc.log_return_matrix(m)[:, 0]                   # SPY's ten years, day for day with the holdings
    long = market_history.extend(days[1], Rm, since=MEMORY_FROM)     # ... and the market's years before them
    seed = int(days[-1].replace("-", ""))
    fits = pmc.fit(R, "us", None, seed, market_long=long)
    # no holding counts as safer in a crash than it was on the market's worst days of these ten years
    return days, P, m, R, long, seed, pmc.crisis_fit(fits, pmc.log_return_matrix(P), Rm)


def gfc_estimate(values, betas) -> dict:
    """The 2008 row: the holdings' deepest drop if the index fell as it did then, from their crisis betas (the ones
    the simulation runs on: _fit), with the error such an estimate had on the real 2008 for a portfolio this
    concentrated. Cash is left out, as in the replayed episodes."""
    w = np.asarray(values, dtype=float)
    w = w / w.sum()
    beta = float(w @ np.asarray(betas, dtype=float))
    spread = 1.0 / float(w @ w)
    error, deeper = next((e, d) for top, e, d in GFC_ERROR if spread < top)
    return {"name": "gfc_2008", "estimate": True, "beta": round(beta, 2), "index": pmc.pct(GFC_INDEX_DROP),
            "portfolio": pmc.pct(float(np.exp(max(beta, 0.0) * np.log(1 + GFC_INDEX_DROP)) - 1)),
            "effective_holdings": round(spread, 1), "error": error, "deeper": deeper}


def _stress(days, P, m, weights):
    """Deepest drop inside each episode of today's holdings at today's stock weights (cash left out), and SPY's."""
    out = []
    w = np.asarray(weights, dtype=float)
    for name, start, end in STRESS:
        a = next((k for k, d in enumerate(days) if d >= start), None)
        b = next((k for k in range(len(days) - 1, -1, -1) if days[k] <= end), None)
        if a is None or b is None or a >= b or days[0] > start:                 # the history starts after the episode began
            continue
        have = np.isfinite(P[a]) & (w > 0)
        row = {"name": name, "from": days[a], "to": days[b], "stocks": int(have.sum()), "of": int((w > 0).sum()),
               "index": pmc.pct(pmc.deepest_drop(m[a: b + 1]))}
        if have.any() and w[have].sum() >= 0.5 * w.sum():                        # at least half the money existed then
            seg = P[a: b + 1][:, have].copy()
            for t in range(1, len(seg)):
                bad = ~np.isfinite(seg[t])
                seg[t, bad] = seg[t - 1, bad]
            row["portfolio"] = pmc.pct(pmc.deepest_drop((seg / seg[0]) @ (w[have] / w[have].sum())))
        out.append(row)
    return out


def analyse(positions: dict, cash: float, history, n: int = PATHS) -> dict:
    """positions: {symbol: value in dollars}; cash in dollars."""
    symbols = sorted(s for s, v in positions.items() if v > 0)
    if not symbols:
        raise RiskError("no holdings")
    if len(symbols) > MAX_HOLDINGS:
        raise RiskError("too many holdings")
    days, P, m, R, long, seed, fits = _fit(symbols, history)
    values = np.array([positions[s] for s in symbols], dtype=float)
    cash = max(0.0, float(cash))
    sim = pmc.simulate(R, values, cash=cash, n=n, seed=seed, fits=fits)
    gfc = gfc_estimate(values, [h["beta"] for h in sim["holdings"]])
    out = {"as_of": days[-1], "paths": n, "window_days": int(fits["T"]), "risk": pmc.summary(sim),
           "index": pmc.summary(pmc.simulate(long[:, None], [1.0], n=n, seed=seed, window=len(long))),
           "spread": {"average_stock_vol": pmc.pct(sim["weighted_vol"] / max(1e-9, 1 - sim["cash"])),
                      "portfolio_vol": pmc.pct(sim["portfolio_vol"]),
                      "average_correlation": None if sim["avg_correlation"] is None else round(sim["avg_correlation"], 2)},
           "holdings": sorted(({"ticker": s, "weight": pmc.pct(h["weight"]), "tail_share": pmc.pct(h["tail_share"]),
                                "vol": pmc.pct(h["vol"], 0), "beta": round(h["beta"], 2), "short_history": h["proxy"]}
                               for s, h in zip(symbols, sim["holdings"])), key=lambda x: -(x["tail_share"] or 0)),
           "stress": [gfc] + _stress(days, P, m, values), "calibration": pmc.CALIBRATION,
           "market_history_from": MEMORY_FROM if len(long) > len(days) else days[0]}
    return out


def compare(positions: dict, cash: float, symbol: str, cost: float, history, n: int = 3000) -> dict:
    """The account before and after buying `cost` dollars of `symbol` out of cash: the 12-month bad case (5th
    percentile), the bad-case worst drop, and the stock's weight and share of the bad cases afterwards."""
    held = {s: v for s, v in positions.items() if v > 0}
    symbols = sorted(set(held) | {symbol})
    if len(symbols) > MAX_HOLDINGS or cost <= 0 or cost > cash + 0.01:
        raise RiskError("not comparable")
    days, P, m, R, _, seed, fits = _fit(symbols, history)
    j = symbols.index(symbol)
    if fits["proxy"][j]:
        raise RiskError("not enough history for the stock")
    before = np.array([held.get(s, 0.0) for s in symbols])
    after = before.copy()
    after[j] += cost
    a = pmc.simulate(R, before, cash=cash, n=n, seed=seed, fits=fits)
    b = pmc.simulate(R, after, cash=max(0.0, cash - cost), n=n, seed=seed, fits=fits)
    h = b["holdings"][j]
    return {"before": {"p5": pmc.pct(a["horizons"]["252"]["pct"]["5"]), "drop": pmc.pct(a["drawdown"]["5"])},
            "after": {"p5": pmc.pct(b["horizons"]["252"]["pct"]["5"]), "drop": pmc.pct(b["drawdown"]["5"])},
            "weight": pmc.pct(h["weight"]), "tail_share": pmc.pct(h["tail_share"]), "beta": round(h["beta"], 2),
            "vol": pmc.pct(h["vol"], 0)}
