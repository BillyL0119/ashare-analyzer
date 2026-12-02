"""
Which volatility model should the market part of the portfolio Monte Carlo run on?
(services/portfolio_mc.py; a check of a risk tool, not a stock-picking test)

    .venv/bin/python tools/market_history_fetch.py && .venv/bin/python -m research.market_vol_study     (about 3 minutes)

The portfolio replays (portfolio_mc_study.py, small_portfolio_mc_study.py) show the tails about right and the middle
too wide: the real 12-month result lands inside the simulated P25-P75 band 64% of the time, not 50%, and a year's
deepest drop is milder than the simulated median two times in three. That is what a volatility model does when it
pulls volatility back to its long-run level within months: calm years are simulated too wild, and the wild ones only
arrive through the tail.

This study tests the fix on the market alone, where there is a century of data: the US market's daily return since
July 1926 (Kenneth French's data library: every listed US stock, value-weighted, dividends included). At each
month-end from 1936 the model sees only the past, simulates the next year, and the real outcome is looked up.

  garch       GJR-GARCH(1,1), variance targeting: what the engine runs today
  component   the same short-run part around a slow LONG-RUN component (Engle and Lee 1999):
                q' = (1-rho)*var + rho*q + phi*(shock^2 - h)                                   the slow level
                h' = q' + (alpha + gamma*[shock<0])*shock^2 - (alpha + gamma/2)*q + beta*(h - q)   today's variance
              so a calm stretch lowers the level the short-run part returns to, and a storm raises it for years
  robust      GJR-GARCH whose reaction to one day's shock is capped (Beta-t-GARCH, Harvey and Chakravarty 2008):
                h' = omega + (alpha + gamma*[shock<0]) * (nu+1)*shock^2 / ((nu-2) + shock^2/h) + beta*h
              For an ordinary day this is GARCH; a crash day cannot raise tomorrow's variance by more than (nu+1)
              times alpha times today's. Plain GARCH treats a one-day jump as a lasting rise in volatility, which
              is where its one-month ranges get their over-sharp middle (1936-2025: 43% of real results inside the
              "50%" band, the 90% band right).
Parameters are re-estimated once a year on everything up to the previous year-end, and every model draws its
shocks from the market's own past standardised shocks (filtered historical simulation), as the engine does.

The rule, written before the first run, the same for each candidate: it replaces GARCH if its pinball loss (the standard score
for quantile forecasts, averaged over the seven quantiles the cards show and the four horizons) is lower on start
dates 1936-1989, AND lower on 1990-2025, which is looked at once, AND there the share of 12-month results under the
5% line and the share of years whose deepest drop goes beyond the bad case both stay within 2 points of 5%.

Result for the component model (2026-12-02): NOT adopted. It fits the past far better (log-likelihood +250 on the
whole century, a slow level with a half-life of a year and a half), and forecasts worse: on 1936-1989 its pinball loss
is 1.8% higher and its 90% band holds 81-84% of the results. The slow level makes a calm stretch look as if it
will last, and it does not. On 1990-2025 the two are level. Plain GARCH's fast return to the long-run level is the
better forecast.

Result for the capped-reaction model: it passes the rule by a hair (pinball -0.13% on 1936-1989, -0.40% on 1990-2025;
tails inside the limits) and was still left out: a gain of a few tenths of a percent on the market alone, and none on
single stocks (single_stock_mc_study.py: +0.12% on starts from 2016), does not pay for a second volatility model in
every simulation.

Also printed: whether the next year's REALISED volatility landed inside the simulated range. For GARCH on 1990-2025 it
did 85% of the time for the 90% band (9.8% below, 5.1% above): about right, so nothing was added for "uncertainty
about the volatility level". (Before 1970 the figure is far lower, but the old index's daily returns are positively
autocorrelated, which makes daily realised volatility understate the swings that matter; the return bands above
are the fair test and they hold.)

What the study is kept for: GARCH's row for all 1,076 start dates is the century-long check of the market part's
model that the risk card quotes (portfolio_mc.CALIBRATION["market_century"]).
"""
import json
import os
import sys
import time

import numpy as np

from math import lgamma, log, pi

from services import market_history
from services.monte_carlo import _GRID, PRIOR_ANNUAL, fit_garch

