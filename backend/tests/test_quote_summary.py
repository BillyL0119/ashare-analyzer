"""Summary tab logic: parsing, ranges, performance, peers, the live payload. No network."""

import json
import pathlib
from datetime import datetime

import pytest
from fastapi import HTTPException

from routers import quote_summary as qs
from services import nasdaq as nq

FIX = pathlib.Path(__file__).parent / "fixtures"


def bars(*pairs):
    return [{"date": d, "close": c, "open": c, "high": c, "low": c, "volume": 1} for d, c in pairs]


def test_stamp_and_status():
    assert qs._stamp("Nov 18, 2026 11:52 AM ET") == ("2026-11-18", "11:52 AM ET", 11 * 60 + 52)
    assert qs._stamp("Nov 17, 2026 4:00 PM ET")[2] == 16 * 60
    assert qs._stamp("Nov 17, 2026") == ("2026-11-17", None, None)
    assert qs._stamp(None) == (None, None, None)
    noon = datetime(2026, 11, 18, 12, 0, tzinfo=nq.ET)             # a Wednesday
    assert [qs._status(x, noon) for x in ("Open", "Market Closed", "Pre-Market", "After-Hours", None)] == \
        ["open", "closed", "pre", "post", "closed"]


def test_status_reads_new_words_and_falls_back_on_the_clock():
    """Nasdaq renamed the regular session on 2026-12-08 and every quote page said "At close" all day."""
    at = lambda h, m=0, day=8: datetime(2026, 12, day, h, m, tzinfo=nq.ET)      # Dec 8 is a Tuesday
    assert qs._status("U.S. Trading Session", at(12, 23)) == "open"
    assert qs._status("U.S. Trading Session", at(23)) == "open"                 # known words win over the clock
    # words never seen before: the clock decides, and open needs a trade stamped today with a time
    assert [qs._status("Core Session", at(*t)) for t in ((3, 59), (4, 0), (9, 29), (9, 30), (15, 59), (16, 0), (19, 59), (20, 0))] == \
        ["closed", "pre", "pre", "open", "open", "post", "post", "closed"]
    assert qs._status("Core Session", at(12), traded_now=False) == "closed"     # a holiday
    assert qs._status("Core Session", at(12, day=12)) == "closed"               # a Saturday
    # pre-market and after-hours words are not believed at night or at a weekend
    assert qs._status("After-Hours", at(19, 59)) == "post" and qs._status("After-Hours", at(22)) == "closed"
    assert qs._status("Pre-Market", at(4)) == "pre" and qs._status("Pre-Market", at(2)) == "closed"
    assert qs._status("Post-Midnight Session", at(1)) == "closed" and qs._status("Pre-Market", at(8, day=12)) == "closed"
    # a half day: the words say after hours at 14:00 and they are believed
    assert qs._status("After-Hours", at(14)) == "post"
    # the whole quote: the record of 12:23 on 2026-12-08, then the same words over a stale stamp
    info = {"marketStatus": "Core Session", "primaryData": {"lastTradeTimestamp": "Dec 8, 2026 12:23 PM ET"}}
    assert qs.session_status(info, at(12, 24)) == "open"
    assert qs.session_status({**info, "primaryData": {"lastTradeTimestamp": "Dec 7, 2026"}}, at(12, 24)) == "closed"
    assert qs.session_status({**info, "primaryData": {"lastTradeTimestamp": "Dec 7, 2026 4:00 PM ET"}}, at(12, 24)) == "closed"
    assert qs.session_status(None, at(12)) == "closed" and qs.session_status({}, at(12)) == "closed"
    renamed = {"marketStatus": "U.S. Trading Session", "primaryData": {"lastTradeTimestamp": "Dec 8, 2026 12:23 PM ET"}}
    assert qs.session_status(renamed, at(12, 24)) == "open" and qs.info_open(renamed)


def test_tidy_name_and_pair():
    assert qs._tidy_name("Apple Inc. Common Stock") == "Apple Inc."
    assert qs._tidy_name("Rivian Automotive, Inc. Class A Common Stock") == "Rivian Automotive, Inc."
    assert qs._tidy_name("Coca-Cola Company (The)") == "The Coca-Cola Company"
    assert qs._pair("$356.42/$351.4706") == (356.42, 351.4706)
    assert qs._pair("N/A") == (None, None)


# Nasdaq's answer at 6:05 PM ET on 2026-11-18: the after-hours trade in primaryData, the close in secondaryData
AFTER_HOURS = {
    "marketStatus": "After-Hours",
    "primaryData": {"lastSalePrice": "$352.70", "netChange": "+0.25", "percentageChange": "+0.07%",
                    "lastTradeTimestamp": "Nov 18, 2026 6:05 PM ET", "bidPrice": "$351.80", "askPrice": "$352.76",
                    "bidSize": "40", "askSize": "450", "volume": "34,073,280.676810"},
    "secondaryData": {"lastSalePrice": "$352.45", "netChange": "+0.54", "percentageChange": "+0.15%",
                      "lastTradeTimestamp": "Closed at Nov 18, 2026 4:00 PM ET"},
}


def test_extended_hours_reads_the_close_as_the_price():
    reg, ext = nq.regular_and_extended(AFTER_HOURS)
    assert nq.num(reg["lastSalePrice"]) == 352.45 and nq.num(ext["lastSalePrice"]) == 352.70
    e = qs._extended(AFTER_HOURS, "post")
    assert e == {"session": "post", "price": 352.70, "change": 0.25, "change_pct": 0.07, "as_of_text": "Nov 18, 2026 6:05 PM ET"}
    assert qs._extended(AFTER_HOURS, "pre")["session"] == "pre"
    during = {"primaryData": {"lastSalePrice": "$351.65"}, "secondaryData": None}
    assert nq.regular_and_extended(during)[1] is None and qs._extended(during, "open") is None
    assert qs._stamp(AFTER_HOURS["secondaryData"]["lastTradeTimestamp"])[:2] == ("2026-11-18", "4:00 PM ET")


def test_live_after_hours(monkeypatch):
    summ = json.loads((FIX / "nasdaq" / "summary.json").read_text())["data"]["summaryData"]
    stub_nasdaq(monkeypatch, AFTER_HOURS, summ, eps=8.98)
    monkeypatch.setattr(qs, "_now_et", lambda: datetime(2026, 11, 18, 18, 5, tzinfo=nq.ET))
    d = qs.build_live("AAPL")
    assert d["price"] == 352.45 and d["change_pct"] == 0.15 and d["market_status"] == "post"
    assert d["trade_time"] == "4:00 PM ET" and d["extended"]["price"] == 352.70
    assert d["bid"] == 351.80                                    # bid / ask keep the latest quote


