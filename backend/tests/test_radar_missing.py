"""Radar comparison (/api/radar): an axis with no data behind it is listed in "missing" instead of being drawn as a
made-up 50, and unknown symbols answer 404 (the 404 used to be swallowed into a 500). No network."""
import importlib
import sys
import time
import types

import pytest

import stubs
stubs.stub()

try:
    importlib.import_module("services.stock_service")      # the real one where its dependencies are installed
except ImportError:                  # CI installs only pytest and numpy (the stand-in of test_etf_routes)
    fake = types.ModuleType("services.stock_service")
    fake.sina_a_daily = fake.sina_index_daily = fake.get_stock_history = lambda *a, **kw: None
    fake._is_fund = lambda code: code.lstrip("shszbj").startswith(("5", "1"))
    fake._get_sina_symbol = lambda code: code
    sys.modules["services.stock_service"] = fake

from routers import radar  # noqa: E402

YEAR = [100 * 1.001 ** i + (i % 3) for i in range(252)]
VOLS = [1e6 + (i % 7) * 1e4 for i in range(252)]
MKT = [3000 * 1.0005 ** i + (i % 5) for i in range(252)]


def test_a_year_of_data_has_nothing_missing():
    scores, missing = radar.score_axes(20.0, 2.0, YEAR, VOLS, MKT, us=False)
    assert missing == []
    assert list(scores) == list(radar.AXES)
    assert scores["valuation"] == 80 and scores["pb"] == 90           # the formulas did not change
    assert all(isinstance(v, int) and 0 <= v <= 100 for v in scores.values())


def test_a_new_listing_without_figures_has_every_axis_missing():
    closes = [129.0 - i for i in range(18)]
    scores, missing = radar.score_axes(None, None, closes, [1e6] * 18, MKT, us=True)
    assert missing == list(radar.AXES)
    assert scores == dict.fromkeys(radar.AXES, 50)           # the stand-in numbers the field has always held


def test_loss_maker_short_volume_and_no_market_series():
    closes = YEAR[:25]
    scores, missing = radar.score_axes(-12.0, 3.0, closes, VOLS[:25], [], us=True)
    assert missing == ["valuation", "volume", "similarity"]
    assert "_corr" not in scores and len(scores) == 6


def test_the_answer_lists_the_missing_axes(monkeypatch):
    monkeypatch.setattr(radar, "_cache", {})
    monkeypatch.setattr(radar, "_compute_us", lambda s: (dict.fromkeys(radar.AXES, 50), list(radar.AXES), "Anthropic"))
    out = radar.get_radar("ANT")
    assert out == {"symbol": "ANT", "name": "Anthropic", "scores": dict.fromkeys(radar.AXES, 50),
                   "missing": list(radar.AXES)}


def test_unknown_symbols_answer_404(monkeypatch):
    def unknown(symbol):
        raise radar.UnknownSymbol(symbol)
    monkeypatch.setattr(radar, "_cache", {})
    monkeypatch.setattr(radar, "_compute_us", unknown)
    monkeypatch.setattr(radar, "_compute", unknown)
    for sym in ("ZZZZQ", "999999", "1234", "12345A", "TOOLONGTICKER"):
        with pytest.raises(Exception) as e:
            radar.get_radar(sym)
        assert getattr(e.value, "status_code", None) == 404, sym


def test_an_a_share_fund_has_its_price_axes(monkeypatch):
    """510300: Sina's stock feed has no funds, so the radar had no prices and answered 404. Its prices now come from
    the K-line's loader (routers/score.cn_prices); a fund has no P/E or P/B (Tencent: none, 0.00)."""
    score = importlib.import_module("routers.score")
    monkeypatch.setattr(score, "cn_prices", lambda code: (YEAR, VOLS) if code == "510300" else ([], []))
    monkeypatch.setattr(radar, "_pe_pb", lambda code: (None, 0.0))
    monkeypatch.setattr(radar, "_csi300_closes", lambda: MKT)
    scores, missing = radar._compute("510300")
    assert missing == ["valuation", "pb"]
    assert all(0 <= scores[a] <= 100 for a in ("momentum", "stability", "volume", "similarity"))


def test_no_data_is_unknown_only_when_no_source_knows_the_symbol(monkeypatch):
    score = importlib.import_module("routers.score")
    monkeypatch.setattr(score, "cn_prices", lambda code: ([], []))
    monkeypatch.setattr(radar, "_pe_pb", lambda code: (None, None))
    monkeypatch.setattr(radar, "_csi300_closes", lambda: MKT)
    monkeypatch.setattr(score, "cn_known", lambda code: False)
    with pytest.raises(radar.UnknownSymbol):
        radar._compute("999999")
    monkeypatch.setattr(score, "cn_known", lambda code: None)               # no source could be asked: 503
    monkeypatch.setattr(radar, "_cache", {})
    with pytest.raises(Exception) as e:
        radar.get_radar("510300")
    assert getattr(e.value, "status_code", None) == 503 and "510300" not in radar._cache
    monkeypatch.setattr(score, "cn_known", lambda code: True)               # Tencent quotes it: all six missing
    monkeypatch.setattr(radar, "_get_name", lambda code: "沪深300")
    out = radar.get_radar("000300")
    assert out["missing"] == list(radar.AXES)
    ts, cached = radar._cache["000300"]
    assert cached is out and time.time() - ts == pytest.approx(radar._CACHE_TTL - radar._NO_DATA_TTL, abs=5)

    us_stocks = types.ModuleType("routers.us_stocks")
    us_stocks._fetch_history_candles = lambda s, days: []
    monkeypatch.setitem(sys.modules, "routers.us_stocks", us_stocks)
    us_market = types.ModuleType("routers.us_market")
    us_market.us_quotes = lambda symbols: {}
    monkeypatch.setitem(sys.modules, "routers.us_market", us_market)
    monkeypatch.setattr(score, "_nasdaq_fundamentals_us", lambda s: {})
    monkeypatch.setattr(score, "us_known", lambda s: {"ZZZZQ": False, "TCEHY": True}.get(s))
    with pytest.raises(radar.UnknownSymbol):
        radar._compute_us("ZZZZQ")
    with pytest.raises(radar.DataUnavailable):
        radar._compute_us("SPY")
    assert radar._compute_us("TCEHY")[1] == list(radar.AXES)