HORIZONS = (21, 63, 126, 252)
KINDS = ("garch", "component", "robust")
QUANTILES = (5, 10, 25, 50, 75, 90, 95)
PATHS = 2000
FIRST_YEAR = 1936
SPLIT = 19900101
MAX_STEP = 0.5


def load_market():
    """(dates as YYYYMMDD ints, daily log returns of the whole US market, dividends included) from the stored file."""
    got = market_history.load()
    if not got:
        sys.exit("no century file: run tools/market_history_fetch.py first")
    days, rets = got
    return np.array([int(d.replace("-", "")) for d in days]), np.asarray(rets, dtype=float)


# ── the component model ──────────────────────────────────────────────────────

def _candidates(rng, k):
    """Parameter sets (alpha, gamma, beta, rho, phi) inside the model's limits."""
    alpha = rng.uniform(0.0, 0.10, k)
    gamma = rng.uniform(0.0, 0.25, k)
    beta = rng.uniform(0.55, 0.97, k)
    rho = 1 - 10 ** rng.uniform(-3.7, -1.7, k)                  # 0.98 .. 0.9998: half-lives of a month to a decade
    phi = rng.uniform(0.002, 0.08, k)
    short = alpha + gamma / 2 + beta
    ok = (short < rho - 0.005) & (alpha + gamma > 0.005) & (beta > phi)
    return alpha[ok], gamma[ok], beta[ok], rho[ok], phi[ok]


def _likelihood(e, var, a, g, b, rho, phi):
    """Gaussian log-likelihood of every parameter set at once (arrays of equal length)."""
    k = len(a)
    h = np.full(k, var)
    q = np.full(k, var)
    ll = np.zeros(k)
    floor = var * 0.02
    for x in e:
        x2 = x * x
        ll -= np.log(h) + x2 / h
        qn = (1 - rho) * var + rho * q + phi * (x2 - h)
        np.maximum(qn, floor, out=qn)
        h = qn + (a + (g if x < 0 else 0.0)) * x2 - (a + g / 2) * q + b * (h - q)
        np.maximum(h, floor, out=h)
        q = qn
    return ll


def fit_component(r, seed=1, k=1500, rounds=2):
    """Variance targeting; (alpha, gamma, beta, rho, phi) by a random search refined around its best points.
    No optimiser to fail to converge; the same idea as fit_garch's grid, in five dimensions."""
    e = r - r.mean()
    var = float(e.var())
    rng = np.random.default_rng(seed)
    a, g, b, rho, phi = _candidates(rng, k)
    ll = _likelihood(e, var, a, g, b, rho, phi)
    for _ in range(rounds):
        top = np.argsort(-ll)[:12]
        na, ng, nb, nr, nf = [], [], [], [], []
        for i in top:
            m = 60
            na.append(np.clip(a[i] + rng.normal(0, 0.008, m), 0, 0.15))
            ng.append(np.clip(g[i] + rng.normal(0, 0.02, m), 0, 0.30))
            nb.append(np.clip(b[i] + rng.normal(0, 0.02, m), 0.4, 0.985))
            nr.append(1 - np.clip((1 - rho[i]) * np.exp(rng.normal(0, 0.35, m)), 1e-4, 0.05))
            nf.append(np.clip(phi[i] * np.exp(rng.normal(0, 0.3, m)), 0.001, 0.12))
        na, ng, nb, nr, nf = map(np.concatenate, (na, ng, nb, nr, nf))
        ok = (na + ng / 2 + nb < nr - 0.003) & (na + ng > 0.004) & (nb > nf)
        na, ng, nb, nr, nf = na[ok], ng[ok], nb[ok], nr[ok], nf[ok]
        nll = _likelihood(e, var, na, ng, nb, nr, nf)
        a, g, b, rho, phi, ll = (np.concatenate(p) for p in ((a, na), (g, ng), (b, nb), (rho, nr), (phi, nf), (ll, nll)))
    i = int(np.argmax(ll))
    return {"alpha": float(a[i]), "gamma": float(g[i]), "beta": float(b[i]), "rho": float(rho[i]), "phi": float(phi[i]),
            "var_lr": var, "mean": float(r.mean()), "loglik": float(ll[i])}


