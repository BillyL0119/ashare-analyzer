"""A-share stock routes and their data service (site sweep 2026-12-16):
- Beijing exchange codes (920xxx) take the A-share history; they were sent to the B-share feed, a 404.
- Weekly and monthly bars carry their last trading day, not a period end still to come (2026-12-18, 12-31).
- Search offers only codes a stock page can chart (no bonds, NEEQ companies or delisted stocks).
- A date range with no trading days answers an empty result with a notice, not 25 years of candles;
  From after To is refused.
- The pair analysis answers ja, ko and fr in English, not Chinese.
No network: the feeds are replaced by small samples captured from them."""
import importlib.util
import pathlib
import sys
import types
import urllib.parse

import pytest

import stubs
stubs.stub()

BACKEND = pathlib.Path(__file__).resolve().parent.parent


def _stand_ins():
    """akshare's feed constants, where akshare is not installed (CI, and the stub stubs.stub() puts in its
    place is not a package): the functions tested here never call them."""
    if getattr(sys.modules.get("akshare"), "__file__", None):
        return
    urls = ("hk_js_decode", "zh_sina_a_stock_amount_url", "zh_sina_a_stock_hfq_url", "zh_sina_a_stock_hist_url",
            "zh_sina_a_stock_qfq_url")
    for name, attrs in (("akshare.index", {}), ("akshare.index.cons", {"zh_sina_index_stock_hist_url": ""}),
                        ("akshare.stock", {}), ("akshare.stock.cons", dict.fromkeys(urls, "")),
                        ("akshare.utils", {"demjson": None})):
        if name not in sys.modules:
            m = types.ModuleType(name)
            m.__dict__.update(attrs)
            sys.modules[name] = m


