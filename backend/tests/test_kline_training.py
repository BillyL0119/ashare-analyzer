"""K-line training: the hidden window, its outcome, the token, dealing and revealing a round. No network."""
import random
from datetime import date, timedelta

import pytest

pytest.importorskip("cryptography")             # the round's token is encrypted with it; CI installs only pytest and numpy
from fastapi import HTTPException, Response  # noqa: E402

from routers import kline_training as route  # noqa: E402
from services import kline_training as kt  # noqa: E402


def make_days(n, start=50.0, step=0.1, jump_at=None):
    """n weekdays of bars whose close rises by `step` a day (a jump of +80% at index `jump_at`)."""
    out, d, close = [], date(2015, 1, 1), start
    while len(out) < n:
        d += timedelta(days=1)
        if d.weekday() >= 5:
            continue
        close = close * 1.8 if jump_at is not None and len(out) == jump_at else close + step
        out.append((d.isoformat(), close - 0.2, close + 0.5, close - 0.6, close, 1000 + len(out)))
    return out


DAYS = make_days(600)


@pytest.fixture(autouse=True)
def own_key(tmp_path, monkeypatch):
    monkeypatch.setattr(kt, "_KEY_PATH", str(tmp_path / "kt" / "key"))
    monkeypatch.setattr(kt, "_fernet", None)


# ── the window ──

def test_cut_range_leaves_room_before_and_after():
    assert kt.cut_range(600, 120, 20) == (kt.LEAD + 119, 579)
    assert kt.cut_range(kt.LEAD + 120 + 20, 120, 20) == (kt.LEAD + 119, kt.LEAD + 119)      # exactly one place
    assert kt.cut_range(kt.LEAD + 120 + 19, 120, 20) is None


def test_usable_needs_the_whole_window_and_no_wild_day():
    lo, hi = kt.cut_range(len(DAYS), 120, 20)
    assert kt.usable(DAYS, lo, 120, 20) and kt.usable(DAYS, hi, 120, 20)
    assert not kt.usable(DAYS, lo - 1, 120, 20) and not kt.usable(DAYS, hi + 1, 120, 20)
    wild = make_days(600, jump_at=400)
    assert not kt.usable(wild, 390, 120, 20)          # the jump is among the days that follow
    assert not kt.usable(wild, 450, 120, 20)          # ... among the visible candles
    assert not kt.usable(wild, 590 - 20, 120, 20)     # ... among the closes the long average is made of
    assert kt.usable(wild, 399 - 20, 120, 20)         # the window ends the day before it


def test_build_puts_now_at_100_and_keeps_every_ratio():
    cut = 400
    b = kt.build(DAYS, cut, 120, 20)
    assert len(b["bars"]) == 120 and len(b["future"]) == 20 and len(b["lead"]) == kt.LEAD and len(b["dates"]) == 140
    assert b["bars"][-1][3] == 100.0 and b["price"] == DAYS[cut][4]
    assert b["dates"][119] == DAYS[cut][0] and b["dates"][120] == DAYS[cut + 1][0] and b["dates"][0] == DAYS[cut - 119][0]
    k = 100 / DAYS[cut][4]
    o, h, low, c, v = b["bars"][0]
    day = DAYS[cut - 119]
    assert (o, h, low, c) == tuple(round(x * k, kt.PLACES) for x in day[1:5])
    assert low <= o <= h and low <= c <= h
    assert b["lead"][-1] == round(DAYS[cut - 120][4] * k, kt.PLACES) and b["lead"][0] == round(DAYS[cut - 119 - kt.LEAD][4] * k, kt.PLACES)
    assert b["future"][0][3] == round(DAYS[cut + 1][4] * k, kt.PLACES)
    # volume: relative to the median of the visible candles, so the middle of the window is about 1
    vols = sorted(x[4] for x in b["bars"])
    assert vols[59] <= 1 <= vols[60]