def filter_component(r, p):
    """Run the fitted model over the returns: h[t], q[t] = the variance and its slow level expected for day t."""
    e = r - p["mean"]
    var, a, g, b, rho, phi = p["var_lr"], p["alpha"], p["gamma"], p["beta"], p["rho"], p["phi"]
    n = len(e)
    h = np.empty(n + 1)
    q = np.empty(n + 1)
    h[0] = q[0] = var
    floor = var * 0.02
    for t in range(n):
        x2 = e[t] * e[t]
        qn = max((1 - rho) * var + rho * q[t] + phi * (x2 - h[t]), floor)
        h[t + 1] = max(qn + (a + (g if e[t] < 0 else 0.0)) * x2 - (a + g / 2) * q[t] + b * (h[t] - q[t]), floor)
        q[t + 1] = qn
    return h, q, e / np.sqrt(h[:-1])


# ── the capped-reaction model ────────────────────────────────────────────────

_NU = (5.0, 6.0, 8.0, 12.0)


def fit_robust(r):
    """Variance targeting; (alpha, gamma, beta) over fit_garch's grid and nu over _NU, by Student-t likelihood."""
    e = r - r.mean()
    var = float(e.var())
    a = np.tile(_GRID[:, 0], len(_NU))
    g = np.tile(_GRID[:, 1], len(_NU))
    b = np.tile(_GRID[:, 2], len(_NU))
    nu = np.repeat(_NU, len(_GRID))
    omega = var * (1 - a - g / 2 - b)
    h = np.full(len(a), var)
    ll = np.zeros(len(a))
    for x in e:
        x2 = x * x
        ll -= 0.5 * np.log(h) + (nu + 1) / 2 * np.log1p(x2 / ((nu - 2) * h))
        h = omega + (a + (g if x < 0 else 0.0)) * (nu + 1) * x2 / ((nu - 2) + x2 / h) + b * h
    ll += len(e) * np.array([lgamma((v + 1) / 2) - lgamma(v / 2) - 0.5 * log(pi * (v - 2)) for v in nu])
    k = int(np.argmax(ll))
    return {"alpha": float(a[k]), "gamma": float(g[k]), "beta": float(b[k]), "nu": float(nu[k]), "omega": float(omega[k]),
            "var_lr": var, "mean": float(r.mean()), "loglik": float(ll[k])}


def filter_robust(r, p):
    e = r - p["mean"]
    a, g, b, w, nu = p["alpha"], p["gamma"], p["beta"], p["omega"], p["nu"]
    n = len(e)
    h = np.empty(n + 1)
    h[0] = p["var_lr"]
    for t in range(n):
        x2 = e[t] * e[t]
        h[t + 1] = w + (a + (g if e[t] < 0 else 0.0)) * (nu + 1) * x2 / ((nu - 2) + x2 / h[t]) + b * h[t]
    return h, e / np.sqrt(h[:-1])


def filter_garch(r, p):
    e = r - p["mean"]
    a, g, b, w = p["alpha"], p["gamma"], p["beta"], p["omega"]
    n = len(e)
    h = np.empty(n + 1)
    h[0] = p["var_lr"]
    for t in range(n):
        h[t + 1] = w + (a + (g if e[t] < 0 else 0.0)) * e[t] * e[t] + b * h[t]
    return h, e / np.sqrt(h[:-1])


# ── simulation of the market alone ───────────────────────────────────────────

