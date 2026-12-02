"""
Monte Carlo price ranges for one stock (routers/simulation.py), built from its own last three years of
daily total returns:

- Volatility follows a GJR-GARCH(1,1) process fitted to those returns. The near term starts from
  today's volatility (calm or stormy, as the recent past says), longer horizons drift back to the
  stock's long-run level, and a falling day raises volatility more than a rising one where the
  stock's history shows that. A bell curve with one fixed volatility misses all three.
- Each day's shock is drawn from the stock's own past shocks, each rescaled by how volatile its own
  day was (filtered historical simulation), so fat tails and lopsided moves stay in.
- Drift: 25% the stock's own past return and 75% a long-run market return (PRIOR_ANNUAL), because a
  stock's past return says little about its future one.
- A-shares cannot move past their daily price limit.

What "accurate" means here: nobody can say which way a price will go, so the test is whether the
bands are honest. tools/backtest_monte_carlo.py replays about 20 years of real prices for 111 US,
A-share and Hong Kong stocks and indices: a forecast every month from what was known that day,
checked against what happened 1 week to 1 year later. The 80% band (P10–P90) should hold the real
price 80% of the time; BACKTEST has what it measured. The choices above (GJR over plain GARCH, past
shocks over a bell curve, the 3-year window, the drift weights) were made by comparing variants on
those start dates, with the ones from 2016 on held back as a check.
"""
from math import log, sqrt
from typing import Optional

import numpy as np

HIST_WEIGHT = 0.25
# Long-run average yearly return of each stock market (arithmetic, dividends included). The US figure
# is the usual "about 10% a year"; over 2003–2026 the broad index funds in the backtest averaged 12–13%
# in the US and about 9–11% in mainland China and Hong Kong, so these lean cautious.
PRIOR_ANNUAL = {"us": 0.10, "cn": 0.07, "hk": 0.07, "jp": 0.07}
PERCENTILES = (5, 10, 25, 50, 75, 90, 95)
MAX_ABS_RETURN = 0.5          # a daily log move beyond ±50% is a split or a bad tick, not a return
SPIKE = 0.3                   # ... and so is a move this large that reverses the next day

# Variance targeting: the long-run variance is the sample variance; (alpha, gamma, beta) maximise the
# Gaussian likelihood over this grid. A grid is slower than an optimiser but cannot fail to converge.
# The gamma = 0 rows are plain GARCH, so a stock whose history shows no asymmetry gets none.
_GRID = np.array([(a, g, b) for a in (0.0, 0.02, 0.04, 0.06, 0.08, 0.12) for g in (0.0, 0.04, 0.08, 0.12, 0.16, 0.20)
                  for b in np.arange(0.70, 0.985, 0.02) if 0 < a + g and a + g / 2 + b < 0.995])


# The deepest drop on the way (simulate()'s "worst"): which simulated percentile is the page's "bad case".
# The plain 5% line is too mild: for US large caps picked at random (which includes the ones that later collapsed)
# the real drop went beyond it 6.4%, 7.7% and 10.5% of the time over 3, 6 and 12 months. Three calm years of one
# stock's prices cannot imagine what a crisis year does to it. research/single_stock_drop_study.py chose, on start
# dates before 2016, the percentile that was beaten closest to 5% of the time, and checked it on the later ones:
#   3 months   3%     beaten 5.1% before 2016, 4.0% from 2016
#   6 months   1.5%          5.0%              3.6%
#   12 months  1%            7.6%              3.8%      (2008 is still too much for it)
# The middle path needs no such help (real drops beyond it 45-47% of the time, ideal 50%).
DROP_BAD_LEVEL = {63: 3.0, 126: 1.5, 252: 1.0}
# How often the real deepest drop went beyond the "bad case" read that way and beyond the middle path, in percent:
# "us" from research/single_stock_drop_study.py (7,500 forecasts 2005-2025, 30 random large caps a month); the other
# markets from tools/backtest_monte_carlo.py (today's large companies and index funds, so somewhat flattering).
DROP_CHECK: dict = {
    "us": {"63": {"bad": 4.5, "typical": 46.7, "n": 7500}, "126": {"bad": 4.3, "typical": 45.9, "n": 7500}, "252": {"bad": 5.8, "typical": 44.5, "n": 7500}},
    "cn": {"63": {"bad": 3.0, "typical": 45.8, "n": 7941}, "126": {"bad": 2.0, "typical": 45.5, "n": 7941}, "252": {"bad": 2.6, "typical": 43.9, "n": 7941}},
    "hk": {"63": {"bad": 4.6, "typical": 49.8, "n": 4435}, "126": {"bad": 3.7, "typical": 48.8, "n": 4435}, "252": {"bad": 4.7, "typical": 48.5, "n": 4435}},
    "all": {"63": {"bad": 3.3, "typical": 46.7, "n": 20906}, "126": {"bad": 2.4, "typical": 45.3, "n": 20906}, "252": {"bad": 2.9, "typical": 43.6, "n": 20906}},
}


