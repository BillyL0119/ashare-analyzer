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
    # left as Nasdaq gave it:
    for name, change in (("the session is running", dict(status="open", tm="11:52 AM ET")),
                         ("a price stamped with a time of day", dict(tm="3:59 PM ET")),
                         ("the close is already kept apart", dict(ext={"price": 410.50})),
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
    with pytest.raises(HTTPException) as e:
        qs._symbol("ZZZZ")
    assert e.value.status_code == 404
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