# Nasdaq's answer through the weekend of 2026-12-05: the market is closed, the last after-hours trade is the
# price, stamped with the date alone, and the close (410.65) is nowhere in it
OVERNIGHT = {
    "marketStatus": "Closed",
    "primaryData": {"lastSalePrice": "$410.50", "netChange": "-14.26", "percentageChange": "-3.36%",
                    "lastTradeTimestamp": "Dec 4, 2026", "bidPrice": "N/A", "askPrice": "N/A", "volume": "31,365,757"},
    "secondaryData": None,
}
TQ_CLOSE = {"price": 410.65, "prev_close": 424.76, "open": 420.31, "high": 424.57, "low": 408.35, "volume": 31365757.0,
            "time": "2026-12-04 16:00:01"}


def test_official_close_overnight():
    args = dict(price=410.50, change=-14.26, day="2026-12-04", tm=None, status="closed", ext=None, tq=TQ_CLOSE)
    assert qs.official_close(**args) == {"price": 410.65, "change": -14.11, "change_pct": -3.32}
    assert qs.after_hours_line(410.50, 410.65, "Dec 4, 2026") == \
        {"session": "post", "price": 410.50, "change": -0.15, "change_pct": -0.04, "as_of_text": "Dec 4, 2026"}
    # after hours, from a snapshot stamped after the bell (4:00 PM; 1:00 PM on a half day)
    post = dict(args, status="post", tm="4:00 PM ET", ext={"price": 410.20})
    assert qs.official_close(**post) == {"price": 410.65, "change": -14.11, "change_pct": -3.32}
    assert qs.official_close(**{**post, "ext": None}) == {"price": 410.65, "change": -14.11, "change_pct": -3.32}
    half_day = {**post, "tm": "1:00 PM ET", "tq": {**TQ_CLOSE, "time": "2026-12-04 13:00:02"}}
    assert qs.official_close(**half_day)["price"] == 410.65
    # left as Nasdaq gave it:
    for name, change in (("the session is running", dict(status="open", tm="11:52 AM ET")),
                         ("a price stamped with a time of day", dict(tm="3:59 PM ET")),
                         ("after hours, a snapshot from before the bell", dict(post, tq={**TQ_CLOSE, "time": "2026-12-04 15:59:58"})),
                         ("after hours, a snapshot stamped on the bell", dict(post, tq={**TQ_CLOSE, "time": "2026-12-04 16:00:00"})),
                         ("after hours, a snapshot of another day", dict(post, tq={**TQ_CLOSE, "time": "2026-12-03 16:00:01"})),
                         ("after hours, another previous close", dict(post, tq={**TQ_CLOSE, "prev_close": 212.38})),
                         ("a session in progress beside an extended trade", dict(ext={"price": 410.50}, status="open")),
                         ("no quote from the other feed", dict(tq=None)),
                         ("a quote of another session", dict(tq={**TQ_CLOSE, "time": "2026-12-03 16:00:01"})),
                         ("feeds that measure from different previous closes", dict(tq={**TQ_CLOSE, "prev_close": 212.38})),
                         ("no change figure to check the previous close with", dict(change=None)),
                         ("a quote without a previous close", dict(tq={**TQ_CLOSE, "prev_close": None})),
                         ("the two prices agree", dict(tq={**TQ_CLOSE, "price": 410.50}))):
        assert qs.official_close(**{**args, **change}) is None, name


def test_live_overnight_shows_the_close_and_the_after_hours_trade(monkeypatch):
    summ = json.loads((FIX / "nasdaq" / "summary.json").read_text())["data"]["summaryData"]
    stub_nasdaq(monkeypatch, OVERNIGHT, summ, eps=8.98)
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: TQ_CLOSE)
    d = qs.build_live("TSLA")
    assert (d["price"], d["change"], d["change_pct"], d["market_status"]) == (410.65, -14.11, -3.32, "closed")
    assert (d["trade_date"], d["trade_time"]) == ("2026-12-04", None)
    assert d["extended"] == {"session": "post", "price": 410.50, "change": -0.15, "change_pct": -0.04, "as_of_text": "Dec 4, 2026"}
    assert d["pe_ttm"] == nq.pe_ttm(410.65, 8.98)                # measured against the close, like the price shown
    assert d["session_bar"] == {"date": "2026-12-04", "open": 420.31, "high": 424.57, "low": 408.35, "volume": 31365757}
    # without the other feed the answer is Nasdaq's own, as before
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: None)
    d = qs.build_live("TSLA")
    assert (d["price"], d["change"], d["change_pct"], d["extended"]) == (410.50, -14.26, -3.36, None)


# The first night of Nasdaq's overnight session, 20 tickers as they came (see the file's own note)
NIGHT = json.loads((FIX / "nasdaq" / "overnight_2026-12-08.json").read_text())
NIGHT.pop("_note")
AT_NIGHT = datetime(2026, 12, 8, 21, 15, tzinfo=nq.ET)


def test_overnight_the_close_is_what_the_overnight_change_is_measured_from():
    """Nasdaq's "Closed at ... 4:00 PM ET" price was the last after-hours trade, not the close, for 19 of these
    20 tickers. Tencent's price is the close (and Nasdaq's own daily table agrees: AAPL 354.05)."""
    assert len(NIGHT) == 20
    wrong = restored = 0
    for sym, rec in NIGHT.items():
        info, tq = rec["info"], rec["tencent"]
        shown = nq.num(info["secondaryData"]["lastSalePrice"])
        wrong += round(shown, 4) != tq["price"]
        reg, ext = nq.regular_and_extended(info)
        assert ext is info["primaryData"], sym
        if nq.num(ext.get("netChange")) is None:                 # unchanged overnight: Nasdaq gives no change figure
            assert reg is info["secondaryData"], sym
            continue
        restored += 1
        price, change = nq.num(reg["lastSalePrice"]), nq.num(reg["netChange"])
        assert price == tq["price"], sym
        assert round(price - change, 4) == tq["prev_close"], sym
        assert nq.num(reg["percentageChange"]) == round((tq["price"] / tq["prev_close"] - 1) * 100, 2), sym
        assert reg["lastTradeTimestamp"] == info["secondaryData"]["lastTradeTimestamp"]
    assert (wrong, restored) == (19, 17)             # the three without a change figure are put right by build_live
    assert nq.regular_and_extended(NIGHT["GME"]["info"])[0] is NIGHT["GME"]["info"]["secondaryData"]    # already the close
    for sym in ("AAPL", "SPY", "NIO"):
        assert qs.session_status(NIGHT[sym]["info"], AT_NIGHT) == "closed"


