"""K-line view of the summary chart: daily rows, weekly / monthly bars, the routes. No network."""
from datetime import date, datetime, timedelta, timezone

import pytest

pytest.importorskip("cryptography")             # the route loads the alerts (browser push); CI installs only pytest and numpy
from fastapi import HTTPException  # noqa: E402

from routers import quote_history as qh  # noqa: E402
from routers import quote_kline as qk  # noqa: E402
from services import nasdaq as nq  # noqa: E402


def bar(day, o, h, l, c, v=100):
    return {"date": day, "open": o, "high": h, "low": l, "close": c, "volume": v}


# Fri Jan 2 alone in its week, a full week Jan 5-9, Mon Jan 12, then Mon Feb 2
DAILY = [
    bar("2026-01-02", 10, 12, 9, 11, 100),
    bar("2026-01-05", 11, 13, 10, 12, 200), bar("2026-01-06", 12, 16, 11, 15, 300), bar("2026-01-07", 15, 15, 8, 9, 400),
    bar("2026-01-08", 9, 10, 6, 8, 500), bar("2026-01-09", 8, 9, 7, 7, 600),
    bar("2026-01-12", 7, 20, 7, 19, 700), bar("2026-02-02", 19, 19, 5, 6, 800),
]


# ── one day ──

def test_daily_rows_are_the_bars_in_order():
    rows = qk.bars(DAILY, "1d")
    assert len(rows) == 8 and rows[0] == ["2026-01-02", 10, 12, 9, 11, 100] and rows[-1][0] == "2026-02-02"
    assert [r[0] for r in rows] == sorted(r[0] for r in rows)


def test_missing_open_high_low_become_a_flat_tick_at_the_close():
    assert qk.clean_bar({"date": "2026-01-05", "open": None, "high": None, "low": None, "close": 42.5, "volume": None}) \
        == ("2026-01-05", 42.5, 42.5, 42.5, 42.5, None)
    # only the open is missing: the range still holds the close
    assert qk.clean_bar(bar("2026-01-05", None, 44, 41, 42.5)) == ("2026-01-05", 42.5, 44, 41, 42.5, 100)


def test_range_is_widened_to_hold_the_body():
    # a high below the close and a low above the open: a slip in the source
    assert qk.clean_bar(bar("2026-01-05", 10, 10.5, 10.2, 11))[2:4] == (11, 10)


def test_days_without_a_usable_close_are_left_out():
    rows = qk.bars([bar("2026-01-05", 1, 2, 1, None), bar("2026-01-06", 1, 2, 1, 0), bar("2026-01-07", 1, 2, 1, 1.5),
                    {"date": None, "close": 3.0}], "1d")
    assert [r[0] for r in rows] == ["2026-01-07"]


def test_prices_are_rounded_and_volume_is_whole():
    row = qk.bars([bar("2026-01-05", 10.123456, 11.000049, 9.99995, 10.5, 1234.6)], "1d")[0]
    assert row == ["2026-01-05", 10.1235, 11.0, 10.0, 10.5, 1235]


# ── weeks and months ──

def test_weekly_bars():
    rows = qk.bars(DAILY, "1wk")
    assert [r[0] for r in rows] == ["2026-01-02", "2026-01-05", "2026-01-12", "2026-02-02"]
    wk = rows[1]                                                          # Mon-Fri Jan 5-9
    assert wk == ["2026-01-05", 11, 16, 6, 7, 2000, "2026-01-09"]
    assert rows[0] == ["2026-01-02", 10, 12, 9, 11, 100, "2026-01-02"]    # a lone Friday is its own week


def test_monthly_bars():
    jan, feb = qk.bars(DAILY, "1mo")
    assert jan == ["2026-01-02", 10, 20, 6, 19, 2800, "2026-01-12"]
    assert feb == ["2026-02-02", 19, 19, 5, 6, 800, "2026-02-02"]


