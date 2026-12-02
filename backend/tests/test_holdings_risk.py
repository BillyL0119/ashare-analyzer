"""Risk of real holdings (services/holdings_risk.py) and the Monte Carlo / timing notes of the pre-trade check."""
from datetime import date, timedelta

import numpy as np
import pytest

from services import holdings_risk as HR


def make_history(seed=3, years=8):
    """Fake daily closes for SPY and a few stocks: CALM follows the market gently, WILD three times as hard, NEW listed
    two months ago. The 2020 crash is put into the market by hand so the replay has something to find."""
    rng = np.random.default_rng(seed)
    days, d = [], date(2026, 11, 27)
    while len(days) < years * 252:
        if d.weekday() < 5:
            days.append(d.isoformat())
        d -= timedelta(days=1)
    days.reverse()
    T = len(days)
    m = rng.standard_normal(T) * 0.008 + 0.0003
    crash = [k for k, x in enumerate(days) if "2020-02-20" <= x <= "2020-03-23"]
    m[crash] = -0.02
    own = {s: rng.standard_normal(T) * v for s, v in (("CALM", 0.006), ("WILD", 0.02), ("MID", 0.012), ("NEW", 0.015))}
    beta = {"CALM": 0.5, "WILD": 2.0, "MID": 1.0, "NEW": 1.2}
    rows = {"SPY": [{"date": x, "close": float(c)} for x, c in zip(days, 400 * np.exp(np.cumsum(m)))]}
    for s in own:
        closes = 50 * np.exp(np.cumsum(beta[s] * m + own[s]))
        keep = range(T - 45, T) if s == "NEW" else range(T)
        rows[s] = [{"date": days[k], "close": float(closes[k])} for k in keep]
    return lambda sym: rows.get(sym, [])


def test_analyse_holdings():
    hist = make_history()
    out = HR.analyse({"CALM": 5000, "WILD": 5000}, 0.0, hist, n=2000)
    assert out["as_of"] == "2026-11-27" and out["window_days"] == 756
    by = {h["ticker"]: h for h in out["holdings"]}
    assert by["WILD"]["beta"] > 1.5 > 0.8 > by["CALM"]["beta"]
    assert by["WILD"]["tail_share"] > 75 and abs(by["WILD"]["tail_share"] + by["CALM"]["tail_share"] - 100) < 0.5
    assert out["risk"]["horizons"]["252"]["p5"] < out["index"]["horizons"]["252"]["p5"]       # riskier than SPY alone
    # half in cash: about half the risk, and the cash share is reported
    half = HR.analyse({"CALM": 5000, "WILD": 5000}, 10000.0, hist, n=2000)
    assert half["risk"]["cash_pct"] == 50
    assert half["risk"]["worst_drop"]["bad"] > out["risk"]["worst_drop"]["bad"] * 0.65
    # the 2020 replay: the market fell about a third, the high-beta mix more
    covid = next(s for s in out["stress"] if s["name"] == "covid_2020")
    assert covid["stocks"] == 2 and -45 < covid["index"] < -25 and covid["portfolio"] < covid["index"]
    assert out["calibration"]["starts"] == 263
    gfc = out["stress"][0]                                                           # older than the prices: estimated from beta
    assert gfc["name"] == "gfc_2008" and gfc["estimate"] and gfc["index"] == -55.0
    assert 1.0 < gfc["beta"] < 1.5 and -75 < gfc["portfolio"] < -55                      # beta above 1: worse than the index
    assert gfc["effective_holdings"] == 2.0 and (gfc["error"], gfc["deeper"]) == (12, 21)   # two equal holdings: a wide margin
    calm = HR.analyse({"CALM": 5000}, 0.0, hist, n=1000)["stress"][0]
    assert calm["beta"] < 0.7 and -45 < calm["portfolio"] < -20
    assert out["market_history_from"] < "2020-01-01"
    with pytest.raises(HR.RiskError):
        HR.analyse({}, 100.0, hist)
    with pytest.raises(HR.RiskError):
        HR.analyse({"CALM": 100.0}, 0.0, lambda s: [])


