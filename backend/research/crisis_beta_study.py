"""
How should the journal's risk card guess what today's holdings would do in a 2008-size crash?
(services/holdings_risk.py; a check of a risk estimate, not a stock-picking test)

    .venv/bin/python -m research.crisis_beta_study      (from backend/, about a minute)

The journal has ten years of prices, so 2008 cannot be replayed on the holdings themselves. The card has to turn
the index's fall into a guess for the holdings with one number per stock: how hard it moves with the market. The
first version used the three-year beta the simulation fits. A stock that sat still through three calm years (a
drinks maker, an oil major) gets a beta near zero from that, and then the guess says it would hardly have fallen
in 2008. It fell with everything else.

This study measures the candidates on three real crashes, with only the prices known the day each one began:
large caps of that day, random portfolios of 1 to 40 of them with uneven weights, the guess for the portfolio's
deepest drop against the drop that happened. A stock that stops trading keeps its last price.

  beta_3y      least squares on the last 756 days (what the simulation uses for ordinary days)
  beta_long    the same over up to ten years
  blume        0.67 x beta_3y + 0.33 (the textbook pull towards 1)
  tail         only the market's worst tenth of days in up to ten years: sum(stock x market) / sum(market^2)
  tail_floor   the larger of tail and beta_3y
and two ways of turning a beta into a drop: (1 + index drop) ^ beta - 1 ("log") or beta x index drop ("linear").

Result (2026-12-02): beta_3y is the mildest of all in 2020 (too mild by 5 to 6 points on average, by 10 or more for a
third of five-stock portfolios); beta_long and tail fail in 2008, their ten years being the dot-com years when old
industries barely moved with the index. tail_floor with the log rule has the smallest bias across the three crashes
(within about 4 points for any size) and the fewest badly-too-mild guesses, and is what the card uses. The error by
how concentrated the money is (the last table) is printed on the card next to the guess.
"""
import json
import os
import sys
import time

import numpy as np

from research.sharadar_data import COMPACT, Panel
from research.trend_timing import daily_index

EPISODES = [("gfc_2008", 20071009, 20090309), ("covid_2020", 20200219, 20200323), ("bear_2022", 20220103, 20221012)]
SIZES = (1, 2, 3, 5, 10, 20, 40)
CHOSEN = ("tail_floor", "log")            # what services/holdings_risk.py uses; its error by how concentrated the money is
BINS = (1.0, 1.5, 2.5, 4.0, 7.0, 12.0, 1e9)  # effective number of holdings: 1 / sum(weight^2)
DRAWS = 1500
SHORT, LONG = 756, 2520
TAIL = 0.10
UNIVERSE = 500


def deepest(path):
    return float(np.min(path / np.maximum.accumulate(path) - 1))


def betas(lr, mr):
    """lr: days x stocks log returns (NaN = no bar), mr: the index's. Every candidate, per stock."""
    T, N = lr.shape
    out = {k: np.full(N, np.nan) for k in ("beta_3y", "beta_long", "tail", "tail_ols")}
    cut = np.quantile(mr, TAIL)
    for j in range(N):
        r = lr[:, j]
        ok = np.isfinite(r)
        if ok[-SHORT:].sum() < SHORT * 0.95:                       # the card needs three full years as well
            continue
        s, m = r[-SHORT:][ok[-SHORT:]], mr[-SHORT:][ok[-SHORT:]]
        mm = m - m.mean()
        out["beta_3y"][j] = mm @ (s - s.mean()) / (mm @ mm)
        s, m = r[ok], mr[ok]
        mm = m - m.mean()
        out["beta_long"][j] = mm @ (s - s.mean()) / (mm @ mm)
        bad = m <= cut
        if bad.sum() >= 40:
            out["tail"][j] = (s[bad] @ m[bad]) / (m[bad] @ m[bad])
            mb = m[bad] - m[bad].mean()
            out["tail_ols"][j] = mb @ (s[bad] - s[bad].mean()) / (mb @ mb)
    out["blume"] = 0.67 * out["beta_3y"] + 0.33
    out["tail_floor"] = np.fmax(out["tail"], out["beta_3y"])
    return out