def test_weeks_and_months_are_those_of_the_historical_data_tab():
    for interval in ("1wk", "1mo"):
        mine = qk.bars(DAILY, interval)
        theirs = qh.aggregate([{**r, "adj_close": r["close"]} for r in DAILY], interval)
        assert [(m[0], m[1], m[2], m[3], m[4], m[5]) for m in mine] == \
               [(t["date"], t["open"], t["high"], t["low"], t["close"], t["volume"]) for t in theirs]


def test_a_week_that_spans_new_year_is_one_bar():
    rows = qk.bars([bar("2025-12-29", 1, 2, 1, 2), bar("2025-12-31", 2, 3, 2, 3), bar("2026-01-02", 3, 4, 3, 4)], "1wk")
    assert rows == [["2025-12-29", 1, 4, 1, 4, 300, "2026-01-02"]]
    assert qk.period_key("2026-01-02", "1wk") == "2025-12-29" and qk.period_key("2026-01-02", "1mo") == "2026-01-01"
    assert date.fromisoformat(qk.period_key("2026-03-18", "1wk")).weekday() == 0


def test_volume_missing_on_some_days():
    rows = qk.bars([bar("2026-01-05", 1, 2, 1, 2, None), bar("2026-01-06", 2, 3, 2, 3, 50)], "1wk")
    assert rows[0][5] == 50
    assert qk.bars([bar("2026-01-05", 1, 2, 1, 2, None), bar("2026-01-06", 2, 3, 2, 3, None)], "1wk")[0][5] is None


# ── route ──

def test_route(monkeypatch):
    monkeypatch.setattr(nq, "daily_history", lambda s: DAILY if s == "XYZ" else [])
    r = qk.kline("xyz", "1d")
    assert r["symbol"] == "XYZ" and r["interval"] == "1d" and r["adjusted"] == "splits" and r["source"] == "Nasdaq"
    assert r["columns"] == ["date", "open", "high", "low", "close", "volume"] and len(r["bars"]) == 8
    assert (r["from"], r["to"]) == ("2026-01-02", "2026-02-02")
    wk = qk.kline("XYZ", "1wk")
    assert wk["columns"][-1] == "end" and len(wk["bars"]) == 4 and all(len(b) == 7 for b in wk["bars"])
    assert (wk["from"], wk["to"]) == ("2026-01-02", "2026-02-02")
    assert len(qk.kline("XYZ", "1mo")["bars"]) == 2
    for bad in [lambda: qk.kline("!!", "1d"), lambda: qk.kline("XYZ", "1h")]:
        with pytest.raises(HTTPException) as e:
            bad()
        assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        qk.kline("NOPE", "1d")
    assert e.value.status_code == 404


# ── where the stock stands against its averages ──

def test_ma_route(monkeypatch):
    # 260 sessions: flat at 100, the last close at 110, so the close has just gone above both averages
    days, d = [], date(2025, 1, 1)
    while len(days) < 260:
        if d.weekday() < 5:
            days.append(d.isoformat())
        d += timedelta(days=1)
    rows = [bar(day, 100, 100, 100, 100) for day in days[:-2]] + [bar(days[-2], 99, 99, 99, 99), bar(days[-1], 110, 110, 110, 110)]
    calls = []
    monkeypatch.setattr(nq, "daily_history", lambda s: calls.append(s) or (rows if s == "XYZ" else rows[:30] if s == "NEW" else []))
    monkeypatch.setattr(qk, "_ma_cache", {})
    # a history that ends long ago is answered as it is: no closing quote is asked for
    monkeypatch.setattr(qk.alerts, "us_close_quotes", lambda symbols: pytest.fail("asked for a quote"))
    r = qk.ma("xyz")
    assert (r["symbol"], r["day"], r["close"], r["sessions"], r["source"]) == ("XYZ", days[-1], 110, 260, "Nasdaq")
    assert r["close_from"] == "history"
    assert r["ma50"] == round((48 * 100 + 99 + 110) / 50, 4) and r["ma200"] == round((198 * 100 + 99 + 110) / 200, 4)
    assert (r["side50"], r["side200"], r["trend"]) == (1, 1, 1)
    assert r["crossed_1y"] == {"50": 1, "200": 1}
    assert r["last"]["50"] == {"dir": "up", "day": days[-1]} and r["last"]["200"] == {"dir": "up", "day": days[-1]}
    # the dip to 99 put the 50-day average a hair under the 200-day one; the jump to 110 took it back above
    assert r["last"]["cross"] == {"dir": "golden", "day": days[-1]}
    # worked out once for the same history
    with monkeypatch.context() as m:
        m.setattr(qk.ma_signals, "summary", lambda *a: pytest.fail("worked out twice"))
        assert qk.ma("XYZ") == r
    for sym, status in (("NEW", 404), ("NOPE", 404), ("!!", 400)):
        with pytest.raises(HTTPException) as e:
            qk.ma(sym)
        assert e.value.status_code == status