def test_a_stock_that_only_follows_the_market_down_is_not_called_safe():
    from services import portfolio_mc as pmc
    rng = np.random.default_rng(8)
    T = 2400
    m = rng.standard_normal(T) * 0.01
    crash = m <= np.quantile(m, 0.10)
    sleepy = rng.standard_normal(T) * 0.006
    sleepy[crash] += m[crash]                                  # ignores the market on ordinary days, falls with it on its worst
    steady = 0.8 * m + rng.standard_normal(T) * 0.006
    R = np.column_stack([sleepy, steady])
    mm = m - m.mean()
    ordinary = np.array([mm @ (R[:, j] - R[:, j].mean()) / (mm @ mm) for j in range(2)])
    crisis = pmc.crisis_betas(R, m, ordinary)
    assert ordinary[0] < 0.6 and 0.9 < crisis[0] < 1.1                                  # the everyday beta misses the crash
    assert 0 <= crisis[1] - ordinary[1] < 0.1                                           # a steady follower: nothing changes
    assert list(pmc.crisis_betas(R[:200], m[:200], ordinary)) == list(ordinary)         # too few bad days to measure: unchanged
    one = HR.gfc_estimate([1000.0, 1.0], crisis)
    assert -58 < one["portfolio"] < -50 and one["beta"] == round(float(crisis[0] * 1000 / 1001 + crisis[1] / 1001), 2)
    assert one["effective_holdings"] == 1.0 and (one["error"], one["deeper"]) == (16, 30)   # one stock: a rough guess
    many = HR.gfc_estimate([1.0] * 20, [0.8] * 20)
    assert many["effective_holdings"] == 20.0 and (many["error"], many["deeper"]) == (6, 3) and -48 < many["portfolio"] < -46


def test_three_calm_years_do_not_make_a_holding_crash_proof():
    """A stock that fell with the market on its worst days until three years ago and has ignored it since: its
    three-year beta is about zero, and the simulation must not believe it."""
    from services import portfolio_mc as pmc
    rng = np.random.default_rng(12)
    days, d = [], date(2026, 11, 27)
    while len(days) < 2016:
        if d.weekday() < 5:
            days.append(d.isoformat())
        d -= timedelta(days=1)
    days.reverse()
    T = len(days)
    m = rng.standard_normal(T) * 0.009 + 0.0003
    r = rng.standard_normal(T) * 0.007
    before = (np.arange(T) < T - 800) & (m <= np.quantile(m, 0.10))
    r[before] += 1.2 * m[before]
    rows = {"SPY": [{"date": x, "close": float(c)} for x, c in zip(days, 400 * np.exp(np.cumsum(m)))],
            "SLEEPY": [{"date": x, "close": float(c)} for x, c in zip(days, 60 * np.exp(np.cumsum(r)))]}
    hist = lambda sym: rows.get(sym, [])                                                 # noqa: E731
    _, _, _, R, Rm, seed, fits = HR._fit(["SLEEPY"], hist)
    plain = pmc.fit(R, "us", None, seed, market_long=Rm)
    assert abs(plain["beta"][0]) < 0.15 and fits["beta"][0] > 0.5                       # the floor is what the ten years say
    assert plain["beta"][0] != fits["beta"][0] and "var_own" in plain                    # a copy: the plain fit is untouched
    trusting = pmc.simulate(R, [1.0], n=2000, seed=seed, fits=plain)
    careful = pmc.simulate(R, [1.0], n=2000, seed=seed, fits=fits)
    assert careful["drawdown"]["5"] < trusting["drawdown"]["5"] - 0.02                   # a deeper bad case
    assert careful["horizons"]["252"]["pct"]["5"] < trusting["horizons"]["252"]["pct"]["5"]
    assert abs(careful["horizons"]["252"]["pct"]["50"] - trusting["horizons"]["252"]["pct"]["50"]) < 0.03   # same expected return
    out = HR.analyse({"SLEEPY": 5000.0}, 0.0, hist, n=1500)
    assert out["holdings"][0]["beta"] == round(float(fits["beta"][0]), 2) == out["stress"][0]["beta"]   # one beta everywhere
    assert out["calibration"]["small"]["portfolios"] == 1044


