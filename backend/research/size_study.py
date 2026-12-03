"""
Trial 38: would the basket do better without its bet on company size?      DEVELOPMENT PERIOD ONLY, RUN ONCE.

    .venv/bin/python -m research.size_study        (from backend/, about 3 minutes)

Why. The exposure report (research/exposure.py) says about half of the basket's gap to the index comes from one
bet: fifty equal positions hold none of the giants the index is full of. Billy asked (2026-12-02) to test a basket
without that bet. We had agreed to stop trying ideas on the past, so this is ONE candidate, run ONCE, with
everything below written and committed before the first run.

Where the idea came from, said plainly: the attribution that prompted it covered 2005 to 2026, hold-out years
included (the size bet earned +0.55 points a year in 2005-2020 and -2.80 since). So the hold-out years cannot
confirm this idea later, and nothing after DEV_END is touched by any back-test here.

The candidate: "size-matched basket"
  Same score, same quarterly review, same trading assumptions as the current rule (model E as the audit measures
  it: trades the day after the signal, shares held between reviews, delisting losses, 10 bp a trade). Only the
  step from ranking to basket changes:
    1  at each review the large caps are ordered by market value and cut into 5 groups that each hold one fifth of
       the index's value (a stock belongs to the group in which the middle of its own slice of the index falls);
       group 1 is a handful of giants, group 5 several hundred companies
    2  every group gets one fifth of the money
    3  in each group the 10 best-scored stocks are held in equal amounts; all of them when the group has fewer
       than 10 the model can score (so the giants are simply owned, much as the index owns them)
    4  a stock already held stays while it is in the best-scored 30% of the group it is in now (never fewer than
       10 places): the current rule's keep rule, applied inside a group
  Nothing else: no optimiser, no extra sleeve, no weights by market value inside a group.

What it is compared with
  current   the current rule: the 50 best-scored, equal amounts
  mix       the plain alternative that needs no new rule: part of the money in the current basket, the rest in the
            index, in the proportion that gives the SAME tracking error as the candidate over the period. If the
            candidate cannot do better than this, mixing in an index fund is simpler and cheaper.
            (The mix is helped a little: moving money between its two parts each month is free here.)

The rule for adopting it, fixed in advance. On 2005-01 .. 2020-10 ALL FOUR must hold:
  1  its tracking error is at least 25% below the current rule's             (otherwise nothing was achieved)
  2  its yearly return is not more than 0.5 points below the mix's, at 10 bp a trade AND at 160 bp a trade
     (Billy's CAD account: research/broker_cost.py). Returns this close cannot be told apart in 16 years, so this
     only guards against visible harm; it is not evidence of a gain
  3  its deepest fall behind the index is shallower than the mix's             (the risk the change is for)
  4  its worst drop in value is not more than 2 points deeper than the current rule's
Passes: the size-matched basket becomes the desk's way of turning the ranking into a basket (scores and ranking
unchanged); the current basket's live record keeps running beside the new one; the hold-out years are then read
once for it and shown as a description, flagged as not independent for the reason above.
Fails any one: nothing changes; the result goes on the desk's exposure card and into the trial log.
Either way no second variant is tried (other group counts, names per group, weights inside a group, a sleeve of
giants only, an optimiser): that would be fitting the past.

Also reported, not part of the rule: turnover; how often 12- and 36-month stretches end behind the index; the
average size exposure and predicted tracking error under the risk model; what the basket would hold today and its
predicted tracking error today (a risk forecast: no returns are involved).

Machinery, checked without looking at the candidate: with one group of 50 the code below must reproduce the
audited path of the current rule month for month (asserted in the run, and on made-up data in
tests/test_size_study.py).

RESULT (2026-12-02, the one run; the rule above was committed first, 5bb441a): NOT ADOPTED. The current rule stays.
  10 bp     current 9.63%/yr, tracking error 7.72, deepest fall behind the index -40.4%, worst drop -57.4%
            size-matched 9.82, 4.57, -18.9%, -52.9%          mix (59.2% in the basket) 9.50, 4.57, -26.0%, -54.8%
            index 9.10, worst drop -51.7%
  160 bp    current 7.90, size-matched 7.87, mix 8.47
  1 PASS    tracking error 41% lower
  2 FAIL    against the mix: +0.32 a year at 10 bp, -0.60 at 160 bp (the limit was -0.5). More trading (60% of the
            basket a year against 53%) on all of the money, where the mix trades 59% of it, costs more than the
            candidate gives back once every trade pays the conversion fee
  3 PASS    deepest fall behind the index -18.9% against the mix's -26.0%
  4 PASS    worst drop -52.9% against -57.4%
  The construction did what it was built for (size exposure -1.05 -> -0.03; 16.0% of the money in the index's ten
  largest against 1.6%, the index itself 17.3%), and at 10 bp it would have met all four. The written rule asked
  for both costs. Return differences are noise either way (size-matched minus current t -0.33, minus the mix t 0.11).
  Nothing here may be re-run with another cost, group count or threshold.
"""
import json
import math
import os
import sys
import time

