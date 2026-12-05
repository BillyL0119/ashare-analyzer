"""K-line view of the summary chart: daily rows, weekly / monthly bars, the route. No network."""
from datetime import date

import pytest
from fastapi import HTTPException

from routers import quote_history as qh
from routers import quote_kline as qk
from services import nasdaq as nq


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
    from datetime import timedelta
    days, d = [], date(2025, 1, 1)
    while len(days) < 260:
        if d.weekday() < 5:
            days.append(d.isoformat())
        d += timedelta(days=1)
    rows = [bar(day, 100, 100, 100, 100) for day in days[:-2]] + [bar(days[-2], 99, 99, 99, 99), bar(days[-1], 110, 110, 110, 110)]
    calls = []
    monkeypatch.setattr(nq, "daily_history", lambda s: calls.append(s) or (rows if s == "XYZ" else rows[:30] if s == "NEW" else []))
    monkeypatch.setattr(qk, "_ma_cache", {})
    r = qk.ma("xyz")
    assert (r["symbol"], r["day"], r["close"], r["sessions"], r["source"]) == ("XYZ", days[-1], 110, 260, "Nasdaq")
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
