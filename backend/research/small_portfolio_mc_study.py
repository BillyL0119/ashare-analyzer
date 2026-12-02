"""
Are the Monte Carlo ranges honest for a SMALL portfolio, the kind a person actually holds?
(services/portfolio_mc.py as the journal uses it; a check of a risk tool, not a stock-picking test)

    .venv/bin/python -m research.small_portfolio_mc_study      (from backend/, about 10 minutes)

research/portfolio_mc_study.py checked the ranges on the desk's 50-stock model portfolio. The journal runs the same
engine on a handful of real holdings, where one stock's own trouble is not averaged away and where a stock that sat
still for three years gets a market beta near zero. This replays that case: at every month-end from 2005, four
portfolios of 3, 5, 8 and 12 large caps drawn at random with uneven weights; the simulation sees only what was
known that day (three years of the stocks, the index's whole past), then the real buy-and-hold result is looked up.

Two engines on the very same portfolios and simulated days:
  now     each stock's market part uses its three-year beta
  floor   the market part is at least the stock's crisis beta (portfolio_mc.crisis_betas over up to ten years
          before that day), the candidate
The rule for adopting the floor, written before the first run: over all the small portfolios, the share of real
12-month results under the simulated 5% line and the share of years whose deepest drop went beyond the simulated bad
case must both end closer to 5% than with "now" (or within one point of 5%), and the 12-month 90% band must not
hold more than 95% of the results. The 50-stock replay must then not get worse by the same measures.

Result (2026-12-02, 1,044 portfolios): "now" was already close (12-month results under the 5% line 4.5% of the time,
deepest drop beyond the bad case 6.2%; for low-beta portfolios 8.4%). With the floor: 4.4% and 5.2% (low beta 7.6%),
12-month 90% band 93.8%. On the 50-stock replay: 4.4 -> 4.0 and 6.4 -> 4.4. The rule is met on both and the floor
was adopted. Its price is a one-month band that is a little wide (95.3% inside the 90% band here, 92.7% for 50 stocks).
What settled it is today's market: over the last three years staples and oil majors had betas near zero, so "now"
gave a four-stock defensive account a bad-case deepest drop of -20% when the same four really fell 33% in 2020.

A third engine, on trial the same day:
  century  the floor, and the market part remembers a century (services/market_history.py: every US stock since
           1926) instead of the index's own years since 1998
Its rule, written before the run: adopted if, here AND on the 50-stock replay, the pinball loss (the score for
quantile forecasts, averaged over the seven quantiles and four horizons) is not higher than "floor" and the 12-month
share under the 5% line and the share of deepest drops beyond the bad case both stay within 2 points of 5%.
Result: the century scored better (pinball 305.0 against 309.9; 12-month "50%" band 57% against 63%) but the deepest
drop went beyond the bad case 7.2% of the time (5.2%): outside the rule, not adopted as it stood. Pairing a simulated
crash day with the stocks' own shocks from a window day of like severity (instead of a random day) changed nothing
(7.4%, pinball 304.2) and was dropped.

And one engine that was already running without having been replayed:
  ten      the floor, with a market memory of ten years. This is what the journal's card ran on until 2026-12-02 (SPY's
           ten years of prices were all the market history the server had), while the calibration it quotes comes
           from "floor", whose market part remembers back to 1998.
Its rule, written before the run: the journal moves to the longer memory (the years back to 1998 from
services/market_history.py in front of SPY's ten) unless "ten" has BOTH a lower pinball loss than "floor" and a share
of deepest drops beyond the bad case at least as close to 5%.
Result: "ten" scores about the same (pinball 309.2 against 309.9) and lets the deepest drop go beyond the bad case
6.5% of the time against 5.2% (low-beta portfolios 9.2% against 7.6%). The journal moved to the longer memory
(services/holdings_risk.MEMORY_FROM).
"""
import json
import os
import sys
import time

import numpy as np

from research.sharadar_data import COMPACT, Panel
from research.trend_timing import daily_index
from services import market_history
from services import portfolio_mc as pmc

SIZES = (3, 5, 8, 12)
PATHS = 1000
UNIVERSE = 500
LONG = 2520


