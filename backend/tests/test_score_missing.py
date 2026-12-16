"""Stock score (/api/stock/score): a part with no data behind it is marked missing and counts neither for nor against
the stock. It used to get a made-up middle score (news "neutral" without any news read, PE 7/15 without a P/E,
technicals 15/30 for a two-week-old listing), too little data now gives no grade, and unknown symbols answer 404
instead of a placeholder grade. The iOS app decodes the answer strictly: its fields keep their types. No network."""
import importlib
import sys
import threading
import time
import types
from datetime import date

import pytest

import stubs
stubs.stub()

try:
    importlib.import_module("services.stock_service")      # the real one where its dependencies are installed
except ImportError:                  # CI installs only pytest and numpy (the stand-in of test_etf_routes)
    fake = types.ModuleType("services.stock_service")
    fake.sina_a_daily = fake.sina_index_daily = fake.get_stock_history = lambda *a, **kw: None
    fake._is_fund = lambda code: code.lstrip("shszbj").startswith(("5", "1"))
    fake._get_sina_symbol = lambda code: code
    sys.modules["services.stock_service"] = fake

from routers import score  # noqa: E402
from services import nasdaq  # noqa: E402

stock_service = sys.modules["services.stock_service"]


def _news(pos, neu, neg):
    """A news answer in the shape routers/news.py sends: "overall" has the counts, no label (only items have one)."""
    n = pos + neu + neg
    return {"symbol": "X", "stock_name": "X", "news": [{"title": f"t{i}"} for i in range(n)],
            "overall": {"positive_count": pos, "neutral_count": neu, "negative_count": neg,
                        "sentiment_score": round((pos - neg) / n, 3) if n else 0.0, "ai_summary": "..."}}


EMPTY_NEWS = _news(0, 0, 0)


def _part(dim, s, mx):
    return {"dim": dim, "dim_zh": dim, "score": s, "max": mx, "note_zh": "", "note_en": ""}


def _complete(**over):
    parts = {
        "technical": [_part("trend", 10, 10), _part("rsi", 5, 10), _part("macd", 10, 10)],
        "fundamental": [_part("pe", 12, 15), _part("pb", 8, 10), _part("roe", 9, 10), _part("revenue", 4, 5)],
        "sentiment": [_part("volume", 5, 8), _part("news", 4, 7)],
        "risk": [_part("volatility", 5, 8), _part("drawdown", 4, 7)],
    }
    parts.update(over)
    return parts


def test_complete_data_scores_as_before():
    out = score._assemble("AAPL", _complete())
    assert (out["total"], out["grade"], out["graded"], out["assessed"], out["missing"]) == (76, "B+", True, 100, [])
    assert out["summary_zh"] == "综合评级 B+（较好），总分 76/100。主要特点：技术面强势、基本面扎实。建议结合市场行情综合决策。"
    assert out["dimensions"]["fundamental"] == {"score": 33, "max": 40, "details": _complete()["fundamental"]}
    # the fields the iOS app decodes, with their types
    assert isinstance(out["symbol"], str) and isinstance(out["total"], (int, float)) and isinstance(out["grade"], str)
    for dim in out["dimensions"].values():
        assert isinstance(dim["score"], (int, float)) and isinstance(dim["max"], (int, float))
        for d in dim["details"]:
            assert {"dim", "dim_zh", "score", "max", "note_zh", "note_en"} <= set(d)


def test_parts_without_data_are_left_out_of_the_total():
    news = score._missing("news", "新闻情绪", 7, "最近没有读过这只股票的新闻", "No recent news")
    out = score._assemble("AAPL", _complete(sentiment=[_part("volume", 5, 8), news]))
    assert out["assessed"] == 93 and out["missing"] == ["news"]
    assert out["total"] == round(72 * 100 / 93)            # 77: neither a free 4 of 7 nor a 0 of 7
    assert out["graded"] is True and out["grade"] == "B+"
    assert out["summary_zh"].endswith("有 7 分的指标暂无数据，不计入总分。")
    assert "Parts worth 7 of the 100 points have no data" in out["summary_en"]
    assert out["dimensions"]["sentiment"]["max"] == 8