import numpy as np

from research.factor_study import COST, annual, tstat
from research.portfolio_study import FIRST_YEAR, choose, composite

GROUPS = 5
PER_GROUP = 10
KEEP_PCT = 0.3
NEED_TE_CUT = 0.25            # criterion 1
RETURN_SLACK = 0.5            # criterion 2, percentage points a year
DROP_SLACK = 2.0              # criterion 4, percentage points
COSTS = {"usd": 0.001, "cad": 0.016}
TRIAL_NAME = "dev size-matched basket, 5 groups x 10 (one-off test, trial 38)"


def size_groups(mc, member, n_groups):
    """Group number (0 = the largest companies) of every stock in `member`, -1 elsewhere. The stocks are ordered
    by market value and the index's value is cut into n_groups equal parts; a stock belongs to the part in which
    the middle of its own slice falls."""
    mc = np.asarray(mc, dtype=float)
    out = np.full(len(mc), -1, dtype=int)
    idx = np.where(np.asarray(member, dtype=bool) & np.isfinite(mc) & (mc > 0))[0]
    if not len(idx):
        return out
    order = idx[np.argsort(-mc[idx], kind="stable")]
    w = mc[order] / mc[order].sum()
    middle = np.cumsum(w) - w / 2
    out[order] = np.minimum((middle * n_groups).astype(int), n_groups - 1)
    return out


def pick(order, held, n, keep_pct):
    """The current rule's choice among `order` (best score first): holdings still in the keep zone stay, the rest
    of the n places go to the best-scored (portfolio_study.simulate does the same over the whole universe)."""
    order = [int(h) for h in order]
    n = min(n, len(order))
    keep_cut = set(order[: max(n, int(len(order) * keep_pct))]) if keep_pct else set()
    new = [h for h in order if h in held and h in keep_cut][:n]
    chosen = set(new)
    for h in order:
        if len(new) >= n:
            break
        if h not in chosen:
            new.append(h)
            chosen.add(h)
    return new


def targets(score, mc, large, held, n_groups, per_group, keep_pct):
    """Target weights {column: weight} of the size-matched basket and, per group, (companies in it, names held)."""
    group = size_groups(mc, large, n_groups)
    chosen, sizes = [], []
    for g in range(n_groups):
        idx = np.where((group == g) & np.isfinite(score))[0]
        names = pick(idx[np.argsort(-score[idx], kind="stable")], held, per_group, keep_pct)
        chosen.append(names)
        sizes.append((int((group == g).sum()), len(names)))
    filled = sum(1 for names in chosen if names)
    out = {}
    for names in chosen:
        for h in names:
            out[h] = 1.0 / filled / len(names)
    return out, sizes


