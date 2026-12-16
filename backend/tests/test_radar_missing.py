"""Radar comparison (/api/radar): an axis with no data behind it is listed in "missing" instead of being drawn as a
made-up 50, and unknown symbols answer 404 (the 404 used to be swallowed into a 500). No network."""
import importlib
import sys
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
