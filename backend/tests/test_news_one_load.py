"""A stock's news is loaded once at a time (routers/news.py _get_news_base): the app asks for a stock's news and its
score together, and the score reads the news (routers/score.py), so two loads would fetch every source and make every
AI call twice. A second request for the same stock waits for the first one's answer. No network."""
import threading
import time

import pytest

import stubs
stubs.stub()

from routers import news  # noqa: E402


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(news, "_result_cache", {})
    monkeypatch.setattr(news, "_loads", {})


def _loader(monkeypatch, delay=0.3, fail=False):
    calls = []

    def load(symbol, market):
        key = f"{symbol}_{market}"
        hit = news._result_cache.get(key)
        if hit and time.time() - hit[0] < news._RESULT_TTL:
            return hit[1]
        calls.append(key)
        time.sleep(delay)
        if fail:
            raise RuntimeError("source down")
        answer = {"symbol": symbol, "news": [{"title": "a"}], "overall": {"positive_count": 1}}
        news._result_cache[key] = (time.time(), answer)
        return answer
    monkeypatch.setattr(news, "_load_news_base", load)
    return calls


def _together(*calls):
    out, errors = [None] * len(calls), []

    def run(i, fn):
        try:
            out[i] = fn()
        except Exception as e:
            errors.append(e)
    threads = [threading.Thread(target=run, args=(i, fn)) for i, fn in enumerate(calls)]
    for t in threads:
        t.start()
        time.sleep(0.02)
    for t in threads:
        t.join(5)
    return out, errors


def test_two_requests_for_one_stock_share_one_load(monkeypatch):
    calls = _loader(monkeypatch)
    out, errors = _together(lambda: news._get_news_base("600519", "cn"), lambda: news._get_news_base("600519", "cn"))
    assert errors == [] and calls == ["600519_cn"]
    assert out[0] is out[1]
    assert news._loads == {}                                    # nothing left behind
    assert news._get_news_base("600519", "cn") is out[0] and calls == ["600519_cn"]       # a cache hit


def test_other_stocks_load_side_by_side(monkeypatch):
    calls = _loader(monkeypatch)
    started = time.time()
    _, errors = _together(lambda: news._get_news_base("600519", "cn"), lambda: news._get_news_base("PEP", "us"))
    assert errors == [] and sorted(calls) == ["600519_cn", "PEP_us"]
    assert time.time() - started < 0.55                         # not one after the other


def test_a_failed_load_lets_the_waiting_request_load_itself(monkeypatch):
    calls = _loader(monkeypatch, fail=True)
    out, errors = _together(lambda: news._get_news_base("600519", "cn"), lambda: news._get_news_base("600519", "cn"))
    assert len(errors) == 2 and calls == ["600519_cn", "600519_cn"]
    assert news._loads == {}


def test_a_waiting_request_gives_up_after_a_while(monkeypatch):
    calls = _loader(monkeypatch, delay=0.5)
    monkeypatch.setattr(news, "_LOAD_WAIT", 0.1)
    _, errors = _together(lambda: news._get_news_base("600519", "cn"), lambda: news._get_news_base("600519", "cn"))
    assert errors == [] and calls == ["600519_cn", "600519_cn"]


def test_a_us_answer_nasdaq_was_too_late_for_is_marked(monkeypatch):
    """The score reads the mark (routers/score.py): Nasdaq too late is not "no news". It never leaves the server."""
    monkeypatch.setattr(news, "_us_symbol_news", lambda s: ([], False))
    late = news._load_news_base("SPY", "us")
    assert late["_partial"] is True and late["news"] == []
    assert "_partial" not in news._localized_news(late, "en")
    monkeypatch.setattr(news, "_result_cache", {})
    monkeypatch.setattr(news, "_us_symbol_news", lambda s: ([], True))     # Nasdaq answered: nothing about SPY
    assert "_partial" not in news._load_news_base("SPY", "us")
