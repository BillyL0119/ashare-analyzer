"""The admin desk's chart data: futures and crypto bars (services/desk_markets.py). No network here."""
import json
from datetime import datetime, timezone

import pytest

from services import desk_markets as M


def row(day, o, h, l, c, v=0):
    return {"date": day, "open": o, "high": h, "low": l, "close": c, "volume": v}


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setattr(M, "_DIR", str(tmp_path))
    monkeypatch.setattr(M, "_mem", M.OrderedDict())
    monkeypatch.setattr(M, "_key_locks", {})
    return tmp_path


def test_the_list_of_markets_is_well_formed():
    codes = [c for _, _, _, items in M.FUTURES for c, *_ in items]
    assert len(codes) == len(set(codes)) == 35 and len(M.FUT) == 35 and "FEF" not in M.FUT
    for g, zh, en, items in M.FUTURES:
        assert zh and en and items
        for code, z, e, uz, ue in items:
            assert code.isupper() and z and e and uz and ue
    coins = [c for c, _, _ in M.CRYPTO]
    assert len(coins) == len(set(coins)) == 20 and "TON" not in coins
    cat = M.catalogue()
    assert [g["group"] for g in cat["futures"]] == ["index", "metal", "energy", "agri", "other"]
    assert cat["futures"][0]["items"][0] == {"inst": "fut:ES", "code": "ES", "zh": "标普 500 指数期货", "en": "S&P 500 futures",
                                             "unit_zh": "指数点", "unit_en": "index points"}
    assert cat["crypto"][0] == {"inst": "crypto:BTC", "code": "BTC", "zh": "比特币", "en": "Bitcoin"}
    assert cat["intervals"] == ["1d", "1wk", "1mo"] and all(M.parse(f"us:{s}") for s in cat["us"]["examples"])
    json.dumps(cat)


def test_an_instrument_is_named_by_market_and_code():
    assert M.parse("fut:gc") == ("fut", "GC") and M.parse(" crypto:btc ") == ("crypto", "BTC")
    assert M.parse("us:aapl") == ("us", "AAPL") and M.parse("us:brk-b") == ("us", "BRK.B")
    for bad in ("", None, "GC", "fut:", "fut:ZZ", "crypto:TON", "crypto:BTCUSDT", "us:", "us:../etc", "cn:600519", "fut:GC;x"):
        assert M.parse(bad) is None, bad
    assert M.describe("fut", "HG")["unit_en"] == "US cents per pound" and M.describe("us", "AAPL")["zh"] == "AAPL"
    assert M.describe("crypto", "DOGE") == {"zh": "狗狗币", "en": "Dogecoin", "unit_zh": "USDT", "unit_en": "USDT"}


def test_sinas_answer_is_read_and_junk_is_not():
    text = '/*<script>location.href=\'//sina.com\';</script>*/\nvar _X=([{"date":"2026-12-04","open":"3758.400","high":"3821.800","low":"3653.600","close":"3820.000","volume":"0","position":"0","s":"0.000"},{"date":"2026-12-07","open":"3820.000","high":"3847.800","low":"3778.000","close":"3794.900","volume":"12"}]);'
    rows = M.sina_rows(text)
    assert rows == [row("2026-12-04", 3758.4, 3821.8, 3653.6, 3820.0, 0.0), row("2026-12-07", 3820.0, 3847.8, 3778.0, 3794.9, 12.0)]
    for junk in ("", None, "var _X=(null);", "var _X=([{broken);", "<html>blocked</html>"):
        assert M.sina_rows(junk) == []


def test_binance_candles_are_dated_by_utc_day():
    ms = lambda d: int(datetime(2026, 12, d, tzinfo=timezone.utc).timestamp() * 1000)  # noqa: E731
    k = [[ms(5), "45500.00", "45937.50", "40832.87", "43078.71", "130651.80", ms(6) - 1, "5697921978.4", 11739772, "0", "0", "0"],
         ["junk"], None,
         [ms(6), "43077.93", "47314.31", "42938.99", "46428.74", "44661.41", ms(7) - 1]]
    assert M.binance_rows(k) == [row("2026-12-05", 45500.0, 45937.5, 40832.87, 43078.71, 130651.8),
                                 row("2026-12-06", 43077.93, 47314.31, 42938.99, 46428.74, 44661.41)]
    assert M.binance_rows(None) == [] and M.binance_rows({"code": -1121}) == []


