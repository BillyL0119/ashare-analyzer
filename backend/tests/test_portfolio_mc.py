"""Portfolio Monte Carlo (services/portfolio_mc.py): shapes, diversification, tail shares, short histories, cash."""
import numpy as np
import pytest

from services import portfolio_mc as pmc


def fake_returns(T=600, N=6, common=0.6, seed=1):
    """Daily log returns with one shared market shock and a stock-specific part."""
    rng = np.random.default_rng(seed)
    mkt = rng.standard_t(5, T) * 0.008
    own = rng.standard_t(5, (T, N)) * 0.012
    return common * mkt[:, None] + own + 0.0003


def test_ranges_are_ordered_and_reproducible():
    R = fake_returns()
    w = np.full(6, 1 / 6)
    a = pmc.simulate(R, w, n=1500, seed=7)
    b = pmc.simulate(R, w, n=1500, seed=7)
    assert a["horizons"] == b["horizons"]                                   # same seed, same answer
    for h in ("21", "63", "126", "252"):
        q = a["horizons"][h]["pct"]
        assert q["5"] < q["25"] < q["50"] < q["75"] < q["95"]
        assert a["horizons"][h]["cvar95"] <= a["horizons"][h]["var95"] == q["5"]
    assert a["horizons"]["252"]["pct"]["5"] < a["horizons"]["21"]["pct"]["5"]   # a year is riskier than a month
    d = a["drawdown"]
    assert d["5"] < d["25"] < d["50"] < 0
    assert a["path"][-1][0] == 252 and len(a["path"][0]) == 6
    assert abs(sum(h["weight"] for h in a["holdings"]) - 1) < 1e-9
    assert abs(sum(h["tail_share"] for h in a["holdings"]) - 1) < 1e-9      # the parts add up to the whole tail loss


def test_holding_stocks_together_cuts_risk_but_shared_shocks_remain():
    R = fake_returns(common=0.0)                                            # independent stocks
    one = pmc.simulate(R[:, :1], [1.0], n=2000, seed=3)
    six = pmc.simulate(R, np.full(6, 1 / 6), n=2000, seed=3)
    assert six["horizons"]["252"]["pct"]["5"] > one["horizons"]["252"]["pct"]["5"] + 0.05
    assert six["portfolio_vol"] < 0.6 * six["weighted_vol"]
    tied = pmc.simulate(fake_returns(common=2.0), np.full(6, 1 / 6), n=2000, seed=3)   # they move together
    assert tied["avg_correlation"] > 0.4 > abs(six["avg_correlation"])
    assert tied["portfolio_vol"] > 0.75 * tied["weighted_vol"]


def test_the_volatile_holding_carries_more_of_the_bad_cases():
    R = fake_returns(common=0.3)
    R[:, 0] *= 3.0
    s = pmc.simulate(R, np.full(6, 1 / 6), n=3000, seed=5)
    shares = [h["tail_share"] for h in s["holdings"]]
    assert shares[0] == max(shares) and shares[0] > 1 / 6 + 0.1


def test_cash_and_short_histories():
    R = fake_returns()
    full = pmc.simulate(R, np.full(6, 1 / 6), n=2000, seed=2)
    half = pmc.simulate(R, np.full(6, 1 / 6), cash=1.0, cash_rate=0.04, n=2000, seed=2)   # half in cash at 4%
    assert half["cash"] == pytest.approx(0.5)
    assert half["horizons"]["252"]["pct"]["5"] > full["horizons"]["252"]["pct"]["5"] / 2
    assert half["drawdown"]["5"] > full["drawdown"]["5"] * 0.6
    young = R.copy()
    young[:-40, 5] = np.nan                                                 # listed 40 days ago
    y = pmc.simulate(young, np.full(6, 1 / 6), n=1500, seed=2)
    assert y["holdings"][5]["proxy"] and not y["holdings"][0]["proxy"]
    assert y["holdings"][5]["vol"] > np.median([h["vol"] for h in y["holdings"][:5]])     # counted as risky, not dropped
    gaps = R.copy()
    gaps[::7, 2] = np.nan                                                   # a stock with missing days still fits
    assert not pmc.simulate(gaps, np.full(6, 1 / 6), n=500)["holdings"][2]["proxy"]
    with pytest.raises(ValueError):
        pmc.simulate(R, np.full(5, 0.2))
    with pytest.raises(ValueError):
        pmc.simulate(R, [-0.5, 0.5, 0.25, 0.25, 0.25, 0.25])