def _load(name, rel):
    """A fresh copy of a backend module under its own name, so other tests' stand-ins for it are left alone."""
    _stand_ins()
    spec = importlib.util.spec_from_file_location(name, BACKEND / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def ss():
    return _load("_cn_stock_service_under_test", "services/stock_service.py")


# ── Beijing exchange vs B shares ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("code", ["200596", "900901", "sz200596", "sh900901", "SZ200002"])
def test_b_shares_are_200_and_900(ss, code):
    assert ss._is_b_share(code)


@pytest.mark.parametrize("code", ["920392", "bj920392", "920185", "600519", "000001", "300750", "688981",
                                  "510300", "159915", "830799", "430047"])
def test_beijing_and_other_codes_are_not_b_shares(ss, code):
    assert not ss._is_b_share(code)


def test_a_beijing_stock_takes_the_a_share_history(ss, monkeypatch):
    pd = pytest.importorskip("pandas", minversion="1.0")
    asked = []

    def a_daily(sym, start, end, adjust):
        asked.append((sym, start, end, adjust))
        return pd.DataFrame({"date": ["2026-12-14", "2026-12-15"], "open": [10.0, 10.1], "high": [10.3, 10.4],
                             "low": [9.9, 10.0], "close": [10.1, 10.16], "volume": [1e5, 2e5],
                             "amount": [1e6, 2e6], "outstanding_share": [1e8, 1e8], "turnover": [0.001, 0.002]})

    def b_daily(*a, **kw):
        raise AssertionError("a Beijing stock is not a B share")
    monkeypatch.setattr(ss, "sina_a_daily", a_daily)
    monkeypatch.setattr(ss, "_fetch_b_share_daily", b_daily)
    df = ss._fetch_stock_history("920392", "daily", "20261201", "20261216", "qfq")
    assert asked == [("bj920392", "20261201", "20261216", "qfq")]
    assert list(df["date"]) == ["2026-12-14", "2026-12-15"] and list(df["close"]) == [10.1, 10.16]


# ── Weekly and monthly bars ──────────────────────────────────────────────────────────────────────

def _daily(pd, days):
    n = len(days)
    return pd.DataFrame({"date": days, "open": [10.0 + i for i in range(n)], "high": [11.0 + i for i in range(n)],
                         "low": [9.0 + i for i in range(n)], "close": [10.5 + i for i in range(n)],
                         "volume": [100.0] * n, "amount": [1000.0] * n, "turnover": [0.5] * n})


def test_weekly_bars_carry_their_last_trading_day(ss):
    pd = pytest.importorskip("pandas", minversion="1.0")
    # Mon 12-07 .. Fri 12-11, then Mon 12-14 and Tue 12-15 (the week is not over: its Friday is 12-18)
    days = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-14", "2026-12-15"]
    out = ss._resample_to_period(_daily(pd, days), "weekly")
    assert list(out["date"]) == ["2026-12-11", "2026-12-15"]
    first, last = out.iloc[0], out.iloc[1]
    assert (first["open"], first["close"], first["high"], first["low"], first["volume"]) == (10.0, 14.5, 15.0, 9.0, 500.0)
    assert (last["open"], last["close"], last["volume"]) == (15.0, 16.5, 200.0)
    assert round(last["pct_change"], 6) == round((16.5 / 14.5 - 1) * 100, 6)


def test_monthly_bars_carry_their_last_trading_day(ss):
    pd = pytest.importorskip("pandas", minversion="1.0")
    # October 2026 ends on a Saturday (last session Fri 10-30); December is still running (last session 12-15)
    days = ["2026-10-29", "2026-10-30", "2026-11-27", "2026-11-30", "2026-12-14", "2026-12-15"]
    out = ss._resample_to_period(_daily(pd, days), "monthly")
    assert list(out["date"]) == ["2026-10-30", "2026-11-30", "2026-12-15"]


def test_weeks_without_trading_leave_no_bar(ss):
    pd = pytest.importorskip("pandas", minversion="1.0")
    days = ["2026-09-28", "2026-09-30", "2026-10-09"]          # National Day week: no session from 10-01 to 10-08
    out = ss._resample_to_period(_daily(pd, days), "weekly")
    assert list(out["date"]) == ["2026-09-30", "2026-10-09"]


# ── Search ───────────────────────────────────────────────────────────────────────────────────────

# /api/suggest/get?input=7203 (Eastmoney, 2026-12-16), trimmed to the fields the code reads
EASTMONEY_7203 = [
    {"Code": "7203", "Name": "丰田汽车", "MktNum": "176", "Classify": "JPX"},
    {"Code": "872038", "Name": "帮实科技", "MktNum": "0", "Classify": "NEEQ"},        # NEEQ (三板), not listed
    {"Code": "197203", "Name": "江西2413", "MktNum": "0", "Classify": "Bond"},        # local-government bond
    {"Code": "237203", "Name": "26安徽56", "MktNum": "1", "Classify": "Bond"},
    {"Code": "567203", "Name": "河南2671", "MktNum": "0", "Classify": "Bond"},
    {"Code": "007203", "Name": "银河新动能混合A", "MktNum": "150", "Classify": "OTCFUND"},
]
# codes the stock pages do chart, from other Eastmoney answers the same day
EASTMONEY_SERVED = [
    {"Code": "600519", "Name": "贵州茅台", "MktNum": "1", "Classify": "AStock"},
    {"Code": "920392", "Name": "佳合科技", "MktNum": "0", "Classify": "NEEQ"},        # Beijing exchange (京A)
    {"Code": "900901", "Name": "云赛B股", "MktNum": "1", "Classify": "BStock"},
    {"Code": "200596", "Name": "古井贡B", "MktNum": "0", "Classify": "BStock"},
    {"Code": "510300", "Name": "沪深300ETF华泰柏瑞", "MktNum": "1", "Classify": "Fund"},
    {"Code": "161725", "Name": "白酒基金LOF", "MktNum": "0", "Classify": "Fund"},
    {"Code": "180107", "Name": "平安西安高科产业园REIT", "MktNum": "0", "Classify": "Fund"},
    {"Code": "127030", "Name": "盛虹转债", "MktNum": "0", "Classify": "Bond"},        # convertibles chart
]
EASTMONEY_DEAD = [
    {"Code": "110081", "Name": "闻泰转债", "MktNum": "1", "Classify": "Bond"},        # charts, but _is_index has always
    # left Shanghai codes outside 6/5/9 out of search (unchanged here)
    {"Code": "127001", "Name": "14电投02", "MktNum": "1", "Classify": "Bond"},        # Shanghai corporate bond
    {"Code": "831230", "Name": "双申医疗", "MktNum": "0", "Classify": "NEEQ"},
    {"Code": "000300", "Name": "沪深300", "MktNum": "1", "Classify": "Index"},
]


class _Response:
    def __init__(self, text="", data=None):
        self.text, self._data, self.encoding = text, data, None

    def json(self):
        return self._data


def _requests(answer):
    return types.SimpleNamespace(get=lambda *a, **kw: answer, utils=types.SimpleNamespace(quote=urllib.parse.quote))


def test_eastmoney_search_drops_bonds_neeq_and_other_markets(ss, monkeypatch):
    monkeypatch.setattr(ss, "requests", _requests(_Response(data={"QuotationCodeTable": {"Data": EASTMONEY_7203}})))
    assert ss._search_via_eastmoney("7203") == []


def test_eastmoney_search_keeps_every_code_a_page_can_chart(ss, monkeypatch):
    rows = EASTMONEY_SERVED + EASTMONEY_DEAD
    monkeypatch.setattr(ss, "requests", _requests(_Response(data={"QuotationCodeTable": {"Data": rows}})))
    assert [r["code"] for r in ss._search_via_eastmoney("x")] == [r["Code"] for r in EASTMONEY_SERVED]


# suggest3.sinajs.cn/suggest/type=11,12 answers (2026-12-16), several queries in one
SINA = ('var suggestdata="sh600087,11,600087,sh600087,退市长油,,退市长油,99,0,,,,;'
        'bj920392,11,920392,bj920392,佳合科技,,佳合科技,99,1,,,,;'
        'sz399303,11,399303,sz399303,国证2000,,国证2000,99,1,,,,;'
        '古井贡B,12,200596,sz200596,古井贡B,,古井贡B,99,1,ESG,,,;'
        'sh900933,12,900933,sh900933,华新B股,,华新B股,99,0,,,,;'
        '中国平安,11,601318,sh601318,中国平安,,中国平安,99,1,ESG,,,";')


def test_sina_search_drops_indices_and_delisted_stocks(ss, monkeypatch):
    monkeypatch.setattr(ss, "requests", _requests(_Response(text=SINA)))
    assert [r["code"] for r in ss._search_via_sina("x")] == ["920392", "200596", "601318"]


@pytest.mark.parametrize("sym,ok", [("sh600519", True), ("sh688981", True), ("sz000001", True), ("sz300750", True),
                                    ("bj920392", True), ("sh900901", True), ("sz200596", True), ("sh510300", True),
                                    ("sz159915", True), ("sz161725", True), ("sz180107", True), ("sh508036", True),
                                    ("sh110081", True), ("sh118005", True), ("sz127030", True), ("sz123107", True),
                                    ("bj872038", False), ("bj430047", False), ("sz197203", False), ("sz567203", False),
                                    ("sh237203", False), ("sh127001", False), ("sz112801", False), ("sh000300", False),
                                    ("sz399001", False)])
def test_has_page(ss, sym, ok):
    assert ss._has_page(sym) is ok


# ── The history route: empty and reversed ranges ────────────────────────────────────────────────

@pytest.fixture
def route(ss, monkeypatch):
    pytest.importorskip("pandas", minversion="1.0")
    pytest.importorskip("pydantic")
    pytest.importorskip("scipy")
    monkeypatch.setitem(sys.modules, "services.stock_service", ss)    # what routers/stocks.py imports from
    mod = _load("_cn_stocks_router_under_test", "routers/stocks.py")
    monkeypatch.setattr(mod, "get_stock_name", lambda symbol: "贵州茅台")
    monkeypatch.setattr(mod, "get_realtime_quote", lambda symbol: None)
    return mod


def _history(pd, start="2001-08-27", end="2026-12-11"):
    """Weekday bars from start to end, as get_stock_history returns them."""
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range(start, end)]
    frame = _daily(pd, days)
    frame["close"] = [100.0 + (i % 50) for i in range(len(days))]
    frame["pct_change"] = 0.0
    return frame