def test_rows_are_cleaned_before_anything_reads_them():
    rows = [row("2026-12-03", 10, 12, 9, 11, 5), row("2026-12-01", 10, 11, 9, 10, 4), row("2026-12-02", 10, 10.5, 9.5, 0, 9),
            row("2026-12-03", 10.5, 12, 9, 11.5, 6), row("bad", 1, 1, 1, 1), row("2026-12-04", None, None, None, 12, -3),
            row("2026-12-05", 11, 12, 11.5, 14, None)]
    bars, repaired = M.clean_rows(rows)
    assert bars == [["2026-12-01", 10, 11, 9, 10, 4],             # sorted by day
                    ["2026-12-03", 10.5, 12, 9, 11.5, 6],         # sent twice: the later row; the day without a close is gone
                    ["2026-12-04", 12, 12, 12, 12, None],         # only a close: a flat tick, a negative volume is unknown
                    ["2026-12-05", 11, 14, 11, 14, None]]         # the range is widened to hold the close and the open
    assert repaired == []


def test_an_open_outside_its_own_day_is_replaced_not_drawn_as_a_wick():
    rows = [row("2026-12-01", 100, 103, 99, 102),
            row("2026-12-02", 110, 104, 101, 103),               # open above the high, the close before (102) is inside
            row("2026-12-03", 90, 108, 105, 107),                # open below the low, the close before (103) is outside too
            row("2026-12-04", 107, 109, 106, 108)]
    bars, repaired = M.clean_rows(rows, repair_open=True)
    assert [b[1] for b in bars] == [100, 102, 105, 107] and repaired == ["2026-12-02", "2026-12-03"]
    assert [(b[2], b[3]) for b in bars] == [(103, 99), (104, 101), (108, 105), (109, 106)]      # no range was stretched
    stretched, none = M.clean_rows(rows)                         # without the repair the range is widened instead
    assert stretched[1][1:4] == [110, 110, 101] and none == []
    for b in bars:
        assert b[3] <= min(b[1], b[4]) and b[2] >= max(b[1], b[4])


def test_a_volume_of_zero_every_day_means_unknown():
    cme = [row(f"2026-11-{d:02d}", 10, 11, 9, 10, 0) for d in range(1, 29)]
    assert all(b[5] is None for b in M.clean_rows(cme, zero_volume_is_unknown=True)[0])
    assert all(b[5] == 0 for b in M.clean_rows(cme)[0])
    lme = [row(f"2026-11-{d:02d}", 10, 11, 9, 10, 0 if d == 5 else 800 + d) for d in range(1, 29)]
    kept = M.clean_rows(lme, zero_volume_is_unknown=True)[0]
    assert kept[4][5] == 0 and kept[5][5] == 806              # a real series keeps its one quiet day


def test_prices_keep_enough_digits_at_any_level():
    assert M.sig(59750.0) == 59750.0 and M.sig(3794.916) == 3794.916 and M.sig(98765.43219) == 98765.4322
    assert M.sig(0.0501234567) == 0.0501235 and M.sig(0.58721234) == 0.587212 and M.sig(3.4981234) == 3.49812
    assert M.sig(0) == 0.0 and M.sig(None) is None and M.sig(-2.5) == -2.5
    assert M._vol(None) is None and M._vol(84916.0) == 84916 and M._vol(16955.66342) == 16955.66 and M._vol(226714305.4) == 226714305


def test_weeks_and_months_and_whether_the_last_one_is_finished():
    days = [["2026-11-27", 10, 11, 9, 10.5, 100], ["2026-11-30", 10.5, 12, 10, 11.5, 200], ["2026-12-01", 11.5, 13, 11, 12.5, None],
            ["2026-12-02", 12.5, 12.6, 8, 9, 300], ["2026-12-04", 9, 10, 8.5, 9.5, 50]]
    daily, forming = M.aggregate(days, "1d", True, every_day=False)
    assert daily == days and forming is True and daily[0] is not days[0]
    weeks, forming = M.aggregate(days, "1wk", False, every_day=False)
    assert weeks == [["2026-11-27", 10, 11, 9, 10.5, 100, "2026-11-27"], ["2026-11-30", 10.5, 13, 8, 9.5, 550, "2026-12-04"]]
    assert forming is False                                        # Friday done: the next session is another week
    assert M.aggregate(days, "1wk", False, every_day=True)[1] is True      # a market open on Saturday is still in that week
    assert M.aggregate(days[:4], "1wk", False, every_day=False)[1] is True     # Wednesday: Thursday can still come
    assert M.aggregate(days, "1wk", True, every_day=False)[1] is True          # the last day itself is unfinished
    months, forming = M.aggregate(days, "1mo", False, every_day=False)
    assert months == [["2026-11-27", 10, 12, 9, 11.5, 300, "2026-11-30"], ["2026-12-01", 11.5, 13, 8, 9.5, 350, "2026-12-04"]]
    assert forming is True
    assert M.aggregate([["2026-11-30", 1, 1, 1, 1, None]], "1mo", False, every_day=False) == ([["2026-11-30", 1, 1, 1, 1, None, "2026-11-30"]], False)
    assert M.next_day("2026-12-04", every_day=False) == "2026-12-07" and M.next_day("2026-12-04", every_day=True) == "2026-12-05"
    assert M.period_key("2026-12-03", "1wk") == "2026-11-30" and M.period_key("2026-12-03", "1mo") == "2026-12-01"


