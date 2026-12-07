"""The admin desk's indicator library (services/indicator_lib.py)."""
import math

import numpy as np
import pytest

from services import indicator_lib as L
from services import rules


def bars(n=700, seed=3, volume=True):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0003, 0.015, n)))
    o = c * np.exp(rng.normal(0, 0.004, n))
    h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 0.006, n)))
    l = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 0.006, n)))
    v = rng.integers(100_000, 10_000_000, n).astype(float) if volume else None
    return L.Bars(o, h, l, c, v)


def line(id, b, params=None, key=None):
    res = L.compute(id, b, params)["lines"]
    vals = res[key] if key else next(iter(res.values()))
    return np.array([np.nan if v is None else v for v in vals])


def flat(values, volume=None):
    x = np.asarray(values, dtype=float)
    return L.Bars(x, x, x, x, volume)


B = bars()


def test_there_are_a_hundred_indicators_and_each_is_described():
    assert len(L.REG) == 100
    cats = {c for c, _, _ in L.CATEGORIES}
    for id, r in L.REG.items():
        assert r["cat"] in cats, id
        assert r["pane"] == ("price" if r["cat"] in ("ma", "band") else "sub"), id
        assert r["zh"] and r["en"] and r["zh_d"].endswith("。") and r["en_d"].endswith("."), id
        assert "!" not in r["en_d"] and "！" not in r["zh_d"], id
        assert r["lines"] and all(x["style"] in ("line", "bars", "dots") for x in r["lines"]), id
        assert len({x["key"] for x in r["lines"]}) == len(r["lines"]), id
        if len(r["lines"]) > 1:
            assert all(x["zh"] and x["en"] for x in r["lines"]), id
        for p in r["params"]:
            assert p["min"] <= p["default"] <= p["max"], (id, p)
        assert r["money"] <= r["volume"], id
        assert 0 < len(r["short_zh"]) <= 10 and 0 < len(r["short_en"]) <= 13, id
    assert set(L.SHORT) <= set(L.REG) and L.REG["sma"]["short_zh"] == "SMA" and L.REG["drawdown"]["short_zh"] == "回撤"
    assert "fn" not in L.catalogue()[0] and len(L.catalogue()) == 100


def test_every_indicator_runs_and_fills_its_lines():
    for id, r in L.REG.items():
        res = L.compute(id, B)
        assert list(res["lines"]) == [x["key"] for x in r["lines"]], id
        for key, vals in res["lines"].items():
            assert len(vals) == len(B), (id, key)
            known = [v for v in vals if v is not None]
            assert len(known) > len(B) - 420 and all(math.isfinite(v) for v in known), (id, key)


def test_nothing_looks_ahead():
    """The values on the first m bars are the same whether or not later bars exist."""
    m = 520
    head = L.Bars(B.o[:m], B.h[:m], B.l[:m], B.c[:m], B.v[:m])
    for id in L.REG:
        whole, part = L.compute(id, B)["lines"], L.compute(id, head)["lines"]
        for key in whole:
            if (id, key) == ("ichimoku", "chikou"):          # by definition the close drawn 26 bars back
                continue
            a = np.array([np.nan if v is None else v for v in whole[key][:m]])
            b = np.array([np.nan if v is None else v for v in part[key]])
            assert np.array_equal(np.isnan(a), np.isnan(b)), (id, key)
            assert np.allclose(a[~np.isnan(a)], b[~np.isnan(b)], rtol=1e-9, atol=1e-12), (id, key)


def test_the_lines_the_site_already_draws_agree_with_it():
    P = B.c[:, None]
    assert np.allclose(line("sma", B, [50]), rules.sma(P, 50)[:, 0], equal_nan=True, rtol=1e-5)
    assert np.allclose(line("rsi", B, [14]), rules.rsi(P)[:, 0], equal_nan=True, rtol=1e-5)
    dif, dea = rules.macd(P)
    got_dif, got_dea = line("macd", B, key="dif"), line("macd", B, key="dea")
    assert np.isnan(got_dif[:25]).all() and np.isnan(got_dea[:33]).all()
    assert np.allclose(got_dif[25:], dif[25:, 0], rtol=1e-5, atol=1e-6) and np.allclose(got_dea[33:], dea[33:, 0], rtol=1e-5, atol=1e-6)
    assert np.allclose(line("macd", B, key="hist")[33:], (dif - dea)[33:, 0], rtol=1e-4, atol=1e-5)
    lower, upper = rules.bands(P)
    assert np.allclose(line("boll", B, key="lo"), lower[:, 0], equal_nan=True, rtol=1e-5)
    assert np.allclose(line("boll", B, key="up"), upper[:, 0], equal_nan=True, rtol=1e-5)


