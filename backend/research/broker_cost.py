"""
What Wealthsimple's currency conversion would cost the desk's rules (2026-12-01; Billy will use Wealthsimple).

    .venv/bin/python -m research.broker_cost        (from backend/; ~2 min, one factor pass)

Wealthsimple (fee schedule read 2026-12-01): US stock trades from a CAD account convert at the corporate rate with a
1.5% fee on every buy and every sell; from a USD account there is no conversion fee but the USD account costs
CA$10 a month (cash moved between the CAD and USD accounts: 1.5% under $10k, 1% to $25k, 0.5% to $100k, 0 above).

Nothing here changes a rule. Same back-test as the audit's step 4 (next-day trade, delistings, weights drift between
quarterly reviews); only the cost per one-way trade changes:
  usd   10 bp (spread etc.; what the desk's results assume)
  cad   10 bp + 1.5% conversion = 160 bp, on every dollar bought or sold
For the split trend rule each part that moves between stocks and cash pays the same per-dollar cost.
"""
import json
import os
import sys
import time

import numpy as np

from research.factor_study import run
from research.improve_study import DEV_END
from research.portfolio_study import STEPS, benchmarks, market_returns, sector_codes_of, simulate, stats
from research.rates import monthly_cash_returns
from research.sharadar_data import COMPACT, Panel
from research.trend_timing import daily_index, invested_fraction

REPORTS = os.path.join(COMPACT, "..", "reports")
COSTS = {"usd": 0.001, "cad": 0.016}


def cagr_dd(r, per_year):
    g = np.cumprod(1 + np.asarray(r))
    years = len(r) / per_year
    peak = np.maximum.accumulate(g)
    return round(float((g[-1] ** (1 / years) - 1) * 100), 1), round(float((g / peak - 1).min() * 100), 1)


def trend_part(P):
    val = np.load(os.path.join(COMPACT, "valuation_monthly.npz"))
    level = daily_index(P, val)
    dates = P.dates
    dret = np.r_[0, level[1:] / level[:-1] - 1]
    months = sorted({int(d // 100) for d in dates})
    rf_m = dict(zip(months, monthly_cash_returns([m * 100 + 28 for m in months])))
    cash = np.array([rf_m.get(int(x // 100), 0.0) / 21 for x in dates])
    frac, _ = invested_fraction(dates, level, P.month_ends())
    moved = np.r_[0, np.abs(np.diff(frac))]                  # share of the money switched that day
    out = {}
    for name, sel in (("dev", (dates >= 20050101) & (dates < DEV_END)), ("holdout", dates >= DEV_END)):
        years = sel.sum() / 252
        row = {"switched_per_year": round(float(moved[sel].sum() / years), 2), "index": cagr_dd(dret[sel], 252)}
        for k, c in COSTS.items():
            row[k] = cagr_dd((frac * dret + (1 - frac) * cash - moved * c)[sel], 252)
        out[name] = row
    return out


def model_part(P):
    books, months, _ = run(lag=1, delist_penalty=0.3)
    _, codes = sector_codes_of(P)
    rf = monthly_cash_returns([m[0] for m in months])
    _, _, flags, _, _ = benchmarks(months)
    mkt = market_returns(months)
    base = dict(STEPS)["E +50 names"]
    out = {}
    for k, c in COSTS.items():
        series, turns = simulate(books, months, codes, cash_flags=flags, mkt=mkt, rf=rf, drift=True, cost_rate=c, **base)
        for name, lo, hi in (("dev", 20050101, DEV_END), ("holdout", DEV_END, 10 ** 9)):
            idx = [i for i, m in enumerate(months) if lo <= m[0] < hi]
            keep = {months[i][0] for i in idx}
            cw = [mkt[i] for i in idx]
            ew = [float(months[i][4][months[i][2]].mean()) for i in idx]
            st = stats([x for x in series if x[0] in keep], ew, cw)
            row = out.setdefault(name, {"index": cagr_dd(cw, 12)})
            row[k] = {"cagr": st["cagr"], "max_drawdown": st["max_drawdown"], "vs_index": st["vs_cap_weight"]}
        out["one_way_turnover_per_year_pct"] = round(float(np.mean(turns)) * 4 * 100, 1)
    return out


def main():
    import warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    t0 = time.time()
    P = Panel()
    report = {"ran_at": time.strftime("%Y-%m-%d %H:%M"), "costs_per_one_way_trade": COSTS,
              "trend_split": trend_part(P), "model_E": model_part(P)}
    with open(os.path.join(REPORTS, "broker_cost.json"), "w") as fh:
        json.dump(report, fh, indent=1)
    print(json.dumps(report, indent=1))
    print(f"saved data/sharadar/reports/broker_cost.json ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
