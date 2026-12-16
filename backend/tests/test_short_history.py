"""Too few prices for a back-test or the factor analysis (a stock listed a few weeks ago, or a short choice of dates).
The answer keeps its 400 and its old "detail" text and adds a code and the counts, so the page can say it in the
reader's language ("only 18 trading days so far; the test needs 30") instead of showing the English text.
routers/backtest.py, routers/rule_lab.py, routers/stocks.py (factor route). No network."""
import importlib
import importlib.util
import json
import sys
import types

import pytest

import stubs
stubs.stub()

import routers  # noqa: E402
from routers import backtest  # noqa: E402
from services import price_history  # noqa: E402


def answer(resp):
    """(status, body) of a JSONResponse: the real one keeps the JSON in .body, the CI stand-in in .content."""
    raw = getattr(resp, "body", None)
    return resp.status_code, (json.loads(raw) if raw is not None else resp.content)


@pytest.fixture
def new_listing(monkeypatch):
    """A stock with 18 daily closes (ANT on 2026-12-15)."""
    dates = [f"2026-11-{d:02d}" for d in range(2, 30)][:18]

    def closes(market, code, bars):
        return {"dates": dates[-bars:], "closes": [10.0 + i * 0.1 for i in range(len(dates))][-bars:], "source": "test"}
    monkeypatch.setattr(price_history, "closes", closes)
    monkeypatch.setattr(backtest, "_cache", {})


def test_backtest_of_a_new_listing_says_how_many_days_it_has(new_listing):
    status, body = answer(backtest.backtest("ANT", "ma", "1y", 5, 20, "us", 0))
    assert status == 400
    assert body == {"detail": "Insufficient price data for backtest", "code": "short_history", "days": 18, "need": 30}
    status, body = answer(backtest.backtest("ANT", "ma", "10y", 5, 20, "us", 0))      # the K-line's back-test marks
    assert status == 400 and body["code"] == "short_history" and body["days"] == 18


def test_the_grid_needs_more_days_than_the_test(new_listing):
    status, body = answer(backtest.ma_grid("ANT", "5y", "us"))
    assert status == 400 and body["code"] == "short_history" and (body["days"], body["need"]) == (18, 120)
    assert isinstance(body["detail"], str)                     # the old text stays where older pages read it


@pytest.mark.skipif(importlib.util.find_spec("pydantic") is None, reason="routers/rule_lab.py needs pydantic")
def test_a_built_rule_on_a_new_listing_gets_the_same_answer(new_listing):
    from routers import rule_lab as lab
    rule = {"buy": {"when": [{"k": "ma_cross", "fast": 5, "slow": 20, "dir": "up"}]},
            "sell": {"when": [{"k": "ma_cross", "fast": 5, "slow": 20, "dir": "down"}]}}
    status, body = answer(lab.rule_backtest("ANT", lab.RuleBody(rule=rule, period="1y", market="us")))
    assert status == 400 and body == {"detail": "Insufficient price data for backtest", "code": "short_history",
                                      "days": 18, "need": 30}


# ── Factor analysis (A-shares; the route needs pandas and scipy, which CI does not install) ──────────────────────

_STOCK_SERVICE = ("search_stocks", "get_stock_history", "get_stock_name", "get_realtime_quote")


@pytest.fixture
def factor(monkeypatch):
    pd = pytest.importorskip("pandas")
    pytest.importorskip("scipy")
    pytest.importorskip("pydantic")
    try:
        ss = importlib.import_module("services.stock_service")
    except ImportError:          # akshare is not installed here: the route's history loader is replaced below anyway
        ss = None
    if ss is None or not all(hasattr(ss, n) for n in _STOCK_SERVICE):
        fake = types.ModuleType("services.stock_service")
        for n in _STOCK_SERVICE:
            setattr(fake, n, lambda *a, **kw: None)
        monkeypatch.setitem(sys.modules, "services.stock_service", fake)
        # routers.stocks is imported against the stand-in here and forgotten again after the test
        monkeypatch.setitem(sys.modules, "routers.stocks", None)
        del sys.modules["routers.stocks"]
        monkeypatch.setattr(routers, "stocks", None, raising=False)
        delattr(routers, "stocks")
    stocks = importlib.import_module("routers.stocks")
    days = pd.bdate_range("2024-01-02", periods=500).strftime("%Y-%m-%d").tolist()
    listed = {"688845": days[-15:], "600519": days}          # a listing of three weeks ago, and an old stock

    def history(symbol, period, start, end, adjust):
        s, e = f"{start[:4]}-{start[4:6]}-{start[6:]}", f"{end[:4]}-{end[4:6]}-{end[6:]}"
        rows = [d for d in listed[symbol] if s <= d <= e]
        return pd.DataFrame({"date": rows, "close": [10.0 + i * 0.01 for i in range(len(rows))]})
    monkeypatch.setattr(stocks, "get_stock_history", history)
    return stocks, days


def test_factor_on_a_new_listing_says_that_is_all_it_has(factor):
    stocks, days = factor
    status, body = answer(stocks.stock_factor("688845", "daily", "20241216", days[-1].replace("-", ""), "qfq"))
    assert status == 400 and body["code"] == "short_history" and (body["days"], body["need"]) == (15, 30)
    assert body["period"] == "daily" and body["detail"] == "Insufficient data for factor analysis"


def test_factor_on_a_short_choice_of_dates_says_the_dates_are_too_few(factor):
    stocks, days = factor
    start, end = days[-21].replace("-", ""), days[-1].replace("-", "")
    status, body = answer(stocks.stock_factor("600519", "daily", start, end, "qfq"))
    assert status == 400 and body["code"] == "short_window" and (body["days"], body["need"]) == (21, 30)
