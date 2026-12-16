"""services/us_history.py (when a cached US history is out of date, weekly and monthly candles, the quote feed's
"no such ticker") and the /api/us/stock routes that use it: unknown tickers, Weekly / Monthly. No network."""
import json
from datetime import datetime

import pytest

import stubs
stubs.stub()

from services import us_history as uh  # noqa: E402
from routers import us_stocks as us  # noqa: E402

ET = uh.ET


def at(y, mo, d, h, mi):
    return datetime(y, mo, d, h, mi, tzinfo=ET).timestamp()


def body(r):
    """The JSON of a JSONResponse: the test stand-in keeps it as `content`, Starlette as bytes in `body`."""
    return r.content if isinstance(getattr(r, "content", None), dict) else json.loads(r.body)


def day(d, o, h, l, c, v=100):
    return {"date": d, "open": o, "high": h, "low": l, "close": c, "volume": v}


# ── when a copy is out of date ──

def test_a_bar_fetched_during_the_session_is_fetched_again_after_the_close():
    # 2026-12-15 (a Tuesday): fetched at 11:05, the first fetch after midnight in Hong Kong. It used to be kept
    # until the next day there, so the SPY candle stayed at its 11:05 figures all evening.
    fetched = at(2026, 12, 15, 11, 5)
    assert uh.history_fresh(fetched, fetched + 30)                       # a bar in progress: good for a minute
    assert not uh.history_fresh(fetched, fetched + 90)
    assert not uh.history_fresh(fetched, at(2026, 12, 15, 18, 40))       # the evening: the close is in by now
    after = at(2026, 12, 15, 16, 20)
    assert uh.history_fresh(after, at(2026, 12, 15, 23, 59))             # fetched after the close settled
    assert uh.history_fresh(after, at(2026, 12, 16, 9, 29))              # ... and good until the next open
    assert not uh.history_fresh(after, at(2026, 12, 16, 9, 31))          # the next session has started


def test_the_minutes_after_the_bell_still_count_as_the_session():
    fetched = at(2026, 12, 15, 16, 2)                                    # closing prints still arriving
    assert not uh.history_fresh(fetched, at(2026, 12, 15, 16, 5))
    assert not uh.history_fresh(fetched, at(2026, 12, 15, 16, 30))


def test_weekends_and_holidays_keep_fridays_copy():
    friday_evening = at(2026, 12, 11, 20, 0)
    assert uh.history_fresh(friday_evening, at(2026, 12, 13, 12, 0))     # Sunday
    assert not uh.history_fresh(at(2026, 12, 11, 15, 0), at(2026, 12, 13, 12, 0))   # fetched before Friday's close
    # Christmas Day 2026 (a Friday) is a holiday: Thursday's settled copy holds through it
    assert uh.history_fresh(at(2026, 12, 24, 17, 0), at(2026, 12, 25, 12, 0))
    assert not uh.history_fresh(at(2026, 12, 24, 12, 0), at(2026, 12, 25, 12, 0))


def test_before_the_open_the_last_session_counts():
    assert uh.history_fresh(at(2026, 12, 15, 20, 0), at(2026, 12, 16, 8, 0))
    assert not uh.history_fresh(at(2026, 12, 15, 10, 0), at(2026, 12, 16, 8, 0))


# ── weekly and monthly candles ──

DAILY = [day("2026-11-27", 10, 11, 9, 10.5, 50),                         # Fri after Thanksgiving, alone in its week
         day("2026-11-30", 10.5, 12, 10, 11, 100),                       # Mon: a new week and the last day of November
         day("2026-12-01", 11, 13, 10.5, 12, 200), day("2026-12-02", 12, 12.5, 8, 9, 300),
         day("2026-12-04", 9, 10, 8.5, 9.5, 400),                         # Fri
         day("2026-12-07", 9.5, 9.8, 9, 9.2, 500), day("2026-12-08", 9.2, 11, 9.1, 10.8, 600)]   # week in progress


def test_weekly_candles_are_dated_with_their_last_session():
    w = uh.resample(DAILY, "weekly")
    assert [c["date"] for c in w] == ["2026-11-27", "2026-12-04", "2026-12-08"]   # never a Friday still to come
    assert w[1] == {"date": "2026-12-04", "open": 10.5, "high": 13, "low": 8, "close": 9.5, "volume": 1000}
    assert w[2]["open"] == 9.5 and w[2]["close"] == 10.8 and w[2]["high"] == 11 and w[2]["low"] == 9


def test_monthly_candles_and_amounts():
    rows = [{**c, "amount": c["close"] * c["volume"]} for c in DAILY]
    m = uh.resample(rows, "monthly")
    assert [c["date"] for c in m] == ["2026-11-30", "2026-12-08"]
    assert m[0]["open"] == 10 and m[0]["close"] == 11 and m[0]["volume"] == 150
    assert m[0]["amount"] == pytest.approx(10.5 * 50 + 11 * 100)
    assert m[1]["open"] == 11 and m[1]["low"] == 8 and m[1]["volume"] == 2000


def test_daily_and_unknown_periods_are_left_as_they_are():
    assert uh.resample(DAILY, "daily") == DAILY and uh.resample(DAILY, "") == DAILY
    assert uh.resample([], "weekly") == []
    assert DAILY[1]["volume"] == 100                                     # the input is not changed


