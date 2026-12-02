"""
Are the portfolio Monte Carlo ranges honest?  (services/portfolio_mc.py; a check of a risk tool, not a stock-picking test)

    .venv/bin/python -m research.portfolio_mc_study      (from backend/, ~10 min)

At every month-end from 2005 the 50 best-ranked large caps (the desk's rule E scores, as known that day) are taken
as an equal-weight portfolio. The simulation sees only the three years of prices before that day and gives its
ranges for 1, 3, 6 and 12 months ahead; then the real buy-and-hold result is looked up (a stock that stops trading
keeps its last price). If the ranges are honest, the real result lands inside the 50% band half the time, inside
the 90% band nine times in ten, and below the "bad case" (5th percentile) one time in twenty. The same for the
deepest drop inside the following year.

The volatility model's settings are the single-stock engine's (tools/backtest_monte_carlo.py). Three structural choices
were made here, on 2026-12-02 (the second: the market part's volatility model and pool of past days use the whole
index history up to the start date, not three years; `--window-only` replays the version before it. The third: each
stock's market part is floored at its crisis beta, judged first on small portfolios in small_portfolio_mc_study.py;
`--no-floor` replays the version before it). A fourth is on trial with `--century`: the market part remembers a
century (services/market_history.py: every US stock since 1926) instead of the index's own years since 1998. Its rule,
written before the run: adopted if, here AND on the small portfolios, the pinball loss (the score for quantile
forecasts, averaged over the seven quantiles and four horizons) is not higher than with the shorter memory and the
12-month share under the 5% line and the share of deepest drops beyond the bad case both stay within 2 points of 5%.
(First run: the century alone scored better and put the bands almost exactly right, but the deepest drop went beyond
the bad case 8.8% of the time here, against 4.4%: not adopted as it stood. Nearly all of the extra misses are the
eleven month-ends before the 2020 crash. Pairing a simulated crash day with the stocks' own shocks from a window
day of like severity, instead of a random one, was tried next and changed nothing: 8.8% again, pinball 292.6.)
The first: a first version without the market part (each stock's volatility on its own) put the
real 12-month result below its 5% line 10.8% of the time and the worst drop beyond its bad case 17% of the time,
because a market-wide scare did not spread. The version with the market part is what runs now; start dates from
2016 on are reported separately as the check. Yearly windows from monthly starts overlap, so 250 starts are worth about 20
independent years: read the 12-month rows with that in mind.
"""
import json
import os
import sys
import time

import numpy as np

from research.factor_study import run
from research.portfolio_study import STEPS, choose, composite, sector_codes_of
from research.sharadar_data import COMPACT
from research.trend_timing import daily_index
from services import market_history
from services import portfolio_mc as pmc

TOP_N = 50
PATHS = 2000
LONG = "--window-only" not in sys.argv   # adopted 2026-12-02: the market part remembers its whole history
FLOOR = "--no-floor" not in sys.argv     # adopted 2026-12-02: each stock's market part at least its crisis beta
CENTURY = "--century" in sys.argv        # on trial 2026-12-02: the market's memory starts in 1926, not 1998
QUANTILES = ("5", "10", "25", "50", "75", "90", "95")


def pinball(q: dict, x: float) -> float:
    """The quantile (pinball) loss of the simulated quantiles against the real outcome, averaged over the quantiles."""
    total = 0.0
    for name in QUANTILES:
        u, d = int(name) / 100.0, x - q[name]
        total += u * d if d >= 0 else (u - 1) * d
    return total / len(QUANTILES)


def forward_values(adj, i, cols, days):
    """Buy-and-hold value of an equal-weight portfolio for `days` trading days after row i (start = 1)."""
    seg = adj[i: i + days + 1, cols].astype(float)
    for t in range(1, len(seg)):                       # a stock that stops trading keeps its last price
        bad = ~np.isfinite(seg[t])
        seg[t, bad] = seg[t - 1, bad]
    return (seg / seg[0]).mean(axis=1)