def test_official_close_is_left_alone_unless_the_figures_make_one():
    reg = {"lastSalePrice": "$364.57", "netChange": "-3.55", "percentageChange": "-0.96%", "lastTradeTimestamp": "Closed at Dec 8, 2026 4:00 PM ET"}
    ext = {"lastSalePrice": "$361.78", "netChange": "-2.92"}
    fixed = nq.with_official_close(reg, ext)
    assert (fixed["lastSalePrice"], fixed["netChange"], fixed["percentageChange"]) == ("$364.70", "-3.42", "-0.93%")
    assert fixed["restoredFrom"] == "$364.57" and reg["lastSalePrice"] == "$364.57"          # the answer itself is not touched
    assert nq.with_official_close({**reg, "lastSalePrice": "$2.3223", "netChange": "-0.0477"}, {"lastSalePrice": "$2.31", "netChange": "-0.01"})["lastSalePrice"] == "$2.32"
    assert nq.with_official_close({**reg, "lastSalePrice": "$0.5120", "netChange": "+0.0020"}, {"lastSalePrice": "$0.5200", "netChange": "+0.0065"})["lastSalePrice"] == "$0.5135"
    for name, e in (("no change on the extended trade", {"lastSalePrice": "$361.78", "netChange": ""}),
                    ("no extended price", {"lastSalePrice": "N/A", "netChange": "-2.92"}),
                    ("the two already agree", {"lastSalePrice": "$364.00", "netChange": "-0.57"}),
                    ("a change measured from the previous close", {"lastSalePrice": "$361.78", "netChange": "-6.34"}),
                    ("a figure that cannot be a close", {"lastSalePrice": "$361.78", "netChange": "+300.00"})):
        assert nq.with_official_close(reg, e) is reg, name
    assert nq.with_official_close({**reg, "netChange": "UNCH"}, ext)["lastSalePrice"] == "$364.57"


def night_quote(monkeypatch, sym, tencent=True):
    rec = NIGHT[sym]
    stub_nasdaq(monkeypatch, rec["info"], rec["summary"], eps=8.98)
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: rec["tencent"] if tencent else None)
    monkeypatch.setattr(qs, "_now_et", lambda: AT_NIGHT)
    return qs.build_live(sym)


def test_live_overnight_shows_the_days_own_close_range_and_volume(monkeypatch):
    d = night_quote(monkeypatch, "AAPL")
    assert (d["price"], d["change"], d["change_pct"], d["market_status"]) == (354.05, 4.59, 1.31, "closed")
    assert (d["trade_date"], d["trade_time"]) == ("2026-12-08", "4:00 PM ET")
    assert d["prev_close"] == 349.46                   # Nasdaq's "Previous Close" read 354.05 by then: the close itself
    assert (d["day_low"], d["day_high"], d["volume"]) == (348.16, 354.7, 38083153)    # not the night's 352.13-353.52 and 12,673
    assert d["open"] == 350.63 and d["day_low"] <= d["price"] <= d["day_high"]
    assert d["extended"] == {"session": "overnight", "price": 352.8937, "change": -1.1563, "change_pct": -0.33,
                             "as_of_text": "Dec 8, 2026 9:17 PM ET"}
    assert round(d["extended"]["price"] - d["extended"]["change"], 4) == d["price"]
    assert d["pe_ttm"] == nq.pe_ttm(354.05, 8.98) and d["bid"] == 352.74             # the bid and ask are the night's
    # a fund: its summary had not moved on to the next session, and its range held stray overnight trades
    d = night_quote(monkeypatch, "SPY")
    assert (d["price"], d["change"], d["prev_close"]) == (724.36, 3.22, 721.14)
    assert (d["day_low"], d["day_high"], d["volume"]) == (719.36, 725.82, 33818584)
    # every ticker of that night: the close, its change and the session's own figures
    for sym, rec in NIGHT.items():
        d, tq = night_quote(monkeypatch, sym), rec["tencent"]
        assert (d["price"], d["prev_close"]) == (tq["price"], tq["prev_close"]), sym
        assert d["change"] == round(tq["price"] - tq["prev_close"], 4), sym
        assert (d["day_low"], d["day_high"], d["volume"]) == (tq["low"], tq["high"], round(tq["volume"])), sym
        assert d["day_low"] <= d["price"] <= d["day_high"], sym
        assert d["extended"]["session"] == "overnight" and d["market_status"] == "closed", sym
        assert round(d["extended"]["price"] - d["extended"]["change"], 4) == d["price"], sym


def test_live_overnight_without_a_change_figure_and_without_the_second_feed(monkeypatch):
    # LCID traded unchanged overnight: Nasdaq gave no change, so the close comes from Tencent and the line from it
    d = night_quote(monkeypatch, "LCID")
    assert (d["price"], d["change"], d["change_pct"], d["prev_close"]) == (2.32, -0.04, -1.69, 2.36)
    assert d["extended"] == {"session": "overnight", "price": 2.32, "change": 0.0, "change_pct": 0.0, "as_of_text": "Dec 8, 2026 9:00 PM ET"}
    # no second feed: the close is still Nasdaq's own arithmetic, and the night's range and volume are withheld
    d = night_quote(monkeypatch, "AAPL", tencent=False)
    assert (d["price"], d["change"], d["change_pct"], d["prev_close"]) == (354.05, 4.59, 1.31, 349.46)
    assert (d["day_low"], d["day_high"], d["volume"], d["open"], d["session_bar"]) == (None, None, None, None, None)
    d = night_quote(monkeypatch, "LCID", tencent=False)              # nothing to put the close back with: as it came
    assert (d["price"], d["change"], d["prev_close"]) == (2.315, -0.045, 2.36)


def test_overnight_words_and_the_line_they_label():
    at = lambda h, m=0, day=8: datetime(2026, 12, day, h, m, tzinfo=nq.ET)
    words = "Global Trading Session"
    assert [qs._status(words, at(*t)) for t in ((21, 9), (3, 59), (4, 0), (12, 0), (17, 0))] == ["closed", "closed", "pre", "open", "post"]
    assert qs._status(words, at(12), traded_now=False) == "closed" and qs._status(words, at(12, day=12)) == "closed"
    assert not qs._unknown_words & {words}
    info = NIGHT["TSLA"]["info"]
    assert qs._extended(info, "closed")["session"] == "overnight" and qs._extended(info, "pre")["session"] == "pre"
    early = {**info, "primaryData": {**info["primaryData"], "lastTradeTimestamp": "Dec 9, 2026 3:59 AM ET"}}
    last = {**info, "primaryData": {**info["primaryData"], "lastTradeTimestamp": "Dec 8, 2026 7:59 PM ET"}}
    dated = {**info, "primaryData": {**info["primaryData"], "lastTradeTimestamp": "Dec 8, 2026"}}
    assert [qs._extended(x, "closed")["session"] for x in (early, last, dated)] == ["overnight", "post", "post"]
    assert qs._extended(info, "post")["session"] == "post"