def test_build_without_volume():
    days = [(d, o, h, low, c, None) for d, o, h, low, c, _ in DAYS]
    b = kt.build(days, 400, 120, 20)
    assert all(x[4] is None for x in b["bars"] + b["future"])


def test_outcome_reads_the_closes_that_follow():
    days = make_days(600, step=0.0)                   # flat closes at 50
    cut = 400
    days[cut + 1] = (*days[cut + 1][:4], 55.0, 1)     # +10% on the way
    days[cut + 3] = (*days[cut + 3][:4], 45.0, 1)     # -10% on the way
    o = kt.outcome(days, cut, 5)
    assert o == {"change_pct": 0.0, "max_pct": 10.0, "min_pct": -10.0, "up": False}     # unchanged is not "higher"
    days[cut + 5] = (*days[cut + 5][:4], 50.5, 1)
    assert kt.outcome(days, cut, 5)["up"] is True and kt.outcome(days, cut, 5)["change_pct"] == 1.0


def test_outcome_agrees_with_the_numbers_shown():
    """The page shows the index with two decimals; the outcome is judged on those, so the two never disagree."""
    days = make_days(600, step=0.0)
    cut = 400
    for close in (50.002, 49.998):                    # shows as 100.00: unchanged, so not higher
        days[cut + 5] = (*days[cut + 5][:4], close, 1)
        o = kt.outcome(days, cut, 5)
        assert kt.build(days, cut, 120, 5)["future"][-1][3] == 100.0
        assert o["change_pct"] == 0.0 and o["up"] is False
    days[cut] = (*days[cut][:4], 19.82, 1)            # 24.33 / 19.82 = 122.7548...: shown as 122.75
    days[cut + 5] = (*days[cut + 5][:4], 24.33, 1)
    shown = kt.build(days, cut, 120, 5)["future"][-1][3]
    o = kt.outcome(days, cut, 5)
    assert shown == 122.75 and o["change_pct"] == 22.75 and o["up"] is True
    for d in make_days(900, step=0.37)[300:320]:      # any closes: the three figures are the shown closes minus 100
        days[cut + 5] = (*days[cut + 5][:4], d[4], 1)
        fut = [x[3] for x in kt.build(days, cut, 120, 5)["future"]]
        o = kt.outcome(days, cut, 5)
        assert o["change_pct"] == round(fut[-1] - 100, 2) and o["max_pct"] == round(max(fut) - 100, 2)
        assert o["min_pct"] == round(min(fut) - 100, 2) and o["up"] == (fut[-1] > 100)


# ── the token ──

def test_token_round_trip_and_tamper():
    t = kt.seal("AAPL", "2022-03-14", 120, 20)
    assert kt.unseal(t) == ("AAPL", "2022-03-14", 120, 20)
    assert "AAPL" not in t and "2022" not in t
    assert kt.unseal(t[:-4] + "AAAA") is None and kt.unseal("not a token") is None and kt.unseal("") is None


def test_token_expires(monkeypatch):
    t = kt.seal("AAPL", "2022-03-14", 120, 20)
    monkeypatch.setattr(kt, "TOKEN_TTL", -1)
    assert kt.unseal(t) is None


def test_token_with_values_outside_the_rules_is_refused():
    assert kt.unseal(kt.seal("AAPL", "2022-03-14", 120, 7)) is None
    assert kt.unseal(kt.seal("AAPL", "2022-03-14", 5000, 20)) is None


def test_key_file_is_created_once_and_private(tmp_path):
    import os
    kt.seal("AAPL", "2022-03-14", 120, 20)
    assert oct(os.stat(kt._KEY_PATH).st_mode & 0o777) == "0o600"
    key = open(kt._KEY_PATH, "rb").read()
    kt._fernet = None                                  # a second process starting later
    t = kt.seal("MSFT", "2022-03-14", 120, 20)
    assert open(kt._KEY_PATH, "rb").read() == key and kt.unseal(t)[0] == "MSFT"
    assert os.listdir(os.path.dirname(kt._KEY_PATH)) == ["key"]      # nothing left beside it


