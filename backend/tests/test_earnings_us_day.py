"""The US earnings list goes by New York's date. The server runs on Beijing time, already on the next day from
11:00 or 12:00 in New York, and that day's reports (the after-the-close ones included) used to drop out of the
list. The A-share list keeps Beijing's date. No network."""
import importlib
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest

import stubs
stubs.stub()

_BJ = ZoneInfo("Asia/Shanghai")


class _Clock(datetime):
    """datetime whose now() is the test's moment; now() without a zone is the server's Beijing wall clock."""
    at = datetime(2026, 12, 15, 22, 30, tzinfo=timezone.utc)

    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz) if tz else cls.at.astimezone(_BJ).replace(tzinfo=None)


@pytest.fixture
def earnings(monkeypatch):
    monkeypatch.setenv("BFS_STANDBY", "1")          # importing must not start the warm-up thread
    mod = importlib.import_module("routers.earnings")
    monkeypatch.setattr(mod, "datetime", _Clock)
    return mod


def test_a_new_york_evening_is_still_that_day(earnings, monkeypatch):
    # 17:30 on Tuesday Dec 15 in New York is 06:30 on Wednesday Dec 16 in Beijing
    monkeypatch.setattr(_Clock, "at", datetime(2026, 12, 15, 22, 30, tzinfo=timezone.utc))
    assert earnings._us_today() == date(2026, 12, 15)
    assert earnings._today() == date(2026, 12, 16)

    days = earnings.us_days(earnings._us_today())
    assert days[0] == date(2026, 12, 15)
    assert days[-1] == date(2027, 1, 4)
    assert len(days) == 15 and all(d.weekday() < 5 for d in days)

    assert earnings._in_window(date(2026, 12, 15), earnings._us_today())     # the evening's reports stay listed
    assert not earnings._in_window(date(2026, 12, 15))                        # Beijing's day: the A-share list
    assert not earnings._in_window(date(2027, 1, 15), earnings._us_today())   # 31 days on


def test_a_cached_list_is_rebuilt_when_new_york_turns_a_day(earnings, monkeypatch):
    builds = []
    monkeypatch.setattr(earnings, "_fetch_us_earnings", lambda: builds.append(1) or [{"date": "2026-12-15"}])
    monkeypatch.setattr(earnings, "_fetch_ashare_earnings", lambda: [])
    monkeypatch.setattr(earnings, "_cache_data", None)
    monkeypatch.setattr(earnings, "_cache_ts", 0)
    monkeypatch.setattr(earnings, "_cache_day", None)

    monkeypatch.setattr(_Clock, "at", datetime(2026, 12, 15, 22, 30, tzinfo=timezone.utc))
    earnings.earnings_calendar()
    earnings.earnings_calendar()
    assert len(builds) == 1                     # within the hour: the cached list

    monkeypatch.setattr(_Clock, "at", datetime(2026, 12, 16, 5, 30, tzinfo=timezone.utc))    # 00:30 in New York
    earnings.earnings_calendar()
    assert len(builds) == 2