def test_the_market_part_remembers_the_years_before_the_price_history(monkeypatch):
    """SPY's prices start a few years back; the market's years before them come from the stored century."""
    from services import market_history
    hist = make_history(years=5)
    short = HR.analyse({"MID": 5000.0}, 0.0, hist, n=1500)
    assert short["market_history_from"] > "2020-01-01"                      # no stored file: the prices' own first day
    rng = np.random.default_rng(21)
    wild = rng.standard_normal(2500) * 0.022                                # older years that were far stormier
    seen = {}

    def before(first_day, since=None):
        seen.update(first_day=first_day, since=since)
        return wild
    monkeypatch.setattr(market_history, "before", before)
    long = HR.analyse({"MID": 5000.0}, 0.0, hist, n=1500)
    assert seen["since"] == HR.MEMORY_FROM == long["market_history_from"] and seen["first_day"] > "2021-01-01"
    assert long["risk"]["worst_drop"]["bad"] < short["risk"]["worst_drop"]["bad"] - 3      # a market that remembers storms
    assert long["index"]["horizons"]["252"]["p5"] < short["index"]["horizons"]["252"]["p5"] - 3
    assert long["holdings"][0]["beta"] == short["holdings"][0]["beta"]                      # the stock's own figures do not move
    _, _, _, R, market, _, fits = HR._fit(["MID"], hist)
    assert len(market) == 2500 + len(R) + (5 * 252 - 1 - len(R)) and fits["Tm"] == len(market)   # the holdings' days stay last


def test_a_new_listing_is_counted_as_risky_and_left_out_of_old_crashes():
    out = HR.analyse({"CALM": 6000, "NEW": 4000}, 0.0, make_history(), n=1500)
    new = next(h for h in out["holdings"] if h["ticker"] == "NEW")
    assert new["short_history"] and new["beta"] == 1.3
    covid = next(s for s in out["stress"] if s["name"] == "covid_2020")
    assert covid["stocks"] == 1 and covid["of"] == 2 and "portfolio" in covid               # 60% of the money existed then
    only_new = HR.analyse({"MID": 1000, "NEW": 9000}, 0.0, make_history(), n=1500)
    assert "portfolio" not in next(s for s in only_new["stress"] if s["name"] == "covid_2020")


def test_compare_a_buy_before_and_after():
    hist = make_history()
    wild = HR.compare({"CALM": 8000}, 4000.0, "WILD", 4000.0, hist)
    calm = HR.compare({"CALM": 8000}, 4000.0, "MID", 4000.0, hist)
    assert wild["after"]["p5"] < calm["after"]["p5"] < wild["before"]["p5"] == calm["before"]["p5"]
    assert wild["after"]["drop"] < wild["before"]["drop"]
    assert wild["weight"] == pytest.approx(33.3, abs=0.1) and wild["tail_share"] > 55
    first = HR.compare({}, 5000.0, "MID", 2500.0, hist)                                       # the account's first buy
    assert first["before"]["p5"] == 0 and first["after"]["p5"] < 0 and first["tail_share"] == 100
    for bad in (dict(symbol="WILD", cost=9000.0), dict(symbol="NEW", cost=1000.0), dict(symbol="NOPE", cost=1000.0)):
        with pytest.raises(HR.RiskError):
            HR.compare({"CALM": 8000}, 4000.0, bad["symbol"], bad["cost"], hist)


def test_timing_notes_are_information_only():
    pytest.importorskip("fastapi.testclient")
    from routers.journal import trade_notes
    ranking = [{"ticker": "AAA", "rank": 1, "top": True, "keep": True, "metrics": {},
                "timing": {"ma_gap": -4.2, "pair": {"ticker": "BBB", "corr": 0.81, "z": 2.4}}},
               {"ticker": "BBB", "rank": 2, "top": True, "keep": True, "metrics": {},
                "timing": {"ma_gap": 6.0, "pair": {"ticker": "AAA", "corr": 0.81, "z": -2.4}}}]
    entries = [{"id": "1", "type": "deposit", "date": "2026-11-02", "amount": 10000.0}]
    notes = trade_notes(entries, {"type": "buy", "ticker": "AAA", "shares": 10, "price": 50.0}, ranking, {}, {}, None, "2026-12-01")
    codes = {n["code"]: n for n in notes}
    assert codes["level"]["grade"] == "A"                                                   # the grade is unchanged
    assert codes["ma_below"] == {"code": "ma_below", "level": "info", "pct": -4.2}
    assert codes["pair_rich"]["with"] == "BBB" and codes["pair_rich"]["level"] == "info"
    other = {n["code"] for n in trade_notes(entries, {"type": "buy", "ticker": "BBB", "shares": 10, "price": 50.0},
                                            ranking, {}, {}, None, "2026-12-01")}
    assert "ma_below" not in other and "pair_rich" not in other
