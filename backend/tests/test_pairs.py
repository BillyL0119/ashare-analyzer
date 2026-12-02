"""Pairs trading lab (services/pairs.py): a year of learning, half a year of trading, then learning again."""
import numpy as np
import pytest

from services import pairs


def make(n=2000, kind="tied", seed=5):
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
    dates, d = [], np.datetime64("2018-01-01")
    while len(dates) < n:
        if np.is_busday(d):
            dates.append(str(d))
        d += 1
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
    assert pairs.passes("yes") and pairs.passes("strong") and not pairs.passes("weak") and not pairs.passes("no")


def test_each_half_year_learns_on_the_year_before_it_and_on_nothing_later():
    dates, pa, pb = make()
    r = pairs.analyse(dates, pa, pb)
    ps = r["periods"]
    jan, jul = dates.index("2019-01-01"), dates.index("2019-07-01")            # the made-up calendar has no holidays
    assert r["trade_index"] == jan and r["trade_from"] == "2019-01-01" and r["periods_total"] == len(ps) == 14
    assert (ps[0]["learn_from"], ps[0]["from"], ps[0]["to"]) == (dates[jan - 252], "2019-01-01", "2019-06-28")
    assert (ps[1]["learn_from"], ps[1]["from"]) == (dates[jul - 252], "2019-07-01") and ps[-1]["to"] == dates[-1]
    assert [p["from"][5:7] for p in ps] == ["01", "07"] * 7                    # every January and every July
    assert r["rule"]["learn_days"] == 252 and r["rule"]["trade_days"] == 126
    assert pairs.half_year_starts(["2024-12-30", "2024-12-31", "2025-01-02", "2025-06-30", "2025-07-01"], 0) == [2, 4]
    # one more day of prices moves nothing that is already past
    longer = pairs.analyse(dates[1:], pa[1:], pb[1:])
    assert [(p["from"], p["adf_t"], p["passed"], p["trades"], p["return_every"]) for p in longer["periods"]] == \
           [(p["from"], p["adf_t"], p["passed"], p["trades"], p["return_every"]) for p in ps]
    # prices changed after day 900: every half-year that started by then keeps its parameters, and the account's
    # value up to that day is the same to the cent
    later = pa.copy()
    later[900:] *= np.linspace(1, 3, len(pa) - 900)
    q = pairs.analyse(dates, later, pb)
    started = [k for k, p in enumerate(ps) if p["from"] <= dates[900]]
    assert len(started) == 5
    for k in started:
        assert all(ps[k][f] == q["periods"][k][f] for f in ("beta", "adf_t", "verdict", "half_life", "passed"))
    assert ps[-1]["beta"] != q["periods"][-1]["beta"]
    assert r["series"]["every"][:900] == q["series"]["every"][:900] and r["series"]["z"][:900] == q["series"]["z"][:900]
    # the many-pair study starts trading later: the first half-year at or after `start`
    late = pairs.analyse(dates, pa, pb, start=1000, series=False)
    first = dates.index("2022-01-03")
    assert dates[1000] < "2022-01-03" and late["trade_index"] == first and late["periods"][0]["learn_from"] == dates[first - 252]
    assert late["periods_total"] == 8
    with pytest.raises(pairs.PairError):                                       # a learning year fits, but nothing is left to trade
        pairs.analyse(dates[:270], pa[:270], pb[:270])


