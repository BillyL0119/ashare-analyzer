"""When Nasdaq cannot be reached (2026-12-17/18: api.nasdaq.com reset or left hanging every request for hours and
every US quote page stayed blank): the breaker in services/nasdaq.py, and the quote pages' Tencent-only answers."""

import json
import pathlib
import time
from datetime import datetime

import pytest

import stubs

stubs.stub()                                     # CI installs only pytest and numpy: requests and fastapi are stand-ins

import requests  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from routers import quote_summary as qs  # noqa: E402
from services import nasdaq as nq  # noqa: E402

FIX = pathlib.Path(__file__).parent / "fixtures"

# Tencent's quote of TSLA after the close of 2026-12-17 (us_market.parse_quote's fields)
TQ = {"symbol": "TSLA", "name": "Tesla, Inc.", "name_zh": "特斯拉", "price": 376.03, "prev_close": 363.56,
      "open": 373.05, "high": 381.13, "low": 371.08, "change": 12.47, "pct": 3.43, "volume": 81234567.0,
      "market_cap": 1.21e12, "high52": 488.54, "low52": 214.25, "time": "2026-12-17 16:00:01"}


class _Answer:
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


def test_breaker_holds_requests_back_after_three_failures_and_a_probe_finds_nasdaq_back(monkeypatch):
    timeouts = []

    def reset(url, params=None, headers=None, timeout=None):
        timeouts.append(timeout)
        raise requests.ConnectionError("stream reset")
    monkeypatch.setattr(nq.requests, "get", reset)
    for _ in range(nq.DOWN_AFTER):
        assert nq.get_answer("quote/AAPL/info") is None
    assert timeouts == [8] * nq.DOWN_AFTER and not nq.reachable()
    assert nq.get_answer("quote/NVDA/info") is None and len(timeouts) == nq.DOWN_AFTER    # held back: no request

    nq._breaker["until"] = time.time() - 1          # DOWN_FOR has passed: one probe, with a short timeout
    assert nq.reachable()
    assert nq.get_answer("quote/AAPL/historical", timeout=20) is None
    assert timeouts[-1] == nq.PROBE_TIMEOUT and not nq.reachable()                        # still out: held back again

    nq._breaker["until"] = time.time() - 1
    monkeypatch.setattr(nq.requests, "get", lambda url, params=None, headers=None, timeout=None:
                        timeouts.append(timeout) or _Answer({"data": {"ok": 1}}))
    assert nq.get_answer("quote/AAPL/info") == {"data": {"ok": 1}} and nq.reachable()
    assert nq.get("quote/AAPL/info") == {"ok": 1} and timeouts[-1] == 8                    # back to normal


def test_an_answer_that_says_no_such_symbol_is_not_a_failure(monkeypatch):
    no_such = {"data": None, "status": {"bCodeMessage": [{"code": 1001, "errorMessage": "Symbol not exists"}]}}
    monkeypatch.setattr(nq.requests, "get", lambda *a, **kw: _Answer(no_such))
    for _ in range(nq.DOWN_AFTER + 2):
        assert nq.says_no_such_symbol(nq.get_answer("quote/ZZZZQ/info"))
    assert nq.reachable()


def at(y, mo, d, h, mi):
    return datetime(y, mo, d, h, mi, tzinfo=nq.ET)


def test_tencent_shown_quote_reads_the_stamp_and_the_clock():
    q = qs.tencent_shown_quote(TQ, at(2026, 12, 18, 2, 39))                  # overnight: the close of 12-17
    assert q == {"price": 376.03, "change": 12.47, "change_pct": 3.43, "status": "closed", "day": "2026-12-17",
                 "tm": "4:00 PM ET", "as_of_text": "Dec 17, 2026 4:00 PM ET", "ext": None}
    running = {**TQ, "time": "2026-12-17 11:52:03"}
    assert qs.tencent_shown_quote(running, at(2026, 12, 17, 11, 55))["status"] == "open"
    assert qs.tencent_shown_quote(running, at(2026, 12, 17, 11, 55))["tm"] == "11:52 AM ET"
    # the clock says open but the quote is of an earlier day (a holiday): closed
    assert qs.tencent_shown_quote(TQ, at(2026, 12, 25, 11, 0))["status"] == "closed"
    # no change figures: worked out from the previous close
    bare = {k: v for k, v in TQ.items() if k not in ("change", "pct")}
    q = qs.tencent_shown_quote(bare, at(2026, 12, 18, 2, 39))
    assert q["change"] == round(376.03 - 363.56, 4) and q["change_pct"] == round((376.03 / 363.56 - 1) * 100, 2)
    assert qs.tencent_shown_quote({**TQ, "price": 0}) is None and qs.tencent_shown_quote(None) is None