def main():
    import warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    t0 = time.time()
    books, months, _, latest = run(return_latest=True)
    P = latest["panel"]
    adj, ends = P.adj, list(latest["ends"])
    row_of = {int(d): r for r, d in enumerate(P.dates)}
    _, codes = sector_codes_of(P)
    cfg = dict(STEPS)["E +50 names"]
    # the market each stock is measured against: the daily cap-weighted large-cap index (weights from market caps
    # known at each month-end, so nothing here looks ahead)
    level = daily_index(P, np.load(os.path.join(COMPACT, "valuation_monthly.npz")))
    first = int(np.argmax(level != level[0])) - 1          # the index starts moving when valuations begin (1998)
    d0 = str(P.dates[first + 1])
    century = market_history.before(f"{d0[:4]}-{d0[4:6]}-{d0[6:]}") if CENTURY else np.empty(0)
    if CENTURY and not len(century):
        sys.exit("no century file: run tools/market_history_fetch.py first")
    rows, chosen_by_year = [], {}
    for month, liquid, large, signed, later in months:
        y = month // 10000
        if y < 2005:
            continue
        j = row_of[month]
        i = ends[ends.index(j) - 1]                    # the month-end the scores were known on
        if i < pmc.WINDOW + 1:
            continue
        if y not in chosen_by_year:
            chosen_by_year[y] = choose(books, "large", y)
        score = composite(signed, large, chosen_by_year[y], codes, cfg["sector_neutral"], cfg["ic_weights"])
        idx = np.where(large & np.isfinite(score))[0]
        cols = idx[np.argsort(-score[idx], kind="stable")][:TOP_N]
        if len(cols) < TOP_N:
            continue
        R = pmc.log_return_matrix(adj[i - pmc.WINDOW: i + 1, cols])
        with np.errstate(all="ignore"):
            Rm = np.diff(np.log(level[i - pmc.WINDOW: i + 1]))
        if LONG:                                        # the market's whole past up to that day, not only three years
            with np.errstate(all="ignore"):
                long = np.concatenate([century, np.diff(np.log(level[first: i + 1]))])
            fits = pmc.fit(R, "us", None, int(P.dates[i]), market_long=long)
            if FLOOR:                                   # crisis betas from up to ten years before that day
                lo = max(first, i - pmc.CRISIS_HISTORY)
                with np.errstate(all="ignore"):
                    ten = np.diff(np.log(level[lo: i + 1]))
                fits = pmc.crisis_fit(fits, pmc.log_return_matrix(adj[lo: i + 1, cols]), ten)
            sim = pmc.simulate(R, np.full(TOP_N, 1.0 / TOP_N), n=PATHS, seed=int(P.dates[i]), fits=fits)
        else:
            sim = pmc.simulate(R, np.full(TOP_N, 1.0 / TOP_N), market_returns=Rm, n=PATHS, seed=int(P.dates[i]))
        real = forward_values(adj, i, cols, 252)
        row = {"date": int(P.dates[i]), "h": {}}
        for h in pmc.HORIZONS:
            if len(real) > h:
                q = sim["horizons"][str(h)]["pct"]
                x = float(real[h] - 1)
                row["h"][h] = {"real": x, "pinball": pinball(q, x), "in50": q["25"] <= x <= q["75"], "in80": q["10"] <= x <= q["90"],
                               "in90": q["5"] <= x <= q["95"], "below5": x < q["5"], "above95": x > q["95"],
                               "below_median": x < q["50"]}
        if len(real) > 252:
            dd = float(np.min(real / np.maximum.accumulate(real) - 1))
            row["dd"] = {"real": dd, "worse_than_p5": dd < sim["drawdown"]["5"], "worse_than_p25": dd < sim["drawdown"]["25"],
                         "worse_than_median": dd < sim["drawdown"]["50"], "p5": sim["drawdown"]["5"], "p50": sim["drawdown"]["50"]}
        rows.append(row)
        if len(rows) % 24 == 0:
            print(f"  {row['date']}  {len(rows)} start dates  ({time.time() - t0:.0f}s)", flush=True)

    def share(items, key):
        return round(100 * float(np.mean([it[key] for it in items])), 1) if items else None

    def block(sel):
        out = {"starts": len(sel), "h": {}}
        for h in pmc.HORIZONS:
            it = [r["h"][h] for r in sel if h in r["h"]]
            out["h"][str(h)] = {"n": len(it), "in50": share(it, "in50"), "in80": share(it, "in80"), "in90": share(it, "in90"),
                                "below5": share(it, "below5"), "above95": share(it, "above95"),
                                "below_median": share(it, "below_median"),
                                "pinball": round(1e4 * float(np.mean([x["pinball"] for x in it])), 1) if it else None}
        out["pinball"] = round(float(np.mean([out["h"][str(h)]["pinball"] for h in pmc.HORIZONS])), 1)
        dd = [r["dd"] for r in sel if "dd" in r]
        out["drawdown"] = {"n": len(dd), "worse_than_p5": share(dd, "worse_than_p5"), "worse_than_p25": share(dd, "worse_than_p25"),
                           "worse_than_median": share(dd, "worse_than_median")}
        return out

    report = {"portfolio": f"top {TOP_N} by the desk's score, equal weight, bought and held", "paths": PATHS,
              "ideal": {"in50": 50, "in80": 80, "in90": 90, "below5": 5, "above95": 5, "below_median": 50,
                        "worse_than_p5": 5, "worse_than_p25": 25, "worse_than_median": 50},
              "all": block(rows),
              # as for the single-stock engine: start dates from 2016 on are the check on choices made before them
              "before_2016": block([r for r in rows if r["date"] < 20160101]),
              "from_2016": block([r for r in rows if r["date"] >= 20160101]),
              # the years a risk tool exists for: starts whose following 12 months lost more than 20%
              "worst_years": sorted(({"date": r["date"], "real_12m": round(r["h"][252]["real"] * 100, 1),
                                      "real_worst_drop": round(r["dd"]["real"] * 100, 1),
                                      "sim_bad_case_drop": round(r["dd"]["p5"] * 100, 1)}
                                     for r in rows if 252 in r["h"] and r["h"][252]["real"] < -0.20),
                                    key=lambda x: x["real_12m"])[:12]}
    name = ("portfolio_mc_study_window_only.json" if not LONG else "portfolio_mc_study_no_floor.json" if not FLOOR
            else "portfolio_mc_study_century.json" if CENTURY else "portfolio_mc_study.json")
    path = os.path.join(COMPACT, "..", "reports", name)
    with open(path, "w") as fh:
        json.dump(report, fh, indent=1)
    for name in ("all", "before_2016", "from_2016"):
        b = report[name]
        print(f"\n{name}: {b['starts']} start dates   (ideal: 50 / 80 / 90 inside, 5 below, 5 above)   pinball {b['pinball']}")
        for h, s in b["h"].items():
            print(f"  {h:>3}d  n={s['n']:3}  in50 {s['in50']}  in80 {s['in80']}  in90 {s['in90']}  below5 {s['below5']}  "
                  f"above95 {s['above95']}  below median {s['below_median']}")
        d = b["drawdown"]
        print(f"  worst drop in the year: worse than bad case {d['worse_than_p5']} (ideal 5), worse than P25 "
              f"{d['worse_than_p25']} (25), worse than median {d['worse_than_median']} (50)")
    print(f"\n{path}  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