def _feed(pd, full):
    """get_stock_history over a whole history: the bars between the two dates (None when there are none)."""
    asked = []

    def get(symbol, period, start, end, adjust):
        asked.append((start, end))
        lo, hi = f"{start[:4]}-{start[4:6]}-{start[6:]}", f"{end[:4]}-{end[4:6]}-{end[6:]}"
        part = full[(full["date"] >= lo) & (full["date"] <= hi)].reset_index(drop=True)
        return None if part.empty else part
    return get, asked


def test_a_weekend_range_answers_no_trading_days(route, monkeypatch):
    import pandas as pd
    get, asked = _feed(pd, _history(pd, end="2026-12-15"))
    monkeypatch.setattr(route, "get_stock_history", get)
    res = route.stock_history("600519", period="daily", start_date="20261213", end_date="20261213", adjust="qfq")
    assert res.candles == [] and res.ma == [] and res.macd == [] and res.rsi == []
    assert res.notice == "no_trading_days" and res.first_date == "2001-08-27" and res.last_date == "2026-12-15"
    assert res.name == "贵州茅台" and res.symbol == "600519"


def test_a_range_before_the_listing_answers_no_trading_days(route, monkeypatch):
    import pandas as pd
    get, _ = _feed(pd, _history(pd, start="2021-06-01", end="2026-12-15"))
    monkeypatch.setattr(route, "get_stock_history", get)
    res = route.stock_history("600519", period="weekly", start_date="20200101", end_date="20201231", adjust="qfq")
    assert res.candles == [] and res.notice == "no_trading_days" and res.first_date == "2021-06-01"


def test_todays_live_bar_fills_a_range_of_today(route, monkeypatch):
    import pandas as pd
    get, _ = _feed(pd, _history(pd, end="2026-12-15"))           # the daily feed does not have today yet
    monkeypatch.setattr(route, "get_stock_history", get)
    monkeypatch.setattr(route, "get_realtime_quote", lambda symbol: {
        "time": "20261216143000", "volume": 2e6, "open": 101.0, "price": 102.0, "high": 103.0, "low": 100.5,
        "amount": 2e8, "turnover": 0.3})
    res = route.stock_history("600519", period="daily", start_date="20261216", end_date="20261216", adjust="qfq")
    assert [c.date for c in res.candles] == ["2026-12-16"] and res.candles[0].close == 102.0
    assert res.notice is None and res.first_date is None and res.last_date is None