def test_too_little_data_gives_no_grade():
    # a stock listed 18 trading days ago with no company figures yet (ANT on 2026-12-16)
    _, tech = score._tech([100.0 + i for i in range(18)])
    fund = [score._missing(k, k, w, "", "") for k, w in (("pe", 15), ("pb", 10), ("roe", 10), ("revenue", 5))]
    closes = [100.0 + i for i in range(18)]
    _, sent = score._sentiment(score._volume_detail(closes, [1e6] * 18), score._news_detail(EMPTY_NEWS))
    _, risk = score._risk(closes)
    out = score._assemble("ANT", {"technical": tech, "fundamental": fund, "sentiment": sent, "risk": risk})
    assert out["graded"] is False and out["grade"] == "—"
    assert out["assessed"] == 8 + 15
    assert out["missing"] == ["technical", "pe", "pb", "roe", "revenue", "news"]
    assert out["summary_en"] == "Not enough data for a rating: only 23 of the 100 points have data behind them."
    assert isinstance(out["total"], int)                    # still a number for the iOS app


def test_short_histories_are_missing_not_low():
    total, details = score._tech([10.0] * 18)
    assert total == 0 and details[0]["missing"] and details[0]["weight"] == 30 and details[0]["max"] == 0
    assert "18" in details[0]["note_en"]
    _, details = score._tech([10.0 + (i % 4) for i in range(25)])
    assert [d["dim"] for d in details] == ["trend", "rsi", "macd"] and details[2]["missing"]
    assert score._risk([10.0] * 9)[1][0]["missing"]
    assert score._volume_detail([1.0] * 4, [1.0] * 4)["missing"]


def test_a_dimension_with_little_data_speaks_for_no_strength_or_warning():
    # only the P/B of the fundamentals: 10 of its 40 points, under half
    fund = [score._missing("pe", "pe", 15, "", ""), _part("pb", 10, 10), score._missing("roe", "roe", 10, "", ""),
            score._missing("revenue", "revenue", 5, "", "")]
    out = score._assemble("X", _complete(fundamental=fund))
    assert "基本面" not in out["summary_zh"]


def test_news_part_is_scored_from_the_counts_the_news_route_sends():
    # the news route's "overall" has never had a "label": reading one left the news part missing for every stock
    ko = score._news_detail(_news(0, 15, 0))                 # KO on 2026-12-16: 15 neutral headlines
    assert (ko["score"], ko["max"], ko.get("missing")) == (4, 7, None)
    assert ko["note_en"] == "Neutral news sentiment (15 recent headlines: 0 positive, 15 neutral, 0 negative)"
    assert ko["note_zh"] == "新闻舆情中性（最近 15 条新闻：正面 0、中性 15、负面 0）"
    assert score._news_detail(_news(3, 13, 0))["score"] == 7          # 600519: 3 positive, none negative
    assert score._news_detail(_news(1, 5, 4))["score"] == 1
    assert score._news_detail(_news(2, 5, 2))["score"] == 4
    empty = score._news_detail(EMPTY_NEWS)                   # no headline at all: the only "no data" case
    assert empty["missing"] and empty["weight"] == 7 and empty["max"] == 0
    assert empty["note_en"] == "No recent news found for this stock: news sentiment not scored"
    assert score._news_detail(None)["missing"]


def test_the_news_tone_is_the_one_the_news_tab_states():
    """The score reads the counts with the rule of the tab's own summary sentence, so they never disagree."""
    news = importlib.import_module("routers.news")
    for pos, neu, neg in ((0, 15, 0), (3, 13, 0), (1, 14, 0), (0, 10, 1), (2, 0, 2), (5, 1, 7)):
        overall = _news(pos, neu, neg)["overall"]
        sentence = news._count_summary(overall, "en")
        word = "positive" if "leans positive" in sentence else "negative" if "leans negative" in sentence else "neutral"
        assert score.news_tone(overall) == word, (pos, neu, neg, sentence)
    assert score.news_tone(EMPTY_NEWS["overall"]) is None and news._count_summary(EMPTY_NEWS["overall"], "en") == ""


