"""
What the 50-stock basket bets on, read the way an institutional desk reads its book every morning: against the
index, through a factor risk model (research/risk_model.py: sectors + size / value / momentum / volatility / beta,
plus each stock's own part). It describes the basket; it changes no rank and picks nothing.

    walk(months, codes, n_sec)     the risk model run through history. Each step hands back what the model knew
                                   BEFORE that month (exposures, factor covariance, own variances) and the factor
                                   returns the month then produced
    current(...)                   today's basket against the cap-weighted large caps (about the S&P 500):
        sectors    weight in the basket minus weight in the index, percentage points
        styles     the basket's average style score; the index is 0 and one unit is one standard deviation across
                   the index's money (size -1 = companies one standard deviation smaller than where index money sits)
        risk       predicted tracking error (how far a year's return usually lands from the index's) and where it
                   comes from: sectors, styles, the stocks' own parts. The level runs low (evidence_study.py measures
                   by how much: its `risk_model.bias`); the split is the useful part
        positions  the largest single differences from the index, held or not, with their share of that risk
        giants     how much of the index sits in its ten largest companies, and how many of them the basket holds
        fewer      how far a year with only the first 20 or 30 names of the basket usually lands from a year with all
                   of it (the same model, the two baskets against each other): a risk estimate for someone who holds
                   fewer names than the rule; no returns are involved and no number of names is chosen by it
"""
import math

import numpy as np

from research.portfolio_study import market_returns
from research.risk_model import STYLES, RiskModel, beta_matrix

FEWER = (20, 30)          # the smaller baskets the journal's action list offers (services/rebalance.py)


def walk(months, codes, n_sec, own_variances=True):
    """Yield one dict per month: t, month, idx (columns of the large caps with a return that month), X (their
    exposures), mc, later, F and D (factor covariance and own variances known before the month; None in the first
    two years) and f (the month's factor returns, measured afterwards). own_variances=False skips D (faster)."""
    rm = RiskModel(codes, n_sec)
    mkt = market_returns(months)
    hist = []
    for t, (month, liquid, large, signed, later) in enumerate(months):
        mc = np.exp(-signed["size"])
        beta = beta_matrix(np.vstack(hist[-36:]), mkt[max(0, t - 36):t]) if len(hist) >= 24 else np.full(len(mc), np.nan)
        idx = np.where(large & np.isfinite(mc) & np.isfinite(later))[0]
        X = rm.exposures(idx, signed, beta, mc)
        F = rm.factor_cov()
        D = rm.specific_var(idx, t) if (own_variances and F is not None) else None
        rm.learn(t, idx, X, later[idx], mc)
        hist.append(later)
        yield {"t": t, "month": int(month), "idx": idx, "X": X, "mc": mc, "later": later, "F": F, "D": D,
               "f": rm.f[-1], "model": rm, "history": hist, "market": mkt}


def active_risk(X, F, D, a):
    """Monthly variance of the active return a'r under the model, split into (factor, own) and per factor."""
    e = X.T @ a
    per_factor = e * (F @ e)
    return float(per_factor.sum()), float(np.sum(D * a * a)), per_factor, e


def yearly_gap(X, F, D, w1, w2):
    """Predicted yearly gap (percent, one standard deviation) between two portfolios over the same stocks."""
    var_f, var_s, _, _ = active_risk(X, F, D, np.asarray(w1, dtype=float) - np.asarray(w2, dtype=float))
    return math.sqrt(max(var_f + var_s, 0.0) * 12) * 100


def fewer_names(X, F, D, held, sizes=FEWER):
    """{"20": gap, ...}: equal amounts in the first n of `held` (best-ranked first) against equal amounts in all."""
    full = np.zeros(X.shape[0])
    full[held] = 1.0 / len(held)
    out = {}
    for n in sizes:
        if 0 < n < len(held):
            part = np.zeros(X.shape[0])
            part[held[:n]] = 1.0 / n
            out[str(n)] = round(yearly_gap(X, F, D, part, full), 1)
    return out


