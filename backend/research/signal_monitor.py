"""
Is the ranking still doing what the back-test says it does? The live check of the SIGNAL, not of the 50-stock basket.

The basket's lead over the index is one noisy number a month. The ranking covers about a thousand stocks, so each
month also gives a second reading that institutions watch: the rank correlation between the published score and
what every stock then returned (the "information coefficient", IC), and the average return of each rating level.
Read from the weekly archive (research/archive.py), so it uses what the desk really published.

Steps do not overlap: from a kept ranking to the first one at least 28 days later, and on from there.
One month's IC says nothing by itself (the back-test's monthly IC averages about 0.014 with a standard deviation of
about 0.106: research/evidence_study.py), so the summary puts the live mean next to that yardstick.
"""
import numpy as np

MIN_GAP_DAYS = 28
LEVELS = ("A", "B", "C", "D")


def _rank(x):
    """Average ranks (ties share their mean rank), numpy only."""
    x = np.asarray(x, dtype=float)
    order = np.argsort(x, kind="stable")
    ranks = np.empty(len(x))
    ranks[order] = np.arange(1, len(x) + 1)
    _, inv, counts = np.unique(x, return_inverse=True, return_counts=True)
    sums = np.zeros(len(counts))
    np.add.at(sums, inv, ranks)
    return (sums / counts)[inv]


def spearman(a, b):
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    ok = np.isfinite(a) & np.isfinite(b)
    if ok.sum() < 30:
        return None
    ra, rb = _rank(a[ok]), _rank(b[ok])
    if ra.std() == 0 or rb.std() == 0:
        return None
    return float(np.corrcoef(ra, rb)[0, 1])


def _days_between(a, b):
    from datetime import date
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def steps_of(archives, min_gap=MIN_GAP_DAYS):
    """Pairs (earlier, later) of kept rankings at least `min_gap` days apart, chained without overlap."""
    out, k = [], 0
    while k < len(archives):
        j = next((j for j in range(k + 1, len(archives))
                  if _days_between(archives[k]["as_of"], archives[j]["as_of"]) >= min_gap), None)
        if j is None:
            break
        out.append((archives[k], archives[j]))
        k = j
    return out


def build(archives, dates, tickers, adj, backtest=None):
    """dates: 'YYYY-MM-DD' per row of adj (total-return closes, columns = tickers). backtest: the evidence
    study's all-period IC block (mean, sd), shown as the yardstick."""
    dates = [str(d) for d in dates]
    row = {d: i for i, d in enumerate(dates)}
    col = {str(t): i for i, t in enumerate(tickers)}
    steps = []
    for a, b in steps_of(archives):
        if a["as_of"] not in row or b["as_of"] not in row:
            continue
        i, j = row[a["as_of"]], row[b["as_of"]]
        score, ret, lev = [], [], []
        for ticker, rank, level, _sector in a["rows"]:
            c = col.get(ticker)
            if c is None:
                continue
            p0, p1 = float(adj[i, c]), float(adj[j, c])
            if not (np.isfinite(p0) and p0 > 0):
                continue
            # a stock that stopped trading in between keeps its last price, as in the live record
            if not np.isfinite(p1):
                seen = adj[i: j + 1, c]
                seen = seen[np.isfinite(seen)]
                p1 = float(seen[-1]) if len(seen) else p0
            score.append(-rank)
            ret.append(p1 / p0 - 1)
            lev.append(level)
        ic = spearman(score, ret)
        if ic is None:
            continue
        ret, lev = np.array(ret), np.array(lev)
        mean_all = float(ret.mean())
        steps.append({"from": a["as_of"], "to": b["as_of"], "stocks": len(ret), "ic": round(ic, 3),
                      "levels": {x: round(float(ret[lev == x].mean() - mean_all) * 100, 2) for x in LEVELS if (lev == x).any()}})
    ics = [s["ic"] for s in steps]
    out = {"archives": len(archives), "first": archives[0]["as_of"] if archives else None,
           "last": archives[-1]["as_of"] if archives else None, "min_gap_days": MIN_GAP_DAYS,
           "steps": steps, "mean_ic": round(float(np.mean(ics)), 3) if ics else None,
           "positive": sum(1 for x in ics if x > 0), "backtest": backtest}
    if backtest and ics and backtest.get("sd"):
        # how far the live mean is from the back-test's mean, in standard errors of a mean of this many months
        out["z_vs_backtest"] = round((float(np.mean(ics)) - backtest["mean"]) / (backtest["sd"] / np.sqrt(len(ics))), 2)
    return out