def test_the_score_reads_the_news_tab_cache_or_loads_the_news(monkeypatch):
    news = importlib.import_module("routers.news")
    now = time.time()
    monkeypatch.setattr(news, "_result_cache", {
        "AAPL_us": (now - 60, _news(4, 10, 1)),
        "TSLA_us": (now - 7 * 3600, _news(0, 3, 9)),                       # older than six hours: not used
        "pep_us": (now - 60, _news(0, 15, 0)),                             # the page sent the ticker in lower case
    })
    loads = []
    monkeypatch.setattr(news, "_get_news_base", lambda s, m: (loads.append((s, m)), _news(1, 2, 0))[1])
    assert score._news_answer("AAPL", "us")["overall"]["positive_count"] == 4 and loads == []
    assert score._news_answer("PEP", "us")["overall"]["neutral_count"] == 15 and loads == []
    # nobody read the stock's news lately: the score loads it through the news route (which keeps it for the tab)
    assert score._news_answer("TSLA", "us")["overall"]["positive_count"] == 1 and loads == [("TSLA", "us")]
    assert score._news_answer("600519", "cn")["overall"]["positive_count"] == 1 and loads[-1] == ("600519", "cn")


def _stub_data(monkeypatch, closes=None, fund=None, news=None):
    """A US score's sources without network: a year of prices, company figures, the news answer."""
    closes = [100 * 1.001 ** i + (i % 3) for i in range(252)] if closes is None else closes
    monkeypatch.setattr(score, "_us_prices", lambda s: (list(closes), [1e6 + (i % 7) * 1e4 for i in range(len(closes))]))
    monkeypatch.setattr(score, "_fundamental_us", lambda s: fund or (21, [_part("pe", 8, 15), _part("pb", 5, 10),
                                                                          _part("roe", 7, 10), _part("revenue", 1, 5)]))
    monkeypatch.setattr(score, "_news_answer", news or (lambda s, m: _news(0, 15, 0)))
    monkeypatch.setitem(sys.modules, "yfinance", None)                    # no fallback, no network
    monkeypatch.setattr(score, "_cache", {})
    monkeypatch.setattr(score, "_news_jobs", {})


def test_a_score_has_its_news_part_when_the_stock_has_news(monkeypatch):
    _stub_data(monkeypatch)
    out = score.get_score("KO")
    assert out["missing"] == [] and out["assessed"] == 100
    news_part = out["dimensions"]["sentiment"]["details"][1]
    assert (news_part["dim"], news_part["score"], news_part["max"]) == ("news", 4, 7)


def test_news_that_comes_in_after_the_wait_is_taken_by_the_cached_score(monkeypatch):
    """The app asks for the news and the score together; a news load that outlasts the score's wait goes on and fills
    the news tab's cache, and the cached score then takes the news part instead of keeping "no data" for an hour."""
    news = importlib.import_module("routers.news")
    monkeypatch.setattr(news, "_result_cache", {})
    release = threading.Event()

    def slow_load(symbol, market):
        release.wait(5)
        news._result_cache[f"{symbol}_{market}"] = (time.time(), _news(5, 9, 1))
        return news._result_cache[f"{symbol}_{market}"][1]
    _stub_data(monkeypatch, news=slow_load)
    monkeypatch.setattr(score, "_NEWS_WAIT", 0.2)
    first = score.get_score("PEP")
    assert first["missing"] == ["news"] and first["assessed"] == 93
    pending = first["dimensions"]["sentiment"]["details"][1]
    assert pending["missing"] and "still being read" in pending["note_en"]
    assert score.get_score("PEP") is first                     # nothing new yet: the same cached answer
    release.set()
    for _ in range(50):
        if "PEP_us" in news._result_cache:
            break
        time.sleep(0.02)
    second = score.get_score("PEP")
    assert second["missing"] == [] and second["assessed"] == 100
    assert second["dimensions"]["sentiment"]["details"][1]["score"] == 7
    assert second["dimensions"]["technical"] == first["dimensions"]["technical"]    # the rest as computed
    assert second["total"] == sum(d["score"] for d in first["dimensions"].values()) + 7     # out of all 100 points
    assert score.get_score("PEP") is score._cache["PEP"][1] and score._cache["PEP"][1] == second


