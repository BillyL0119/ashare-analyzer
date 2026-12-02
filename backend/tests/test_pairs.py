"""Pairs trading lab (services/pairs.py): cointegration test, frozen z-score, next-day trades on the second half."""
import numpy as np
import pytest

from services import pairs


def make(n=1000, kind="tied", seed=5):
    """Two price series: 'tied' share one random walk plus a mean-reverting gap; 'apart' are unrelated walks;
    'breaks' is tied in the first half and drifts apart in the second."""
    rng = np.random.default_rng(seed)
    common = np.cumsum(rng.standard_normal(n) * 0.012)
    gap = np.zeros(n)
    for t in range(1, n):
        gap[t] = 0.94 * gap[t - 1] + rng.standard_normal() * 0.012
    if kind == "apart":
        a, b = np.cumsum(rng.standard_normal(n) * 0.015), np.cumsum(rng.standard_normal(n) * 0.015)
    else:
        a, b = common + gap, 0.8 * common
        if kind == "breaks":
            a = a + np.concatenate([np.zeros(n // 2), np.linspace(0, 1.2, n - n // 2)])
    dates = [f"{2021 + i // 250}-{1 + (i % 250) // 21:02d}-{1 + (i % 21):02d}" for i in range(n)]
    return dates, 100 * np.exp(a), 60 * np.exp(b)


def test_statistics_helpers():
    rng = np.random.default_rng(1)
    walk = np.cumsum(rng.standard_normal(800))
    e = np.zeros(800)
    for t in range(1, 800):
        e[t] = 0.9 * e[t - 1] + rng.standard_normal()
    assert pairs.adf_t(e) < pairs.EG_CRIT["1"] < -3 < -2.6 < pairs.adf_t(walk)     # the reverting one is far more negative
    assert 4 < pairs.half_life(e) < 11                                               # ln2 / -ln(0.9) = 6.6 days
    alpha, beta = pairs.ols(np.arange(50.0), 3 + 2 * np.arange(50.0))
    assert abs(alpha - 3) < 1e-9 and abs(beta - 2) < 1e-9
    days, pa, pb = pairs.align([{"date": "d1", "close": 1}, {"date": "d2", "close": 2}, {"date": "d3", "close": 0}],
                               [{"date": "d2", "close": 5}, {"date": "d3", "close": 6}, {"date": "d4", "close": 7}])
    assert days == ["d2"] and list(pa) == [2.0] and list(pb) == [5.0]


def test_a_tied_pair_is_found_and_traded_out_of_sample():
    dates, pa, pb = make()
    r = pairs.analyse(dates, pa, pb)
    assert r["learn"]["verdict"] in ("yes", "strong") and r["test"]["verdict"] in ("yes", "strong")
    assert 1.0 < r["beta"] < 1.5 and r["split"] == dates[500] and 5 < r["learn"]["half_life"] < 25
    b = r["backtest"]
    assert b["tradable"] and b["from"] == dates[500] and b["trades"] >= 3 and b["total_return"] > 0
    assert b["wins"] >= b["closed"] * 0.6 and b["time_in_market"] < 80
    s = r["series"]
    assert s["equity"][:500] == [None] * 500 and s["equity"][500] == 100.0            # nothing is traded in the first half
    assert len(s["z"]) == len(s["dates"]) == 1000
    for t in b["list"]:                                                              # every trade opened beyond 2 sd, a day later
        assert abs(t["entry_z"]) >= 2 and t["entry"] > dates[500]
        assert (t["side"] == "long_a") == (t["entry_z"] < 0)
    costly = pairs.analyse(dates, pa, pb, cost=0.01)["backtest"]
    assert costly["total_return"] < b["total_return"]


def test_unrelated_and_broken_pairs_are_called_out():
    r = pairs.analyse(*make(kind="apart"))
    assert r["learn"]["verdict"] in ("no", "weak")
    broke = pairs.analyse(*make(kind="breaks"))
    assert broke["learn"]["verdict"] in ("yes", "strong") and broke["test"]["verdict"] == "no"   # held, then stopped holding
    assert broke["backtest"]["stopped"] >= 1 and broke["backtest"]["total_return"] < 0
    with pytest.raises(pairs.PairError):
        pairs.analyse(*[x[:200] for x in make()])
    dates, pa, pb = make()
    opposite = pairs.analyse(dates, pa, 6000 / pb)                                    # moves against A: no long/short pair
    assert not opposite["backtest"]["tradable"] and opposite["backtest"]["trades"] == 0


def test_the_borrowed_leg_costs_money_while_a_position_is_open():
    dates, pa, pb = make()
    free = pairs.analyse(dates, pa, pb, borrow=0.0)["backtest"]
    paid = pairs.analyse(dates, pa, pb)["backtest"]
    dear = pairs.analyse(dates, pa, pb, borrow=0.20)["backtest"]
    assert free["total_return"] > paid["total_return"] > dear["total_return"]
    assert free["trades"] == paid["trades"] == dear["trades"]                         # the fee changes the money, not the signals
    years_open = paid["time_in_market"] / 100 * paid["years"]
    assert 0 < free["total_return"] - paid["total_return"] < years_open * 1.0 + 0.2   # at most 1% a year on the short leg
    assert pairs.analyse(dates, pa, pb)["rule"]["borrow_pct"] == 1.0
    assert "series" not in pairs.analyse(dates, pa, pb, series=False)