def test_the_other_copy_creating_the_key_first_wins(monkeypatch):
    """Both copies of the backend find no key at the same moment: the one that links second keeps the first one's key."""
    import os
    from cryptography.fernet import Fernet
    theirs = Fernet.generate_key()
    real_link = os.link

    def link(src, dst):
        with open(dst, "wb") as f:                     # the other copy gets there just before us
            f.write(theirs)
        return real_link(src, dst)

    monkeypatch.setattr(os, "link", link)
    t = kt.seal("AAPL", "2022-03-14", 120, 20)
    assert open(kt._KEY_PATH, "rb").read() == theirs
    assert Fernet(theirs).decrypt(t.encode())          # sealed with their key, so either copy can read it
    assert os.listdir(os.path.dirname(kt._KEY_PATH)) == ["key"]


# ── dealing and revealing ──

@pytest.fixture
def stocks(monkeypatch):
    hist = {"AAA": DAYS, "BBB": make_days(700, start=20, step=-0.01), "SHORT": make_days(100)}
    monkeypatch.setattr(kt, "sectors", lambda: {"AAA": "Energy", "BBB": "Utilities", "SHORT": "Materials"})
    monkeypatch.setattr(kt, "history", lambda sym, fetch=True: hist.get(sym, []))
    return hist


def test_round_hides_the_stock_and_reveal_tells(stocks):
    r = kt.new_round(20, 120, rng=random.Random(7))
    assert set(r) == {"id", "horizon", "visible", "bars", "lead"}          # no name, no dates, nothing after "now"
    assert len(r["bars"]) == 120 and r["bars"][-1][3] == 100.0 and len(r["lead"]) == kt.LEAD
    out = kt.reveal(r["id"], "up")
    days = stocks[out["symbol"]]
    cut = next(i for i, d in enumerate(days) if d[0] == out["dates"][119])
    assert out["future"] == kt.build(days, cut, 120, 20)["future"] and len(out["dates"]) == 140
    assert out["price"] == days[cut][4] and out["sector"] in ("Energy", "Utilities")
    assert out["up"] == (out["future"][-1][3] > 100) and out["change_pct"] == round(out["future"][-1][3] - 100, 2)
    assert out["correct"] == out["up"] and out["guess"] == "up"
    assert kt.reveal(r["id"], "down")["correct"] == (not out["up"])
    assert kt.reveal(r["id"])["correct"] is None


def test_round_never_uses_a_history_that_is_too_short(stocks):
    seen = {kt.unseal(kt.new_round(20, 120, rng=random.Random(i))["id"])[0] for i in range(60)}
    assert seen == {"AAA", "BBB"}


def test_round_avoids_the_stocks_just_seen(stocks):
    seen = {kt.unseal(kt.new_round(5, 60, avoid=["AAA"], rng=random.Random(i))["id"])[0] for i in range(30)}
    assert seen == {"BBB"}
    # avoiding everything falls back to the whole list rather than dealing nothing
    assert kt.new_round(5, 60, avoid=["AAA", "BBB", "SHORT"], rng=random.Random(1)) is not None


def test_no_round_when_nothing_fits(monkeypatch):
    monkeypatch.setattr(kt, "sectors", lambda: {"SHORT": "Materials"})
    monkeypatch.setattr(kt, "history", lambda sym, fetch=True: make_days(100))
    assert kt.new_round(20, 120) is None
    monkeypatch.setattr(kt, "sectors", lambda: {})
    assert kt.new_round(20, 120) is None


def test_fetches_are_limited_while_dealing(monkeypatch):
    calls = []
    monkeypatch.setattr(kt, "sectors", lambda: {f"S{i}": "Energy" for i in range(50)})

    def history(sym, fetch=True):
        calls.append(fetch)
        return []
    monkeypatch.setattr(kt, "history", history)
    assert kt.new_round(20, 120) is None
    assert sum(1 for f in calls if f) == kt.MAX_FETCHES


