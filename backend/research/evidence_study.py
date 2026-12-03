"""
How strong is the evidence for the stock rule, and where did its record come from?

    .venv/bin/python -m research.evidence_study       (from backend/, about 2 minutes)

The desk reports "+4.5 points a year over the index since 2020-11, t 1.05". An institutional desk asks four more
questions of the same record before it trusts a number like that, and this file answers them for rule E exactly as
the audit measured it (audit_study.py step 4: trades the day after the signal, shares held between reviews, extra
loss on bankrupt delistings, 10 bp a trade). No candidate, no variant, nothing chosen: this is not a trial and the
trial log is not touched. The hold-out months are read here as they were in the audit, to describe the adopted
rule, never to pick anything.

  1 how wide is the uncertainty?   tracking error (how far a year's return lands from the index's), the information
                                   ratio, and the 95% range of the yearly edge that the record cannot tell apart
  2 how long until we would know?  years of record needed before an edge of a given size reaches t = 2
  3 how bad did "normal" get?      the deepest and longest stretch behind the index, and how often any 12- or
                                   36-month window ended behind: the yardstick for the live record
  4 where did the gain come from?  each month's gap to the index split with the risk model (research/risk_model.py)
                                   into sector weights, style tilts (size, value, momentum, volatility, beta) and the
                                   stocks' own part: tilts are what a cheap index of that style would also give
Also: the composite score's monthly rank correlation with the next month's return (the "IC" the live monitor is
compared with), and the risk model's own check (realised gap / predicted gap should have a standard deviation of 1;
above 1 means the model's tracking error is too small by that factor).

Fixed numbers for the desk (signals.json -> evidence), like the audit: not recomputed weekly.
"""
import json
import math
import os
import sys
import time

import numpy as np

from research.exposure import active_risk, walk
from research.factor_study import annual, run, spearman, tstat
from research.improve_study import DEV_END
from research.portfolio_study import STEPS, benchmarks, choose, composite, market_returns, sector_codes_of, simulate
from research.rates import monthly_cash_returns
from research.risk_model import STYLES
from research.sharadar_data import COMPACT, Panel

REPORTS = os.path.join(COMPACT, "..", "reports")
FIRST = 20050101
Z95 = 1.96
EDGES = (1.0, 2.0, 3.0, 5.0)              # yearly edges, percentage points, for the "how long until we know" table


def ym(month):
    s = str(int(month))
    return f"{s[:4]}-{s[4:6]}"


def active_stats(model, index):
    """Yearly figures of the gap between two monthly return series (percent; t and ratio plain)."""
    model, index = np.asarray(model, dtype=float), np.asarray(index, dtype=float)
    a = model - index
    years = len(a) / 12
    te = float(np.std(a, ddof=1) * math.sqrt(12)) * 100
    mean = float(np.mean(a)) * 12 * 100
    return {"months": len(a), "model_cagr": annual(model), "index_cagr": annual(index),
            "cagr_gap": round(annual(model) - annual(index), 2), "mean_active": round(mean, 2),
            "tracking_error": round(te, 2), "information_ratio": round(mean / te, 2) if te > 0 else None,
            "t": tstat(a), "half_width_95": round(Z95 * te / math.sqrt(years), 2)}


def relative_drawdown(model, index, months):
    """The deepest fall of (model / index) from an earlier high, when it ran, and the longest time spent below
    an earlier high (months); `open` says the series ends below its high."""
    rel = np.cumprod(1 + np.asarray(model, dtype=float)) / np.cumprod(1 + np.asarray(index, dtype=float))
    rel = np.concatenate([[1.0], rel])                 # index k = after k months
    peak = np.maximum.accumulate(rel)
    dd = rel / peak - 1
    k = int(np.argmin(dd))
    start = int(np.max(np.where(rel[: k + 1] >= peak[k] - 1e-12)[0]))
    after = np.where(rel[k:] >= peak[k] - 1e-12)[0]
    longest = run_len = 0
    for x in dd:
        run_len = run_len + 1 if x < -1e-12 else 0
        longest = max(longest, run_len)
    label = lambda i: ym(months[i - 1]) if i > 0 else None      # month i ends at months[i - 1]
    return {"depth": round(float(dd[k]) * 100, 1), "from": label(start + 1), "to": label(k), "months": k - start,
            "recovered": label(k + int(after[0])) if len(after) else None,
            "longest_behind_months": int(longest), "open": bool(dd[-1] < -1e-12),
            "now": round(float(dd[-1]) * 100, 1)}