def describe(X, F, D, w, b, idx, codes, labels, tickers, top=8):
    n_sec = len(labels)
    a = w - b
    var_f, var_s, per_factor, e = active_risk(X, F, D, a)
    var = var_f + var_s
    sigma_a = X @ (F @ e) + D * a                       # covariance of every stock with the active return
    share = a * sigma_a / var if var > 0 else np.zeros(len(a))
    sigma_b = X @ (F @ (X.T @ b)) + D * b
    var_b = float(b @ sigma_b)
    var_w = float(w @ (X @ (F @ (X.T @ w)) + D * w))
    sec = codes[idx]
    sectors = []
    for c in range(n_sec):
        m = sec == c
        if m.any() and (b[m].sum() > 0.001 or w[m].sum() > 0):
            sectors.append({"sector": str(labels[c]), "basket": round(float(w[m].sum()) * 100, 1),
                            "index": round(float(b[m].sum()) * 100, 1), "active": round(float(a[m].sum()) * 100, 1),
                            "names": int((w[m] > 0).sum())})
    sectors.sort(key=lambda x: -x["active"])
    order = np.argsort(-share)[:top]
    big = np.argsort(-b)[:10]
    return {
        "sectors": sectors,
        "styles": {s: round(float(e[n_sec + k]), 2) for k, s in enumerate(STYLES)},
        "risk": {"tracking_error": round(math.sqrt(max(var, 0) * 12) * 100, 1),
                 "from_sectors": round(float(per_factor[:n_sec].sum()) / var * 100, 0) if var > 0 else None,
                 "from_styles": round(float(per_factor[n_sec:].sum()) / var * 100, 0) if var > 0 else None,
                 "from_stocks": round(var_s / var * 100, 0) if var > 0 else None,
                 "by_style": {s: round(float(per_factor[n_sec + k]) / var * 100, 0) for k, s in enumerate(STYLES)} if var > 0 else {},
                 "basket_vol": round(math.sqrt(max(var_w, 0) * 12) * 100, 1),
                 "index_vol": round(math.sqrt(max(var_b, 0) * 12) * 100, 1),
                 "beta": round(float(w @ sigma_b) / var_b, 2) if var_b > 0 else None},
        "positions": [{"ticker": str(tickers[idx[i]]), "basket": round(float(w[i]) * 100, 1), "index": round(float(b[i]) * 100, 1),
                       "active": round(float(a[i]) * 100, 1), "risk_share": round(float(share[i]) * 100, 0)} for i in order],
        "giants": {"index_weight": round(float(b[big].sum()) * 100, 1), "held": int((w[big] > 0).sum()),
                   "tickers": [str(tickers[idx[i]]) for i in big]},
        "active_share": round(float(0.5 * np.abs(a).sum()) * 100, 0),
        "index_effective_names": round(float(1.0 / np.sum(b * b)), 0),
        "names": int((w > 0).sum()),
    }


def current(months, latest, codes, labels, basket, weights=None):
    """Today's exposures of the basket (columns of the panel) against the cap-weighted large caps: equal amounts,
    or the given {column: weight} (research/size_study.py)."""
    n_sec = len(labels)
    last = None
    for last in walk(months, codes, n_sec, own_variances=False):
        pass
    if last is None or last["model"].factor_cov() is None:
        return None
    rm, hist, mkt = last["model"], last["history"], last["market"]
    t = len(hist)
    mc = np.asarray(latest["mc"], dtype=float)
    beta = beta_matrix(np.vstack(hist[-36:]), mkt[-36:])
    idx = np.where(latest["large"] & np.isfinite(mc) & (mc > 0))[0]
    pos = {int(j): n for n, j in enumerate(idx)}
    held = [pos[int(j)] for j in basket if int(j) in pos]
    if not held:
        return None
    X = rm.exposures(idx, latest["signed"], beta, mc)
    w = np.zeros(len(idx))
    if weights:
        for j in basket:
            if int(j) in pos:
                w[pos[int(j)]] = float(weights[j])
        w /= w.sum()
    else:
        w[held] = 1.0 / len(held)
    F, D = rm.factor_cov(), rm.specific_var(idx, t)
    out = describe(X, F, D, w, mc[idx] / mc[idx].sum(), idx, codes, labels, latest["panel"].tickers)
    out["months_learned"] = int(np.isfinite(np.array(rm.f)).all(1).sum())
    if not weights:                                     # `basket` comes best-ranked first
        out["fewer"] = fewer_names(X, F, D, held)
    return out