def _offline_slow_helpers(monkeypatch):
    monkeypatch.setattr(nq, "summary", lambda s: None)
    monkeypatch.setattr(nq, "eps_ttm", lambda s: None)
    monkeypatch.setattr(nq, "beta_5y_monthly", lambda s: 1.07)
    monkeypatch.setattr(nq, "avg_volume", lambda s, n=63: 42_000_000)
    monkeypatch.setattr(nq, "dividends", lambda s: [])
    monkeypatch.setattr(qs, "_next_earnings", lambda s: None)


def test_live_answers_from_tencent_with_every_field_when_nasdaq_cannot_be_reached(monkeypatch):
    _offline_slow_helpers(monkeypatch)
    monkeypatch.setattr(nq, "info", lambda s: None)
    monkeypatch.setattr(nq, "known_asset_class", lambda s: None)
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: TQ)
    monkeypatch.setattr(qs, "_now_et", lambda: at(2026, 12, 18, 2, 39))
    d = qs.build_live("TSLA")
    assert d["source"] == "Tencent" and d["partial"] is False and d["name"] == "Tesla, Inc."
    assert d["price"] == 376.03 and d["change"] == 12.47 and d["change_pct"] == 3.43 and d["prev_close"] == 363.56
    assert d["market_status"] == "closed" and d["trade_date"] == "2026-12-17" and d["trade_time"] == "4:00 PM ET"
    assert d["as_of_text"] == "Dec 17, 2026 4:00 PM ET" and d["extended"] is None
    assert (d["open"], d["day_low"], d["day_high"], d["volume"]) == (373.05, 371.08, 381.13, 81234567)
    assert (d["week52_low"], d["week52_high"], d["market_cap"]) == (214.25, 488.54, 1.21e12)
    assert d["session_bar"] == {"date": "2026-12-17", "open": 373.05, "high": 381.13, "low": 371.08, "volume": 81234567}
    assert d["bid"] is None and d["ask_size"] is None and d["exchange"] is None and d["target_1y"] is None
    assert d["beta_5y_monthly"] == 1.07 and d["avg_volume_3m"] == 42_000_000 and d["asset_class"] == "stocks"

    # the same fields as Nasdaq's answer: the iOS app decodes it strictly
    info = json.loads((FIX / "nasdaq" / "info.json").read_text())["data"]
    summ = json.loads((FIX / "nasdaq" / "summary.json").read_text())["data"]["summaryData"]
    monkeypatch.setattr(nq, "info", lambda s: info)
    monkeypatch.setattr(nq, "summary", lambda s: summ)
    assert set(qs.build_live("AAPL")) == set(d)

    monkeypatch.setattr(nq, "info", lambda s: None)
    quick = qs.build_live("TSLA", fast=True)
    assert quick["partial"] is True and quick["price"] == 376.03 and quick["avg_volume_3m"] is None
    monkeypatch.setattr(nq, "known_asset_class", lambda s: "etf")
    assert qs.build_live("TSLA")["asset_class"] == "etf"


def test_live_is_a_502_when_tencent_has_no_price_either(monkeypatch):
    _offline_slow_helpers(monkeypatch)
    monkeypatch.setattr(nq, "info", lambda s: None)
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: None)
    with pytest.raises(HTTPException) as e:
        qs.build_live("TSLA")
    assert e.value.status_code == 502


