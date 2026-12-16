"""services/nasdaq.py: parsers and the shared figures (EPS, P/E, beta, average volume) from saved Nasdaq
answers in tests/fixtures/nasdaq. No network."""
import json
import pathlib
from datetime import date, timedelta

import pytest

from services import nasdaq as nq

FIX = pathlib.Path(__file__).parent / "fixtures" / "nasdaq"


def fixture(name):
    return json.loads((FIX / f"{name}.json").read_text())["data"]


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """Every test starts with an empty cache, writes no files into backend/data and makes no requests."""
    monkeypatch.setattr(nq, "_mem", {})
    monkeypatch.setattr(nq, "_disk_lru", nq.OrderedDict())
    monkeypatch.setattr(nq, "_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(nq, "asset_class", lambda sym: "stocks")

    def no_network(*a, **kw):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(nq.requests, "get", no_network)


@pytest.mark.parametrize("raw, want", [
    ("$1,234.5", 1234.5), ("-$5", -5.0), ("($0.33)", -0.33), ("(1,200)", -1200.0), ("12.5%", 12.5), ("$143,756(m)", 143756.0), ("--", None),
    ("N/A", None), ("", None), (None, None), (3, 3.0), ("12,640,411.183510", 12640411.18351), (True, None),
])
def test_num(raw, want):
    assert nq.num(raw) == want


@pytest.mark.parametrize("raw, want", [
    ("11/17/2026", "2026-11-17"), ("Nov 12, 2026", "2026-11-12"), ("2026-11-12", "2026-11-12"),
    ("$2.84 (12/27/2025)", "2025-12-27"), ("N/A", None), (None, None),
])
def test_parse_date(raw, want):
    assert nq.parse_date(raw) == want


def test_val_reads_summary_fields():
    s = fixture("summary")["summaryData"]
    assert nq.val(s, "PreviousClose") == "$351.91"
    assert nq.val(s, "Missing") is None


def test_quarterly_results_and_eps_ttm(monkeypatch):
    monkeypatch.setattr(nq, "get", lambda path, params=None, timeout=8: fixture("revenue"))
    monkeypatch.setattr(nq, "daily_history", lambda sym: [{"date": "2026-11-17", "close": 351.91, "volume": 1.0}])
    q = nq.quarterly_results("AAPL")
    assert [x["period_end"] for x in q] == sorted(x["period_end"] for x in q)
    last = q[-1]
    assert last["period_end"] == "2026-09-26" and last["eps"] == 2.1 and last["revenue"] == 114477e6
    assert nq.eps_ttm("AAPL") == pytest.approx(2.84 + 2.01 + 2.03 + 2.10)


def test_negative_eps_in_parentheses(monkeypatch):
    data = {"revenueTable": {"rows": [
        {"value1": "March"}, {"value1": "Revenue", "value2": "$1,381(m)"},
        {"value1": "EPS", "value2": "($0.33) (03/31/2026)"}]}}
    monkeypatch.setattr(nq, "get", lambda path, params=None, timeout=8: data)
    assert nq.quarterly_results("RIVN") == [{"period_end": "2026-03-31", "eps": -0.33, "revenue": 1381e6, "quarter": "March"}]


def test_eps_of_another_share_class_is_refused(monkeypatch):
    rows = [{"period_end": d, "eps": e, "revenue": 1.0} for d, e in
            (("2025-12-31", 13358.0), ("2026-03-31", 7032.0), ("2026-06-30", 17874.0), ("2026-09-30", 15498.0))]
    monkeypatch.setattr(nq, "quarterly_results", lambda sym: rows)
    monkeypatch.setattr(nq, "daily_history", lambda sym: [{"date": "2026-11-17", "close": 576.0, "volume": 1.0}])
    assert nq.eps_ttm("BRK.B") is None                                   # Class A's $53,762 against a $576 price
    monkeypatch.setattr(nq, "daily_history", lambda sym: [{"date": "2026-11-17", "close": 576000.0, "volume": 1.0}])
    assert nq.eps_ttm("BRK.A") == 53762.0


def test_eps_ttm_refuses_a_gap(monkeypatch):
    rows = [{"period_end": d, "eps": 1.0, "revenue": 1.0} for d in ("2025-03-29", "2025-06-28", "2025-12-27", "2026-03-28")]
    monkeypatch.setattr(nq, "quarterly_results", lambda sym: rows)
    assert nq.eps_ttm("X") is None          # September is missing: not four consecutive quarters


def test_pe_ttm():
    assert nq.pe_ttm(352.0, 8.98) == 39.2
    assert nq.pe_ttm(352.0, -1.2) is None and nq.pe_ttm(352.0, None) is None


def _bars(closes, start="2021-01"):
    """One bar on the 15th and one on the 28th of each month, so month ends are the second close."""
    y, m = map(int, start.split("-"))
    out = []
    for c in closes:
        out.append({"date": f"{y:04d}-{m:02d}-15", "close": c * 0.99, "volume": 100.0})
        out.append({"date": f"{y:04d}-{m:02d}-28", "close": c, "volume": 300.0})
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def test_beta_of_a_doubled_market_is_two(monkeypatch):
    import random
    random.seed(1)
    mkt, stk = [100.0], [100.0]
    for _ in range(61):
        r = random.uniform(-0.05, 0.05)
        mkt.append(mkt[-1] * (1 + r))
        stk.append(stk[-1] * (1 + 2 * r))
    hist = {"SPY": _bars(mkt), "X": _bars(stk)}
    monkeypatch.setattr(nq, "daily_history", lambda sym: hist[sym])
    assert nq.beta_5y_monthly("X") == pytest.approx(2.0, abs=0.01)


def test_beta_needs_three_years(monkeypatch):
    hist = {"SPY": _bars([100 + i for i in range(20)]), "X": _bars([50 + i for i in range(20)])}
    monkeypatch.setattr(nq, "daily_history", lambda sym: hist[sym])
    assert nq.beta_5y_monthly("X") is None


def test_avg_volume_and_close_lookup(monkeypatch):
    rows = _bars([10, 11, 12])
    monkeypatch.setattr(nq, "daily_history", lambda sym: rows)
    assert nq.avg_volume("X", 2) == 200
    assert nq.close_on_or_before(rows, "2021-02-20")["date"] == "2021-02-15"
    assert nq.close_on_or_before(rows, "2020-12-31") is None
    assert nq.pct_change(110, 100) == 10.0 and nq.pct_change(None, 100) is None


def test_daily_history_parses_and_sorts(monkeypatch):
    monkeypatch.setattr(nq, "get", lambda path, params=None, timeout=8: fixture("historical"))
    rows = nq.daily_history("AAPL")
    assert rows[0]["date"] < rows[-1]["date"]
    assert rows[-1] == {"date": "2026-11-17", "open": 352.83, "high": 355.36, "low": 349.67, "close": 351.91, "volume": 37407540.0}


def test_dividends_are_put_on_todays_shares(monkeypatch):
    """Nasdaq lists AAPL's dividends as paid (0.82 before the 2020 4-for-1 split); prices are split-adjusted."""
    monkeypatch.setattr(nq, "get", lambda path, params=None, timeout=8: fixture("dividends"))
    monkeypatch.setattr(nq, "corporate_actions", lambda s: {"splits": [{"date": "2020-08-31", "ratio": 4.0}], "dividends": []})
    d = {x["ex_date"]: x for x in nq.dividends("AAPL")}
    assert d["2026-11-12"]["amount"] == 0.27 and d["2026-11-12"]["source"] == "Nasdaq"
    assert d["2020-08-07"]["amount_paid"] == 0.82 and d["2020-08-07"]["amount"] == pytest.approx(0.205)
    assert d["2020-11-06"]["amount"] == pytest.approx(0.205)             # after the split: as paid
    assert min(d) >= (date.today() - timedelta(days=3653)).isoformat()     # ten years
    keys = list(d)
    assert keys == sorted(keys)


def test_dividends_fall_back_to_tencent(monkeypatch):
    monkeypatch.setattr(nq, "get", lambda path, params=None, timeout=8: {"dividends": {"rows": None}})
    monkeypatch.setattr(nq, "corporate_actions", lambda s: {"splits": [], "dividends": [{"ex_date": "2026-09-15", "amount_paid": 0.53}]})
    d = nq.dividends("KO")
    assert d == [{"ex_date": "2026-09-15", "amount_paid": 0.53, "pay_date": None, "record_date": None,
                  "declared_date": None, "amount": 0.53, "source": "Tencent"}]


def test_dividends_need_the_split_records(monkeypatch):
    monkeypatch.setattr(nq, "get", lambda path, params=None, timeout=8: fixture("dividends"))
    monkeypatch.setattr(nq, "corporate_actions", lambda s: None)          # Tencent did not answer
    assert nq.dividends("AAPL") == []
    monkeypatch.setattr(nq, "corporate_actions", lambda s: {"splits": [], "dividends": []})
    assert nq.dividends("AAPL")                                           # not cached: the next call gets them


def test_split_factor_and_suffixes():
    sp = [{"date": "2021-07-20", "ratio": 4.0}, {"date": "2024-06-10", "ratio": 10.0}]
    assert nq.split_factor_after(sp, "2020-01-02") == 40.0
    assert nq.split_factor_after(sp, "2024-06-10") == 1.0 and nq.split_factor_after(sp, "2022-01-03") == 10.0
    assert nq._suffix_order("NASDAQ-GS") == [".OQ", ".N", ".AM"]
    assert nq._suffix_order("NYSE") == [".N", ".OQ", ".AM"]
    assert nq._suffix_order("NYSE Arca")[0] == ".AM" and nq._suffix_order("")[0] == ".OQ"


def test_corporate_actions_from_tencent_notes(monkeypatch):
    rows = [["2020-08-28", "504.05", "499.23", "505.77", "498.31", "46907479"],
            ["2020-08-31", "127.58", "129.04", "131.0", "126.0", "225702688", {"FHcontent": "", "hgcgContent": "每1股拆分成4股"}],
            ["2021-11-30", "55.8", "55.4", "55.9", "55.1", "1", {"FHcontent": "每股分配0.42美元", "hgcgContent": ""}]]
    calls = []
    monkeypatch.setattr(nq, "tencent_code", lambda s: "usX.OQ")
    monkeypatch.setattr(nq, "_tencent_rows", lambda code, a, b, n: calls.append(code) or (rows if len(calls) == 1 else []))
    ca = nq.corporate_actions("X")
    assert ca == {"splits": [{"date": "2020-08-31", "ratio": 4.0}], "dividends": [{"ex_date": "2021-11-30", "amount_paid": 0.42}]}
    assert len(calls) == 2                                                 # two five-year windows


def test_empty_answers_are_not_cached(monkeypatch):
    calls = []
    monkeypatch.setattr(nq, "get", lambda *a, **kw: calls.append(1) or None)
    assert nq.daily_history("AAPL") == [] and nq.daily_history("AAPL") == []
    assert len(calls) == 2


def test_stale_value_is_served_while_one_thread_refreshes(monkeypatch):
    import threading
    clock = [1000.0]
    monkeypatch.setattr(nq.time, "time", lambda: clock[0])
    assert nq.cached("k", 15, lambda: "v1", stale=300) == "v1"
    clock[0] += 60                                        # expired, but within the stale window
    started, release = threading.Event(), threading.Event()

    def slow():
        started.set()
        release.wait(5)
        return "v2"
    assert nq.cached("k", 15, slow, stale=300) == "v1"    # answered at once with the old value
    assert started.wait(5)
    assert nq.cached("k", 15, lambda: "never", stale=300) == "v1"   # refresh already running: no second one
    release.set()
    for _ in range(100):
        if "k" not in nq._inflight:
            break
        threading.Event().wait(0.01)
    clock[0] += 1
    assert nq.cached("k", 15, lambda: "v3", stale=300) == "v2"
    clock[0] += 1000                                      # older than ttl + stale: fetched in line
    assert nq.cached("k", 15, lambda: "v4", stale=300) == "v4"


def test_forward_dividend():
    today = date(2026, 11, 18)
    ko = [{"ex_date": d, "amount": a} for d, a in (("2026-03-13", 0.53), ("2026-06-15", 0.53), ("2026-09-15", 0.53))]
    f = nq.forward_dividend({}, ko, 98.0, today)                       # NYSE: nothing in Nasdaq's summary
    assert f == {"rate": 2.12, "yield": round(2.12 / 98 * 100, 2), "ex_date": "2026-09-15"}
    aapl = {"AnnualizedDividend": {"value": "$1.08"}, "Yield": {"value": "0.31%"}, "ExDividendDate": {"value": "Nov 12, 2026"}}
    assert nq.forward_dividend(aapl, ko, 350.0, today) == {"rate": 1.08, "yield": 0.31, "ex_date": "2026-11-12"}
    stopped = [{"ex_date": d, "amount": 0.125} for d in ("2024-02-06", "2024-05-06", "2024-08-06")]
    assert nq.forward_dividend({}, stopped, 30.0, today)["rate"] is None          # INTC suspended its dividend
    assert nq.forward_dividend({}, [], 30.0, today) == {"rate": None, "yield": None, "ex_date": None}
    future = ko + [{"ex_date": "2026-12-11", "amount": 0.55}]                    # declared, not yet ex
    assert nq.forward_dividend({}, future, 98.0, today)["rate"] == 2.12


def test_disk_backed_values_leave_memory_but_come_back_from_disk(monkeypatch):
    monkeypatch.setattr(nq, "MAX_DISK_IN_MEMORY", 3)
    calls = []

    def fetch(k):
        calls.append(k)
        return [{"date": "2026-11-20", "close": float(k)}]
    for k in range(5):
        nq.cached(f"hist_T{k}", 3600, lambda k=k: fetch(k), disk=True)
    assert len(nq._mem) == 3 and "hist_T0" not in nq._mem          # only the 3 most recent stay in memory
    again = nq.cached("hist_T0", 3600, lambda: fetch(99), disk=True)
    assert again == [{"date": "2026-11-20", "close": 0.0}] and 99 not in calls   # read back from disk, no refetch
    assert nq.cached_history("T1") == [{"date": "2026-11-20", "close": 1.0}]
    nq.cached("live_x", 60, lambda: {"p": 1})                       # memory-only keys are never evicted
    for k in range(5, 9):
        nq.cached(f"hist_T{k}", 3600, lambda k=k: fetch(k), disk=True)
    assert nq.peek("live_x", 60) == {"p": 1}


# ── tickers Nasdaq has no daily table for, and symbols it does not have ──

def test_tencent_rows_are_put_on_todays_shares():
    # NVDA's 10-for-1 split on 2024-06-10, as Tencent's unadjusted K-line notes it (rows: date, open, close, high,
    # low, volume, notes); Nasdaq's adjusted table has 120.888 and 121.79 for these two days
    raw = [["2024-06-07", "1197.70", "1208.88", "1216.92", "1180.22", "41238580.000"],
           ["2024-06-10", "120.37", "121.79", "123.10", "117.01", "314162650.000",
            {"hgcgContent": "每1股拆分成10股", "FHcontent": ""}],
           ["2024-06-11", "121.77", "120.91", "122.87", "118.74", "222551159.000"]]
    bars = nq.split_adjusted_bars(raw)
    assert [b["close"] for b in bars] == [120.888, 121.79, 120.91]
    assert bars[0]["volume"] == 412385800 and bars[0]["open"] == 119.77 and bars[1]["volume"] == 314162650
    assert all(b["source"] == "Tencent" for b in bars) and nq.history_source(bars) == "Tencent"
    # a session that has not settled is left out, as Nasdaq's table leaves it out
    assert [b["date"] for b in nq.split_adjusted_bars(raw, "2024-06-11", settled=False)] == ["2024-06-07", "2024-06-10"]
    assert nq.split_adjusted_bars([["2024-06-12", "x"], []]) == []


def test_an_empty_nasdaq_table_falls_back_to_tencent_but_a_failed_request_does_not(monkeypatch):
    bfb = [{"date": "2026-12-15", "open": 28.75, "high": 28.75, "low": 27.88, "close": 28.02, "volume": 1800076,
            "source": "Tencent"}]
    calls = []
    monkeypatch.setattr(nq, "tencent_daily", lambda sym: calls.append(sym) or bfb)
    # BF.B on 2026-12-16: Nasdaq knows the ticker (info answers) and its historical table is empty
    monkeypatch.setattr(nq, "get", lambda path, params=None, timeout=8: {"symbol": None, "totalRecords": 0, "tradesTable": None})
    assert nq.daily_history("BF.B") == bfb and calls == ["BF.B"]
    monkeypatch.setattr(nq, "get", lambda *a, **kw: None)                      # request failed: retried next time
    assert nq.daily_history("XYZ") == [] and calls == ["BF.B"]
    monkeypatch.setattr(nq, "get", lambda path, params=None, timeout=8: fixture("historical"))
    rows = nq.daily_history("AAPL")
    assert rows and nq.history_source(rows) == "Nasdaq" and "source" not in rows[-1]


_REAL_ASSET_CLASS = nq.asset_class          # the offline fixture replaces it in every test


def test_no_such_symbol_only_when_nasdaq_says_so(monkeypatch):
    missing = {"data": None, "message": None,
               "status": {"rCode": 400, "bCodeMessage": [{"code": 1001, "errorMessage": "Symbol not exists."}]}}
    assert nq.says_no_such_symbol(missing) and not nq.says_no_such_symbol(None) and not nq.says_no_such_symbol({"data": {}})
    monkeypatch.setattr(nq, "asset_class", _REAL_ASSET_CLASS)
    monkeypatch.setattr(nq, "_no_such", {})
    monkeypatch.setattr(nq, "get_answer", lambda path, params=None, timeout=8: missing)
    assert nq.asset_class("NOPEZZ") is None and nq.no_such_symbol("NOPEZZ")
    monkeypatch.setattr(nq, "get_answer", lambda path, params=None, timeout=8: None)      # Nasdaq not reachable
    assert nq.asset_class("AAPL") is None and not nq.no_such_symbol("AAPL")
    monkeypatch.setattr(nq, "get_answer", lambda path, params=None, timeout=8:
                        {"data": {"primaryData": {"lastSalePrice": "$28.12"}}} if params["assetclass"] == "stocks" else missing)
    assert nq.asset_class("NOPEZZ") == "stocks" and not nq.no_such_symbol("NOPEZZ")