def test_nothing_is_fetched_while_a_cached_history_can_be_dealt(monkeypatch):
    """Most of the list is cached; the few stocks that are not must not make the reader wait for Nasdaq."""
    fetched = []
    monkeypatch.setattr(kt, "sectors", lambda: {**{f"NO{c}": "Energy" for c in "ABCDEFGH"}, "AAA": "Energy"})

    def history(sym, fetch=True):
        if fetch:
            fetched.append(sym)
        return DAYS if sym == "AAA" else []
    monkeypatch.setattr(kt, "history", history)
    for i in range(40):
        r = kt.new_round(20, 120, rng=random.Random(i))
        assert r is not None and kt.unseal(r["id"])[0] == "AAA"
    assert fetched == []


def test_an_empty_cache_falls_back_to_fetching(monkeypatch):
    fetched = []
    monkeypatch.setattr(kt, "sectors", lambda: {"AAA": "Energy", "BBB": "Utilities"})

    def history(sym, fetch=True):
        if not fetch:
            return []
        fetched.append(sym)
        return DAYS
    monkeypatch.setattr(kt, "history", history)
    r = kt.new_round(20, 120, rng=random.Random(2))
    assert r is not None and len(fetched) == 1 and kt.unseal(r["id"])[0] == fetched[0]


def test_the_list_holds_stocks_only(monkeypatch, tmp_path):
    assert kt.is_stock("AAPL") and kt.is_stock("BRK.B") and kt.is_stock("F")
    for sym in ("IXTZ6", "XARZ6", "", "aapl", "TOOLONG", "BRK.BB", "A B", None, 5):
        assert not kt.is_stock(sym)
    (tmp_path / "us_gics_sectors.json").write_text('{"sectors": {"AAPL": "Information Technology", "IXTZ6": "Information Technology", "BRK.B": "Financials"}}')
    monkeypatch.setattr(kt, "_DATA", str(tmp_path))
    monkeypatch.setattr(kt, "_pool", None)
    assert kt.sectors() == {"AAPL": "Information Technology", "BRK.B": "Financials"}


def test_reveal_refuses_a_round_whose_days_are_gone(stocks):
    r = kt.new_round(20, 120, rng=random.Random(3))
    sym = kt.unseal(r["id"])[0]
    stocks[sym] = stocks[sym][:300]                    # the history was replaced by a shorter one
    assert kt.reveal(r["id"], "up") is None
    assert kt.reveal("x" * 40, "up") is None


# ── the routes ──

def test_routes(stocks, monkeypatch):
    res = Response()
    r = route.deal(res, h=20, n=120, avoid="")
    assert res.headers["cache-control"] == "no-store" and len(r["bars"]) == 120
    assert len(route.deal(Response(), h=5, n=10, avoid="")["bars"]) == kt.VISIBLE_MIN         # clamped, not refused
    assert len(route.deal(Response(), h=5, n=999, avoid="aaa, ../etc,BBB")["bars"]) == kt.VISIBLE_MAX
    with pytest.raises(HTTPException) as e:
        route.deal(Response(), h=7, n=120, avoid="")
    assert e.value.status_code == 400

    out = route.reveal(Response(), id=r["id"], guess="down")
    assert out["symbol"] in ("AAA", "BBB") and "name" in out and out["guess"] == "down"
    with pytest.raises(HTTPException) as e:
        route.reveal(Response(), id=r["id"], guess="sideways")
    assert e.value.status_code == 400
    with pytest.raises(HTTPException) as e:
        route.reveal(Response(), id="x" * 40, guess="up")
    assert e.value.status_code == 410


def test_name_comes_from_the_loaded_screener_list_only(monkeypatch):
    from routers import screener
    monkeypatch.setitem(screener._state, "rows", [{"symbol": "AAA", "name": "Triple A Inc. Common Stock"}])
    assert route._name("AAA") == "Triple A Inc."
    assert route._name("ZZZ") is None
    monkeypatch.setitem(screener._state, "rows", [])
    assert route._name("AAA") is None