def simulate_matched(books, months, sector_codes, *, n_groups, per_group, keep_pct=KEEP_PCT, every=3, cost_rate=None,
                     log=None, info=None):
    """portfolio_study.simulate for model E with drift=True, except that the names are chosen inside size groups
    that each get the same money. log receives (month, holdings, weights at the start of the month); info receives
    (month, [(companies in the group, names held)]) at every review."""
    cost_rate = COST if cost_rate is None else cost_rate
    held, weights, out, turns, chosen = set(), {}, [], [], {}
    since = None
    for month, liquid, large, signed, later in months:
        y = month // 10000
        if y < FIRST_YEAR:
            continue
        if y not in chosen:
            chosen[y] = choose(books, "large", y)
        held = {h for h in held if np.isfinite(later[h])}             # stopped trading before: already counted
        cost = 0.0
        if since is None or since >= every:
            score = composite(signed, large, chosen[y], sector_codes, True, True)
            target, sizes = targets(score, np.exp(-signed["size"]), large, held, n_groups, per_group, keep_pct)
            assert not target or abs(sum(target.values()) - 1.0) < 1e-9
            cur_tot = sum(weights.get(h, 0.0) for h in held)
            cur = {h: weights.get(h, 0.0) / cur_tot for h in held} if cur_tot > 0 else {}
            traded = sum(abs(target.get(h, 0.0) - cur.get(h, 0.0)) for h in set(target) | set(cur))
            cost = traded * cost_rate
            turns.append(traded / 2)
            weights, held, since = target, set(target), 0
            if info is not None:
                info.append((int(month), sizes))
        since += 1
        if held:
            hl = list(held)
            w = np.array([weights.get(h, 0.0) for h in hl])
            w = w / w.sum() if w.sum() > 0 else np.full(len(hl), 1.0 / len(hl))
            r = float(np.dot(w, later[hl]))
            if log is not None:
                log.append((month, hl, w.copy()))
            weights = {h: float(wi * (1 + later[h])) for h, wi in zip(hl, w)}   # each holding grows with its own return
        else:
            r = 0.0
        out.append((month, r - cost))
    return out, turns


def mix_share(te_candidate, te_current):
    """Share of the money the plain mix keeps in the current basket so that its tracking error equals the
    candidate's (the rest is the index); never more than all of it."""
    return min(1.0, te_candidate / te_current) if te_current > 0 else 1.0


def judge(current, matched, mix, cad):
    """The four criteria written at the top, each as {name, need, got, ok}; `cad` = yearly returns at 160 bp."""
    te_cut = 1 - matched["tracking_error"] / current["tracking_error"]
    gap = matched["cagr"] - mix["cagr"]
    gap_cad = cad["matched"] - cad["mix"]
    rows = [
        {"name": "tracking error", "need": f"at least {NEED_TE_CUT * 100:.0f}% below the current rule's",
         "got": f"{matched['tracking_error']} against {current['tracking_error']} ({te_cut * 100:.0f}% lower)",
         "ok": te_cut >= NEED_TE_CUT},
        {"name": "return against the mix", "need": f"not more than {RETURN_SLACK} points a year below it, at both costs",
         "got": f"{gap:+.2f} at 10 bp, {gap_cad:+.2f} at 160 bp",
         "ok": gap >= -RETURN_SLACK and gap_cad >= -RETURN_SLACK},
        {"name": "deepest fall behind the index", "need": "shallower than the mix's",
         "got": f"{matched['relative_drawdown']['depth']}% against {mix['relative_drawdown']['depth']}%",
         "ok": matched["relative_drawdown"]["depth"] > mix["relative_drawdown"]["depth"]},
        {"name": "worst drop in value", "need": f"not more than {DROP_SLACK:.0f} points deeper than the current rule's",
         "got": f"{matched['max_drawdown']}% against {current['max_drawdown']}%",
         "ok": matched["max_drawdown"] >= current["max_drawdown"] - DROP_SLACK},
    ]
    return rows


