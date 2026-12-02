"""
Monte Carlo risk of a whole portfolio (the quant desk's model portfolio, the journal's real holdings).

The single-stock engine (services/monte_carlo.py) extended to many stocks held together:

- Each stock's daily return is split into the part that follows the market (its beta times the market's return)
  and its own part. The market has its own GJR-GARCH volatility, so a market-wide scare raises the volatility of
  every holding at once and keeps it high, the way crashes actually unfold; each stock's own part has its own
  GJR-GARCH on top. (Without a market series every stock is simulated whole, as on its own page.)
- Each simulated day draws ONE past trading day and uses the market's shock and every stock's own shock of that
  day (each rescaled by how volatile it was then). What moved together in the past moves together here, fat tails
  included.
- The market may be given a LONGER memory than the stocks (`market_long`): its volatility model and its pool of
  past days then cover every year available, so the crashes of earlier years stay possible after three calm ones.
  A market day older than the stocks' window is paired with a randomly drawn day of each stock's own shocks.
- A stock's market part is never weaker than its CRISIS beta (crisis_fit): how hard it fell on the market's worst
  tenth of days over up to ten years. Three calm years can leave a drinks maker or an oil major with a beta near
  zero, and the simulation then treats it as untouched by a crash; in 2020 such a portfolio really fell a third.
- Every holding gets the same long-run expected return (the market's, PRIOR_ANNUAL): a risk number should not
  reward a stock for having gone up. (The single-stock page mixes in a quarter of the stock's own past return.)
- The portfolio is bought once and held (weights drift with prices); money not in stocks earns the cash rate.

What comes out is a range, not a forecast: where the portfolio's value could be after 1, 3, 6 and 12 months, how
deep the worst drop inside the year could go, and how much each holding adds to the bad cases. research/
portfolio_mc_study.py replays it on 20 years of the desk's 50-stock portfolios and research/
small_portfolio_mc_study.py on a thousand portfolios of 3 to 12 stocks, to check that the ranges are honest;
CALIBRATION below is what they measured.

A stock with too little history to fit (a recent listing) is treated as a risky market-like holding (beta 1.3,
twice the median own-variance, the other holdings' average own shock) rather than left out.
"""
from math import sqrt

import numpy as np

from services.monte_carlo import MAX_ABS_RETURN, PRIOR_ANNUAL, clean_mask, fit_garch

HORIZONS = (21, 63, 126, 252)                 # trading days: 1, 3, 6, 12 months
PCTS = (5, 10, 25, 50, 75, 90, 95)
MIN_OBS = 120                                 # daily returns needed to fit a stock on its own history
WINDOW = 756                                  # three years of trading days, as the single-stock engine uses
TAIL = 0.05
PROXY_BETA = 1.3
CRASH_DAYS = 0.10                             # the market's worst tenth of days: what crisis_betas() looks at
CRISIS_HISTORY = 2520                         # trading days of history crisis betas are measured on (ten years)