def test_small_cases_worked_by_hand():
    x = flat([1, 2, 3, 4, 5])
    assert line("sma", x, [3]).tolist()[2:] == [2, 3, 4] and np.isnan(line("sma", x, [3])[:2]).all()
    assert line("wma", x, [3])[2] == pytest.approx((1 + 4 + 9) / 6, rel=1e-5)
    assert line("roc", x, [2]).tolist()[2:] == [200, 100, pytest.approx(66.6667, rel=1e-5)]
    assert line("mom", x, [2]).tolist()[2:] == [2, 2, 2]
    assert line("streak", x).tolist()[1:] == [1, 2, 3, 4]
    assert line("psy", x, [4, 1], "psy")[4] == 100
    # true range counts the gap from the close before; Wilder's average starts on the plain mean of its first n
    b = L.Bars([10, 12, 11, 15], [11, 13, 12, 16], [9, 11, 10, 14], [10, 12, 11, 15])
    assert np.isnan(L.true_range(b)[0]) and L.true_range(b)[1:].tolist() == [3, 2, 5]
    assert line("atr", b, [2]).tolist()[2:] == [2.5, 3.75]
    assert line("donchian", b, [2], "up").tolist()[1:] == [13, 13, 16] and line("donchian", b, [2], "lo").tolist()[1:] == [9, 10, 10]
    assert line("willr", b, [2])[3] == pytest.approx(-100 * (16 - 15) / (16 - 10), rel=1e-5)
    # volume: added on an up day, taken off on a down day, nothing on an unchanged close
    v = L.Bars([10, 11, 10, 10, 12], [10, 11, 10, 10, 12], [10, 11, 10, 10, 12], [10, 11, 10, 10, 12], [1, 2, 3, 4, 5])
    assert line("obv", v).tolist() == [0, 2, -1, -1, 4]
    assert line("vr", v, [4])[4] == pytest.approx(100 * (2 + 5 + 4 / 2) / (3 + 4 / 2), rel=1e-5)
    assert line("rvol", v, [2]).tolist()[1:] == [pytest.approx(2 / 1.5, rel=1e-5), 1.2, pytest.approx(4 / 3.5, rel=1e-5), pytest.approx(5 / 4.5, rel=1e-5)]


def test_bounded_indicators_stay_inside_their_range():
    for id, r in L.REG.items():
        if not r["range"]:
            continue
        lo, hi = r["range"]
        for key, vals in L.compute(id, B)["lines"].items():
            known = [v for v in vals if v is not None]
            assert min(known) >= lo - 1e-6 and max(known) <= hi + 1e-6, (id, key, min(known), max(known))


def test_a_straight_rise_reads_as_one():
    n = 400
    c = np.linspace(100, 300, n)
    b = L.Bars(c - 0.2, c + 0.5, c - 0.5, c, np.full(n, 1000.0))
    last = lambda id, params=None, key=None: line(id, b, params, key)[-1]  # noqa: E731
    assert last("rsi") == 100 and last("cmo") == 100 and last("psy", key="psy") == 100
    assert last("r2") == pytest.approx(1, abs=1e-6) and last("er") == pytest.approx(1, abs=1e-6)
    assert last("lsma") == pytest.approx(300, rel=1e-5) and last("drawdown") == 0 and last("ulcer") == 0
    assert last("slope") == pytest.approx(100 * (200 / (n - 1)) / 300, rel=1e-4)
    assert last("aroon", key="up") == 100 and last("prank") == 100 and last("streak") == n - 1
    assert last("psar") < c[-1] and last("supertrend") < c[-1] and last("chandelier", key="long") < c[-1]
    assert last("adx", key="pdi") > last("adx", key="mdi") and last("adx", key="adx") > 90
    assert last("vortex", key="plus") > 1 > last("vortex", key="minus")
    assert last("macd", key="dif") > 0 and last("roc") > 0 and last("obv") > 0 and last("mfi") == 100