def test_previous_close_and_day_figures():
    assert qs.previous_close(354.05, 4.59, 354.05) == 349.46          # the summary has moved on to the next session
    assert qs.previous_close(351.65, 0.54, 351.11) == 351.11 and qs.previous_close(351.65, 0.54, 351.1102) == 351.1102
    assert qs.previous_close(1.07, -0.01, 1.07) == 1.08               # a cent apart is another figure, not rounding
    assert qs.previous_close(351.65, None, 351.11) == 351.11 and qs.previous_close(None, 0.5, 351.11) == 351.11
    assert qs.previous_close(351.65, 0.54, None) == 351.11 and qs.previous_close(None, None, None) is None
    assert qs.previous_close(0.5, 0.6, 0.45) == 0.45                  # a base below zero is no close
    bar = {"date": "2026-12-08", "open": 350.63, "high": 354.7, "low": 348.16, "volume": 38083153}
    night, ext = (352.13, 353.52, 12673.6), {"session": "overnight", "price": 352.83}
    assert qs.day_figures("closed", "2026-12-08", ext, bar, *night) == (348.16, 354.7, 38083153)
    assert qs.day_figures("pre", "2026-12-08", ext, bar, *night) == (348.16, 354.7, 38083153)
    assert qs.day_figures("closed", "2026-12-08", None, bar, *night) == (348.16, 354.7, 38083153)      # a weekend
    assert qs.day_figures("closed", "2026-12-08", ext, {**bar, "volume": None}, *night) == (348.16, 354.7, None)
    # during the session Nasdaq's own figures stay; after hours they hold stray extended-hours prints
    assert qs.day_figures("open", "2026-12-08", None, bar, *night) == night
    assert qs.day_figures("post", "2026-12-08", ext, bar, *night) == (348.16, 354.7, 38083153)
    assert qs.day_figures("post", "2026-12-08", ext, None, *night) == (None, None, None)
    assert qs.day_figures("post", "2026-12-08", ext, {**bar, "date": "2026-12-07"}, *night) == (None, None, None)
    assert qs.day_figures("post", "2026-12-08", None, None, *night) == night        # no after-hours trade yet
    # a snapshot of another day, or none: the night's figures are not shown as the day's
    assert qs.day_figures("closed", "2026-12-08", ext, {**bar, "date": "2026-12-07"}, *night) == (None, None, None)
    assert qs.day_figures("closed", "2026-12-08", ext, None, *night) == (None, None, None)
    assert qs.day_figures("closed", "2026-12-08", None, None, *night) == night and qs.day_figures("pre", "2026-12-08", ext, None, *night) == night


# The after-hours session of 2026-12-15, as it came (see the file's own note)
EVENING = json.loads((FIX / "nasdaq" / "after_hours_2026-12-15.json").read_text())
EVENING.pop("_note")


def evening_quote(monkeypatch, sym, info="info", at=(18, 45), tencent=None):
    rec = EVENING[sym]
    stub_nasdaq(monkeypatch, rec[info], rec["summary"], eps=8.98)
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: tencent or rec["tencent"])
    monkeypatch.setattr(qs, "_now_et", lambda: datetime(2026, 12, 15, *at, tzinfo=nq.ET))
    return qs.build_live(sym)


def test_after_hours_shows_the_official_close_and_the_sessions_own_range(monkeypatch):
    """Nasdaq's "Closed at ... 4:00 PM ET" block read AAPL 327.63 and BRK.B 554.33 until 20:00; the closes in its own
    daily table were 327.68 and 554.25, Tencent's prices stamped after the bell. Its day range held stray
    extended-hours prints (AAPL 306.425 to 339.97 for a session of 327.63 to 333.38)."""
    d = evening_quote(monkeypatch, "AAPL")
    daily = EVENING["AAPL"]["nasdaq_daily"]
    assert nq.num(EVENING["AAPL"]["info"]["secondaryData"]["lastSalePrice"]) == 327.63      # what the header showed
    assert (d["price"], d["change"], d["change_pct"], d["market_status"]) == (daily["close"], -4.99, -1.5, "post")
    assert d["prev_close"] == 332.67 and (d["trade_date"], d["trade_time"]) == ("2026-12-15", "4:00 PM ET")
    assert (d["day_low"], d["day_high"]) == (daily["low"], daily["high"])
    assert d["volume"] == round(EVENING["AAPL"]["tencent"]["volume"])
    assert d["extended"] == {"session": "post", "price": 327.1285, "change": -0.5515, "change_pct": -0.17,
                             "as_of_text": "Dec 15, 2026 6:45 PM ET"}
    assert d["pe_ttm"] == nq.pe_ttm(327.68, 8.98)
    # 17:32: the after-hours trade was at the close itself
    d = evening_quote(monkeypatch, "AAPL", info="info_1732", at=(17, 32))
    assert (d["price"], d["extended"]["price"], d["extended"]["change"]) == (327.68, 327.68, 0.0)
    # a NYSE listing whose snapshot was stamped minutes after the bell
    d, daily = evening_quote(monkeypatch, "BRK.B", at=(17, 29)), EVENING["BRK.B"]["nasdaq_daily"]
    assert (d["price"], d["change"], d["change_pct"]) == (daily["close"], -7.13, -1.27)
    assert (d["day_low"], d["day_high"]) == (552.41, 562.02)          # not Nasdaq's 534.965 to 569.8412
    # a snapshot not yet past the bell: Nasdaq's close stays, the day's own range is still Tencent's
    early = {**EVENING["AAPL"]["tencent"], "time": "2026-12-15 15:59:58"}
    d = evening_quote(monkeypatch, "AAPL", tencent=early)
    assert (d["price"], d["change"]) == (327.63, -5.04) and (d["day_low"], d["day_high"]) == (327.63, 333.38)
    # without Tencent: the answer stays Nasdaq's, and its day range is withheld rather than shown with stray prints
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: None)
    d = qs.build_live("AAPL")
    assert d["price"] == 327.63 and (d["day_low"], d["day_high"], d["volume"]) == (None, None, None)


