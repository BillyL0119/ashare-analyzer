"""
Two price signals the desk shows next to each stock and research/timing_study.py tests (2026-12-02):

  ma_ratio      moving-average crossover state: the 50-day average of the adjusted close over the 200-day average,
                minus 1. Above 0 is the "golden cross" state, below 0 the "death cross" state.
  pair_signal   pairs trading (statistical arbitrage): each stock's partner is the stock of the same sector whose daily
                returns moved most like its own over the last year. The spread is what is left of the stock's log price
                after its partner's (least squares over that year); z is today's spread in units of its own standard
                deviation. z > 0: the stock is rich against its partner, z < 0: cheap. A pairs trader bets on the spread
                closing; a long-only holder can only use it to judge whether a stock has run ahead of its closest peer.

Both use adjusted closes up to and including the given day only.
"""
import numpy as np

FAST, SLOW = 50, 200
PAIR_WINDOW = 252
MIN_CORR = 0.6


def ma_ratio(adj, i, fast=FAST, slow=SLOW):
    if i < slow:
        return np.full(adj.shape[1], np.nan)
    win = adj[i - slow + 1: i + 1].astype(float)
    ok = (np.isfinite(win).sum(0) >= int(slow * 0.95)) & np.isfinite(win[-1])
    with np.errstate(all="ignore"):
        out = np.nanmean(win[-fast:], axis=0) / np.nanmean(win, axis=0) - 1.0
    return np.where(ok, out, np.nan)


def pair_signal(adj, i, elig, sector_codes, window=PAIR_WINDOW, min_corr=MIN_CORR):
    """(z, partner index or -1, correlation with the partner) for every column; NaN / -1 where a stock has no partner
    whose returns correlate at least `min_corr` with its own."""
    n = adj.shape[1]
    z, partner, corr = np.full(n, np.nan), np.full(n, -1), np.full(n, np.nan)
    if i < window:
        return z, partner, corr
    seg = adj[i - window: i + 1].astype(float)
    with np.errstate(all="ignore"):
        lp_all = np.log(np.where(seg > 0, seg, np.nan))
    full = elig & (np.isfinite(lp_all).sum(0) >= window - 10) & np.isfinite(lp_all[0]) & np.isfinite(lp_all[-1])
    for c in np.unique(sector_codes[full]):
        cols = np.where(full & (sector_codes == c))[0]
        if len(cols) < 3:
            continue
        lp = lp_all[:, cols].copy()
        for t in range(1, len(lp)):                         # a missing day keeps the previous price
            bad = ~np.isfinite(lp[t])
            lp[t, bad] = lp[t - 1, bad]
        r = np.diff(lp, axis=0)
        sd = r.std(axis=0)
        good = sd > 0
        if good.sum() < 3:
            continue
        lp, r, cols = lp[:, good], r[:, good], cols[good]
        C = np.corrcoef(r, rowvar=False)
        np.fill_diagonal(C, -np.inf)
        b = C.argmax(axis=1)
        cmax = C[np.arange(len(cols)), b]
        X, Y = lp[:, b], lp
        xm, ym = X - X.mean(0), Y - Y.mean(0)
        beta = (xm * ym).sum(0) / (xm * xm).sum(0)
        resid = ym - beta * xm
        s = resid.std(axis=0)
        with np.errstate(all="ignore"):
            zz = resid[-1] / s
        ok = (cmax >= min_corr) & (s > 0) & np.isfinite(zz)
        z[cols[ok]], partner[cols[ok]], corr[cols[ok]] = zz[ok], cols[b[ok]], cmax[ok]
    return z, partner, corr