def forward(adj, i, cols, w, days):
    seg = adj[i: i + days + 1, cols].astype(float)
    for t in range(1, len(seg)):                       # a stock that stops trading keeps its last price
        bad = ~np.isfinite(seg[t])
        seg[t, bad] = seg[t - 1, bad]
    return (seg / seg[0]) @ w


QUANTILES = ("5", "10", "25", "50", "75", "90", "95")
VARIANTS = ("now", "floor", "century", "ten")


def pinball(q: dict, x: float) -> float:
    total = 0.0
    for name in QUANTILES:
        u, d = int(name) / 100.0, x - q[name]
        total += u * d if d >= 0 else (u - 1) * d
    return total / len(QUANTILES)


def score(sim, real):
    row = {"h": {}}
    for h in pmc.HORIZONS:
        if len(real) > h:
            q = sim["horizons"][str(h)]["pct"]
            x = float(real[h] - 1)
            row["h"][h] = {"in50": q["25"] <= x <= q["75"], "in90": q["5"] <= x <= q["95"], "below5": x < q["5"],
                           "above95": x > q["95"], "below_median": x < q["50"], "pinball": pinball(q, x)}
    if len(real) > 252:
        dd = float(np.min(real / np.maximum.accumulate(real) - 1))
        row["dd"] = {"worse_than_p5": dd < sim["drawdown"]["5"], "worse_than_p25": dd < sim["drawdown"]["25"],
                     "worse_than_median": dd < sim["drawdown"]["50"]}
    return row


def block(rows):
    def share(items, key):
        return round(100 * float(np.mean([it[key] for it in items])), 1) if items else None
    out = {"portfolios": len(rows), "h": {}}
    for h in pmc.HORIZONS:
        it = [r["h"][h] for r in rows if h in r["h"]]
        out["h"][str(h)] = {k: share(it, k) for k in ("in50", "in90", "below5", "above95", "below_median")}
        out["h"][str(h)]["pinball"] = round(1e4 * float(np.mean([x["pinball"] for x in it])), 1) if it else None
    out["pinball"] = round(float(np.mean([out["h"][str(h)]["pinball"] for h in pmc.HORIZONS])), 1)
    dd = [r["dd"] for r in rows if "dd" in r]
    out["drawdown"] = {k: share(dd, k) for k in ("worse_than_p5", "worse_than_p25", "worse_than_median")}
    return out