def simulate(kind, p, z_pool, h0, q0, mu, rng, days=252, n=PATHS):
    """Paths of the market's log value. Returns values at the horizons and each path's deepest drop."""
    z_pool = (z_pool - z_pool.mean()) / z_pool.std()
    h = np.full(n, h0)
    q = np.full(n, q0)
    logp = np.zeros(n)
    peak = np.zeros(n)
    worst = np.zeros(n)
    sq = np.zeros(n)                                   # running sum of squared daily moves: the path's realised variance
    at, rv = {}, {}
    var = p["var_lr"]
    floor = var * 0.02
    for t in range(1, days + 1):
        eps = np.sqrt(h) * z_pool[rng.integers(0, len(z_pool), n)]
        step = np.clip(mu + eps, -MAX_STEP, MAX_STEP)
        logp += step
        sq += step * step
        x2 = eps * eps
        if kind == "component":
            qn = np.maximum((1 - p["rho"]) * var + p["rho"] * q + p["phi"] * (x2 - h), floor)
            h = np.maximum(qn + (p["alpha"] + p["gamma"] * (eps < 0)) * x2 - (p["alpha"] + p["gamma"] / 2) * q + p["beta"] * (h - q), floor)
            q = qn
        elif kind == "robust":
            h = p["omega"] + (p["alpha"] + p["gamma"] * (eps < 0)) * (p["nu"] + 1) * x2 / ((p["nu"] - 2) + x2 / h) + p["beta"] * h
        else:
            h = p["omega"] + (p["alpha"] + p["gamma"] * (eps < 0)) * x2 + p["beta"] * h
        peak = np.maximum(peak, logp)
        worst = np.minimum(worst, np.expm1(logp - peak))
        if t in HORIZONS:
            at[t] = logp.copy()
            rv[t] = sq / t
    return at, worst, rv


def pinball(q_values, actual):
    """Average quantile (pinball) loss of the forecast quantiles against what happened."""
    loss = 0.0
    for level, qv in zip(QUANTILES, q_values):
        u = level / 100.0
        d = actual - qv
        loss += u * d if d >= 0 else (u - 1) * d
    return loss / len(QUANTILES)