def drop_bad_level(days: int) -> float:
    """The simulated percentile read as the bad case of the deepest drop over `days` trading days."""
    ks = sorted(DROP_BAD_LEVEL)
    return float(np.interp(days, ks, [DROP_BAD_LEVEL[k] for k in ks]))


def clean_mask(r: np.ndarray) -> np.ndarray:
    """Which daily log returns to keep: not a split-sized jump, and not a one-day bad price (a jump of
    over 30% that is undone the next day)."""
    keep = np.isfinite(r) & (np.abs(r) <= MAX_ABS_RETURN)
    if len(r) > 1:
        spike = (np.abs(r[:-1]) > SPIKE) & (np.abs(r[:-1] + r[1:]) < 0.05)
        keep[:-1] &= ~spike
        keep[1:] &= ~spike
    return keep


def log_returns(closes) -> np.ndarray:
    """Cleaned daily log returns of positive closes."""
    c = np.asarray([x for x in closes if x and x > 0], dtype=float)
    r = np.diff(np.log(c))
    return r[clean_mask(r)]


def fit_garch(r: np.ndarray) -> dict:
    """GJR-GARCH(1,1) on demeaned returns: v' = omega + (alpha + gamma*[shock < 0]) * shock^2 + beta * v.
    Returns the parameters, the long-run daily variance, the variance expected for tomorrow, and the
    standardised past shocks (mean 0, variance 1)."""
    e = r - r.mean()
    var_lr = float(e.var())
    a, g, b = _GRID[:, 0], _GRID[:, 1], _GRID[:, 2]
    omega = var_lr * (1 - a - g / 2 - b)
    v = np.full(len(_GRID), var_lr)
    ll = np.zeros(len(_GRID))
    for x in e:
        ll -= np.log(v) + x * x / v
        v = omega + (a + (g if x < 0 else 0.0)) * (x * x) + b * v
    k = int(np.argmax(ll))
    alpha, gamma, beta = float(a[k]), float(g[k]), float(b[k])
    w = var_lr * (1 - alpha - gamma / 2 - beta)
    vt = var_lr
    z = np.empty(len(e))
    for i, x in enumerate(e):
        z[i] = x / sqrt(vt)
        vt = w + (alpha + (gamma if x < 0 else 0.0)) * x * x + beta * vt
    z = (z - z.mean()) / z.std()
    return {"alpha": alpha, "gamma": gamma, "beta": beta, "omega": w, "var_lr": var_lr, "var_next": float(vt),
            "persistence": alpha + gamma / 2 + beta, "z": z}


def daily_limit(market: str, code: str) -> Optional[float]:
    """Largest daily log move allowed: A-share main board ±10%, ChiNext and STAR ±20%."""
    if market != "cn" or not code.isdigit():
        return None
    return log(1.2) if code.startswith(("300", "301", "688", "689")) else log(1.1)


def drift(r: np.ndarray, var_lr: float, market: str) -> float:
    prior = PRIOR_ANNUAL.get(market, 0.07) / 252 - var_lr / 2      # arithmetic -> log drift
    return HIST_WEIGHT * float(r.mean()) + (1 - HIST_WEIGHT) * prior


