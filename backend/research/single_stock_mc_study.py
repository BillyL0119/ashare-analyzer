"""
Should the public Monte Carlo page (one stock) run on the portfolio engine's market-part model?
(services/monte_carlo.py against services/portfolio_mc.py with one holding; a check of a forecast tool)

    .venv/bin/python -m research.single_stock_mc_study      (from backend/, about 10 minutes)

The page simulates a stock from its own three years alone. The desk's engine splits a stock into a market part
(with a century of market memory and a crisis-beta floor) and the stock's own part. For 50 stocks held together the
split was decisive. For ONE stock the stock's own swings dominate, so the gain is an open question; this measures it.

At every month-end from 2005, 30 large caps drawn at random; each engine sees only what was known that day and gives
its quantiles for 1, 3, 6 and 12 months; the real outcome is looked up (a stock that stops trading keeps its last
price). Scored in log-return terms.

  page     services/monte_carlo.simulate: the stock's own GJR-GARCH, its own past shocks, drift 25% own + 75% prior
  market   portfolio_mc with one holding: beta x market (the index's whole past, crisis floor) + own part, prior drift
  robust   the page's model with its reaction to one day's shock capped (Beta-t-GARCH, as in market_vol_study.py:
           an earnings gap of 20% is one day's news, and plain GARCH turns it into weeks of simulated turmoil)

The rule, written before the first run, the same for both candidates: the page switches for US stocks only if the
candidate's pinball loss is lower on start dates before 2016 AND at least 1% lower on start dates from 2016 (looked
at once), and its 90% band is no further from 90% than the page's at any horizon by more than a point. A change to
a public page that people and the iOS app already use has to earn itself.

Result (2026-12-02, 7,500 forecasts): the page stays as it is. Its bands are honest already (90% band: 90.8% at one
month, 89.9% at twelve). "market" is 1.2% better before 2016 and 0.5% WORSE from 2016, with bands too wide (93%);
"robust" is level (-0.3%, +0.1%). Neither meets the rule.
"""
import json
import os
import sys
import time

import numpy as np

from research import market_vol_study as mv
from research.sharadar_data import COMPACT, Panel
from research.trend_timing import daily_index
from services import monte_carlo as mc
from services import portfolio_mc as pmc

PER_MONTH = 30
PATHS = 2000
UNIVERSE = 500
HORIZONS = (21, 63, 126, 252)
DD_DAYS = (63, 126, 252)          # the page offers 60, 125 and 252 days
LEVELS = (5, 10, 25, 50, 75, 90, 95)


def pinball(qs, x):
    total = 0.0
    for level, q in zip(LEVELS, qs):
        u, d = level / 100.0, x - q
        total += u * d if d >= 0 else (u - 1) * d
    return total / len(LEVELS)


def score(qs, x):
    return {"pinball": pinball(qs, x), "in50": qs[2] <= x <= qs[4], "in80": qs[1] <= x <= qs[5], "in90": qs[0] <= x <= qs[6],
            "below5": x < qs[0], "above95": x > qs[6], "below_median": x < qs[3]}