def test_ma_summary_follows_a_new_session(monkeypatch):
    monkeypatch.setattr(qk, "_ma_cache", {})
    rows = [bar(f"2026-01-{i:02d}", 10, 10, 10, 10) for i in range(1, 29)] + [bar(f"2026-02-{i:02d}", 10, 10, 10, 10) for i in range(1, 28)]
    first = qk.ma_summary("ABC", rows)
    assert first["day"] == "2026-02-27" and first["ma200"] is None and first["crossed_1y"]["200"] is None
    second = qk.ma_summary("ABC", rows + [bar("2026-02-28", 12, 12, 12, 12)])
    assert second["day"] == "2026-02-28" and second["close"] == 12 and second["side50"] == 1
    assert qk.ma_summary("ABC", []) is None


# ── the session that has just closed, before the history has it ──

def _weekdays_to(last: date, n: int) -> list:
    out, d = [], last
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return out[::-1]


def _fresh(monkeypatch):
    for name in ("_ma_cache", "_session_close", "_session_tried"):
        monkeypatch.setattr(qk, name, {})


FRI_AFTER_CLOSE = datetime(2026, 12, 4, 21, 30, tzinfo=timezone.utc)        # 16:30 in New York
NO_SPLITS = lambda sym: []                                                   # noqa: E731


def test_session_close_adds_the_day_the_history_lacks(monkeypatch):
    _fresh(monkeypatch)
    days = _weekdays_to(date(2026, 12, 3), 60)                                               # ends on Thursday
    rows = [bar(d, 100, 100, 100, 100) for d in days[:-1]] + [bar(days[-1], 101, 101, 101, 101)]
    asked = []

    def quotes(symbols):
        asked.append(list(symbols))
        return {"XYZ": {"price": 90.0, "prev_close": 101.0, "day": "2026-12-04"}}
    assert qk.ma_summary("XYZ", rows)["side50"] == 1                     # Thursday: above its 50-day average
    latest = qk.session_close("XYZ", rows, FRI_AFTER_CLOSE, quotes, NO_SPLITS)
    assert latest == ("2026-12-04", 90.0)
    out = qk.ma_summary("XYZ", rows, latest)
    # Friday's close is the last day, and it fell through the average
    assert (out["day"], out["close"], out["sessions"], out["side50"]) == ("2026-12-04", 90.0, 61, -1)
    assert out["ma50"] == round((48 * 100 + 101 + 90) / 50, 4) and out["last"]["50"] == {"dir": "down", "day": "2026-12-04"}
    # found once: the close of a finished session is not asked for again
    assert qk.session_close("XYZ", rows, FRI_AFTER_CLOSE, quotes, NO_SPLITS) == latest and len(asked) == 1
    # once the history holds the session, nothing is added and nothing is asked
    full = rows + [bar("2026-12-04", 100, 100, 90, 90)]
    assert qk.session_close("XYZ", full, FRI_AFTER_CLOSE, quotes, NO_SPLITS) is None and len(asked) == 1
    assert qk.ma_summary("XYZ", full, latest) == out