def simulate(r: np.ndarray, days: int, n: int, market: str, code: str = "", seed: Optional[int] = 42,
             fit: Optional[dict] = None, drawdown_at: tuple = ()) -> dict:
    """Simulate n paths of `days` trading days of log price change. Returns the percentiles of the log
    change for each day (shape days x 7, PERCENTILES order), the share of paths above today's price for
    each day, the final log changes, and each path's deepest drop from an earlier high along the way
    ("worst": a fraction, 0 or below; "worst_at"[d] is the same after d days, for the days asked for)."""
    fit = fit or fit_garch(r)
    mu = drift(r, fit["var_lr"], market)
    lim = daily_limit(market, code)
    rng = np.random.default_rng(seed)
    alpha, gamma, beta, omega = fit["alpha"], fit["gamma"], fit["beta"], fit["omega"]
    # Paths come in pairs: where one draws the k-th smallest past shock, its partner draws the k-th
    # largest. Each path is still an ordinary draw from the stock's past shocks, but a pair's luck
    # partly cancels, which halves the run-to-run noise in the median and the chance of a gain.
    z = np.sort(fit["z"])
    m, half = len(z), (n + 1) // 2
    v = np.full(n, fit["var_next"])
    logp = np.zeros(n)
    peak = np.zeros(n)                    # the highest log price so far (today's price counts)
    worst = np.zeros(n)                   # the deepest log drop below it so far
    worst_at = {}
    pct = np.empty((days, len(PERCENTILES)))
    up = np.empty(days)
    for t in range(days):
        i = rng.integers(0, m, half)
        eps = np.sqrt(v) * np.concatenate([z[i], z[m - 1 - i]])[:n]
        step = mu + eps
        if lim is not None:
            step = np.clip(step, -lim, lim)
        logp += step
        np.maximum(peak, logp, out=peak)
        np.minimum(worst, logp - peak, out=worst)
        if t + 1 in drawdown_at:
            worst_at[t + 1] = np.expm1(worst)
        pct[t] = np.percentile(logp, PERCENTILES)
        up[t] = float(np.mean(logp > 0))
        v = omega + (alpha + gamma * (eps < 0)) * eps * eps + beta * v
    return {"pct": pct, "up": up, "final": logp, "fit": fit, "mu": mu, "worst": np.expm1(worst), "worst_at": worst_at}


# Printed by tools/backtest_monte_carlo.py (run again 2026-12-02 on refetched prices): the share of real outcomes inside the
# P25–P75, P10–P90 and P5–P95 bands (ideal 50, 80, 90) by horizon in trading days, over monthly start
# dates. The model before it (one fixed volatility, bell-curve shocks) put 59% inside its "50%" band
# at one week and 85% inside its "80%" band, and its pinball loss was 1.6–2.8% higher at every horizon.
BACKTEST: dict = {
    "all": {"stocks": 111, "years": "2006–2025", "h": {
        "5": {"cov50": 51, "cov80": 81, "cov90": 90, "n": 20906}, "21": {"cov50": 51, "cov80": 81, "cov90": 90, "n": 20906},
        "63": {"cov50": 52, "cov80": 81, "cov90": 91, "n": 20906}, "126": {"cov50": 52, "cov80": 81, "cov90": 90, "n": 20906},
        "252": {"cov50": 52, "cov80": 80, "cov90": 89, "n": 20906}}},
    "cn": {"stocks": 45, "years": "2007–2025", "h": {
        "5": {"cov50": 51, "cov80": 81, "cov90": 90, "n": 7941}, "21": {"cov50": 51, "cov80": 81, "cov90": 90, "n": 7941},
        "63": {"cov50": 52, "cov80": 80, "cov90": 90, "n": 7941}, "126": {"cov50": 51, "cov80": 80, "cov90": 89, "n": 7941},
        "252": {"cov50": 51, "cov80": 78, "cov90": 87, "n": 7941}}},
    "hk": {"stocks": 20, "years": "2006–2025", "h": {
        "5": {"cov50": 49, "cov80": 78, "cov90": 88, "n": 4435}, "21": {"cov50": 50, "cov80": 80, "cov90": 89, "n": 4435},
        "63": {"cov50": 50, "cov80": 79, "cov90": 88, "n": 4435}, "126": {"cov50": 49, "cov80": 78, "cov90": 88, "n": 4435},
        "252": {"cov50": 50, "cov80": 78, "cov90": 88, "n": 4435}}},
    "us": {"stocks": 46, "years": "2006–2025", "h": {
        "5": {"cov50": 51, "cov80": 81, "cov90": 91, "n": 8530}, "21": {"cov50": 51, "cov80": 82, "cov90": 91, "n": 8530},
        "63": {"cov50": 52, "cov80": 84, "cov90": 93, "n": 8530}, "126": {"cov50": 55, "cov80": 84, "cov90": 92, "n": 8530},
        "252": {"cov50": 55, "cov80": 84, "cov90": 92, "n": 8530}}},
}