def main():
    import warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    t0 = time.time()
    P = Panel()
    adj = P.adj
    val = np.load(os.path.join(COMPACT, "valuation_monthly.npz"))
    level = daily_index(P, val)
    first = int(np.argmax(level != level[0])) - 1
    ends = list(P.month_ends())
    rng = np.random.default_rng(20261204)
    rows = []
    for k, i in enumerate(ends):
        if P.dates[i] < 20050101 or i < first + pmc.WINDOW + 1 or i + 252 >= len(P.dates):
            continue
        mcap = val["marketcap"][min(k, len(val["marketcap"]) - 1)].astype(float)
        with np.errstate(all="ignore"):
            win = adj[i - pmc.WINDOW: i + 1].astype(float)
            ok = (np.isfinite(win).mean(axis=0) >= 0.98) & np.isfinite(mcap) & (mcap > 0) & (win[-1] >= 5)
        pool = np.where(ok)[0]
        pool = pool[np.argsort(-mcap[pool])][:UNIVERSE]
        if len(pool) < 100:
            continue
        lo = max(first, i - pmc.CRISIS_HISTORY)
        with np.errstate(all="ignore"):
            m_long = np.diff(np.log(level[first: i + 1]))
            m_ten = np.diff(np.log(level[lo: i + 1]))
        cols = rng.choice(pool, size=PER_MONTH, replace=False)
        for c in cols:
            seed = int(P.dates[i]) + int(c)
            closes = win[:, c]
            closes = closes[np.isfinite(closes)]
            r = mc.log_returns(closes)
            if len(r) < 500:
                continue
            fwd = adj[i: i + 253, c].astype(float)
            for t in range(1, len(fwd)):
                if not np.isfinite(fwd[t]):
                    fwd[t] = fwd[t - 1]
            real = np.log(fwd / fwd[0])
            page = mc.simulate(r, 252, PATHS, "us", "", seed, drawdown_at=DD_DAYS)
            R = pmc.log_return_matrix(adj[i - pmc.WINDOW: i + 1, [c]])
            try:
                fits = pmc.fit(R, "us", None, seed, market_long=m_long)
            except ValueError:
                continue
            fits = pmc.crisis_fit(fits, pmc.log_return_matrix(adj[lo: i + 1, [c]]), m_ten)
            mkt = pmc.simulate(R, [1.0], n=PATHS, seed=seed, fits=fits)
            pr = mv.fit_robust(r)
            hr, zr = mv.filter_robust(r, pr)
            at, _, _ = mv.simulate("robust", pr, zr, hr[-1], hr[-1], mc.drift(r, pr["var_lr"], "us"), np.random.default_rng(seed), n=PATHS)
            row = {"date": int(P.dates[i]), "page": {}, "market": {}, "robust": {}, "dd": {}}
            for d in DD_DAYS:                          # the page engine's deepest drop inside the first d days
                path = np.exp(real[: d + 1])
                x = float(np.min(path / np.maximum.accumulate(path) - 1))
                p5, p25, p50 = np.percentile(page["worst_at"][d], (5, 25, 50))
                row["dd"][d] = {"worse_than_p5": x < p5, "worse_than_p25": x < p25, "worse_than_median": x < p50}
            for h in HORIZONS:
                x = float(real[h])
                row["page"][h] = score(page["pct"][h - 1], x)
                q = mkt["horizons"][str(h)]["pct"]
                row["market"][h] = score([float(np.log1p(q[str(lv)])) for lv in LEVELS], x)
                row["robust"][h] = score(np.percentile(at[h], LEVELS), x)
            rows.append(row)
        if len(rows) % 600 < PER_MONTH:
            print(f"  {P.dates[i]}  {len(rows)} forecasts  ({time.time() - t0:.0f}s)", flush=True)

    def block(sel, kind):
        out = {"forecasts": len(sel), "h": {}}
        for h in HORIZONS:
            it = [x[kind][h] for x in sel]
            out["h"][str(h)] = {k: round(100 * float(np.mean([y[k] for y in it])), 1) for k in ("in50", "in80", "in90", "below5", "above95", "below_median")}
            out["h"][str(h)]["pinball"] = round(1e4 * float(np.mean([y["pinball"] for y in it])), 1)
        out["pinball"] = round(float(np.mean([out["h"][str(h)]["pinball"] for h in HORIZONS])), 1)
        return out

    groups = {"starts before 2016": [x for x in rows if x["date"] < 20160101], "starts from 2016": [x for x in rows if x["date"] >= 20160101], "all": rows}
    kinds = ("page", "market", "robust")
    report = {"per_month": PER_MONTH, "paths": PATHS, "groups": {g: {k: block(sel, k) for k in kinds} for g, sel in groups.items()}}
    for g, sel in groups.items():
        report["groups"][g]["page"]["deepest_drop"] = {str(d): {k: round(100 * float(np.mean([x["dd"][d][k] for x in sel])), 1)
                                                               for k in ("worse_than_p5", "worse_than_p25", "worse_than_median")} for d in DD_DAYS}
    for g, both in report["groups"].items():
        gains = ", ".join(f"{k} {(both[k]['pinball'] / both['page']['pinball'] - 1) * 100:+.2f}%" for k in kinds[1:])
        print(f"\n{g}: {both['page']['forecasts']} forecasts   pinball loss against the page's: {gains}   (ideal: 50 / 80 / 90 inside, 5 below, 5 above)")
        print("  page's deepest drop inside the period, beyond its bad case / P25 / median (ideal 5 / 25 / 50): " + "; ".join(
            f"{d}d {v['worse_than_p5']} / {v['worse_than_p25']} / {v['worse_than_median']}" for d, v in both["page"]["deepest_drop"].items()))
        for kind in kinds:
            b = both[kind]
            print(f"  {kind:<7} pinball {b['pinball']}")
            for h, s in b["h"].items():
                print(f"      {h:>3}d in50 {s['in50']:5.1f} in80 {s['in80']:5.1f} in90 {s['in90']:5.1f} below5 {s['below5']:4.1f} above95 {s['above95']:4.1f} below median {s['below_median']:5.1f}  pinball {s['pinball']}")
    path = os.path.join(COMPACT, "..", "reports", "single_stock_mc_study.json")
    with open(path, "w") as fh:
        json.dump(report, fh, indent=1)
    print(f"\n{path}  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
