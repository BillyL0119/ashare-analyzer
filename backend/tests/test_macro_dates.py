"""Economic calendar dates (routers/macro.py). Nasdaq's economicevents?date=D answers with the releases of the US
Eastern day before D; the saved answers (fixtures/nasdaq/econ_by_date_2026-12.json, captured 2026-12-15) show it
with releases that keep their weekday. Each event must carry its own day and its own time. No network."""
import json
import pathlib
from datetime import date, timedelta

import pytest

import stubs
stubs.stub()

from routers import events_calendar as ev  # noqa: E402
from routers import macro  # noqa: E402

ANSWERS = json.loads((pathlib.Path(__file__).parent / "fixtures" / "nasdaq" / "econ_by_date_2026-12.json").read_text())["answers"]


class _Resp:
    def __init__(self, rows):
        self._rows = rows

    def json(self):
        return {"data": {"rows": self._rows} if self._rows else None}


def nasdaq(monkeypatch, shift=0):
    """Nasdaq as captured (shift=0), or as if it had moved its dates by `shift` days. Records the dates asked for."""
    asked = []

    def get(url, params=None, **kw):
        asked.append(params["date"])
        key = (date.fromisoformat(params["date"]) + timedelta(days=shift)).isoformat()
        return _Resp(ANSWERS.get(key, []))
    monkeypatch.setattr(macro.requests, "get", get)
    return asked


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(macro, "_cache", {})
    monkeypatch.setattr(macro, "_streak", [])
    monkeypatch.setattr(macro, "_lag", 1)


def by_name(rows):
    return {(e["name"], e["previous"]): e for e in rows}


def test_each_release_lands_on_its_own_day_and_time(monkeypatch):
    asked = nasdaq(monkeypatch)
    tue = by_name(macro._load_day(date(2026, 12, 15)))          # Tuesday: PPI, Empire State, Redbook
    assert asked == ["2026-12-16"]
    ppi = next(e for (n, _), e in tue.items() if n == "PPI")
    assert ppi["date"] == "2026-12-15" and ppi["time_utc"] == "2026-12-15T13:30:00+00:00" and ppi["actual"]
    assert {"NY Empire State Manufacturing Index", "Redbook", "API Weekly Crude Oil Stock"} <= {n for n, _ in tue}
    thu = {e["name"]: e for e in macro._load_day(date(2026, 12, 10))}          # Thursday
    assert thu["Initial Jobless Claims"]["time_utc"] == "2026-12-10T13:30:00+00:00"
    assert "Natural Gas Storage" in thu and "CPI" in thu
    wed = {e["name"]: e for e in macro._load_day(date(2026, 12, 9))}           # Wednesday: Fed decision 14:00 ET
    assert wed["Fed Interest Rate Decision"]["time_utc"] == "2026-12-09T19:00:00+00:00"
    assert "MBA Mortgage Applications" in wed


def test_weekly_releases_fall_on_their_weekday_every_day_of_the_week(monkeypatch):
    nasdaq(monkeypatch)
    for d in (date(2026, 12, 7), date(2026, 12, 8), date(2026, 12, 9), date(2026, 12, 10), date(2026, 12, 11), date(2026, 12, 15)):
        assert macro._weekday_shift(macro._load_day(d), d) == 0, d
    assert macro._lag == 1


def test_read_without_the_offset_every_day_is_a_day_late():
    rows = [{"country": "United States", "name": n} for n in ("Initial Jobless Claims", "Natural Gas Storage")]
    assert macro._weekday_shift(rows, date(2026, 12, 11)) == -1                 # Thursday's releases stamped Friday
    assert macro._weekday_shift(rows, date(2026, 12, 9)) == 1                   # ... stamped Wednesday
    assert macro._weekday_shift(rows[:1], date(2026, 12, 11)) is None           # one release proves nothing
    # a holiday week moves some releases only: no verdict
    mixed = rows + [{"country": "United States", "name": "MBA Mortgage Applications"}]
    assert macro._weekday_shift(mixed, date(2026, 12, 9)) is None


def test_if_nasdaq_fixes_its_dates_the_calendar_follows(monkeypatch):
    asked = nasdaq(monkeypatch, shift=1)                       # date=D now answers with day D itself
    first = macro._load_day(date(2026, 12, 9))                 # read from date=12-10: Thursday's releases
    assert macro._lag == 1                                     # one odd day is not enough
    second = {e["name"]: e for e in macro._load_day(date(2026, 12, 14))}
    assert macro._lag == 0                                     # two in a row: the offset moved
    assert second["3-Month Bill Auction"]["date"] == "2026-12-14"     # read again with the new offset, Monday's own
    assert asked[-1] == "2026-12-14" and "2026-12-09" not in macro._cache
    assert {e["name"] for e in macro._load_day(date(2026, 12, 9))} >= {"MBA Mortgage Applications"}
    assert first                                               # (that first answer was Thursday's, now dropped)


def test_the_week_strip_counts_each_day_from_its_own_releases(monkeypatch):
    nasdaq(monkeypatch)
    monkeypatch.setattr(ev, "_LOADERS", {t: (lambda d: {"rows": []}) for t in ev._LOADERS})
    monkeypatch.setattr(ev, "_splits_all", lambda: {"rows": []})
    counts = {d["date"]: d["counts"]["economic"] for d in ev.week("2026-12-13")["days"]}
    assert counts["2026-12-15"] > 0                            # PPI and Empire State are Tuesday's
    rows = ev.day("2026-12-15", "economic", "en")["rows"]
    assert any(r["name"] == "PPI" and r["date"] == "2026-12-15" for r in rows)
