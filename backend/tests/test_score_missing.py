"""Stock score (/api/stock/score): a part with no data behind it is marked missing and counts neither for nor against
the stock. It used to get a made-up middle score (news "neutral" without any news read, PE 7/15 without a P/E,
technicals 15/30 for a two-week-old listing), too little data now gives no grade, and unknown symbols answer 404
instead of a placeholder grade. The iOS app decodes the answer strictly: its fields keep their types. No network."""
import importlib
import sys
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

stock_service = sys.modules["services.stock_service"]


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
    _, sent = score._sentiment(score._volume_detail(closes, [1e6] * 18), "ANT", "us")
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


def test_news_part_reads_the_news_tab_cache(monkeypatch):
    news = types.ModuleType("routers.news")
    news._result_cache = {"AAPL_us": (time.time(), {"overall": {"label": "positive"}}),
                          "TSLA_us": (time.time() - 7 * 3600, {"overall": {"label": "negative"}})}
    monkeypatch.setitem(sys.modules, "routers.news", news)
    assert score._news_detail("AAPL", "us")["score"] == 7
    assert score._news_detail("TSLA", "us")["missing"]                  # older than six hours
    assert score._news_detail("MSFT", "us")["missing"]                  # never read: not "neutral"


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


def test_nasdaq_unknown_ticker_answer():
    body = {"data": None, "status": {"rCode": 400, "bCodeMessage": [{"code": 1001, "errorMessage": "Symbol not exists."}]}}
    assert score._nasdaq_says_unknown(body)
    assert not score._nasdaq_says_unknown({"data": {"tradesTable": {"rows": []}}, "status": {"rCode": 200}})
    assert not score._nasdaq_says_unknown(None)


def test_no_source_knows_the_symbol(monkeypatch):
    monkeypatch.setattr(score, "_nasdaq_prices_us", lambda s: ([], []))
    monkeypatch.setattr(score, "_nasdaq_fundamentals_us", lambda s: {})
    monkeypatch.setitem(sys.modules, "yfinance", None)                     # no fallback, no network
    with pytest.raises(score.UnknownSymbol):
        score._compute("ZZZZQ")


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