def test_a_copy_is_kept_and_served_when_the_source_is_silent(store):
    calls = []

    def fetch(answer):
        def run(old):
            calls.append(old)
            return answer
        return run
    rows = [row("2026-12-04", 1, 2, 1, 2)]
    assert M._stored("fut_GC", 900, fetch([]), now=1000) is None            # never had one, nothing came
    got = M._stored("fut_GC", 900, fetch(rows), now=1000)
    assert got == {"at": 1000, "rows": rows} and (store / "desk_fut_GC.json").exists()
    assert M._stored("fut_GC", 900, fetch([row("x", 0, 0, 0, 0)]), now=1500) is got and len(calls) == 2     # young: no fetch
    M._mem.clear()                                                            # after a restart the disk copy is used
    assert M._stored("fut_GC", 900, fetch([]), now=1600)["rows"] == rows and len(calls) == 2
    old = M._stored("fut_GC", 900, fetch([]), now=5000)                       # too old, the source is silent
    assert old["rows"] == rows and old["stale"] is True and calls[-1] == rows
    newer = rows + [row("2026-12-07", 2, 3, 2, 3)]
    assert M._stored("fut_GC", 900, fetch(newer), now=5001) == {"at": 5001, "rows": newer}
    assert json.loads((store / "desk_fut_GC.json").read_text())["rows"] == newer


def test_only_a_few_series_stay_in_memory(store):
    for i in range(12):
        M._stored(f"fut_K{i}", 900, lambda _old: [row("2026-12-04", 1, 1, 1, 1)], now=100)
    assert len(M._mem) == M._MEM_MAX and "fut_K11" in M._mem and "fut_K0" not in M._mem
    assert M._stored("fut_K0", 900, lambda _old: [], now=200)["rows"]          # read back from its file


def test_crypto_asks_only_for_recent_days_once_the_history_is_here(store, monkeypatch):
    asked = []

    def fake(code, since_ms=M.BINANCE_FROM):
        asked.append(since_ms)
        if since_ms == M.BINANCE_FROM:
            return [row("2026-12-01", 1, 1, 1, 1), row("2026-12-02", 2, 2, 2, 2), row("2026-12-03", 3, 3, 3, 3)]
        return [row("2026-12-03", 3, 4, 3, 4), row("2026-12-04", 4, 5, 4, 5)]
    monkeypatch.setattr(M, "fetch_crypto", fake)
    fetch = M._crypto_fetch("BTC")
    first = fetch(None)
    assert [r["date"] for r in first] == ["2026-12-01", "2026-12-02", "2026-12-03"] and asked == [M.BINANCE_FROM]
    joined = fetch(first)
    assert [(r["date"], r["close"]) for r in joined] == [("2026-12-01", 1), ("2026-12-02", 2), ("2026-12-03", 4), ("2026-12-04", 5)]
    assert asked[1] > M.BINANCE_FROM
    monkeypatch.setattr(M, "fetch_crypto", lambda code, since_ms=0: [])
    assert M._crypto_fetch("BTC")(first) == []                                 # silent source: the caller keeps the old copy


def _fut(days=40, last="2026-12-07"):
    out = []
    for i in range(days):
        d = M.date.fromisoformat("2026-10-01") + M.timedelta(days=i)
        if d.weekday() < 5 and d.isoformat() <= last:
            out.append(row(d.isoformat(), 100 + i, 102 + i, 99 + i, 101 + i, 0))
    return out