def main():
    import warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    from research.evidence_study import active_stats, relative_drawdown, rolling_gap, ym
    from research.exposure import active_risk, current as exposure_now, walk
    from research.factor_study import max_drawdown, run
    from research.improve_study import DEV_END, log_trial
    from research.portfolio_study import STEPS, benchmarks, market_returns, sector_codes_of, simulate
    from research.rates import monthly_cash_returns
    from research.risk_model import STYLES
    from research.sharadar_data import COMPACT
    from research.improve_study import TRIALS_LOG
    path = os.path.join(COMPACT, "..", "reports", "size_study.json")
    logged = json.load(open(TRIALS_LOG)) if os.path.exists(TRIALS_LOG) else []
    if any(t.get("name") == TRIAL_NAME for t in logged):
        print(f"trial 38 is already in the trial log: it is run once. Its result is in {path}")
        return 1
    t0 = time.time()
    books, months, _, latest = run(return_latest=True, lag=1, delist_penalty=0.3)
    P = latest["panel"]
    labels, codes = sector_codes_of(P)
    n_sec = len(labels)
    dev = [m for m in months if m[0] < DEV_END]                  # no back-test below sees a month after this
    rf = monthly_cash_returns([m[0] for m in dev])
    _, cw, flags, _, _ = benchmarks(dev)
    mkt = market_returns(dev)
    base = dict(STEPS)["E +50 names"]
    index = np.array(cw)

    def describe(series, turns):
        m = np.array([r for _, r in series])
        ms = [int(mo) for mo, _ in series]
        vol = float(np.std(m, ddof=1) * math.sqrt(12)) * 100
        return {**active_stats(m, index), "cagr": annual(m), "vol": round(vol, 1), "max_drawdown": max_drawdown(m),
                "relative_drawdown": relative_drawdown(m, index, ms),
                "rolling": {str(w): rolling_gap(m, index, w) for w in (12, 36)},
                "one_way_turnover_per_year": round(float(np.mean(turns)) * 4 * 100, 1) if turns is not None else None}

    series, logs, info = {}, {"current": [], "matched": []}, []
    for cost_name, c in COSTS.items():
        cur, turns_cur = simulate(books, dev, codes, cash_flags=flags, mkt=mkt, rf=rf, drift=True, cost_rate=c,
                                  log=logs["current"] if cost_name == "usd" else None, **base)
        same, turns_same = simulate_matched(books, dev, codes, n_groups=1, per_group=base["n_names"],
                                            keep_pct=base["keep_pct"], every=base["every"], cost_rate=c)
        assert [a for a, _ in cur] == [a for a, _ in same] and np.allclose([b for _, b in cur], [b for _, b in same], atol=1e-12), \
            "one group of 50 does not reproduce the current rule: the machinery is wrong, nothing was measured"
        assert np.allclose(turns_cur, turns_same, atol=1e-12)
        cand, turns_cand = simulate_matched(books, dev, codes, n_groups=GROUPS, per_group=PER_GROUP, cost_rate=c,
                                            log=logs["matched"] if cost_name == "usd" else None,
                                            info=info if cost_name == "usd" else None)
        series[cost_name] = {"current": (cur, turns_cur), "matched": (cand, turns_cand)}
    assert len(index) == len(series["usd"]["current"][0]) == len(series["usd"]["matched"][0])
    print(f"simulations done, machinery check passed ({time.time() - t0:.0f}s)", flush=True)

    current = describe(*series["usd"]["current"])
    matched = describe(*series["usd"]["matched"])
    share = mix_share(matched["tracking_error"], current["tracking_error"])

    def mixed(cost_name):
        cur = np.array([r for _, r in series[cost_name]["current"][0]])
        return [(mo, share * a + (1 - share) * b) for (mo, _), a, b in zip(series[cost_name]["current"][0], cur, index)]
    mix = describe(mixed("usd"), None)
    mix["share_in_basket"] = round(share * 100, 1)
    cad = {"current": annual([r for _, r in series["cad"]["current"][0]]),
           "matched": annual([r for _, r in series["cad"]["matched"][0]]),
           "mix": annual([r for _, r in mixed("cad")]),
           "matched_turnover": round(float(np.mean(series["cad"]["matched"][1])) * 4 * 100, 1)}
    rule = judge(current, matched, mix, cad)
    passed = all(x["ok"] for x in rule)

    def paired(a, b):                    # how far apart two paths' returns are, and whether that can be told from noise
        d = np.array([r for _, r in a]) - np.array([r for _, r in b])
        return {"per_year": round(float(np.mean(d)) * 12 * 100, 2), "t": tstat(d)}
    apart = {"matched_vs_current": paired(series["usd"]["matched"][0], series["usd"]["current"][0]),
             "matched_vs_mix": paired(series["usd"]["matched"][0], mixed("usd"))}

    # what the two baskets looked like to the risk model, month by month (holdings only, no returns)
    held = {name: {int(m): (np.asarray(hl, dtype=int), w) for m, hl, w in lg} for name, lg in logs.items()}
    seen = {name: {"size": [], "te": [], "names": [], "top10": []} for name in held}
    index_top10 = []
    for step in walk(dev, codes, n_sec):
        month, idx = step["month"], step["idx"]
        if month < FIRST_YEAR * 10000 or step["F"] is None or step["D"] is None:
            continue
        pos = {int(j): n for n, j in enumerate(idx)}
        b = step["mc"][idx] / step["mc"][idx].sum()
        big = np.argsort(-b)[:10]
        index_top10.append(float(b[big].sum()) * 100)
        for name in held:
            if month not in held[name]:
                continue
            w = np.zeros(len(idx))
            for j, x in zip(*held[name][month]):
                if int(j) in pos:
                    w[pos[int(j)]] = x
            if w.sum() <= 0:
                continue
            w /= w.sum()
            vf, vs, _, e = active_risk(step["X"], step["F"], step["D"], w - b)
            seen[name]["size"].append(float(e[n_sec + STYLES.index("size")]))
            seen[name]["te"].append(math.sqrt(max(vf + vs, 0) * 12) * 100)
            seen[name]["names"].append(int((w > 0).sum()))
            seen[name]["top10"].append(float(w[big].sum()) * 100)
    looked = {name: {"size_exposure": round(float(np.mean(v["size"])), 2), "predicted_tracking_error": round(float(np.mean(v["te"])), 1),
                     "names": round(float(np.mean(v["names"])), 1), "in_ten_largest": round(float(np.mean(v["top10"])), 1),
                     "months": len(v["size"])} for name, v in seen.items()}
    looked["index_in_ten_largest"] = round(float(np.mean(index_top10)), 1)
    per_group = np.array([[k for _, k in sizes] for _, sizes in info], dtype=float)
    members = np.array([[n for n, _ in sizes] for _, sizes in info], dtype=float)

    # today's basket under the candidate rule, bought fresh, and the risk model's forecast for it (no returns involved)
    year = latest["date"] // 10000
    score = composite(latest["signed"], latest["large"], choose(books, "large", year + 1), codes, True, True)
    weights_now, sizes_now = targets(score, np.asarray(latest["mc"], dtype=float), latest["large"], set(), GROUPS, PER_GROUP, KEEP_PCT)
    group_now = size_groups(np.asarray(latest["mc"], dtype=float), latest["large"], GROUPS)
    total_mc = float(np.nansum(np.where(group_now >= 0, latest["mc"], 0.0)))
    today_groups = []
    for g in range(GROUPS):
        names = sorted((h for h in weights_now if group_now[h] == g), key=lambda h: -latest["mc"][h])
        today_groups.append({"group": g + 1, "companies": sizes_now[g][0],
                             "index_share": round(float(np.nansum(np.where(group_now == g, latest["mc"], 0.0))) / total_mc * 100, 1),
                             "held": [str(P.tickers[h]) for h in names],
                             "weight_each": round(weights_now[names[0]] * 100, 2) if names else None})
    risk_now = exposure_now(months, latest, codes, labels, list(weights_now), weights=weights_now)
    as_of = str(latest["date"])
    today = {"as_of": f"{as_of[:4]}-{as_of[4:6]}-{as_of[6:]}", "names": len(weights_now), "groups": today_groups,
             "risk": (risk_now or {}).get("risk"), "styles": (risk_now or {}).get("styles"),
             "giants": (risk_now or {}).get("giants"), "active_share": (risk_now or {}).get("active_share")}

    report = {"ran_at": time.strftime("%Y-%m-%d %H:%M"), "trial": 38, "period": f"{ym(series['usd']['current'][0][0][0])} .. {ym(series['usd']['current'][0][-1][0])}",
              "measured_as": "audit step 4: next-day trades, shares held between reviews, delisting losses, 10 bp",
              "candidate": {"groups": GROUPS, "per_group": PER_GROUP, "keep_pct": KEEP_PCT},
              "index": {"cagr": annual(index), "max_drawdown": max_drawdown(index)},
              "current": current, "matched": matched, "mix": mix, "at_broker_cost": cad,
              "rule": rule, "passed": passed, "returns_apart": apart, "risk_model_view": looked,
              "names_per_group": {"held": [round(float(x), 1) for x in per_group.mean(0)],
                                  "companies": [round(float(x), 1) for x in members.mean(0)]},
              "today": today}
    with open(path, "w") as fh:
        json.dump(report, fh, indent=1)
    log_trial(TRIAL_NAME,
              {"cagr": matched["cagr"], "index_cagr": matched["index_cagr"], "tracking_error": matched["tracking_error"],
               "max_drawdown": matched["max_drawdown"], "deepest_fall_behind": matched["relative_drawdown"]["depth"],
               "current_cagr": current["cagr"], "current_tracking_error": current["tracking_error"],
               "mix_cagr": mix["cagr"], "mix_share_in_basket": mix["share_in_basket"],
               "cad": cad, "rule": [{"name": x["name"], "ok": x["ok"]} for x in rule], "adopted": passed})

    print(f"\ndevelopment period {report['period']}, index {report['index']['cagr']}%/yr (worst drop {report['index']['max_drawdown']}%)")
    for name, s in (("current rule", current), ("size-matched", matched), (f"mix ({mix['share_in_basket']}% basket)", mix)):
        dd = s["relative_drawdown"]
        print(f"  {name:22} {s['cagr']:6.2f}%/yr  vs index {s['cagr_gap']:+.2f}  tracking error {s['tracking_error']:5.2f}  IR {s['information_ratio']}"
              f"  worst drop {s['max_drawdown']:6.1f}  deepest fall behind {dd['depth']:6.1f}% ({dd['from']}..{dd['to']})"
              f"  36m behind {s['rolling']['36']['behind_pct']:.0f}%  turnover {s['one_way_turnover_per_year']}")
    print(f"  at 160 bp a trade: current {cad['current']}, size-matched {cad['matched']}, mix {cad['mix']}  (size-matched turnover {cad['matched_turnover']}%/yr)")
    print("\nthe rule written before the run:")
    for x in rule:
        print(f"  {'PASS' if x['ok'] else 'FAIL'}  {x['name']:30} need: {x['need']:58} got: {x['got']}")
    print(f"\n=> {'ADOPTED: all four hold' if passed else 'NOT ADOPTED: the current rule stays'}")
    print(f"returns apart, points a year: size-matched minus current {apart['matched_vs_current']['per_year']:+.2f} "
          f"(t {apart['matched_vs_current']['t']}), minus the mix {apart['matched_vs_mix']['per_year']:+.2f} (t {apart['matched_vs_mix']['t']})")
    print(f"\nrisk model's view (average over {looked['matched']['months']} months): size exposure current {looked['current']['size_exposure']}, "
          f"size-matched {looked['matched']['size_exposure']}; predicted tracking error {looked['current']['predicted_tracking_error']} / "
          f"{looked['matched']['predicted_tracking_error']}; names {looked['current']['names']} / {looked['matched']['names']}; "
          f"money in the index's ten largest {looked['current']['in_ten_largest']}% / {looked['matched']['in_ten_largest']}% "
          f"(the index itself {looked['index_in_ten_largest']}%)")
    print(f"names held per group on average {report['names_per_group']['held']} of {report['names_per_group']['companies']} companies")
    print(f"today ({today['as_of']}): {today['names']} names; " + "; ".join(
        f"group {g['group']}: {len(g['held'])} of {g['companies']} at {g['weight_each']}%" for g in today_groups))
    if today["risk"]:
        print(f"  predicted tracking error today {today['risk']['tracking_error']}% (styles {today['styles']}), "
              f"{today['giants']['held']} of the index's ten largest held, active share {today['active_share']}%")
    print(f"\n{path}  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