def main():
    import warnings
    warnings.filterwarnings("ignore", category=RuntimeWarning)
    t0 = time.time()
    dates, r = load_market()
    print(f"market history: {len(r)} days, {dates[0]} to {dates[-1]}; mean {r.mean() * 252 * 100:.1f}% a year, "
          f"volatility {r.std() * np.sqrt(252) * 100:.1f}%", flush=True)
    year = dates // 10000
    month_end = np.where(np.diff(dates // 100, append=0) != 0)[0]
    prior = PRIOR_ANNUAL["us"] / 252
    rows = []
    params = {}
    for y in range(FIRST_YEAR, int(year[-1]) + 1):
        past = r[year < y]                                         # everything before this year: the estimation sample
        g = fit_garch(past)
        pg = {"alpha": g["alpha"], "gamma": g["gamma"], "beta": g["beta"], "omega": g["omega"], "var_lr": g["var_lr"], "mean": float(past.mean())}
        pc = fit_component(past, seed=y)
        pr = fit_robust(past)
        params[y] = {"garch": pg, "component": pc, "robust": pr}
        upto = r[year <= y]
        hg, zg = filter_garch(upto, pg)
        hc, qc, zc = filter_component(upto, pc)
        hr, zr = filter_robust(upto, pr)
        for i in month_end[(year[month_end] == y)]:
            if i + 252 >= len(r) or dates[i] // 100 % 100 == 0:
                continue
            real = np.cumsum(r[i + 1: i + 253])
            real_dd = float(np.min(np.expm1(real - np.maximum.accumulate(np.concatenate([[0.0], real]))[1:])))
            row = {"date": int(dates[i])}
            for kind, p, z, h0, q0 in (("garch", pg, zg[: i + 1], hg[i + 1], None), ("component", pc, zc[: i + 1], hc[i + 1], qc[i + 1]),
                                       ("robust", pr, zr[: i + 1], hr[i + 1], None)):
                mu = prior - p["var_lr"] / 2
                rng = np.random.default_rng(int(dates[i]))
                at, worst, rv = simulate(kind, p, z, h0, q0 if q0 is not None else h0, mu, rng)
                out = {"h": {}}
                for hz in HORIZONS:
                    qs = np.percentile(at[hz], QUANTILES)
                    x = float(real[hz - 1])
                    out["h"][hz] = {"pit": float(np.mean(at[hz] < x)), "pinball": pinball(qs, x),
                                    "in50": qs[2] <= x <= qs[4], "in80": qs[1] <= x <= qs[5], "in90": qs[0] <= x <= qs[6],
                                    "below5": x < qs[0], "above95": x > qs[6], "below_median": x < qs[3]}
                out["rv"] = {}                                 # was the year's (and quarter's) realised volatility inside the simulated range?
                for hz in (63, 252):
                    lo5, lo25, hi75, hi95 = np.percentile(rv[hz], (5, 25, 75, 95))
                    x = float(np.mean(r[i + 1: i + 1 + hz] ** 2))
                    out["rv"][hz] = {"in50": lo25 <= x <= hi75, "in90": lo5 <= x <= hi95, "below5": x < lo5, "above95": x > hi95}
                d5, d25, d50 = np.percentile(worst, (5, 25, 50))
                out["dd"] = {"worse_than_p5": real_dd < d5, "worse_than_p25": real_dd < d25, "worse_than_median": real_dd < d50}
                row[kind] = out
            rows.append(row)
        if y % 10 == 0:
            print(f"  {y}: {len(rows)} start dates; component rho {pc['rho']:.4f} phi {pc['phi']:.3f} alpha {pc['alpha']:.3f} gamma {pc['gamma']:.3f} "
                  f"beta {pc['beta']:.3f} | garch a {pg['alpha']:.2f} g {pg['gamma']:.2f} b {pg['beta']:.2f} | robust a {pr['alpha']:.2f} g {pr['gamma']:.2f} "
                  f"b {pr['beta']:.2f} nu {pr['nu']:.0f}  ({time.time() - t0:.0f}s)", flush=True)

    def block(sel, kind):
        def share(key, hz):
            return round(100 * float(np.mean([x[kind]["h"][hz][key] for x in sel])), 1)
        out = {"starts": len(sel), "h": {}}
        for hz in HORIZONS:
            out["h"][str(hz)] = {k: share(k, hz) for k in ("in50", "in80", "in90", "below5", "above95", "below_median")}
            out["h"][str(hz)]["pinball"] = round(1e4 * float(np.mean([x[kind]["h"][hz]["pinball"] for x in sel])), 2)
        out["pinball"] = round(float(np.mean([out["h"][str(hz)]["pinball"] for hz in HORIZONS])), 2)
        out["drawdown"] = {k: round(100 * float(np.mean([x[kind]["dd"][k] for x in sel])), 1) for k in ("worse_than_p5", "worse_than_p25", "worse_than_median")}
        out["realised_vol"] = {str(hz): {k: round(100 * float(np.mean([x[kind]["rv"][hz][k] for x in sel])), 1) for k in ("in50", "in90", "below5", "above95")} for hz in (63, 252)}
        return out

    groups = {"1936-1989 (development)": [x for x in rows if x["date"] < SPLIT], "1990-2025 (check)": [x for x in rows if x["date"] >= SPLIT], "all": rows}
    report = {"history": [int(dates[0]), int(dates[-1])], "paths": PATHS, "groups": {name: {k: block(sel, k) for k in KINDS} for name, sel in groups.items()},
              "latest_parameters": params[max(params)]}
    for name, both in report["groups"].items():
        print(f"\n{name}: {both['garch']['starts']} start dates   (ideal: 50 / 80 / 90 inside, 5 below, 5 above; drop beyond bad case 5, P25 25, median 50)")
        for kind in KINDS:
            b = both[kind]
            print(f"  {kind:<10} pinball {b['pinball']:.2f}")
            for hz, s in b["h"].items():
                print(f"      {hz:>3}d in50 {s['in50']:5.1f} in80 {s['in80']:5.1f} in90 {s['in90']:5.1f} below5 {s['below5']:4.1f} above95 {s['above95']:4.1f} "
                      f"below median {s['below_median']:5.1f}  pinball {s['pinball']:.2f}")
            d = b["drawdown"]
            print(f"      deepest drop: beyond bad case {d['worse_than_p5']}, beyond P25 {d['worse_than_p25']}, beyond median {d['worse_than_median']}")
            v = b["realised_vol"]
            print("      realised volatility inside its simulated range: " + "; ".join(
                f"{hz}d in50 {v[hz]['in50']} in90 {v[hz]['in90']} below5 {v[hz]['below5']} above95 {v[hz]['above95']}" for hz in ("63", "252")))
    out = os.path.join(os.path.dirname(__file__), "..", "data", "sharadar", "reports", "market_vol_study.json")
    with open(out, "w") as fh:
        json.dump(report, fh, indent=1)
    print(f"\n{out}  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    sys.exit(main())