def test_a_futures_series(store, monkeypatch):
    rows = _fut(70)
    rows[5] = {**rows[5], "open": 999}                                         # one open outside its day
    monkeypatch.setattr(M, "fetch_futures", lambda code, tries=3: rows)
    s = M.series("fut:gc", "1d", now=datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc))        # 03:00 in New York
    assert s["inst"] == "fut:GC" and s["zh"] == "纽约黄金" and s["unit_en"] == "USD per troy ounce" and s["source"] == "Sina"
    assert s["bars"][-1][0] == "2026-12-07" and s["forming"] is True and s["ppy"] == 252.0
    assert s["volume"] is None and s["money_volume"] is False and s["adjusted"] == "none" and s["stale"] is False
    assert s["repaired_opens"] == 1 and s["bars"][5][1] == rows[4]["close"] and s["trimmed"] is False
    assert s["days"] == len(s["bars"]) == len(rows)
    done = M.series("fut:GC", "1d", now=datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc))     # 01:00 on the 8th in New York
    assert done["forming"] is False
    wk = M.series("fut:GC", "1wk", now=datetime(2026, 12, 8, 6, 0, tzinfo=timezone.utc))
    assert wk["ppy"] == 52.0 and wk["forming"] is True and len(wk["bars"][0]) == 7 and wk["bars"][-1][6] == "2026-12-07"
    # the repaired opens are counted in days, so a weekly chart still says out of how many days
    assert wk["repaired_opens"] == 1 and wk["days"] == len(rows) and len(wk["bars"]) < len(rows) / 4
    assert M.stamp(s) == f"{len(s['bars'])}|2026-10-01|2026-12-07|{M.sig(s['bars'][-1][4])}"
    page = M.page_rows(wk)
    assert page[-1][0] == wk["bars"][-1][0] and page[-1][5] is None and page[-1][6] == "2026-12-07"
    json.dumps({**s, "bars": M.page_rows(s)})