# Printed by research/portfolio_mc_study.py (run 2026-12-02): 263 month-end starts 2005-2025, the desk's top 50 at
# each, equal weight, bought and held. Share of real outcomes inside the P25-P75 and P5-P95 bands (ideal 50, 90),
# below the 5% line (ideal 5), and of years whose deepest drop went beyond the simulated bad case (ideal 5). Yearly
# windows from monthly starts overlap: about 20 independent years.
# Three structural steps got here; each had its rule written down before it was run:
#   stocks only, three years            12-month below-5%: 10.8   worst drop beyond the bad case: 17.1
#   + market part, three years                              6.8                                    10.8
#   + market part with its whole past                       4.4                                     6.4
#   + crisis-beta floor                                     4.0                                     4.4   (this one)
# The floor was judged on small portfolios first (research/small_portfolio_mc_study.py, "small" below: 1,044
# portfolios of 3 to 12 large caps with uneven weights; without it their worst drop went beyond the bad case 6.2% of
# the time, 8.4% for low-beta ones). Its price: the one-month band is a little wide now (92.7% inside the 90% band).
# 2008 is still the hardest case: real drop about -50%, simulated bad case -38% to -47%.
# In calm stretches the one-year band is a little wide (2016 on: 96% inside the 90% band), and the "half the cases"
# band is wide at every horizon (64% inside it at 12 months).
#
# Tried on 2026-12-02 and NOT adopted, each against a rule written before its run (the studies have the numbers):
#   a century of market memory (1926 on, services/market_history.py) instead of the index's years since 1998: better
#     score and bands almost exactly right (12-month "half" band 56%), but the deepest drop went beyond the bad case
#     8.8% of the time (7.2% for small portfolios), nearly all of it the months before the 2020 crash;
#   own shocks paired with market days of like severity instead of at random: no change;
#   a slow second volatility component (research/market_vol_study.py): fits the past better, forecasts worse;
#   a capped reaction to one-day shocks: 0.1-0.4% better on the market alone, nothing on single stocks.
# "market_century" below is the market part's own model on the market alone, each month-end from 1936 with all the
# history to that day (research/market_vol_study.py): a century says the model class is sound.
CALIBRATION = {
    "starts": 263, "years": "2005-2025",
    "h": {"21": {"in50": 54.2, "in90": 92.7, "below5": 3.4}, "63": {"in50": 56.2, "in90": 94.6, "below5": 2.7},
          "126": {"in50": 57.8, "in90": 94.6, "below5": 3.5}, "252": {"in50": 64.1, "in90": 92.0, "below5": 4.0}},
    "worst_drop_beyond_bad_case": 4.4,
    "crisis_2008": {"real": -50, "simulated_from": -38, "simulated_to": -47},
    "from_2016": {"252": {"in50": 71.2, "in90": 95.8, "below5": 0.0}, "worst_drop_beyond_bad_case": 0.0},
    "market_century": {"starts": 1076, "years": "1936-2025",
                       "h": {"21": {"in50": 43.4, "in90": 89.6, "below5": 5.2}, "63": {"in50": 48.3, "in90": 89.5, "below5": 4.7},
                             "126": {"in50": 47.2, "in90": 89.6, "below5": 4.6}, "252": {"in50": 49.8, "in90": 91.0, "below5": 4.0}},
                       "worst_drop_beyond_bad_case": 3.8},
    "small": {"portfolios": 1044, "sizes": "3-12",
              "h": {"21": {"in50": 57.9, "in90": 95.3, "below5": 2.6}, "252": {"in50": 62.7, "in90": 93.8, "below5": 4.4}},
              "worst_drop_beyond_bad_case": 5.2},
}


def log_return_matrix(prices) -> np.ndarray:
    """Daily log returns of aligned prices (rows = days, columns = stocks). NaN where a price is missing or the
    move is a split-sized jump or a one-day bad tick."""
    p = np.asarray(prices, dtype=float)
    if p.ndim == 1:
        p = p[:, None]
    with np.errstate(all="ignore"):
        r = np.diff(np.log(np.where(p > 0, p, np.nan)), axis=0)
    for j in range(r.shape[1]):
        col = r[:, j]
        ok = np.isfinite(col)
        keep = np.zeros(len(col), dtype=bool)
        keep[ok] = clean_mask(col[ok])
        col[~keep] = np.nan
    return r


def _place(z, ok, rng):
    """Standardised shocks back on their days; a day without one gets one of the series' own, drawn at random."""
    out = np.empty(len(ok))
    out[ok] = z
    gaps = np.where(~ok)[0]
    if len(gaps):
        out[gaps] = rng.choice(z, size=len(gaps))
    return out