def test_a_news_load_that_fails_says_so(monkeypatch):
    def broken(symbol, market):
        raise RuntimeError("Eastmoney down")
    _stub_data(monkeypatch, news=broken)
    out = score.get_score("PEP")
    part = out["dimensions"]["sentiment"]["details"][1]
    assert out["missing"] == ["news"] and part["note_en"] == "The stock's news could not be read just now: news sentiment not scored"


def test_news_that_comes_in_empty_replaces_still_being_read(monkeypatch):
    """A load that outlasts the score's wait and finds no headline: the cached score says so, not "still being
    read, check back shortly" for the rest of its hour."""
    news = importlib.import_module("routers.news")
    monkeypatch.setattr(news, "_result_cache", {})
    release = threading.Event()

    def slow_empty(symbol, market):
        release.wait(5)
        news._result_cache[f"{symbol}_{market}"] = (time.time(), EMPTY_NEWS)
        return EMPTY_NEWS
    _stub_data(monkeypatch, news=slow_empty)
    monkeypatch.setattr(score, "_NEWS_WAIT", 0.2)
    first = score.get_score("SPY")
    assert "still being read" in first["dimensions"]["sentiment"]["details"][1]["note_en"]
    release.set()
    for _ in range(50):
        if "SPY_us" in news._result_cache:
            break
        time.sleep(0.02)
    second = score.get_score("SPY")
    assert second["missing"] == ["news"] and second["assessed"] == 93 and second["total"] == first["total"]
    assert second["dimensions"]["sentiment"]["details"][1]["note_en"] == \
        "No recent news found for this stock: news sentiment not scored"
    assert score.get_score("SPY") is second                    # nothing changes after that


@pytest.mark.parametrize("outcome, note", [
    ("fails", "The stock's news could not be read just now: news sentiment not scored"),
    ("empty", "No recent news found for this stock: news sentiment not scored"),          # gone from the tab's cache
    ("headlines", "Negative news sentiment (6 recent headlines: 1 positive, 1 neutral, 4 negative)")])
def test_the_cached_score_takes_the_outcome_of_its_own_late_news_load(monkeypatch, outcome, note):
    news = importlib.import_module("routers.news")
    monkeypatch.setattr(news, "_result_cache", {})
    release = threading.Event()

    def late(symbol, market):
        release.wait(5)
        if outcome == "fails":
            raise RuntimeError("Nasdaq down")
        return EMPTY_NEWS if outcome == "empty" else _news(1, 1, 4)     # the news tab's cache is left empty
    _stub_data(monkeypatch, news=late)
    monkeypatch.setattr(score, "_NEWS_WAIT", 0.2)
    first = score.get_score("SPY")
    assert "still being read" in first["dimensions"]["sentiment"]["details"][1]["note_en"]
    release.set()
    for _ in range(50):
        if score._news_jobs["SPY"].done():
            break
        time.sleep(0.02)
    second = score.get_score("SPY")
    assert second["dimensions"]["sentiment"]["details"][1]["note_en"] == note
    assert second["missing"] == ([] if outcome == "headlines" else ["news"]) and score._news_jobs == {}
    assert score.get_score("SPY") is second


