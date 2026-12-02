"""
Do pairs trading and the moving-average crossover belong in the desk's stock selection?  DEVELOPMENT PERIOD ONLY.

    .venv/bin/python -m research.timing_study        (from backend/, ~2 min)

Billy asked (2026-12-02) for both to feed the desk's picks. After the mid-cap test we had agreed to stop trying new
ideas on the past, so this is run ONCE, with everything below written down before the first run:

Signals (research/timing_signals.py), from adjusted closes up to the month-end only:
  ma_trend     50-day average / 200-day average - 1                    (higher = better, the crossover's claim)
  pair_cheap   minus the z of the spread against the closest same-sector partner (correlation >= 0.6, one year)
               (cheap against the partner = better, the pairs trader's claim)

Tests, large-cap universe, months before DEV_END (2020-11); the six years after it are not looked at:
  1  each signal as a factor: monthly rank IC and its t-stat, 2000-2020
  2  each signal as a filter on the model: at a quarterly rebalance a stock is not bought as a NEW holding when
       MA filter    its 50-day average is below its 200-day average
       pair filter  it is more than 2 standard deviations rich against its partner
     (the next-ranked stock is bought instead; existing holdings follow the usual rule), measured with the audit's
     settings: trade the day after, weights drift, delisting losses, 10 bp a trade.

Rule for adopting one into the selection, fixed in advance: the desk's own rule for admitting any factor, IC t >= 2
on the development period (portfolio_study.choose). The filter results are reported either way. A signal that fails
is shown on the desk as information only and never changes a rank. No second variant is tried (other windows,
thresholds, sectors): that would be fitting the past.
"""
import json
import os
import sys
import time

import numpy as np

from research.factor_study import Book, run, tstat
from research.improve_study import DEV_END, log_trial
from research.portfolio_study import STEPS, benchmarks, sector_codes_of, simulate, stats
from research.rates import monthly_cash_returns
from research.sharadar_data import COMPACT
from research.timing_signals import ma_ratio, pair_signal

PAIR_RICH = 2.0
ADMIT_T = 2.0


def main():
    import warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    t0 = time.time()
    books, months, _, latest = run(return_latest=True, lag=1, delist_penalty=0.3)
    P = latest["panel"]
    adj, ends = P.adj, list(latest["ends"])
    row_of = {int(d): r for r, d in enumerate(P.dates)}
    _, codes = sector_codes_of(P)
    dev = [m for m in months if m[0] < DEV_END]                  # nothing after this is touched
    bk = {"ma_trend": Book(), "pair_cheap": Book()}
    veto = {"ma": {}, "pair": {}}
    flagged = {"ma": [], "pair": [], "paired": []}
    for month, liquid, large, signed, later in dev:
        i = ends[ends.index(row_of[month]) - 1]                  # the month-end the scores are known on
        ma = ma_ratio(adj, i)
        z, _, _ = pair_signal(adj, i, large, codes)
        bk["ma_trend"].add(ma, large, later, month)
        bk["pair_cheap"].add(-z, large, later, month)
        veto["ma"][month] = np.nan_to_num(ma, nan=0.0) < 0
        veto["pair"][month] = np.nan_to_num(z, nan=0.0) > PAIR_RICH
        flagged["ma"].append(float(veto["ma"][month][large].mean()))
        flagged["pair"].append(float(veto["pair"][month][large].mean()))
        flagged["paired"].append(float(np.isfinite(z[large]).mean()))
    print(f"signals done ({time.time() - t0:.0f}s)", flush=True)

    report = {"ran_at": time.strftime("%Y-%m-%d %H:%M"), "dev_period": "2000-01 .. 2020-10 (filters from 2005)",
              "admit_rule": f"IC t >= {ADMIT_T} on the development period", "factors": {}, "filters": {},
              "share_flagged": {"ma_below": round(100 * float(np.mean(flagged["ma"])), 1),
                                "pair_rich": round(100 * float(np.mean(flagged["pair"])), 1),
                                "has_partner": round(100 * float(np.mean(flagged["paired"])), 1)}}
    for name, b in bk.items():
        s = b.summary(until=DEV_END)
        first, second = b.summary(until=20100701), b.summary(since=20100701, until=DEV_END)
        s["ic_first_half"], s["ic_second_half"] = (first or {}).get("ic_mean"), (second or {}).get("ic_mean")
        s["admitted"] = bool(s["ic_t"] is not None and s["ic_t"] >= ADMIT_T)
        report["factors"][name] = s
        log_trial(f"dev timing factor {name} (one-off test)", s)
        print(f"{name:11} IC {s['ic_mean']:+.4f}  t {s['ic_t']}  top fifth vs universe {s['top_excess_annual']:+.2f}%/yr "
              f"(t {s['top_excess_t']})  first/second half IC {s['ic_first_half']} / {s['ic_second_half']}  "
              f"-> {'ADMITTED' if s['admitted'] else 'not admitted'}")

    rf = monthly_cash_returns([m[0] for m in dev])
    ew, cw, flags, _, _ = benchmarks(dev)
    base = dict(STEPS)["E +50 names"]
    runs = {"model E": None, "model E + MA filter": veto["ma"], "model E + pair filter": veto["pair"]}
    series = {}
    for name, v in runs.items():
        series[name], turns = simulate(books, dev, codes, cash_flags=flags, rf=rf, drift=True, veto=v, **base)
        st = stats(series[name], ew, cw)
        st["turnover_per_rebalance"] = round(float(np.mean(turns)) * 100, 1)
        if v is not None:
            diff = np.array([a[1] - b[1] for a, b in zip(series[name], series["model E"])])
            st["vs_model_annual"] = round(float(np.mean(diff)) * 12 * 100, 2)
            st["vs_model_t"] = tstat(diff)
            log_trial(f"dev {name} (one-off test)", st)
        report["filters"][name] = st
        print(f"{name:24} {st['cagr']:6.2f}%/yr  DD {st['max_drawdown']:6.1f}  vs index {st['vs_cap_weight']:+.2f} "
              f"(t {st['t_vs_cap_weight']})" + (f"  vs model {st['vs_model_annual']:+.2f}/yr (t {st['vs_model_t']})" if v is not None else ""))
    path = os.path.join(COMPACT, "..", "reports", "timing_study.json")
    with open(path, "w") as fh:
        json.dump(report, fh, indent=1)
    print(f"flagged on average: MA below {report['share_flagged']['ma_below']}% of large caps, pair rich "
          f"{report['share_flagged']['pair_rich']}%, with a partner {report['share_flagged']['has_partner']}%")
    print(f"{path}  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