def test_a_crypto_series_and_a_stock_series(store, monkeypatch):
    coins = [row((M.date(2026, 9, 1) + M.timedelta(days=i)).isoformat(), 0.05 + i * 1e-4, 0.06 + i * 1e-4, 0.04 + i * 1e-4, 0.0512345678 + i * 1e-4, 1e6 + i)
             for i in range(98)]
    monkeypatch.setattr(M, "fetch_crypto", lambda code, since_ms=M.BINANCE_FROM: coins)
    s = M.series("crypto:doge", "1d", now=datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc))
    assert s["bars"][-1][0] == "2026-12-07" and s["forming"] is True and s["ppy"] == 365.0 and s["source"] == "Binance"
    assert s["volume"] == "coins" and s["money_volume"] is True and s["repaired_opens"] == 0
    assert M.page_rows(s)[0][4] == 0.0512346
    assert M.series("crypto:DOGE", "1d", now=datetime(2026, 12, 8, 0, 0, 1, tzinfo=timezone.utc))["forming"] is False
    mo = M.series("crypto:DOGE", "1mo", now=datetime(2026, 12, 8, 0, 0, 1, tzinfo=timezone.utc))
    assert mo["forming"] is True and [b[0] for b in mo["bars"]] == ["2026-09-01", "2026-10-01", "2026-11-01", "2026-12-01"]

    stock = [{"date": f"2026-11-{d:02d}", "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.5, "volume": 1000.0} for d in range(2, 28) if M.date(2026, 11, d).weekday() < 5]
    stock += [{"date": f"2026-10-{d:02d}", "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.5, "volume": 1000.0} for d in range(1, 31) if M.date(2026, 10, d).weekday() < 5]
    monkeypatch.setattr(M.nq, "daily_history", lambda sym: stock if sym == "AAPL" else [])
    s = M.series("us:aapl", "1d")
    assert s["inst"] == "us:AAPL" and s["forming"] is False and s["volume"] == "shares" and s["money_volume"] is True
    assert s["adjusted"] == "splits" and s["source"] == "Nasdaq" and s["bars"][0][0] == "2026-10-01" and s["unit_en"] == "USD"
    assert M.series("us:NOPE", "1d") is None and M.series("fut:ZZ", "1d") is None and M.series("us:AAPL", "5m") is None

    # A stock listed a few weeks ago (fewer than 30 sessions) has a volume when every session has one
    young = [{"date": f"2026-11-{d:02d}", "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.5, "volume": 1000.0} for d in range(19, 28) if M.date(2026, 11, d).weekday() < 5]
    monkeypatch.setattr(M.nq, "daily_history", lambda sym: young if sym == "NEW" else [])
    s = M.series("us:NEW", "1wk")
    assert len(young) == 7 and s["volume"] == "shares" and s["money_volume"] is True
    young[3]["volume"] = None                                                          # one session unknown: not counted
    assert M.series("us:NEW", "1d")["volume"] is None


def test_a_long_history_is_cut_to_what_the_chart_needs(store, monkeypatch):
    start = M.date(1996, 1, 1)
    rows, i = [], 0
    while len(rows) < M.MAX_BARS + 300:
        d = start + M.timedelta(days=i)
        i += 1
        if d.weekday() < 5:
            rows.append(row(d.isoformat(), 20, 21, 19, 20, 0))
    rows[10] = {**rows[10], "open": 50}                                        # a repaired open that falls off the chart
    rows[-10] = {**rows[-10], "open": 50}
    monkeypatch.setattr(M, "fetch_futures", lambda code, tries=3: rows)
    s = M.series("fut:CL", "1d", now=datetime(2030, 1, 1, tzinfo=timezone.utc))
    assert len(s["bars"]) == M.MAX_BARS and s["trimmed"] is True and s["bars"][0][0] == rows[300]["date"] and s["repaired_opens"] == 1
    assert s["days"] == M.MAX_BARS


def test_nothing_from_the_source_and_no_copy_is_no_series(store, monkeypatch):
    monkeypatch.setattr(M, "fetch_futures", lambda code, tries=3: [])
    assert M.series("fut:GC", "1d") is None
    monkeypatch.setattr(M, "fetch_futures", lambda code, tries=3: [row("2026-12-04", 1, 1, 1, 0)])
    assert M.series("fut:SI", "1d") is None                                    # rows, but none that can be drawn


def test_indicators_on_a_series(store, monkeypatch):
    monkeypatch.setattr(M, "fetch_futures", lambda code, tries=3: _fut(400, last="2027-12-31"))
    s = M.series("fut:GC", "1d", now=datetime(2026, 12, 7, 8, 0, tzinfo=timezone.utc))
    asked = M.lib.parse_request("rsi:14;rsi:14;rsi:9999;rsi:7;macd;obv;dvol;nope;sma:x")
    done, skipped = M.indicators_for(s, asked)
    assert [d["key"] for d in done] == ["rsi:14", "rsi:7", "macd:12,26,9", "sma:20"]          # same thing once; bad numbers fall back
    assert skipped == [{"id": "obv", "reason": "needs_volume"}, {"id": "dvol", "reason": "needs_volume"}, {"id": "nope", "reason": "unknown"}]
    assert all(len(v) == len(s["bars"]) for d in done for v in d["lines"].values())
    many = M.lib.parse_request(";".join(f"sma:{n}" for n in range(5, 25)))
    done, skipped = M.indicators_for(s, many)
    assert len(done) == M.lib.MAX_PER_CALL and skipped == [{"id": "sma", "reason": "too_many"}] * 8

    coins = [row((M.date(2026, 1, 1) + M.timedelta(days=i)).isoformat(), 10 + i * .01, 11 + i * .01, 9 + i * .01, 10.5 + i * .01, 1000 + i) for i in range(300)]
    monkeypatch.setattr(M, "fetch_crypto", lambda code, since_ms=M.BINANCE_FROM: coins)
    c = M.series("crypto:BTC", "1d")
    done, skipped = M.indicators_for(c, M.lib.parse_request("obv;dvol;hv"))
    assert [d["key"] for d in done] == ["obv", "dvol:20", "hv:20"] and skipped == []
    assert M.to_bars(c).ppy == 365.0 and M.to_bars(s).has_volume is False

    monkeypatch.setattr(M, "VOLUME_UNIT", {**M.VOLUME_UNIT})
    lme = [dict(r, volume=500 + i) for i, r in enumerate(_fut(400, last="2027-12-31"))]
    monkeypatch.setattr(M, "fetch_futures", lambda code, tries=3: lme)
    M._mem.clear()
    for f in store.iterdir():
        f.unlink()
    z = M.series("fut:CAD", "1d")
    done, skipped = M.indicators_for(z, M.lib.parse_request("obv;dvol"))
    assert z["volume"] == "contracts" and [d["key"] for d in done] == ["obv"] and skipped == [{"id": "dvol", "reason": "needs_money_volume"}]
