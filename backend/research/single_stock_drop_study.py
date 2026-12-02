"""
The public Monte Carlo page's "deepest drop on the way": which simulated percentile is an honest bad case?
(services/monte_carlo.py; a check of a forecast tool)

    .venv/bin/python -m research.single_stock_drop_study      (from backend/, about 3 minutes)

The deepest drop from a high inside the period, per simulated path, is easy to compute. Its 5% line turned out too
mild at long horizons (single_stock_mc_study.py: for US large caps picked at random, which includes the ones that
later collapsed, the real drop went beyond it 6.4%, 7.7% and 10.5% of the time at 3, 6 and 12 months; the middle
and the 25% line are right). Three calm years of one stock's prices cannot imagine what a crisis year does to it.

So the page's "bad case" reads a deeper simulated percentile. Which one is decided here and nowhere else: for each
period, the one of LEVELS that the real drop went beyond closest to 5% of the time on start dates BEFORE 2016; the
later start dates then say whether that held. Nothing under 1% is considered: the first percentile of a few thousand
paths is a stable number, a quarter of a percent is not. The same 30 random large caps a month as the other study.

Result (2026-12-02, 7,500 forecasts): 3 months -> the 3% line (beaten 5.1% of the time before 2016, 4.0% after);
6 months -> the 1.5% line (5.0%, 3.6%); 12 months -> the 1% line, which is still too mild for the years around 2008
(see the printed table) and about right since 2016. services/monte_carlo.DROP_BAD_LEVEL holds the three levels and
the page prints how often each was beaten.
"""
import json
import os
import sys
import time

import numpy as np

from research.sharadar_data import COMPACT, Panel
from services import monte_carlo as mc
from services import portfolio_mc as pmc

PER_MONTH = 30
PATHS = 4000
UNIVERSE = 500
DD_DAYS = (63, 126, 252)
TARGET = 5.0
LEVELS = (5.0, 4.0, 3.0, 2.5, 2.0, 1.5, 1.0)


def main():
    import warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    t0 = time.time()
    P = Panel()
    adj = P.adj
    val = np.load(os.path.join(COMPACT, "valuation_monthly.npz"))
    ends = list(P.month_ends())
    rng = np.random.default_rng(20261204)
    rows = []                                           # (date, {days: share of simulated paths with a deeper drop than the real one})
    for k, i in enumerate(ends):
        if P.dates[i] < 20050101 or i < pmc.WINDOW + 1 or i + 252 >= len(P.dates):
            continue
        mcap = val["marketcap"][min(k, len(val["marketcap"]) - 1)].astype(float)
        with np.errstate(all="ignore"):
            win = adj[i - pmc.WINDOW: i + 1].astype(float)
            ok = (np.isfinite(win).mean(axis=0) >= 0.98) & np.isfinite(mcap) & (mcap > 0) & (win[-1] >= 5)
        pool = np.where(ok)[0]
        pool = pool[np.argsort(-mcap[pool])][:UNIVERSE]
        if len(pool) < 100:
            continue
        for c in rng.choice(pool, size=PER_MONTH, replace=False):
            closes = win[:, c]
            r = mc.log_returns(closes[np.isfinite(closes)])
            if len(r) < 500:
                continue
            fwd = adj[i: i + 253, c].astype(float)
            for t in range(1, len(fwd)):
                if not np.isfinite(fwd[t]):
                    fwd[t] = fwd[t - 1]
            path = fwd / fwd[0]
            sim = mc.simulate(r, 252, PATHS, "us", "", int(P.dates[i]) + int(c), drawdown_at=DD_DAYS)
            pit = {}
            for d in DD_DAYS:
                seg = path[: d + 1]
                x = float(np.min(seg / np.maximum.accumulate(seg) - 1))
                pit[d] = float(np.mean(sim["worst_at"][d] < x)) * 100          # percent of paths that fell further
            rows.append((int(P.dates[i]), pit))
    dev = [p for d, p in rows if d < 20160101]
    check = [p for d, p in rows if d >= 20160101]
    report = {"forecasts": len(rows), "before_2016": len(dev), "from_2016": len(check), "paths": PATHS, "periods": {}}
    print(f"{len(rows)} forecasts ({len(dev)} before 2016, {len(check)} from 2016), {PATHS} paths  ({time.time() - t0:.0f}s)")
    for d in DD_DAYS:
        a = np.array([p[d] for p in dev])
        b = np.array([p[d] for p in check])
        level = min(LEVELS, key=lambda lv: (abs(float(np.mean(a < lv)) * 100 - TARGET), -lv))   # chosen on the early start dates only
        both = np.concatenate([a, b])
        out = {"level": level, "before_2016_beyond": round(float(np.mean(a < level)) * 100, 1), "from_2016_beyond": round(float(np.mean(b < level)) * 100, 1),
               "all_beyond": round(float(np.mean(both < level)) * 100, 1), "all_middle": round(float(np.mean(both < 50)) * 100, 1),
               "by_level_before_2016": {str(lv): round(float(np.mean(a < lv)) * 100, 1) for lv in LEVELS},
               "by_level_from_2016": {str(lv): round(float(np.mean(b < lv)) * 100, 1) for lv in LEVELS},
               "at_5": [round(float(np.mean(a < 5)) * 100, 1), round(float(np.mean(b < 5)) * 100, 1)],
               "middle": [round(float(np.mean(a < 50)) * 100, 1), round(float(np.mean(b < 50)) * 100, 1)]}
        report["periods"][str(d)] = out
        print(f"  {d:>3} days: the simulated 5% line was beaten {out['at_5'][0]}% / {out['at_5'][1]}% of the time (before / from 2016); "
              f"the {level}% line: {out['before_2016_beyond']}% / {out['from_2016_beyond']}% (all {out['all_beyond']}%); the middle: {out['middle'][0]}% / {out['middle'][1]}% (all {out['all_middle']}%)")
        print("        by level, before 2016: " + "  ".join(f"{lv}%: {v}" for lv, v in out["by_level_before_2016"].items()))
        print("        by level, from 2016:   " + "  ".join(f"{lv}%: {v}" for lv, v in out["by_level_from_2016"].items()))
    path = os.path.join(COMPACT, "..", "reports", "single_stock_drop_study.json")
    with open(path, "w") as fh:
        json.dump(report, fh, indent=1)
    print(f"{path}  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