def test_a_stock_that_stopped_trading_shows_its_last_year_with_a_notice(route, monkeypatch):
    import pandas as pd
    get, _ = _feed(pd, _history(pd, start="2004-01-02", end="2014-06-20"))   # delisted in 2014
    monkeypatch.setattr(route, "get_stock_history", get)
    res = route.stock_history("200002", period="daily", start_date="20251216", end_date="20261216", adjust="qfq")
    assert res.notice == "last_trade" and res.last_date == "2014-06-20"
    assert res.candles[-1].date == "2014-06-20" and res.candles[0].date >= "2013-06-20"
    assert 250 <= len(res.candles) <= 262                       # a year of bars, not the whole history


def test_a_normal_range_is_unchanged(route, monkeypatch):
    import pandas as pd
    get, asked = _feed(pd, _history(pd, end="2026-12-15"))
    monkeypatch.setattr(route, "get_stock_history", get)
    res = route.stock_history("600519", period="daily", start_date="20261201", end_date="20261215", adjust="qfq")
    assert [c.date for c in res.candles][:2] == ["2026-12-01", "2026-12-02"] and res.candles[-1].date == "2026-12-15"
    assert res.notice is None and asked == [("20261201", "20261215")]       # one fetch, no look at the whole history


def test_from_after_to_is_refused(route, monkeypatch):
    def never(*a, **kw):
        raise AssertionError("no history is fetched for a reversed range")
    monkeypatch.setattr(route, "get_stock_history", never)
    with pytest.raises(route.HTTPException) as e:
        route.stock_history("600519", period="daily", start_date="20261210", end_date="20261205", adjust="qfq")
    assert e.value.status_code == 400


def test_a_code_without_any_history_is_still_a_404(route, monkeypatch):
    monkeypatch.setattr(route, "get_stock_history", lambda *a, **kw: None)
    with pytest.raises(route.HTTPException) as e:
        route.stock_history("999999", period="daily", start_date="20251216", end_date="20261216", adjust="qfq")
    assert e.value.status_code == 404


# ── Pair analysis language ───────────────────────────────────────────────────────────────────────

@pytest.fixture(scope="module")
def analysis():
    return _load("_analysis_service_under_test", "services/analysis_service.py")


def _two_bottoms():
    """60 closes with two equal lows and two equal highs (a double bottom and a double top)."""
    import math
    return [15 - 5 * math.cos(2 * math.pi * i / 20) for i in range(60)]


@pytest.mark.parametrize("lang", ["en", "ja", "ko", "fr"])
def test_trend_and_patterns_are_english_outside_chinese(analysis, lang):
    assert analysis._detect_trend([10.0 + i for i in range(30)], lang) == "Uptrend"
    pats = analysis._detect_patterns(_two_bottoms(), lang)
    assert pats and all(p.isascii() for p in pats)


def test_trend_and_patterns_are_chinese_in_chinese(analysis):
    assert analysis._detect_trend([10.0 + i for i in range(30)], "zh") == "上升趋势"
    assert "双底形态" in analysis._detect_patterns(_two_bottoms(), "zh")


@pytest.mark.parametrize("lang,head", [("zh", "【相关性分析】"), ("en", "[Correlation Analysis]"),
                                       ("ja", "[Correlation Analysis]"), ("ko", "[Correlation Analysis]"),
                                       ("fr", "[Correlation Analysis]")])
def test_pair_interpretation_language(analysis, lang, head):
    pd = pytest.importorskip("pandas", minversion="1.0")
    days = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-01-05", periods=60)]
    a = pd.DataFrame({"date": days, "close": _two_bottoms(), "volume": [1.0] * 60})
    b = pd.DataFrame({"date": days, "close": [20 + i * 0.1 for i in range(60)], "volume": [1.0] * 60})
    res = analysis.analyze_pair(a, "A", b, "B", lang=lang)
    assert res["interpretation"].startswith(head)
    if lang != "zh":
        assert res["stock1"]["trend"].isascii() and res["stock2"]["trend"].isascii()


@pytest.mark.parametrize("lang", ["ja", "fr"])
def test_pair_short_overlap_message_is_english_outside_chinese(analysis, lang):
    pd = pytest.importorskip("pandas", minversion="1.0")
    a = pd.DataFrame({"date": ["2026-12-14", "2026-12-15"], "close": [1.0, 1.1], "volume": [1.0, 1.0]})
    assert analysis.analyze_pair(a, "A", a, "B", lang=lang)["error"].startswith("Insufficient shared trading days")