def rolling_gap(model, index, window):
    """Model's return minus the index's over every `window`-month stretch, percentage points."""
    m, x = np.asarray(model, dtype=float), np.asarray(index, dtype=float)
    if len(m) < window:
        return None
    cm, cx = np.concatenate([[1.0], np.cumprod(1 + m)]), np.concatenate([[1.0], np.cumprod(1 + x)])
    gap = (cm[window:] / cm[:-window] - cx[window:] / cx[:-window]) * 100
    return {"windows": len(gap), "behind_pct": round(float(np.mean(gap < 0)) * 100, 0),
            "p5": round(float(np.percentile(gap, 5)), 1), "median": round(float(np.median(gap)), 1),
            "worst": round(float(gap.min()), 1), "best": round(float(gap.max()), 1)}


def years_to_know(tracking_error, edge, t=2.0):
    """Years of record before a true yearly edge (points) is expected to reach the given t-statistic."""
    return round((t * tracking_error / edge) ** 2, 0) if edge > 0 else None


def main():
    import warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    t0 = time.time()
    labels, codes = sector_codes_of(Panel())
    n_sec = len(labels)
    books, months, _ = run(lag=1, delist_penalty=0.3)
    _, _, flags, _, _ = benchmarks(months)
    mkt = market_returns(months)
    rf = monthly_cash_returns([m[0] for m in months])
    log = []
    series, _ = simulate(books, months, codes, cash_flags=flags, mkt=mkt, rf=rf, drift=True, log=log,
                         **dict(STEPS)["E +50 names"])
    held = {int(m): (np.asarray(hl, dtype=int), w) for m, hl, w in log}
    model = {int(m): r for m, r in series}
    index = {int(m[0]): mkt[i] for i, m in enumerate(months)}
    print(f"model path ready ({time.time() - t0:.0f}s), risk model pass...", flush=True)

    rows, chosen_by_year = [], {}
    for step in walk(months, codes, n_sec):
        month = step["month"]
        if month < FIRST or month not in held:
            continue
        idx, X, later = step["idx"], step["X"], step["later"]
        pos = {int(j): n for n, j in enumerate(idx)}
        hl, hw = held[month]
        w = np.zeros(len(idx))
        for j, x in zip(hl, hw):
            if int(j) in pos:
                w[pos[int(j)]] = x
        if w.sum() <= 0:
            continue
        w /= w.sum()
        b = step["mc"][idx] / step["mc"][idx].sum()
        a = w - b
        ret = np.clip(later[idx], -0.9, 3.0)                      # as the regression saw the month
        e = X.T @ a
        f = np.nan_to_num(step["f"])
        per = e * f
        gap = float(a @ ret)
        z = None
        if step["F"] is not None and step["D"] is not None:
            vf, vs, _, _ = active_risk(X, step["F"], step["D"], a)
            z = gap / math.sqrt(vf + vs) if vf + vs > 0 else None
        y = month // 10000
        if y not in chosen_by_year:
            chosen_by_year[y] = choose(books, "large", y)
        large = months[step["t"]][2]
        score = composite(months[step["t"]][3], large, chosen_by_year[y], codes, True, True)
        rows.append({"month": month, "gap": gap, "sectors": float(per[:n_sec].sum()),
                     "styles": {s: float(per[n_sec + k]) for k, s in enumerate(STYLES)},
                     "stocks": gap - float(per.sum()), "z": z,
                     "ic": spearman(np.where(large, score, np.nan), later)})

    def block(sel):
        ms = [m for m in sorted(model) if sel(m)]
        mr, ir = [model[m] for m in ms], [index[m] for m in ms]
        out = {"from": ym(ms[0]), "to": ym(ms[-1]), **active_stats(mr, ir),
               "relative_drawdown": relative_drawdown(mr, ir, ms),
               "rolling": {str(w): rolling_gap(mr, ir, w) for w in (12, 36)}}
        rs = [x for x in rows if sel(x["month"])]
        ann = lambda v: round(float(np.mean(v)) * 12 * 100, 2)
        out["attribution"] = {"sectors": ann([x["sectors"] for x in rs]),
                              "styles": {s: ann([x["styles"][s] for x in rs]) for s in STYLES},
                              "stocks": ann([x["stocks"] for x in rs]), "total": ann([x["gap"] for x in rs]),
                              "months": len(rs)}
        ics = np.array([x["ic"] for x in rs], dtype=float)
        ics = ics[np.isfinite(ics)]
        out["ic"] = {"mean": round(float(ics.mean()), 4), "sd": round(float(ics.std(ddof=1)), 4), "t": tstat(ics),
                     "positive_pct": round(float(np.mean(ics > 0)) * 100, 0), "months": len(ics)}
        zs = np.array([x["z"] for x in rs if x["z"] is not None], dtype=float)
        out["risk_model"] = {"bias": round(float(zs.std(ddof=1)), 2), "months": len(zs)} if len(zs) >= 24 else None
        return out

    report = {"ran_at": time.strftime("%Y-%m-%d %H:%M"),
              "measured_as": "audit step 4: next-day trades, shares held between reviews, delisting losses, 10 bp",
              "periods": {"dev": block(lambda m: FIRST <= m < DEV_END), "holdout": block(lambda m: m >= DEV_END),
                          "all": block(lambda m: m >= FIRST)}}
    te = report["periods"]["all"]["tracking_error"]
    report["years_to_know"] = [{"edge": e, "years": years_to_know(te, e)} for e in EDGES]
    for name, p in report["periods"].items():
        at, dd = p["attribution"], p["relative_drawdown"]
        print(f"\n{name}  {p['from']} .. {p['to']}  ({p['months']} months)")
        print(f"  model {p['model_cagr']}%/yr, index {p['index_cagr']}%/yr, gap {p['cagr_gap']:+.2f}; mean yearly gap "
              f"{p['mean_active']:+.2f} +- {p['half_width_95']} (95%), tracking error {p['tracking_error']}%, "
              f"IR {p['information_ratio']}, t {p['t']}")
        print(f"  deepest stretch behind: {dd['depth']}% from {dd['from']} to {dd['to']} ({dd['months']} months), "
              f"recovered {dd['recovered']}; longest time below an earlier high {dd['longest_behind_months']} months; now {dd['now']}%")
        for w, r in p["rolling"].items():
            if r:
                print(f"  any {w} months: behind {r['behind_pct']:.0f}% of the time, median {r['median']:+.1f}, "
                      f"5th percentile {r['p5']:+.1f}, worst {r['worst']:+.1f}, best {r['best']:+.1f}")
        print(f"  gap per year {at['total']:+.2f} = sectors {at['sectors']:+.2f} + styles "
              + " ".join(f"{s} {v:+.2f}" for s, v in at["styles"].items()) + f" + stocks' own {at['stocks']:+.2f}")
        print(f"  score IC mean {p['ic']['mean']:.4f} sd {p['ic']['sd']:.4f} t {p['ic']['t']} positive {p['ic']['positive_pct']:.0f}%; "
              f"risk model bias {p['risk_model']}")
    print("\nyears of record before an edge reaches t = 2 (tracking error "
          f"{te}%): " + ", ".join(f"+{x['edge']:.0f} a year: {x['years']:.0f}" for x in report["years_to_know"]))
    path = os.path.join(REPORTS, "evidence_study.json")
    with open(path, "w") as fh:
        json.dump(report, fh, indent=1)
    print(f"\n{path}  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