def test_symbol_check_takes_tencents_word_while_nasdaq_cannot_be_reached(monkeypatch):
    monkeypatch.setattr(nq, "asset_class", lambda s: None)
    monkeypatch.setattr(nq, "no_such_symbol", lambda s: False)
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: TQ if s == "TSLA" else None)
    assert qs._symbol("tsla") == "TSLA"
    with pytest.raises(HTTPException) as e:
        qs._symbol("ZZZZQ")
    assert e.value.status_code == 502                        # neither source knows it: not called a missing stock
    monkeypatch.setattr(nq, "no_such_symbol", lambda s: True)
    with pytest.raises(HTTPException) as e:
        qs._symbol("ZZZZQ")
    assert e.value.status_code == 404


def test_the_line_chart_measures_from_tencents_close_while_nasdaq_is_out(monkeypatch):
    monkeypatch.setattr(nq, "info", lambda s: None)
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: TQ)
    monkeypatch.setattr(qs, "_now_et", lambda: at(2026, 12, 18, 2, 39))
    assert qs._live_price("TSLA") == (376.03, 3.43, "2026-12-17", {})


def test_page_history_has_tencent_stand_in_only_while_the_breaker_is_open(monkeypatch, tmp_path):
    monkeypatch.setattr(nq, "_mem", {})
    monkeypatch.setattr(nq, "_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(nq, "daily_history", lambda s: [])
    bars = [{"date": "2026-12-16", "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "volume": 5, "source": "Tencent"}]
    calls = []
    monkeypatch.setattr(nq, "tencent_daily", lambda s: calls.append(s) or bars)
    assert nq.page_history("TSLA") == [] and not calls          # a failed request while Nasdaq answers: retried later
    nq._breaker.update(fails=nq.DOWN_AFTER, until=time.time() + 60)
    assert nq.page_history("TSLA") == bars and nq.history_source(nq.page_history("TSLA")) == "Tencent"
    assert calls == ["TSLA"]                                     # an hour in memory
    assert "hist_TSLA" not in nq._mem and not list(tmp_path.iterdir())   # never under daily_history's key, never on disk
    monkeypatch.setattr(nq, "daily_history", lambda s: [{"date": "2026-12-17", "close": 2.0}])
    assert nq.page_history("TSLA") == [{"date": "2026-12-17", "close": 2.0}]    # Nasdaq's table whenever it has one


def test_known_asset_class_reads_memory_then_disk_of_any_age(monkeypatch, tmp_path):
    monkeypatch.setattr(nq, "_mem", {"ac_SPY": (0, "etf")})
    monkeypatch.setattr(nq, "_CACHE_DIR", str(tmp_path))
    (tmp_path / "nq_ac_AAPL.json").write_text('"stocks"')
    assert nq.known_asset_class("SPY") == "etf" and nq.known_asset_class("AAPL") == "stocks"
    assert nq.known_asset_class("TSLA") is None


def test_fundamentals_say_503_while_nasdaq_is_out_and_404_when_it_has_nothing(monkeypatch):
    fu = pytest.importorskip("routers.fundamentals")
    monkeypatch.setattr(fu, "read_cache", lambda key, max_age_hours=6: None)
    monkeypatch.setattr(fu, "write_cache", lambda key, value: pytest.fail("an empty answer was cached"))
    asked = []

    def reset(*a, **kw):
        asked.append(1)
        raise requests.ConnectionError("stream reset")
    monkeypatch.setattr(nq.requests, "get", reset)
    with pytest.raises(HTTPException) as e:
        fu.get_fundamentals("NVDA")
    assert e.value.status_code == 503 and not nq.reachable()
    before = len(asked)
    with pytest.raises(HTTPException) as e:
        fu.get_fundamentals("AAPL")
    assert e.value.status_code == 503 and len(asked) == before          # held back: answered at once
    nq.reset_breaker()
    monkeypatch.setattr(nq.requests, "get", lambda *a, **kw: _Answer({"data": None}))
    with pytest.raises(HTTPException) as e:
        fu.get_fundamentals("ZZZZQ")
    assert e.value.status_code == 404