def main():
    import warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    t0 = time.time()
    P = Panel()
    val = np.load(os.path.join(COMPACT, "valuation_monthly.npz"))
    level = daily_index(P, val)
    first = int(np.argmax(level != level[0])) - 1
    ends = list(P.month_ends())
    rng = np.random.default_rng(20261202)
    report = {"episodes": {}, "sizes": SIZES, "draws": DRAWS, "tail_share": TAIL}
    for name, start, end in EPISODES:
        a = int(np.searchsorted(P.dates, start))
        b = int(np.searchsorted(P.dates, end, side="right")) - 1
        lo = max(first, a - LONG)
        k = max(i for i, e in enumerate(ends) if e <= a) - 0
        mc = val["marketcap"][min(k, len(val["marketcap"]) - 1)].astype(float)
        with np.errstate(all="ignore"):
            lr = np.diff(np.log(P.adj[lo: a + 1].astype(float)), axis=0)
            mr = np.diff(np.log(level[lo: a + 1]))
        B = betas(lr, mr)
        ok = np.isfinite(B["tail"]) & np.isfinite(B["beta_3y"]) & np.isfinite(mc) & (mc > 0) & np.isfinite(P.adj[a]) & (P.adj[a] > 0)
        cols = np.where(ok)[0]
        cols = cols[np.argsort(-mc[cols])][:UNIVERSE]
        seg = P.adj[a: b + 1, cols].astype(float)
        for t in range(1, len(seg)):                                # a stock that stops trading keeps its last price
            gone = ~np.isfinite(seg[t])
            seg[t, gone] = seg[t - 1, gone]
        rel = seg / seg[0]
        D = deepest(level[a: b + 1])
        est_names = ("beta_3y", "beta_long", "blume", "tail", "tail_ols", "tail_floor")
        block = {"from": int(P.dates[a]), "to": int(P.dates[b]), "index_drop": round(D * 100, 1), "stocks": len(cols),
                 "history_days": int(len(mr)), "median_beta": {e: round(float(np.median(B[e][cols])), 2) for e in est_names},
                 "sizes": {}}
        spread, miss = [], []                                    # per draw: effective holdings, real minus the chosen guess
        for size in SIZES:
            actual = np.empty(DRAWS)
            guess = {(e, how): np.empty(DRAWS) for e in est_names for how in ("log", "linear")}
            for d in range(DRAWS):
                pick = rng.choice(len(cols), size=size, replace=False)
                w = rng.dirichlet(np.ones(size))
                actual[d] = deepest(rel[:, pick] @ w)
                spread.append(1.0 / float(w @ w))
                for e in est_names:
                    bp = max(0.0, float(w @ B[e][cols[pick]]))
                    guess[(e, "log")][d] = np.exp(bp * np.log(1 + D)) - 1
                    guess[(e, "linear")][d] = max(-1.0, bp * D)
            miss.extend((actual - guess[CHOSEN]) * 100)
            rows = {}
            for (e, how), g in guess.items():
                err = (actual - g) * 100                           # negative: the real drop was deeper than the guess
                rows[f"{e}/{how}"] = {"bias": round(float(err.mean()), 1), "mae": round(float(np.abs(err).mean()), 1),
                                      "too_mild_10": round(float((err < -10).mean()) * 100, 1),
                                      "too_harsh_10": round(float((err > 10).mean()) * 100, 1)}
            block["sizes"][str(size)] = {"actual_mean": round(float(actual.mean()) * 100, 1), "estimators": rows}
        spread, miss = np.array(spread), np.array(miss)
        block["chosen_by_effective_holdings"] = []
        for lo_, hi_ in zip(BINS[:-1], BINS[1:]):
            sel = (spread >= lo_) & (spread < hi_)
            if sel.sum() >= 200:
                block["chosen_by_effective_holdings"].append({
                    "from": lo_, "to": None if hi_ > 1e8 else hi_, "n": int(sel.sum()), "bias": round(float(miss[sel].mean()), 1),
                    "mae": round(float(np.abs(miss[sel]).mean()), 1), "too_mild_10": round(float((miss[sel] < -10).mean()) * 100, 1),
                    "deeper_by_p90": round(float(-np.percentile(miss[sel], 10)), 1)})     # one time in ten the real drop was this much deeper
        report["episodes"][name] = block
        print(f"\n{name}: {block['from']} to {block['to']}, index {block['index_drop']}%, {block['stocks']} stocks, "
              f"{block['history_days']} days of history; median betas {block['median_beta']}")
        for size in SIZES:
            s = block["sizes"][str(size)]
            print(f"  portfolios of {size}: real deepest drop on average {s['actual_mean']}%")
            for key, r in s["estimators"].items():
                print(f"    {key:<20} bias {r['bias']:>6}  mae {r['mae']:>5}  too mild by 10+ pts {r['too_mild_10']:>5}%  too harsh {r['too_harsh_10']:>5}%")
    print(f"\n{'/'.join(CHOSEN)} by effective number of holdings (bias, mean error, share too mild by 10+, one-in-ten shortfall):")
    for name, _, _ in EPISODES:
        for r in report["episodes"][name]["chosen_by_effective_holdings"]:
            print(f"  {name:<11} {r['from']:>4} to {str(r['to'] or 'more'):<5} n={r['n']:<5} bias {r['bias']:>5}  mae {r['mae']:>5}  too mild {r['too_mild_10']:>5}%  1-in-10 deeper by {r['deeper_by_p90']}")
    path = os.path.join(COMPACT, "..", "reports", "crisis_beta_study.json")
    with open(path, "w") as fh:
        json.dump(report, fh, indent=1)
    print(f"\n{path}  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