def fit(R: np.ndarray, market: str = "us", market_returns=None, seed: int = 42, market_long=None) -> dict:
    """Everything simulate() needs from the past: per stock its beta, the GARCH of its own part and that part's
    shocks by day; the same for the market. R: T x N daily log returns (NaN allowed); market_returns: T values;
    market_long: the market's returns over a longer stretch ending on the same day (its last T values are the window)."""
    rng = np.random.default_rng(seed)
    R = np.asarray(R, dtype=float)
    T, N = R.shape
    if market_long is not None:
        market_long = np.asarray(market_long, dtype=float).reshape(-1)
        if len(market_long) < T:
            raise ValueError("the long market history is shorter than the holdings' window")
        market_returns = market_long[-T:]
    out = {"T": T, "has_market": market_returns is not None}
    m = None
    if market_returns is not None:
        m = np.asarray(market_returns, dtype=float).reshape(-1)
        if len(m) != T:
            raise ValueError("market returns do not line up with the holdings")
        pool = market_long if market_long is not None else m
        okm = np.isfinite(pool)
        if okm.sum() < MIN_OBS:
            raise ValueError("not enough market history")
        fm = fit_garch(pool[okm])
        out.update(Zm=_place(fm["z"], okm, rng), par_m=(fm["alpha"], fm["gamma"], fm["beta"], fm["omega"], fm["var_next"]),
                   var_m=fm["var_lr"], Tm=len(pool))
    Z = np.full((T, N), np.nan)
    par = np.zeros((N, 5))                    # alpha, gamma, beta, omega, var_next of the stock's own part
    beta, var_own = np.zeros(N), np.zeros(N)
    proxy = np.zeros(N, dtype=bool)
    for j in range(N):
        ok = np.isfinite(R[:, j]) & (np.isfinite(m) if m is not None else True)
        if ok.sum() < MIN_OBS:
            proxy[j] = True
            continue
        r = R[ok, j]
        if m is not None:
            mm = m[ok] - m[ok].mean()
            beta[j] = float(mm @ (r - r.mean()) / (mm @ mm))
            r = r - beta[j] * m[ok]
        f = fit_garch(r)
        Z[:, j] = _place(f["z"], ok, rng)
        par[j] = (f["alpha"], f["gamma"], f["beta"], f["omega"], f["var_next"])
        var_own[j] = f["var_lr"]
    if proxy.all():
        raise ValueError("no holding has enough price history")
    if proxy.any():
        zbar = Z[:, ~proxy].mean(axis=1)
        zbar = (zbar - zbar.mean()) / (zbar.std() or 1.0)
        v = 2.0 * float(np.median(var_own[~proxy]))
        for j in np.where(proxy)[0]:
            Z[:, j] = zbar
            par[j] = (0.05, 0.0, 0.90, v * 0.05, v)            # plain GARCH around the assumed variance
            var_own[j] = v
            beta[j] = PROXY_BETA if m is not None else 0.0
    var_total = var_own + beta ** 2 * out.get("var_m", 0.0)
    prior = PRIOR_ANNUAL.get(market, 0.07) / 252
    out.update(Z=Z, par=par, beta=beta, var_own=var_own, prior=prior, var_total=var_total, mu=prior - var_total / 2, proxy=proxy)
    return out


def with_beta_floor(fits: dict, floor) -> dict:
    """The same fit with each stock's market part at least `floor` strong (crisis_betas()): a copy, the original is
    untouched. The stock's own part stays as fitted; its total variance and drift are worked out again so every
    holding keeps the same long-run expected return."""
    if not fits.get("has_market"):
        return fits
    floor = np.asarray(floor, dtype=float)
    beta = np.where(np.isfinite(floor), np.maximum(fits["beta"], floor), fits["beta"])
    var_total = fits["var_own"] + beta ** 2 * fits["var_m"]
    return {**fits, "beta": beta, "var_total": var_total, "mu": fits["prior"] - var_total / 2}


