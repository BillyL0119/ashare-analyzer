"""
How much the desk's score says about one stock, and over what horizon (2026-11-29, for the single-stock rating).

    .venv/bin/python -m research.rating_study        (from backend/; ~1 min, one factor pass)

The rating levels are the model's OWN rules, fixed before this ran (nothing here is chosen from the results):
  A  ranks 1-50            the model would buy it at a quarterly review
  B  ranks 51 .. top 30%   the model keeps it if already held, but would not buy it new
  C  30% .. 70%            middle
  D  bottom 30%            the model would not hold it
Every month from 2005 the score is built walk-forward (factors chosen on earlier years only, sector-neutral,
IC-weighted, exactly as step E), trades the day after the month-end, delisted stocks lose another 30%. For each
level and horizon (1, 3, 6, 12 months) it measures the return against the cap-weighted large-cap index:
  hit_rate      share of the stocks in that level that beat the index over the horizon
  mean_excess   average return above the index over the horizon, in % (equal weight within the level)
  t             t-statistic of mean_excess over non-overlapping start months
Periods: development (horizon ends before 2020-11) and the hold-out (starts 2020-11 or later). The hold-out is only
measured here, not used to choose anything.
Also: how long rule E (quarterly review, top 50, keep while in the top 30%) actually held its stocks.
"""
import json
import os
import sys
import time

import numpy as np

from research.factor_study import run, tstat
from research.improve_study import DEV_END
from research.portfolio_study import FIRST_YEAR, choose, composite, market_returns, sector_codes_of
from research.sharadar_data import COMPACT, Panel

REPORTS = os.path.join(COMPACT, "..", "reports")
HORIZONS = (1, 3, 6, 12)
TOP_N, KEEP_PCT = 50, 0.3
LEVELS = ("A", "B", "C", "D")


def levels_of(order, n):
    """Level of each ranked position (order = indices best first)."""
    keep_n = max(TOP_N, int(n * KEEP_PCT))
    out = {}
    for rank, j in enumerate(order, 1):
        out[int(j)] = "A" if rank <= TOP_N else "B" if rank <= keep_n else "D" if rank > n * (1 - KEEP_PCT) else "C"
    return out


def main():
    t0 = time.time()
    books, months, _ = run(lag=1, delist_penalty=0.3)
    _, codes = sector_codes_of(Panel())
    mkt = np.array(market_returns(months))
    later = [m[4] for m in months]
    K = len(months)

    per_month = []           # (k, {level: [stock indices]})
    chosen = {}
    for k, (month, liquid, large, signed, _) in enumerate(months):
        y = month // 10000
        if y < FIRST_YEAR:
            continue
        if y not in chosen:
            chosen[y] = choose(books, "large", y)
        score = composite(signed, large, chosen[y], codes, True, True)
        idx = np.where(large & np.isfinite(score))[0]
        order = idx[np.argsort(-score[idx], kind="stable")]
        lv = levels_of(order, len(order))
        groups = {L: [] for L in LEVELS}
        for j, L in lv.items():
            groups[L].append(j)
        per_month.append((k, groups, order))

    result = {}
    for h in HORIZONS:
        rows = {"dev": {L: [] for L in LEVELS}, "holdout": {L: [] for L in LEVELS}}
        for k, groups, _ in per_month:
            if k + h > K:
                continue
            first, last = months[k][0], months[k + h - 1][0]
            period = "dev" if last < DEV_END else "holdout" if first >= DEV_END else None
            if not period:
                continue
            idx_ret = float(np.prod(1 + mkt[k:k + h]) - 1)
            for L, js in groups.items():
                if not js:
                    continue
                cum = np.ones(len(js))
                for m in range(h):
                    cum *= 1 + np.nan_to_num(later[k + m][js])     # after a stock stops trading: cash
                ex = cum - 1 - idx_ret
                rows[period][L].append((k, float(np.mean(ex)), float(np.mean(ex > 0)), len(js)))
        result[str(h)] = {}
        for period, by in rows.items():
            out = {}
            for L, xs in by.items():
                if not xs:
                    continue
                ks = [x[0] for x in xs]
                start = ks[0]
                nonover = [x[1] for x in xs if (x[0] - start) % h == 0]
                out[L] = {"starts": len(xs), "hit_rate": round(float(np.mean([x[2] for x in xs])) * 100, 1),
                          "mean_excess": round(float(np.mean([x[1] for x in xs])) * 100, 2),
                          "level_beat_index": round(float(np.mean([x[1] > 0 for x in xs])) * 100, 1),
                          "t": tstat(nonover), "independent_starts": len(nonover),
                          "avg_stocks": round(float(np.mean([x[3] for x in xs])), 0)}
            result[str(h)][period] = out

    # how long rule E held its stocks (quarterly review from the first month of 2005)
    held, entered, spans = set(), {}, []
    for step, (k, _, order) in enumerate(per_month):
        alive = {j for j in held if np.isfinite(later[k][j])}
        for j in held - alive:
            spans.append(k - entered.pop(j))
        held = alive
        if step % 3:
            continue
        n = len(order)
        keep = set(order[:max(TOP_N, int(n * KEEP_PCT))].tolist())
        new = [j for j in order if j in held and j in keep][:TOP_N]
        for j in order:
            if len(new) >= TOP_N:
                break
            if j not in new:
                new.append(int(j))
        new = set(int(j) for j in new)
        for j in held - new:
            spans.append(k - entered.pop(j))
        for j in new - held:
            entered[j] = k
        held = new
    spans = np.array(spans)
    holding = {"positions_closed": int(len(spans)), "median_months": float(np.median(spans)),
               "mean_months": round(float(np.mean(spans)), 1),
               "share_3_months_or_less": round(float(np.mean(spans <= 3)) * 100, 1),
               "share_12_months_or_more": round(float(np.mean(spans >= 12)) * 100, 1),
               "share_24_months_or_more": round(float(np.mean(spans >= 24)) * 100, 1),
               "still_held_now": len(held)}

    report = {"ran_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "dev_until": DEV_END, "horizons": list(HORIZONS),
              "levels": {"A": "ranks 1-50", "B": f"51 .. top {int(KEEP_PCT * 100)}%", "C": "30% .. 70%",
                         "D": f"bottom {int(KEEP_PCT * 100)}%"},
              "results": result, "holding": holding}
    os.makedirs(REPORTS, exist_ok=True)
    with open(os.path.join(REPORTS, "rating_study.json"), "w") as fh:
        json.dump(report, fh, indent=1)
    for h in HORIZONS:
        for period in ("dev", "holdout"):
            line = "  ".join(f"{L}: hit {v['hit_rate']:.0f}% ex {v['mean_excess']:+.2f}% t {v['t']}"
                             for L, v in result[str(h)][period].items())
            print(f"{h:>2}m {period:<8} {line}")
    print("holding:", holding, f"({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