def test_an_empty_news_answer_counts_only_while_the_news_tab_keeps_it(monkeypatch):
    """The news tab keeps an empty US answer for a minute (Nasdaq late, or nothing found): the score takes it for
    that minute, not for six hours. Nasdaq too late is not "no news"."""
    news = importlib.import_module("routers.news")
    now = time.time()
    late = dict(EMPTY_NEWS, _partial=True)
    monkeypatch.setattr(news, "_result_cache", {
        "SPY_us": (now - news._RESULT_TTL + 30, EMPTY_NEWS),           # stored 30 s ago, kept for a minute
        "IWM_us": (now - news._RESULT_TTL - 1, EMPTY_NEWS),            # stored more than a minute ago
        "QQQ_us": (now - news._RESULT_TTL + 30, late),
        "KO_us": (now - 5 * 3600, _news(0, 15, 0)),                    # headlines: used for six hours
    })
    assert score._cached_news("SPY", "us") is EMPTY_NEWS and score._cached_news("IWM", "us") is None
    assert score._cached_news("KO", "us")["overall"]["neutral_count"] == 15
    part = score._news_detail(score._cached_news("QQQ", "us"))
    assert part["missing"] and part["note_en"] == "The stock's news could not be read just now: news sentiment not scored"


def test_annual_roe_for_a_shares():
    y = date.today().year
    points = [{"date": f"{y - 1}-09-30", "value": 25.59}, {"date": f"{y - 1}-12-31", "value": 36.99},
              {"date": f"{y}-09-30", "value": 25.4}]
    assert score.cn_annual_roe(points, y) == (36.99, y - 1)                # the year to date is not a year
    assert score.cn_annual_roe([{"date": f"{y - 3}-12-31", "value": 30.0}], y) == (None, None)
    assert score.cn_annual_roe([], y) == (None, None)


def test_a_share_fundamentals_come_from_the_quote_and_the_financial_tab(monkeypatch):
    y = date.today().year
    monkeypatch.setattr(stock_service, "tencent_quotes", lambda codes: {"600519": {"pe": 21.3, "pb": 7.2}},
                        raising=False)
    fin = types.ModuleType("routers.financial")
    fin.financial_analysis = lambda s: {
        "history": {"roe": [{"date": f"{y - 1}-12-31", "value": 33.6}, {"date": f"{y}-09-30", "value": 25.4}]},
        "growth": {"revenue_growth": {"value": 1.96, "yoy": None, "date": f"{y}-09-30"}}}
    monkeypatch.setitem(sys.modules, "routers.financial", fin)
    total, details = score._fundamental_cn("600519")
    by = {d["dim"]: d for d in details}
    assert (by["pe"]["score"], by["pb"]["score"], by["roe"]["score"], by["revenue"]["score"]) == (8, 2, 10, 1)
    assert total == 21
    assert by["roe"]["note_en"] == f"ROE=33.6% ({y - 1} full year), strong"
    assert by["revenue"]["note_en"] == f"Revenue growth=2.0% (year to {y}-09-30), stagnant"


def _bars(n, start=100.0):
    return [{"date": f"d{i:03d}", "close": start * 1.001 ** i + (i % 3), "volume": 1e6 + (i % 7) * 1e4}
            for i in range(n)]