def test_market_part_spreads_a_scare_to_every_holding():
    rng = np.random.default_rng(4)
    T, N = 700, 8
    mkt = rng.standard_normal(T) * 0.006
    mkt[-60:] *= 3.0                                                        # the market has just turned stormy
    R = mkt[:, None] * np.linspace(0.6, 1.6, N) + rng.standard_normal((T, N)) * 0.012
    w = np.full(N, 1 / N)
    alone = pmc.simulate(R, w, n=3000, seed=9)
    tied = pmc.simulate(R, w, market_returns=mkt, n=3000, seed=9)
    betas = [h["beta"] for h in tied["holdings"]]
    assert betas == sorted(betas) and 0.4 < betas[0] < 0.8 and 1.4 < betas[-1] < 1.8
    assert alone["holdings"][0]["beta"] is None
    assert tied["horizons"]["21"]["pct"]["5"] < alone["horizons"]["21"]["pct"]["5"]      # the storm reaches the portfolio
    assert tied["holdings"][-1]["tail_share"] > tied["holdings"][0]["tail_share"]         # high beta carries more of it
    # the same seed and fit: only the weights differ, so a calmer mix must look calmer
    f = pmc.fit(R, "us", mkt, 9)
    low = pmc.simulate(R, [1, 1, 1, 1, 0, 0, 0, 0], n=3000, seed=9, fits=f)
    high = pmc.simulate(R, [0, 0, 0, 0, 1, 1, 1, 1], n=3000, seed=9, fits=f)
    assert low["horizons"]["252"]["pct"]["5"] > high["horizons"]["252"]["pct"]["5"]
    with pytest.raises(ValueError):
        pmc.simulate(R, w, market_returns=mkt[:-5])


def test_the_market_remembers_crashes_older_than_the_stocks_window():
    rng = np.random.default_rng(8)
    T, N, older = 756, 6, 1500
    calm = rng.standard_normal(T) * 0.006                                   # three quiet years
    R = calm[:, None] * np.linspace(0.8, 1.2, N) + rng.standard_normal((T, N)) * 0.01
    past = rng.standard_normal(older) * 0.006
    past[300:360] = rng.standard_normal(60) * 0.04 - 0.01                   # a crash long before the window
    long = np.concatenate([past, calm])
    w = np.full(N, 1 / N)
    short_memory = pmc.simulate(R, w, market_returns=calm, n=4000, seed=4)
    long_memory = pmc.simulate(R, w, market_long=long, n=4000, seed=4)
    assert long_memory["window"] == T                                       # betas and own shocks still come from the window
    assert long_memory["drawdown"]["5"] < short_memory["drawdown"]["5"] - 0.02
    assert long_memory["horizons"]["252"]["cvar95"] < short_memory["horizons"]["252"]["cvar95"]
    same = pmc.simulate(R, w, market_long=calm, n=2000, seed=4)             # no extra past: the same answer as before
    again = pmc.simulate(R, w, market_returns=calm, n=2000, seed=4)
    assert same["horizons"] == again["horizons"]
    index_alone = pmc.simulate(long[:, None], [1.0], n=2000, seed=4, window=len(long))
    assert index_alone["window"] == len(long)
    with pytest.raises(ValueError):
        pmc.simulate(R, w, market_long=calm[:100])


def test_the_beta_floor_changes_the_market_part_only():
    R = fake_returns(common=0.3)
    rng = np.random.default_rng(4)
    m = rng.standard_t(5, len(R)) * 0.008
    R = R + 0.2 * m[:, None]
    fits = pmc.fit(R, "us", m, 5)
    floor = np.array([1.5, np.nan, 0.0, fits["beta"][3], 0.9, -2.0])
    up = pmc.with_beta_floor(fits, floor)
    assert up is not fits and up["Z"] is fits["Z"] and up["par"] is fits["par"]          # the stocks' own parts are shared
    assert up["beta"][0] == 1.5 and up["beta"][4] == 0.9 and list(up["beta"][[1, 2, 3, 5]]) == list(fits["beta"][[1, 2, 3, 5]])
    assert up["var_total"][0] > fits["var_total"][0] and up["var_total"][1] == fits["var_total"][1]
    assert np.allclose(up["mu"] + up["var_total"] / 2, fits["mu"] + fits["var_total"] / 2)   # every holding keeps the same expected return
    assert fits["beta"][0] < 1.0                                                          # the original was not changed
    plain = pmc.fit(R, "us", None, 5)
    assert pmc.with_beta_floor(plain, floor) is plain                                     # no market part: nothing to floor
    again = pmc.crisis_fit(fits, R, m)
    assert np.all(again["beta"] >= fits["beta"] - 1e-12)


def test_a_past_winner_gets_no_credit_for_having_risen():
    R = fake_returns(common=0.3)
    R[:, 0] += 0.004                                                        # about +170% a year in the past
    s = pmc.simulate(R, np.full(6, 1 / 6), n=3000, seed=5)
    shares = [h["tail_share"] for h in s["holdings"]]
    assert min(shares) > 0.05 and abs(shares[0] - np.mean(shares[1:])) < 0.08


def test_log_return_matrix_drops_bad_ticks():
    p = np.array([[10.0, 5.0], [10.1, 5.05], [20.2, 5.1], [20.3, np.nan], [20.4, 5.2], [20.5, 0.0]])
    r = pmc.log_return_matrix(p)
    assert r.shape == (5, 2)
    assert np.isnan(r[1, 0]) and np.isfinite(r[0, 0])                       # the 2-for-1 "jump" is not a return
    assert np.isnan(r[2, 1]) and np.isnan(r[3, 1]) and np.isnan(r[4, 1])