def test_a_dead_flat_price_gives_no_invented_numbers():
    b = flat(np.full(120, 50.0), np.full(120, 10.0))
    assert line("rsi", b)[-1] == 50 and line("stdev", b)[-1] == 0 and line("atr", b)[-1] == 0
    assert line("boll", b, key="up")[-1] == line("boll", b, key="lo")[-1] == 50
    for id in ("stoch", "willr", "cci", "zscore", "pctb", "chop"):          # nothing to divide by
        assert np.isnan(line(id, b)[-1]), id
    assert line("imi", b)[-1] == 50 and line("mfi", b)[-1] == 50 and line("kdj", b, key="k")[-1] == 50


def test_percentage_readings_do_not_depend_on_the_price_level():
    big = L.Bars(B.o * 37, B.h * 37, B.l * 37, B.c * 37, B.v)
    for id in ("rsi", "stoch", "roc", "adx", "natr", "hv", "bbw", "cci", "ppo", "willr", "mfi", "aroon", "chop", "bias", "kdj", "tsi"):
        for key in L.compute(id, B)["lines"]:
            assert np.allclose(line(id, B, key=key), line(id, big, key=key), equal_nan=True, rtol=1e-4, atol=1e-4), (id, key)


def test_parameters_outside_their_bounds_fall_back_to_the_default():
    spec = L.REG["boll"]
    assert L.clean_params(spec, None) == [20, 2.0]
    assert L.clean_params(spec, ["30", "2.5"]) == [30, 2.5]
    assert L.clean_params(spec, [10_000, -3]) == [20, 2.0]
    assert L.clean_params(spec, ["x", float("nan")]) == [20, 2.0]
    assert L.clean_params(spec, [14.6]) == [15, 2.0]
    assert L.compute("boll", B, [9999])["params"] == [20, 2.0]
    assert L.compute("no_such_thing", B) is None


def test_volume_indicators_know_what_they_need():
    with_volume, without = bars(200), bars(200, volume=False)
    assert with_volume.has_volume and not without.has_volume
    assert L.available(L.REG["obv"], True, False) and not L.available(L.REG["obv"], False, False)
    assert L.available(L.REG["dvol"], True, True) and not L.available(L.REG["dvol"], True, False)      # futures contracts are not money
    assert L.available(L.REG["rsi"], False, False)
    assert sum(1 for r in L.REG.values() if r["volume"]) == 16 and sum(1 for r in L.REG.values() if r["money"]) == 2


def test_numbers_are_rounded_and_unknown_values_are_none():
    assert L._round(np.array([np.nan, 0.0, 123456.789, 0.000123456789, -98.76543210, np.inf])) == [None, 0.0, 123457.0, 0.000123457, -98.7654, None]


def test_a_request_is_read_by_shape_only():
    assert L.parse_request("rsi:14;macd:12,26,9; OBV ;boll:20,2.5") == [("rsi", ["14"]), ("macd", ["12", "26", "9"]), ("obv", []), ("boll", ["20", "2.5"])]
    assert L.parse_request("") == [] and L.parse_request(None) == [] and L.parse_request(";;:3;rsi:") == [("rsi", [])]
    assert L.parse_request("rsi:1,2,3,4,5,6,7,8,9,10")[0][1] == list("12345678")
    assert L.parse_request("../etc;drop table;rsi:x") == [("rsi", ["x"])]
    assert L.key_of("macd", [12, 26, 9]) == "macd:12,26,9" and L.key_of("boll", [20, 2.0]) == "boll:20,2" and L.key_of("obv", []) == "obv"
    assert L.key_of("psar", [0.02, 0.2]) == "psar:0.02,0.2"