def test_week52_range_takes_in_the_session_shown(monkeypatch):
    """NVDA closed at 119.22 on 2026-12-15 after a low of 119.11, below the 52-week range Nasdaq still gave the next
    morning (123.54 to 243.37, the latest session left out): the card put the price outside its own range."""
    assert qs.week52_range(243.37, 123.54, {"date": "2026-12-15", "low": 119.11, "high": 123.565}) == (243.37, 119.11)
    assert qs.week52_range(243.37, 123.54, {"date": "2026-12-15", "low": 130.0, "high": 250.0}) == (250.0, 123.54)
    assert qs.week52_range(243.37, 123.54, None) == (243.37, 123.54)
    assert qs.week52_range(None, None, {"low": 119.11, "high": 123.565}) == (None, None)     # one session is not 52 weeks
    assert qs.week52_range(243.37, 123.54, {"low": 0.0, "high": None}) == (243.37, 123.54)
    # in the live answer: the session's bar of the day shown, not another day's
    rec = EVENING["AAPL"]
    narrow = {**rec["summary"], "FiftTwoWeekHighLow": {"label": "52 Week High/Low", "value": "$333.00/$328.00"}}
    monkeypatch.setitem(EVENING, "AAPL", {**rec, "summary": narrow})
    d = evening_quote(monkeypatch, "AAPL")
    assert (d["week52_high"], d["week52_low"]) == (333.38, 327.63) and d["day_low"] <= d["price"] <= d["day_high"]
    d = evening_quote(monkeypatch, "AAPL", tencent={**rec["tencent"], "time": "2026-12-14 16:00:01"})
    assert (d["week52_high"], d["week52_low"]) == (333.0, 328.0)


def test_after_midnight_a_closed_at_block_measured_from_the_close(monkeypatch):
    """00:05 on 2026-12-16: MSFT's "Closed at ... 4:00 PM ET" block read 424.98, +2.70: a later after-hours trade measured
    from the close (422.28), like the overnight trade beside it. Taken as it came, the header said +0.64% for a day
    that closed 1.38% down."""
    night = json.loads((FIX / "nasdaq" / "overnight_2026-12-16.json").read_text())
    for sym, want in (("MSFT", (422.28, -5.91, -1.38, 428.19)), ("AAPL", (327.68, -4.99, -1.5, 332.67))):
        rec = night[sym]
        stub_nasdaq(monkeypatch, rec["info"], rec["summary"], eps=8.98)
        monkeypatch.setattr(qs, "_tencent_quote", lambda s, tq=rec["tencent"]: tq)
        monkeypatch.setattr(qs, "_now_et", lambda: datetime(2026, 12, 16, 0, 5, tzinfo=nq.ET))
        d = qs.build_live(sym)
        assert (d["price"], d["change"], d["change_pct"], d["prev_close"]) == want, sym
        assert d["market_status"] == "closed" and d["extended"]["session"] == "overnight", sym
        assert round(d["extended"]["price"] - d["extended"]["change"], 4) == d["price"], sym
        assert (d["day_low"], d["day_high"]) == (rec["tencent"]["low"], rec["tencent"]["high"]), sym
    # the same shape with no second feed to name the close: left as it came
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: None)
    assert qs.build_live("AAPL")["price"] == 327.68                   # restored from the overnight trade's change
    rec = night["MSFT"]
    stub_nasdaq(monkeypatch, rec["info"], rec["summary"], eps=8.98)
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: None)
    assert qs.build_live("MSFT")["price"] == 424.98
    # a base equal to the close counts only once the session is over
    args = dict(price=424.98, change=2.70, day="2026-12-15", tm="4:00 PM ET", status="closed", ext={"price": 424.76},
                tq=rec["tencent"])
    assert qs.official_close(**args) == {"price": 422.28, "change": -5.91, "change_pct": -1.38}
    assert qs.official_close(**{**args, "status": "open"}) is None
    assert qs.official_close(**{**args, "change": 2.60}) is None      # a base that is neither close


def test_the_line_chart_measures_from_the_close_the_header_shows(monkeypatch):
    rec = EVENING["AAPL"]
    monkeypatch.setattr(nq, "info", lambda s: rec["info"])
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: rec["tencent"])
    monkeypatch.setattr(qs, "_now_et", lambda: datetime(2026, 12, 15, 18, 45, tzinfo=nq.ET))
    assert qs._live_price("AAPL")[:3] == (327.68, -1.5, "2026-12-15")