def test_an_etf_is_scored_on_its_prices(monkeypatch):
    """SPY, QQQ: Nasdaq answers "Symbol not exists" for an ETF under the stock class, which the score asked under
    and took for an unknown symbol (404). The shared daily bars ask under the ETF class."""
    monkeypatch.setattr(nasdaq, "daily_history", lambda s: _bars(2513) if s == "SPY" else [])
    monkeypatch.setattr(nasdaq, "asset_class", lambda s: "etf" if s == "SPY" else pytest.fail("asked for " + s))
    # Nasdaq's financials answer nothing for an ETF
    monkeypatch.setattr(score, "_nasdaq_fundamentals_us", lambda s: {} if s == "SPY" else {"pe": 30.0, "roe": 0.5})
    monkeypatch.setattr(score, "_news_answer", lambda s, m: _news(0, 0, 0))     # Nasdaq files no articles under SPY
    monkeypatch.setitem(sys.modules, "yfinance", None)
    closes, volumes = score._us_prices("SPY")
    assert len(closes) == 252 and len(volumes) == 252                     # the last year of the ten
    out = score._compute("SPY")
    assert out["graded"] is True and out["grade"] != "—" and out["assessed"] == 53
    assert out["missing"] == ["pe", "pb", "roe", "revenue", "news"]
    pe = out["dimensions"]["fundamental"]["details"][0]
    assert pe["note_en"] == "P/E is a company figure and does not apply to a fund: not scored"
    assert pe["note_zh"] == "基金不是公司，市盈率不适用，不计分"
    # a company with figures is never asked for its class
    assert [d["dim"] for d in score._fundamental_us("AAPL")[1] if not d.get("missing")] == ["pe", "roe"]


def test_a_ticker_nasdaq_has_no_table_for_takes_tencents_bars(monkeypatch):
    # BF.B: Nasdaq answers no daily table (and no "Symbol not exists"); Tencent's K-line has it, as on the radar
    monkeypatch.setattr(nasdaq, "daily_history", lambda s: [])
    us_stocks = types.ModuleType("routers.us_stocks")
    us_stocks._fetch_history_candles = lambda s, days: _bars(300, 40.0) if s == "BF.B" else []
    monkeypatch.setitem(sys.modules, "routers.us_stocks", us_stocks)
    closes, volumes = score._us_prices("BF.B")
    assert len(closes) == 252 and closes[-1] == pytest.approx(40.0 * 1.001 ** 299 + 299 % 3)
    assert score._us_prices("ZZZZQ") == ([], [])


def test_whether_a_source_knows_the_symbol(monkeypatch):
    def feeds(tencent, nasdaq_class, nasdaq_no):
        monkeypatch.setattr(score, "_quote_feed_knows", lambda codes: tencent)
        monkeypatch.setattr(nasdaq, "asset_class", lambda s: nasdaq_class)
        monkeypatch.setattr(nasdaq, "no_such_symbol", lambda s: nasdaq_no)
    feeds(False, None, True)
    assert score.us_known("ZZZZQ") is False             # both say there is no such ticker
    feeds(None, None, True)
    assert score.us_known("ZZZZQ") is False             # Nasdaq says so under both classes; Tencent not reachable
    feeds(False, None, False)
    assert score.us_known("ZZZZQ") is False             # Tencent says so; Nasdaq not reachable
    feeds(None, None, False)
    assert score.us_known("SPY") is None                # nobody could be asked: an outage, not an unknown symbol
    feeds(True, None, True)
    assert score.us_known("TCEHY") is True              # Tencent quotes it (an OTC ticker Nasdaq does not list)
    feeds(False, "etf", False)
    assert score.us_known("SPY") is True                # Nasdaq lists it, as an ETF
    asked = []
    monkeypatch.setattr(score, "_quote_feed_knows", lambda codes: (asked.append(codes), False)[1])
    assert score.cn_known("999999") is False and asked == ["sh999999,sz999999,bj999999"]
    monkeypatch.setattr(score, "_quote_feed_knows", lambda codes: None)
    assert score.cn_known("510300") is None