# ── what the quote feed says ──

def test_quote_feed_answers():
    assert uh.quote_feed_knows('v_pv_none_match="1";\n') is False
    spy = 'v_usSPY="200~SPDR S&P 500 ETF~SPY.AM~688.57~697.43~701.15~75841505~0~0";'
    assert uh.quote_feed_knows(spy) is True
    assert uh.quote_feed_knows("") is None and uh.quote_feed_knows("<html>busy</html>") is None
    # several codes at once (2026-12-16): q=sh920799,sz920799,bj920799 answers with the Beijing listing alone, and
    # q=sh999999,sz999999,bj999999 with one "none match"; a quote anywhere in the answer counts
    bj = 'v_bj920799="62~艾融软件~920799~28.76~28.58~28.75~47666~21537~26129";'
    assert uh.quote_feed_knows(bj) is True
    assert uh.quote_feed_knows('v_pv_none_match="1";\n' + bj) is True


# ── the routes ──

@pytest.fixture
def no_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(us, "CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(us, "_hist_span", {})
    return tmp_path


def test_unknown_ticker_is_404_and_a_failed_source_502(no_cache, monkeypatch):
    monkeypatch.setattr(us, "_fetch_history_candles", lambda sym, days=365, **kw: [])
    monkeypatch.setattr(us, "_tencent_knows", lambda sym: False)
    for r in (us.get_us_history("QQZZT", "1y", 250), us.get_us_stock("QQZZT", "daily")):
        assert r.status_code == 404 and body(r)["error"] == "Unknown symbol" and "QQZZT" in body(r)["detail"]
    monkeypatch.setattr(us, "_tencent_knows", lambda sym: None)          # the quote feed did not answer either
    for r in (us.get_us_history("AAPL", "1y", 250), us.get_us_stock("AAPL", "daily")):
        assert r.status_code == 502
    monkeypatch.setattr(us, "_tencent_knows", lambda sym: True)          # it exists; the history feed failed
    assert us.get_us_history("AAPL", "1y", 250).status_code == 502


def test_text_that_cannot_be_a_ticker_is_not_sent_to_the_feed(monkeypatch):
    monkeypatch.setattr(us.requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no request")))
    assert us._tencent_knows("A,B") is False and us._tencent_knows("") is False


def test_a_stale_copy_is_fetched_again_and_a_fresh_one_is_not(no_cache, monkeypatch):
    old = [day("2026-12-14", 1, 1, 1, 1), day("2026-12-15", 701.15, 701.88, 693.31, 693.97, 20274276)]
    new = [day("2026-12-14", 1, 1, 1, 1), day("2026-12-15", 701.15, 701.89, 688.45, 688.57, 75841505)]
    calls = []
    monkeypatch.setattr(us, "_tencent_history", lambda sym, days=365: calls.append(days) or [dict(c) for c in new])
    today = datetime.now().strftime("%Y-%m-%d")
    us.write_cache(f"SPY_history_{today}", old)
    us._hist_span[("SPY", today)] = 365
    monkeypatch.setattr(uh, "history_fresh", lambda fetched, now: True)
    assert us._fetch_history_candles("SPY", 365)[-1]["close"] == 693.97 and calls == []
    monkeypatch.setattr(uh, "history_fresh", lambda fetched, now: False)
    assert us._fetch_history_candles("SPY", 365)[-1]["close"] == 688.57 and len(calls) == 1
    assert us.read_cache(f"SPY_history_{today}")[-1]["volume"] == 75841505
    monkeypatch.setattr(us, "_tencent_history", lambda sym, days=365: [])          # Tencent down: keep the copy
    assert us._fetch_history_candles("SPY", 365)[-1]["close"] == 688.57


def test_weekly_and_monthly_are_no_longer_daily(no_cache, monkeypatch):
    pytest.importorskip("pandas")
    if not hasattr(__import__("pandas"), "__version__"):
        pytest.skip("pandas is a stand-in here")
    monkeypatch.setattr(us, "_fetch_history_candles", lambda sym, days=365, **kw: [dict(c) for c in DAILY])
    monkeypatch.setattr(us, "_fetch_company_info", lambda sym: {"name": "Test Co"})
    d = us.get_us_stock("TST", "daily", "20261101", "20261231")
    w = us.get_us_stock("TST", "weekly", "20261101", "20261231")
    m = us.get_us_stock("TST", "monthly", "20261101", "20261231")
    assert len(d["candles"]) == 7 and [c["date"] for c in w["candles"]] == ["2026-11-27", "2026-12-04", "2026-12-08"]
    assert [c["date"] for c in m["candles"]] == ["2026-11-30", "2026-12-08"]
    assert w["candles"][1]["volume"] == 1000 and w["candles"][1]["pct_change"] == pytest.approx((9.5 / 10.5 - 1) * 100, abs=1e-3)
    assert len(w["ma"]) == len(w["macd"]) == len(w["rsi"]) == 3 and w["ma"][2]["date"] == "2026-12-08"
    assert us.get_us_stock("TST", "weekly", "20270101", "20270131").status_code == 404     # nothing in that range