def young_stock(monkeypatch, first="2026-11-19", latest="2026-12-15", price=125.0):
    """A stock listed on `first`: one bar per weekday up to the day before `latest`."""
    from datetime import date as _date, timedelta as _td
    rows, d = [], _date.fromisoformat(first)
    while d.isoformat() < latest:
        if d.weekday() < 5:
            rows.append({"date": d.isoformat(), "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0 + len(rows), "volume": 1.0})
        d += _td(days=1)
    monkeypatch.setattr(qs, "_live_price", lambda s: (price, 1.0, latest, {"exchange": "NASDAQ-GS"}))
    monkeypatch.setattr(qs, "_tencent_days", lambda s, e: [])
    monkeypatch.setattr(nq, "daily_history", lambda s: rows)
    return rows


def test_a_range_longer_than_the_history_draws_the_history_it_has(monkeypatch):
    """ANT (listed 2026-11-19) drew nothing for 6M, YTD, 1Y, 5Y and 10Y: 'No price history for this period.'"""
    rows = young_stock(monkeypatch)
    for rng in ("6m", "ytd", "1y", "5y", "10y"):
        c = qs.build_chart("ANT", rng)
        assert c["starts"] == "2026-11-19", rng
        assert c["points"][0][1] == rows[0]["close"] and c["points"][-1][1] == 125.0, rng
        assert c["change"] is None and c["change_pct"] is None and c["ranges"][rng] is None, rng      # no base: no change
        assert qs._only_if_drawn(c) is c, rng
    assert len(qs.build_chart("ANT", "6m")["points"]) == len(rows) + 1
    assert qs.build_chart("ANT", "10y")["interval"] == "1d"           # a few weeks are drawn day by day
    # a stock listed three years ago: 5Y and 10Y start at its first week, weekly as for any long range
    rows = young_stock(monkeypatch, first="2023-06-01")
    c = qs.build_chart("ARM", "5y")
    assert c["starts"] == "2023-06-01" and c["interval"] == "1wk" and c["change_pct"] is None
    assert c["points"][0][1] == qs._weekly(rows)[0]["close"] and len(c["points"]) == len(qs._weekly(rows)) + 1
    rows = young_stock(monkeypatch)
    # a range its history covers (the first bar within a week of the start) is measured as before
    c = qs.build_chart("ANT", "1m")
    assert "starts" not in c and c["change"] == round(125.0 - rows[0]["close"], 4) and c["change_pct"] == c["ranges"]["1m"]
    # no completed session at all: nothing to draw beyond the day itself
    young_stock(monkeypatch, first="2026-12-15")
    assert qs.build_chart("ANT", "6m")["points"] == []


def test_live_fast_skips_the_slow_figures_and_warm_list_leads_with_views(monkeypatch):
    summ = json.loads((FIX / "nasdaq" / "summary.json").read_text())["data"]["summaryData"]
    stub_nasdaq(monkeypatch, AFTER_HOURS, summ, eps=8.98)
    slow = []
    for name in ("eps_ttm", "beta_5y_monthly", "avg_volume", "dividends"):
        monkeypatch.setattr(nq, name, lambda *a, **k: slow.append(1) or 1.0)
    d = qs.build_live("AAPL", fast=True)
    assert d["partial"] is True and d["price"] == 352.45 and d["market_cap"] is not None
    assert d["eps_ttm"] is None and d["pe_ttm"] is None and d["beta_5y_monthly"] is None and d["dividend_rate"] is None
    assert not slow                                              # none of the slow lookups ran
    monkeypatch.setattr(qs, "_most_viewed", lambda limit=150: ["ZS", "AAPL"])
    monkeypatch.setattr(qs, "_sp500", lambda: ["AAPL", "ABBV"])
    monkeypatch.setattr(qs, "_largest", lambda limit=300: ["NVDA", "ABBV"])
    tickers = qs.warm_tickers()
    assert tickers[:2] == ["ZS", "AAPL"] and {"ABBV", "NVDA", "SPY"} <= set(tickers) and len(tickers) == len(set(tickers))


def test_view_counter_ranks_by_opens(monkeypatch, tmp_path):
    monkeypatch.setattr(qs, "_VIEWS_PATH", str(tmp_path / "views.json"))
    monkeypatch.setattr(qs, "_views", {})
    for s in ("ZS", "MU", "MU", "MU", "ZS"):
        qs.note_view(s)
    assert qs._most_viewed(5) == ["MU", "ZS"]
    assert json.loads((tmp_path / "views.json").read_text())["ZS"] >= 1      # the first call is saved at once


def test_minute_feed_fixture():
    days = qs.parse_minute_feed(json.loads((FIX / "tencent_dayus_AAPL.json").read_text()))
    assert [d["date"] for d in days][-1] == "2026-11-18" and len(days) == 5
    today = days[-1]
    assert today["prev_close"] == 351.91
    assert today["points"][0] == [1795012200000, 353.84]     # 09:30 ET
    assert qs.parse_minute_feed({"data": {}}) == [] and qs.parse_minute_feed(None) == []


def test_five_minute_downsample_keeps_last_point():
    day = {"date": "2026-11-18", "points": [[t * 60000, 1.0 + t] for t in range(0, 13)]}
    pts = qs._downsample_5m([day])
    assert [p[0] // 60000 for p in pts] == [0, 5, 10, 12]


def test_range_starts_and_base_bar():
    assert qs.range_start("ytd", "2026-11-17") == "2025-12-31"
    assert qs.range_start("1m", "2026-03-31") == "2026-02-28"
    assert qs.range_start("10y", "2026-11-17") == "2016-11-17"
    rows = bars(("2025-12-30", 10), ("2025-12-31", 11), ("2026-01-02", 12))
    assert qs.base_bar(rows, "2025-12-31")["close"] == 11
    assert qs.base_bar(rows, "2025-12-29")["close"] == 10       # history starts within a week: first bar
    assert qs.base_bar(rows, "2025-01-01") is None              # younger than the period: no guess


def test_ranges_use_live_price_and_prior_closes():
    prior = bars(("2025-12-31", 100), ("2026-10-16", 110), ("2026-11-10", 120), ("2026-11-11", 121),
                 ("2026-11-12", 122), ("2026-11-13", 123), ("2026-11-14", 124), ("2026-11-17", 125))
    r = qs.build_ranges("X", 130, 1.5, "2026-11-18", prior, [])
    assert r["1d"] == 1.5
    assert r["ytd"] == 30.0                    # vs the last close of 2025
    assert r["1m"] == nq.pct_change(130, 110)  # last close on or before 2026-10-18
    assert r["5d"] == nq.pct_change(130, 121)  # today + 11-17, 14, 13, 12 are five sessions; the base is the 11-11 close
    assert r["5y"] is None and r["10y"] is None


def test_weekly_keeps_last_bar_of_each_week():
    rows = bars(("2026-11-09", 1), ("2026-11-12", 2), ("2026-11-13", 3), ("2026-11-16", 4))
    assert [r["close"] for r in qs._weekly(rows)] == [3, 4]


def test_performance_rows():
    stock = bars(("2021-11-16", 50), ("2023-11-16", 80), ("2025-11-17", 90), ("2025-12-31", 100), ("2026-11-17", 130))
    bench = bars(("2020-01-02", 1), ("2021-11-16", 400), ("2023-11-16", 500), ("2025-11-17", 600),
                 ("2025-12-31", 650), ("2026-11-17", 700))
    rows, as_of = qs.performance_rows(stock, bench)
    by = {r["key"]: r for r in rows}
    assert as_of == "2026-11-17"
    assert by["ytd"] == {"key": "ytd", "stock": 30.0, "benchmark": 7.69}
    assert by["1y"]["stock"] == pytest.approx(44.44, abs=0.01)
    assert by["5y"]["stock"] == 160.0
    young = qs.performance_rows(bars(("2025-06-01", 10), ("2026-11-17", 20)), bench)[0]
    assert {r["key"]: r["stock"] for r in young}["5y"] is None
    assert {r["key"]: r["benchmark"] for r in young}["5y"] == 75.0
    assert qs.performance_rows([], bench) == ([], None)


def test_pick_peers():
    def row(sym, cap, ind, sec="Tech"):
        return {"symbol": sym, "name": sym, "price": 1, "change_pct": 0, "market_cap": cap, "industry": ind,
                "sector": sec, "pe": None}
    uni = [row("ME", 100, "A"), row("B", 90, "A"), row("C", 400, "A"), row("D", 105, "A"), row("E", 5, "A"),
           row("F", 100, "Z", "Tech"), row("G", 3, "Y", "Fin")]
    basis, group, peers = qs.pick_peers(uni, "ME")
    assert (basis, group) == ("industry", "A")
    assert [p["symbol"] for p in peers] == ["D", "B", "C", "E"]        # nearest market cap first
    uni2 = [row("ME", 100, "A"), row("B", 90, "A"), row("F", 100, "Z"), row("H", 50, "Y")]
    assert qs.pick_peers(uni2, "ME")[0] == "sector"                    # fewer than 3 in the industry
    assert qs.pick_peers(uni, "SPY") == (None, None, [])               # an ETF is not in the universe
    # another share class of the company has the whole company's market cap, the nearest of all: it is not a peer
    alphabet = [{**row("GOOGL", 3228e9, "Software"), "name": "Alphabet Inc", "price": 262.57},
                {**row("GOOG", 3183e9, "Software"), "name": "Alphabet Inc", "price": 258.92},
                row("META", 1681e9, "Software"), row("MSFT", 3136e9, "Software"), row("ORCL", 300e9, "Software")]
    assert [p["symbol"] for p in qs.pick_peers(alphabet, "GOOGL")[2]] == ["MSFT", "META", "ORCL"]
    # Berkshire's classes carry the same market cap at very different prices; Liberty Media's two classes are one peer
    media = [{**row("BRK.B", 1222.8e9, "Holding"), "name": "Berkshire Hathaway Inc", "price": 554.25},
             {**row("BRK.A", 1220.4e9, "Holding"), "name": "Berkshire Hathaway Inc", "price": 829700.0},
             {**row("FWONK", 109.27 * 250.8e6, "Holding"), "name": "Liberty Media Corporation", "price": 109.27},
             {**row("FWONA", 106.04 * 250.8e6, "Holding"), "name": "Liberty Media Corporation", "price": 106.04},
             row("JPM", 771e9, "Holding"), row("V", 752e9, "Holding")]
    assert [p["symbol"] for p in qs.pick_peers(media, "BRK.B")[2]] == ["JPM", "V", "FWONK"]


def stub_nasdaq(monkeypatch, info, summ, eps=None):
    monkeypatch.setattr(nq, "info", lambda s: info)
    monkeypatch.setattr(nq, "summary", lambda s: summ)
    monkeypatch.setattr(nq, "eps_ttm", lambda s: eps)
    monkeypatch.setattr(nq, "beta_5y_monthly", lambda s: 1.07)
    monkeypatch.setattr(nq, "avg_volume", lambda s, n=63: 42_000_000)
    monkeypatch.setattr(nq, "dividends", lambda s: [])      # forward dividend comes from the summary here
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: {"open": 351.94, "high": 356.5, "low": 351.4, "volume": 12640000.0,
                                                         "time": "2026-11-18 11:52:03"})
    monkeypatch.setattr(qs, "_next_earnings", lambda s: None)


def test_live_payload_from_fixtures(monkeypatch):
    info = json.loads((FIX / "nasdaq" / "info.json").read_text())["data"]
    summ = json.loads((FIX / "nasdaq" / "summary.json").read_text())["data"]["summaryData"]
    stub_nasdaq(monkeypatch, info, summ, eps=8.98)
    d = qs.build_live("AAPL")
    assert d["name"] == "Apple Inc." and d["price"] == 351.65 and d["change"] == -0.26 and d["change_pct"] == -0.07
    assert d["prev_close"] == 351.91 and d["day_high"] == 356.42 and d["week52_low"] == 243.42
    assert d["market_cap"] == 5112857593060 and d["dividend_rate"] == 1.08 and d["dividend_yield"] == 0.31
    assert d["ex_dividend_date"] == "2026-11-12" and d["target_1y"] == 360.0
    assert d["pe_ttm"] == nq.pe_ttm(351.65, 8.98) and d["market_status"] == "open"
    assert d["volume"] == 12640411 and d["trade_time"] == "11:52 AM ET" and d["extended"] is None
    assert d["open"] == 351.94 and d["trade_date"] == "2026-11-18"
    assert d["session_bar"] == {"date": "2026-11-18", "open": 351.94, "high": 356.5, "low": 351.4, "volume": 12640000}


def test_session_bar_needs_a_stamp_from_the_session_and_a_consistent_range():
    q = {"open": 100.0, "high": 103.0, "low": 99.0, "volume": 5_000_000.0, "time": "2026-12-02 16:00:01"}
    assert qs.session_bar(q) == {"date": "2026-12-02", "open": 100.0, "high": 103.0, "low": 99.0, "volume": 5000000}
    assert qs.session_bar({**q, "time": "2026-12-03 09:30:00"})["date"] == "2026-12-03"
    assert qs.session_bar({**q, "time": "2026-12-03 09:29:59"}) is None      # before the open: yesterday's figures
    assert qs.session_bar({**q, "time": "2026-12-03 04:10:00"}) is None
    assert qs.session_bar({**q, "time": ""}) is None and qs.session_bar({**q, "time": None}) is None
    assert qs.session_bar({**q, "open": 104.0}) is None                      # open outside its own range
    assert qs.session_bar({**q, "low": 0.0}) is None and qs.session_bar({**q, "high": None}) is None
    assert qs.session_bar({**q, "volume": None})["volume"] is None
    assert qs.session_bar(None) is None and qs.session_bar({}) is None


def test_live_hides_class_share_pe(monkeypatch):
    info = json.loads((FIX / "nasdaq" / "info.json").read_text())["data"]
    summ = json.loads((FIX / "nasdaq" / "summary.json").read_text())["data"]["summaryData"]
    stub_nasdaq(monkeypatch, info, summ, eps=53762.0)       # a Class A EPS against a Class B price
    d = qs.build_live("BRK.B")
    assert d["eps_ttm"] is None and d["pe_ttm"] is None


def test_live_etf_has_no_earnings(monkeypatch):
    info = {"companyName": "SPDR ETF", "exchange": "PSE", "assetClass": "ETF", "marketStatus": "Closed",
            "primaryData": {"lastSalePrice": "$732.33", "netChange": "-0.10", "percentageChange": "-0.01%",
                            "lastTradeTimestamp": "Nov 17, 2026 4:00 PM ET"}, "secondaryData": None}
    stub_nasdaq(monkeypatch, info, {"PreviousClose": {"value": "$732.44"}}, eps=3.0)
    d = qs.build_live("SPY")
    assert d["asset_class"] == "etf" and d["eps_ttm"] is None and d["pe_ttm"] is None
    assert d["market_status"] == "closed" and d["dividend_rate"] is None and d["bid"] is None


def test_unknown_symbol(monkeypatch):
    monkeypatch.setattr(nq, "asset_class", lambda s: None)
    monkeypatch.setattr(nq, "no_such_symbol", lambda s: True)            # Nasdaq: "Symbol not exists"
    with pytest.raises(HTTPException) as e:
        qs._symbol("ZZZZ")
    assert e.value.status_code == 404
    # Nasdaq not reachable: not a 404, or the page would tell its reader that AAPL does not exist (and a 502 only
    # when Tencent has no price either: see test_nasdaq_outage.py)
    monkeypatch.setattr(nq, "no_such_symbol", lambda s: False)
    monkeypatch.setattr(qs, "_tencent_quote", lambda s: None)
    with pytest.raises(HTTPException) as e:
        qs._symbol("AAPL")
    assert e.value.status_code == 502
    with pytest.raises(HTTPException) as e:
        qs._symbol("@@")
    assert e.value.status_code == 400


def test_suffix_order_prefers_learned_then_exchange(monkeypatch):
    monkeypatch.setattr(qs, "_suffix_map", lambda: {"KO": ".N"})
    assert qs._suffix_order("KO", "NYSE") == [".N"]
    assert qs._suffix_order("AAPL", "NASDAQ-GS")[0] == ".OQ"
    assert qs._suffix_order("BRK.B", "NYSE")[0] == ".N"
    assert qs._suffix_order("SPY", "PSE")[0] == ".AM"


def test_next_earnings_states(monkeypatch):
    monkeypatch.setattr(nq, "_mem", {})
    zacks_none = {"announcement": "Earnings announcement* for AAPL: ",
                  "reportText": "Our vendor, Zacks Investment Research, hasn't provided us with the upcoming earnings report date."}
    monkeypatch.setattr(nq, "get", lambda path, params=None, timeout=8: zacks_none)
    assert qs._next_earnings("AAPL") == {"date": None, "timing": None, "eps_estimate": None, "announced": False}
    monkeypatch.setattr(nq, "_mem", {})
    wmt = {"announcement": "Earnings announcement* for WMT: Nov 19, 2099",
           "reportText": "Walmart is expected* to report earnings on 11/19/2099 before market open. According to Zacks, "
                         "the consensus EPS forecast for the quarter is $0.64."}
    monkeypatch.setattr(nq, "get", lambda path, params=None, timeout=8: wmt)
    assert qs._next_earnings("WMT") == {"date": "2099-11-19", "timing": "before_open", "eps_estimate": 0.64, "announced": True}
    monkeypatch.setattr(nq, "_mem", {})
    monkeypatch.setattr(nq, "get", lambda path, params=None, timeout=8: None)      # request failed
    assert qs._next_earnings("TSLA") is None


def test_warmup_fills_each_tickers_slow_caches_and_survives_failures(monkeypatch):
    calls = []
    monkeypatch.setattr(qs, "warm_tickers", lambda: ["SPY", "BAD", "AAPL"])
    monkeypatch.setattr(nq, "daily_history", lambda s: calls.append(("h", s)) or (_ for _ in ()).throw(RuntimeError("down")) if s == "BAD" else calls.append(("h", s)))
    monkeypatch.setattr(nq, "quarterly_results", lambda s: calls.append(("q", s)))
    monkeypatch.setattr(nq, "dividends", lambda s: calls.append(("d", s)))

    class Stop(Exception):
        pass
    sleeps = []

    def fake_sleep(sec):
        sleeps.append(sec)
        if sec > 3600:
            raise Stop                                   # end after the first full cycle
    monkeypatch.setattr(qs.time, "sleep", fake_sleep)
    monkeypatch.setattr(qs, "past_member_tickers", lambda skip=(): [t for t in ("AAPL", "BAD", "OLD") if t not in skip])
    with pytest.raises(Stop):
        qs.warmup(pause=0, cycle_hours=6)
    assert ("d", "AAPL") in calls and ("q", "SPY") in calls and ("q", "BAD") not in calls
    # a company that left the index: its prices and dividends are kept up to date, nothing else is fetched for it
    assert ("h", "OLD") in calls and ("d", "OLD") in calls and ("q", "OLD") not in calls
    assert calls.count(("h", "AAPL")) == 1                    # the main list already covered it
    assert sleeps[0] == 30 and sleeps[-1] == 6 * 3600


def test_past_members_to_keep_up_to_date_are_the_ones_with_prices_on_disk(monkeypatch):
    from routers import factors
    monkeypatch.setattr(factors, "_membership", lambda: {"members": {
        "AAPL": [["2015-01-01", None]], "OLD": [["2015-01-01", "2024-03-18"]], "GONE": [["2015-01-01", "2019-06-03"]]}})
    monkeypatch.setattr(nq, "cached_history", lambda s: [] if s == "GONE" else [{"date": "2026-11-23", "close": 1.0}])
    assert qs.past_member_tickers(skip=["SPY", "AAPL"]) == ["OLD"]      # GONE has no prices: Nasdaq dropped it
    assert qs.past_member_tickers() == ["AAPL", "OLD"]
    monkeypatch.setattr(factors, "_membership", lambda: (_ for _ in ()).throw(OSError("no file")))
    assert qs.past_member_tickers() == []                                # never stops the warm-up


def test_quote_text_serves_one_language(monkeypatch, tmp_path):
    f = tmp_path / "quote-text.json"
    f.write_text(json.dumps({"generated": "2026-11-18T00:00:00Z", "langs": {
        "en": {"summary": {"keyStats": "Key statistics"}, "glossary": {"pe_ttm": {"d": "Price per $1 of profit", "f": "price ÷ EPS"}}},
        "zh": {"summary": {"keyStats": "关键数据"}, "glossary": {}}}}))
    monkeypatch.setattr(qs, "_TEXT_PATH", str(f))
    monkeypatch.setattr(qs, "_text_cache", {"mtime": 0.0, "data": None})
    zh = qs.quote_text("zh")
    assert zh["lang"] == "zh" and zh["summary"]["keyStats"] == "关键数据"
    xx = qs.quote_text("xx")
    assert xx["lang"] == "en" and xx["glossary"]["pe_ttm"]["f"] == "price ÷ EPS"
    monkeypatch.setattr(qs, "_TEXT_PATH", str(tmp_path / "missing.json"))
    monkeypatch.setattr(qs, "_text_cache", {"mtime": 0.0, "data": None})
    with pytest.raises(HTTPException) as e:
        qs.quote_text("en")
    assert e.value.status_code == 503