def test_no_data_from_any_source(monkeypatch):
    """No prices and no figures: 404 only when no source knows the symbol, 503 when none could be asked; a symbol a
    source knows (TCEHY: Tencent quotes it but has no daily history for it) gets every part missing, kept 5 minutes."""
    monkeypatch.setattr(score, "_us_prices", lambda s: ([], []))
    monkeypatch.setattr(score, "_nasdaq_fundamentals_us", lambda s: {})
    monkeypatch.setattr(nasdaq, "asset_class", lambda s: None)
    monkeypatch.setattr(nasdaq, "no_such_symbol", lambda s: True)
    monkeypatch.setattr(score, "_news_answer", lambda s, m: EMPTY_NEWS)
    monkeypatch.setitem(sys.modules, "yfinance", None)                     # no fallback, no network
    monkeypatch.setattr(score, "_cache", {})
    monkeypatch.setattr(score, "us_known", lambda s: False)
    with pytest.raises(score.UnknownSymbol):
        score._compute("ZZZZQ")
    with pytest.raises(Exception) as e:
        score.get_score("ZZZZQ")
    assert getattr(e.value, "status_code", None) == 404
    monkeypatch.setattr(score, "us_known", lambda s: None)                 # nobody answered: 503, not "unknown"
    with pytest.raises(Exception) as e:
        score.get_score("SPY")
    assert getattr(e.value, "status_code", None) == 503 and "SPY" not in score._cache
    monkeypatch.setattr(score, "us_known", lambda s: True)
    out = score.get_score("TCEHY")
    assert out["graded"] is False and out["grade"] == "—" and out["assessed"] == 0 and out["total"] == 0
    assert out["missing"] == ["technical", "pe", "pb", "roe", "revenue", "volume", "news", "risk"]
    assert out["summary_en"] == "Not enough data for a rating: only 0 of the 100 points have data behind them."
    ts, cached = score._cache["TCEHY"]
    assert cached is out and time.time() - ts == pytest.approx(score._CACHE_TTL - score._NO_DATA_TTL, abs=5)


def test_yfinance_is_not_asked_about_a_ticker_nasdaq_does_not_list(monkeypatch):
    asked = []
    yf = types.ModuleType("yfinance")
    yf.Ticker = lambda s: asked.append(s) or pytest.fail("asked yfinance")
    monkeypatch.setitem(sys.modules, "yfinance", yf)
    monkeypatch.setattr(score, "_us_prices", lambda s: ([], []))
    monkeypatch.setattr(score, "_nasdaq_fundamentals_us", lambda s: {})
    monkeypatch.setattr(score, "_news_answer", lambda s, m: EMPTY_NEWS)
    monkeypatch.setattr(nasdaq, "no_such_symbol", lambda s: True)
    monkeypatch.setattr(nasdaq, "asset_class", lambda s: None)
    monkeypatch.setattr(score, "us_known", lambda s: False)
    with pytest.raises(score.UnknownSymbol):
        score._compute("ZZZZQ")
    assert asked == []


class _Frame:
    """The few DataFrame calls cn_prices makes on the K-line's frame (CI has no pandas)."""
    def __init__(self, rows):
        self.rows = rows

    @property
    def empty(self):
        return not self.rows

    def tail(self, n):
        return _Frame(self.rows[-n:])

    def __getitem__(self, cols):
        return _Frame([{c: r[c] for c in cols} for r in self.rows])

    def to_dict(self, orient):
        return list(self.rows)


def _a_share_sources(monkeypatch, stock_feed=None):
    """510300 (a fund) and 900901 (a B share) on the K-line's loader; the stock feed fails unless given."""
    def kline(code, period, start, end, adjust):
        assert (period, end, adjust) == ("daily", "20991231", "qfq")
        rows = {"510300": [{"close": 4.0 + i / 100, "volume": 9e8} for i in range(267)] + [{"close": 0.0, "volume": 0.0}],
                "900901": [{"close": 0.5, "volume": 385412.0}] * 267}.get(code)
        return _Frame(rows) if rows else None

    def stock_feed_fails(*a, **kw):
        raise ValueError("No value to decode")               # Sina's share counts: none for funds
    monkeypatch.setattr(stock_service, "get_stock_history", kline, raising=False)
    monkeypatch.setattr(stock_service, "_is_fund", lambda c: c.lstrip("shszbj").startswith(("5", "1")), raising=False)
    monkeypatch.setattr(score, "sina_a_daily", stock_feed or stock_feed_fails)
    monkeypatch.setattr(score, "_to_sina", lambda c: c)