def main():
    import warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    t0 = time.time()
    P = Panel()
    adj = P.adj
    val = np.load(os.path.join(COMPACT, "valuation_monthly.npz"))
    level = daily_index(P, val)
    first = int(np.argmax(level != level[0])) - 1
    d0 = str(P.dates[first + 1])
    century = market_history.before(f"{d0[:4]}-{d0[4:6]}-{d0[6:]}")
    if not len(century):
        sys.exit("no century file: run tools/market_history_fetch.py first")
    ends = list(P.month_ends())
    rng = np.random.default_rng(20261203)
    rows = []                                           # (date, size, ordinary beta, floored beta, score now, score floor)
    for k, i in enumerate(ends):
        if P.dates[i] < 20050101 or i < first + pmc.WINDOW + 1 or i + 21 >= len(P.dates):
            continue
        mc = val["marketcap"][min(k, len(val["marketcap"]) - 1)].astype(float)
        with np.errstate(all="ignore"):
            win = adj[i - pmc.WINDOW: i + 1].astype(float)
            full = np.isfinite(win).mean(axis=0) >= 0.95
            ok = full & np.isfinite(mc) & (mc > 0) & (win[-1] >= 5)
        pool = np.where(ok)[0]
        pool = pool[np.argsort(-mc[pool])][:UNIVERSE]
        if len(pool) < 100:
            continue
        lo = max(first, i - LONG)
        with np.errstate(all="ignore"):
            m_long = np.diff(np.log(level[first: i + 1]))
            m_ten = np.diff(np.log(level[lo: i + 1]))
        for size in SIZES:
            cols = rng.choice(pool, size=size, replace=False)
            w = rng.dirichlet(np.ones(size))
            seed = int(P.dates[i]) + size
            R = pmc.log_return_matrix(adj[i - pmc.WINDOW: i + 1, cols])
            try:
                fits = pmc.fit(R, "us", None, seed, market_long=m_long)
            except ValueError:
                continue
            crisis = pmc.crisis_betas(pmc.log_return_matrix(adj[lo: i + 1, cols]), m_ten, fits["beta"])
            real = forward(adj, i, cols, w, 252)
            now = pmc.simulate(R, w, n=PATHS, seed=seed, fits=fits)
            floor = pmc.simulate(R, w, n=PATHS, seed=seed, fits=pmc.with_beta_floor(fits, crisis))
            wide = pmc.fit(R, "us", None, seed, market_long=np.concatenate([century, m_long]))
            cent = pmc.simulate(R, w, n=PATHS, seed=seed, fits=pmc.with_beta_floor(wide, crisis))
            short = pmc.fit(R, "us", None, seed, market_long=m_ten)
            ten = pmc.simulate(R, w, n=PATHS, seed=seed, fits=pmc.with_beta_floor(short, crisis))
            rows.append({"date": int(P.dates[i]), "size": size, "beta": float(w @ fits["beta"]), "crisis": float(w @ crisis),
                         "now": score(now, real), "floor": score(floor, real), "century": score(cent, real), "ten": score(ten, real),
                         "p5": (now["horizons"]["252"]["pct"]["5"], floor["horizons"]["252"]["pct"]["5"]),
                         "dd5": (now["drawdown"]["5"], floor["drawdown"]["5"])})
        if len(rows) % 96 == 0:
            print(f"  {P.dates[i]}  {len(rows)} portfolios  ({time.time() - t0:.0f}s)", flush=True)

    groups = {"all": rows, "3 or 5 holdings": [r for r in rows if r["size"] <= 5], "8 or 12 holdings": [r for r in rows if r["size"] >= 8],
              "low beta (under 0.8)": [r for r in rows if r["beta"] < 0.8], "others": [r for r in rows if r["beta"] >= 0.8],
              "starts before 2016": [r for r in rows if r["date"] < 20160101], "starts from 2016": [r for r in rows if r["date"] >= 20160101]}
    report = {"sizes": SIZES, "paths": PATHS, "ideal": {"in50": 50, "in90": 90, "below5": 5, "above95": 5, "worse_than_p5": 5},
              "average_beta": round(float(np.mean([r["beta"] for r in rows])), 2),
              "average_crisis_beta": round(float(np.mean([r["crisis"] for r in rows])), 2),
              "average_bad_case_12m": [round(float(np.mean([r["p5"][v] for r in rows])) * 100, 1) for v in (0, 1)],
              "average_bad_case_drop": [round(float(np.mean([r["dd5"][v] for r in rows])) * 100, 1) for v in (0, 1)],
              "groups": {g: {v: block([r[v] for r in sel]) for v in VARIANTS} for g, sel in groups.items()}}
    path = os.path.join(COMPACT, "..", "reports", "small_portfolio_mc_study.json")
    with open(path, "w") as fh:
        json.dump(report, fh, indent=1)
    print(f"\naverage beta {report['average_beta']}, with the crisis floor {report['average_crisis_beta']}; average 12-month bad case "
          f"{report['average_bad_case_12m'][0]}% -> {report['average_bad_case_12m'][1]}%, bad-case deepest drop "
          f"{report['average_bad_case_drop'][0]}% -> {report['average_bad_case_drop'][1]}%")
    for g, both in report["groups"].items():
        print(f"\n{g}: {both['now']['portfolios']} portfolios   (ideal: 50 / 90 inside, 5 below, 5 above; deepest drop beyond the bad case 5)")
        for v in VARIANTS:
            b = both[v]
            line = "  ".join(f"{h}d in50 {s['in50']} in90 {s['in90']} below5 {s['below5']} above95 {s['above95']}" for h, s in b["h"].items() if h in ("21", "252"))
            print(f"  {v:<8} pinball {b['pinball']:<6} {line}  | drop beyond bad case {b['drawdown']['worse_than_p5']}, beyond P25 {b['drawdown']['worse_than_p25']}, median {b['drawdown']['worse_than_median']}")
    print(f"\n{path}  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