def test_session_close_only_when_the_quote_fits(monkeypatch):
    rows = [bar(d, 100, 100, 100, 100) for d in _weekdays_to(date(2026, 12, 3), 60)]
    fits = {"price": 90.0, "prev_close": 100.0, "day": "2026-12-04"}
    for name, quote in (("a quote still of Thursday", {**fits, "day": "2026-12-03"}),
                        ("a previous close that is not the history's last close", {**fits, "prev_close": 50.0}),
                        ("no previous close", {**fits, "prev_close": None}),
                        ("no quote", None)):
        _fresh(monkeypatch)
        assert qk.session_close("XYZ", rows, FRI_AFTER_CLOSE, lambda s, q=quote: {"XYZ": q} if q else {}, NO_SPLITS) is None, name
    # a split that has not reached the history: Thursday to Friday the price halves, as a 2-for-1 split would do
    _fresh(monkeypatch)
    two_for_one = lambda sym: [{"date": "2026-12-03", "ratio": 2.0}]                         # noqa: E731
    old_rows = rows[:-1] + [bar("2026-12-03", 50, 50, 50, 50)]                               # history not rewritten
    assert qk.session_close("XYZ", old_rows, FRI_AFTER_CLOSE, lambda s: {"XYZ": {**fits, "price": 51.0, "prev_close": 50.0}}, two_for_one) is None
    # a feed that fails is not an error of the page
    _fresh(monkeypatch)

    def broken(symbols):
        raise OSError("feed down")
    assert qk.session_close("XYZ", rows, FRI_AFTER_CLOSE, broken, NO_SPLITS) is None


def test_session_close_asks_only_when_there_is_something_to_add(monkeypatch):
    rows = [bar(d, 100, 100, 100, 100) for d in _weekdays_to(date(2026, 12, 3), 60)]
    never = lambda symbols: pytest.fail("asked for a quote")                                 # noqa: E731
    _fresh(monkeypatch)
    # while the market is open, and in the ten minutes after the close, the last close is still Thursday's
    for hour, minute in ((15, 0), (20, 59), (21, 5)):
        assert qk.session_close("XYZ", rows, datetime(2026, 12, 4, hour, minute, tzinfo=timezone.utc), never, NO_SPLITS) is None
    # a history that stopped earlier (a delisted stock, a feed that is behind) is left alone
    assert qk.session_close("XYZ", rows[:-1], FRI_AFTER_CLOSE, never, NO_SPLITS) is None
    assert qk.session_close("XYZ", [], FRI_AFTER_CLOSE, never, NO_SPLITS) is None
    # at the weekend the session to add is still Friday's
    asked = []

    def quotes(symbols):
        asked.append(1)
        return {}
    saturday = datetime(2026, 12, 5, 15, 0, tzinfo=timezone.utc)
    assert qk.session_close("XYZ", rows, saturday, quotes, NO_SPLITS) is None and len(asked) == 1
    # a stock whose quote did not fit is not asked about again straight away
    assert qk.session_close("XYZ", rows, saturday, quotes, NO_SPLITS) is None and len(asked) == 1
    monkeypatch.setattr(qk.time, "time", lambda: 10 ** 10)
    assert qk.session_close("XYZ", rows, saturday, quotes, NO_SPLITS) is None and len(asked) == 2


def test_ma_route_counts_the_session_that_just_closed(monkeypatch):
    _fresh(monkeypatch)
    rows = [bar(d, 100, 100, 100, 100) for d in _weekdays_to(date(2026, 12, 3), 60)]
    monkeypatch.setattr(nq, "daily_history", lambda s: rows)
    monkeypatch.setattr(nq, "splits", lambda s: [])
    monkeypatch.setattr(qk.alerts, "ma_session", lambda now=None: date(2026, 12, 4))
    monkeypatch.setattr(qk.alerts, "us_close_quotes", lambda symbols: {"XYZ": {"price": 110.0, "prev_close": 100.0, "day": "2026-12-04"}})
    r = qk.ma("XYZ")
    assert (r["day"], r["close"], r["close_from"], r["sessions"], r["side50"]) == ("2026-12-04", 110.0, "quote", 61, 1)
    # the next day the history has the session: the same figures, now from the history
    monkeypatch.setattr(nq, "daily_history", lambda s: rows + [bar("2026-12-04", 100, 110, 100, 110)])
    again = qk.ma("XYZ")
    assert again["close_from"] == "history" and {k: v for k, v in again.items() if k != "close_from"} == {k: v for k, v in r.items() if k != "close_from"}