def test_a_share_funds_are_scored_on_the_k_line(monkeypatch):
    """510300, 159915: the score and the radar read Sina's stock feed only, which has no funds, and answered 404."""
    _a_share_sources(monkeypatch)
    monkeypatch.setattr(stock_service, "tencent_quotes", lambda codes: pytest.fail("a fund has no P/E"), raising=False)
    monkeypatch.setattr(score, "_news_answer", lambda s, m: _news(3, 7, 0))
    closes, volumes = score.cn_prices("510300")
    assert len(closes) == 251 and 0.0 not in closes and closes[-1] == pytest.approx(6.66)     # the 0 row is no price
    out = score._compute("510300")
    assert out["graded"] is True and out["assessed"] == 60
    assert out["missing"] == ["pe", "pb", "roe", "revenue"]
    assert out["dimensions"]["sentiment"]["details"][1]["score"] == 7
    assert out["dimensions"]["fundamental"]["details"][3]["note_en"] == \
        "Revenue growth is a company figure and does not apply to a fund: not scored"
    # a B share the stock feed cannot give comes from the same loader
    assert score.cn_prices("900901")[0][-1] == 0.5
    assert score.cn_prices("999999") == ([], [])


def test_a_share_stocks_keep_the_stock_feed(monkeypatch):
    class Df:
        columns = ["close", "volume"]

        def sort_index(self):
            return self

        def tail(self, n):
            return self

        def __getitem__(self, col):
            return types.SimpleNamespace(dropna=lambda: types.SimpleNamespace(
                tolist=lambda: [1514.02] * 30 if col == "close" else [2820869.0] * 30))
    _a_share_sources(monkeypatch, stock_feed=lambda sym, adjust: Df())
    monkeypatch.setattr(stock_service, "get_stock_history", lambda *a: pytest.fail("not asked"), raising=False)
    assert score.cn_prices("600519") == ([1514.02] * 30, [2820869.0] * 30)


def test_an_unknown_a_share_code(monkeypatch):
    _a_share_sources(monkeypatch)
    monkeypatch.setattr(stock_service, "tencent_quotes", lambda codes: {}, raising=False)
    fin = types.ModuleType("routers.financial")
    fin.financial_analysis = lambda s: (_ for _ in ()).throw(RuntimeError("Sina financial page unavailable"))
    monkeypatch.setitem(sys.modules, "routers.financial", fin)
    monkeypatch.setattr(score, "_news_answer", lambda s, m: EMPTY_NEWS)
    monkeypatch.setattr(score, "_quote_feed_knows", lambda codes: False)
    with pytest.raises(score.UnknownSymbol):
        score._compute("999999")
    monkeypatch.setattr(score, "_quote_feed_knows", lambda codes: None)    # Tencent not reachable either
    with pytest.raises(score.DataUnavailable):
        score._compute("999999")
    monkeypatch.setattr(score, "_quote_feed_knows", lambda codes: True)    # 000300: Tencent quotes sh000300, an index
    out = score._compute("000300")
    assert out["assessed"] == 0 and out["graded"] is False


@pytest.mark.parametrize("raw, norm", [("600519", "600519"), ("aapl", "AAPL"), ("brk.b", "BRK.B"), ("1234", None),
                                       ("", None), ("AB$", None), ("TOOLONGTICKER", None)])
def test_symbols(raw, norm):
    assert score.normalize_symbol(raw) == norm


def test_unknown_symbols_answer_404(monkeypatch):
    def unknown(symbol):
        raise score.UnknownSymbol(symbol)
    monkeypatch.setattr(score, "_cache", {})
    monkeypatch.setattr(score, "_compute", unknown)
    for sym in ("ZZZZQ", "999999", "1234"):
        with pytest.raises(Exception) as e:
            score.get_score(sym)
        assert getattr(e.value, "status_code", None) == 404