def simulate(R, weights, *, days: int = 252, n: int = 4000, market: str = "us", market_returns=None, cash: float = 0.0,
             cash_rate: float = 0.0, seed: int = 42, path_every: int = 5, fits: dict = None, market_long=None,
             window: int = WINDOW) -> dict:
    """R: T x N daily log returns (NaN allowed), the last WINDOW rows are used; market_returns: the market's daily
    log returns on the same days (None: no market part). weights: share of the whole portfolio in each stock; `cash`
    is the share in cash earning `cash_rate` a year (weights + cash is scaled to 1). Returns percentiles of the
    portfolio's return at each horizon, its worst drop inside the period, tail measures and each holding's share of
    the bad cases. Two calls with the same seed and `fits` see the same simulated days, so their difference is the
    effect of the weights alone."""
    R = np.asarray(R, dtype=float)[-window:]             # `window` longer than three years: an index on its whole past
    w = np.asarray(weights, dtype=float)
    if R.ndim != 2 or R.shape[1] != len(w) or len(w) == 0:
        raise ValueError("weights and returns do not line up")
    if (w < 0).any() or cash < 0 or w.sum() + cash <= 0:
        raise ValueError("long-only weights expected")
    total = w.sum() + cash
    w, cash = w / total, cash / total
    if fits is None:
        mr = None if market_returns is None else np.asarray(market_returns, dtype=float).reshape(-1)[-window:]
        fits = fit(R, market, mr, seed, market_long=market_long)
    rng = np.random.default_rng(seed)
    Z, par, mu, beta = fits["Z"], fits["par"], fits["mu"], fits["beta"]
    a, g, b, om = par[:, 0], par[:, 1], par[:, 2], par[:, 3]
    T, N = Z.shape
    has_m = fits["has_market"]
    if has_m:
        Zm = fits["Zm"]
        am, gm, bm, omm, vm0 = fits["par_m"]
        vm = np.full(n, vm0)
        older = fits.get("Tm", T) - T                 # market days before the stocks' window
    v = np.tile(par[:, 4], (n, 1))
    logp = np.zeros((n, N))
    peak = np.ones(n)
    worst = np.zeros(n)                        # deepest drop from a running high, as a negative fraction
    daily_cash = (1 + cash_rate) ** (1 / 252) - 1
    at, path = {}, []
    for t in range(1, days + 1):
        if has_m and older > 0:
            day_m = rng.integers(0, T + older, n)
            day = day_m - older
            early = day < 0
            if early.any():                             # no stock shocks that far back: one of their own days at random
                day = np.where(early, rng.integers(0, T, n), day)
        else:
            day = day_m = rng.integers(0, T, n)
        eps = np.sqrt(v) * Z[day]
        step = mu + eps
        if has_m:
            em = np.sqrt(vm) * Zm[day_m]
            step = step + beta * em[:, None]
            vm = omm + (am + gm * (em < 0)) * em * em + bm * vm
        logp += np.clip(step, -MAX_ABS_RETURN, MAX_ABS_RETURN)
        v = om + (a + g * (eps < 0)) * eps * eps + b * v
        value = cash * (1 + daily_cash) ** t + np.exp(logp) @ w
        peak = np.maximum(peak, value)
        worst = np.minimum(worst, value / peak - 1)
        if t in HORIZONS:
            at[t] = value - 1.0
        if t % path_every == 0 or t == days:
            path.append([t] + [float(x) for x in np.percentile(value - 1.0, (5, 25, 50, 75, 95))])
    final = value - 1.0
    stock_ret = np.exp(logp) - 1.0

    horizons = {}
    for h, x in at.items():
        cut = np.percentile(x, TAIL * 100)
        horizons[str(h)] = {"pct": {str(p): float(q) for p, q in zip(PCTS, np.percentile(x, PCTS))},
                            "prob_loss": float(np.mean(x < 0)), "var95": float(cut),
                            "cvar95": float(x[x <= cut].mean())}
    # Each holding's part of the average loss in the worst 5% of years (expected-shortfall allocation):
    # the parts add up to the portfolio's own tail loss, so shares compare directly with weights.
    bad = final <= np.percentile(final, TAIL * 100)
    part = stock_ret[bad].mean(axis=0) * w
    tail_total = float(part.sum())
    vol = np.sqrt(fits["var_total"] * 252)
    port_daily = float(np.nanstd(np.nansum(np.where(np.isfinite(R), R, 0.0) * w, axis=1)) * sqrt(252))
    with np.errstate(all="ignore"):
        C = np.ma.corrcoef(np.ma.masked_invalid(R), rowvar=False) if N > 1 else None
    off = C[np.triu_indices(N, 1)] if N > 1 else np.ma.array([])
    return {
        "days": days, "paths": n, "window": int(T), "cash": float(cash),
        "horizons": horizons,
        "drawdown": {str(p): float(q) for p, q in zip((50, 25, 10, 5), np.percentile(worst, (50, 25, 10, 5)))},
        "path": path,
        "holdings": [{"weight": float(w[j]), "vol": float(vol[j]), "beta": float(beta[j]) if has_m else None,
                      "tail_part": float(part[j]), "tail_share": float(part[j] / tail_total) if tail_total < 0 else None,
                      "p5": float(np.percentile(stock_ret[:, j], 5)), "proxy": bool(fits["proxy"][j])} for j in range(N)],
        "weighted_vol": float(vol @ w), "portfolio_vol": port_daily,
        "avg_correlation": float(off.mean()) if off.size and off.count() else None,
    }