def test_a_tied_pair_pays_and_the_disciplined_way_trades_less():
    dates, pa, pb = make()
    r = pairs.analyse(dates, pa, pb)
    every, strict = r["backtest"]["every"], r["backtest"]["strict"]
    assert 2 <= r["periods_passed"] < r["periods_total"]           # a year is short: even a truly tied pair fails some tests
    assert every["trades"] > strict["trades"] >= 3 and every["total_return"] > 0 and strict["total_return"] > 0
    assert every["wins"] >= every["closed"] * 0.7 and every["time_in_market"] > strict["time_in_market"]
    assert sum(p["trades"] for p in r["periods"]) == every["trades"]
    for p in r["periods"]:                                          # inside a half-year that passed the two ways are one
        assert p["return_strict"] == (p["return_every"] if p["passed"] else 0)
    whole = np.prod([1 + p["return_every"] / 100 for p in r["periods"]]) - 1
    assert abs(whole * 100 - every["total_return"]) < 0.3           # the half-years add up to the whole
    s = r["series"]
    first = r["trade_index"]
    assert s["strict"][:first] == [None] * first and s["strict"][first] == 100.0 and s["hold"][first] == 100.0
    assert s["z"][first - 1] is None and s["z"][first] is not None and len(s["z"]) == len(s["dates"]) == 2000
    assert s["period_starts"] == [p["from"] for p in r["periods"]]
    starts = sorted(dates.index(p["from"]) for p in r["periods"])
    for t in every["list"]:
        assert abs(t["entry_z"]) >= 2 and (t["side"] == "long_a") == (t["entry_z"] < 0)
        assert t["reason"] in ("converged", "stopped", "period_end")
        nxt = [x for x in starts if x > t["entry_i"] - 1]           # closed by the first close of the next half-year
        assert not nxt or t["exit_i"] <= nxt[0]
        assert t["days"] >= 2                                       # nothing is opened the day before a close-out
    costly = pairs.analyse(dates, pa, pb, cost=0.01)["backtest"]["every"]
    assert costly["total_return"] < every["total_return"]


def test_unrelated_and_broken_pairs_are_called_out():
    apart = pairs.analyse(*make(kind="apart"))
    assert apart["periods_passed"] <= 2 and apart["now"]["verdict"] in ("no", "weak")   # luck lets about one test in twenty pass
    tied = pairs.analyse(*make())["backtest"]["every"]
    broke = pairs.analyse(*make(kind="breaks"))
    b = broke["backtest"]["every"]
    assert b["stopped"] >= 2 and b["total_return"] < tied["total_return"] - 30 and b["max_drawdown"] < tied["max_drawdown"]
    assert broke["now"]["verdict"] == "no"
    assert max(abs(z) for z in broke["series"]["z"] if z is not None) > 4              # far outside what its learning years saw
    assert broke["z_now"] == broke["series"]["z"][-1] or abs(broke["z_now"] - broke["series"]["z"][-1]) < 0.006
    with pytest.raises(pairs.PairError):
        pairs.analyse(*[x[:250] for x in make()])                                     # not even one learning year
    dates, pa, pb = make()
    opposite = pairs.analyse(dates, pa, 6000 / pb)                                    # moves against A: no long/short pair
    assert not any(p["tradable"] for p in opposite["periods"]) and opposite["backtest"]["every"]["trades"] == 0
    assert not opposite["now"]["tradable"]


def test_the_borrowed_leg_costs_money_and_cash_earns_interest():
    dates, pa, pb = make()
    r = pairs.analyse(dates, pa, pb)
    free = pairs.analyse(dates, pa, pb, borrow=0.0)["backtest"]["every"]
    paid = r["backtest"]["every"]
    dear = pairs.analyse(dates, pa, pb, borrow=0.20)["backtest"]["every"]
    assert free["total_return"] > paid["total_return"] > dear["total_return"]
    assert free["trades"] == paid["trades"] == dear["trades"]                         # the fee changes the money, not the signals
    years_open = paid["time_in_market"] / 100 * r["years"]
    assert 0 < free["total_return"] - paid["total_return"] < years_open * 1.0 + 0.3   # at most 1% a year on the short leg
    assert r["rule"]["borrow_pct"] == 1.0 and "series" not in pairs.analyse(dates, pa, pb, series=False)
    # a half-year without a trade earns exactly what cash earns; with trades the interest comes on top
    d, a, b = make(kind="apart")
    idle = pairs.analyse(d, a, b, cash_daily=[0.0001] * len(d))
    quiet = [p for p in idle["periods"] if p["trades"] == 0]
    assert len(quiet) >= 8 and all(abs(p["return_every"] - p["cash"]) < 0.011 and 1.25 < p["cash"] < 1.35 for p in quiet[:-1])
    with_cash = pairs.analyse(dates, pa, pb, cash_daily=[0.0001] * len(dates))["backtest"]
    rich = with_cash["every"]
    assert rich["total_return"] > paid["total_return"] + 15 and rich["trades"] == paid["trades"]
    days_traded = len(dates) - 1 - r["trade_index"]
    assert with_cash["cash_return"] == pytest.approx((1.0001 ** days_traded - 1) * 100, abs=0.01) and r["backtest"]["cash_return"] is None
    assert idle["backtest"]["strict"]["total_return"] <= idle["backtest"]["cash_return"] + 0.01    # nothing traded: cash and no more