def crisis_betas(R_long, m_long, ordinary, min_days: int = 40) -> np.ndarray:
    """How hard each stock moves with the market when the market falls hard: over the market's worst tenth of days in
    the history given, sum(stock x market) / sum(market^2), and never less than the stock's ordinary beta (which is
    used alone when the stock has too few of those days). R_long: days x stocks log returns (NaN allowed), m_long:
    the market's on the same days, ordinary: the betas fit() measured.

    A beta measured over three calm years calls a stock that sat still through them safe, and it then falls with
    everything else. research/crisis_beta_study.py tried the candidates on 2008, 2020 and 2022 with only the prices
    known the day each crash began: this one guessed a portfolio's deepest drop with the smallest bias and the fewest
    badly-too-mild guesses."""
    R = np.asarray(R_long, dtype=float)
    m = np.asarray(m_long, dtype=float).reshape(-1)
    out = np.array(ordinary, dtype=float)
    okm = np.isfinite(m)
    if R.ndim != 2 or len(m) != len(R) or R.shape[1] != len(out) or okm.sum() < min_days / CRASH_DAYS:
        return out
    bad = okm & (m <= np.quantile(m[okm], CRASH_DAYS))
    for j in range(R.shape[1]):
        ok = bad & np.isfinite(R[:, j])
        if ok.sum() >= min_days:
            out[j] = max(out[j], float(R[ok, j] @ m[ok] / (m[ok] @ m[ok])))
    return out


def crisis_fit(fits: dict, R_long, m_long) -> dict:
    """fit() with every stock's market part floored at its crisis beta. R_long, m_long: the stocks' and the market's
    daily log returns over the same days, up to CRISIS_HISTORY of them, ending on the day the fit ends."""
    return with_beta_floor(fits, crisis_betas(R_long, m_long, fits["beta"]))


def pct(x, digits=1):
    return None if x is None or not np.isfinite(x) else round(float(x) * 100, digits)


def summary(sim: dict) -> dict:
    """What the pages show of one simulation, in percent."""
    return {
        "horizons": {h: {"p5": pct(v["pct"]["5"]), "p25": pct(v["pct"]["25"]), "p50": pct(v["pct"]["50"]),
                         "p75": pct(v["pct"]["75"]), "p95": pct(v["pct"]["95"]), "prob_loss": pct(v["prob_loss"], 0),
                         "cvar95": pct(v["cvar95"])} for h, v in sim["horizons"].items()},
        "worst_drop": {"typical": pct(sim["drawdown"]["50"]), "bad": pct(sim["drawdown"]["5"])},
        "path": [[int(p[0])] + [pct(x) for x in p[1:]] for p in sim["path"]],
        "cash_pct": pct(sim["cash"], 0),
    }


def deepest_drop(values) -> float:
    """The largest fall from an earlier high along a series of values, as a negative fraction."""
    values = np.asarray(values, dtype=float)
    return float(np.min(values / np.maximum.accumulate(values) - 1))


def hold_values(prices) -> np.ndarray:
    """Value by day of an equal-weight portfolio bought on the first row and held (a missing price keeps the last one)."""
    seg = np.asarray(prices, dtype=float).copy()
    for t in range(1, len(seg)):
        bad = ~np.isfinite(seg[t])
        seg[t, bad] = seg[t - 1, bad]
    return (seg / seg[0]).mean(axis=1)
