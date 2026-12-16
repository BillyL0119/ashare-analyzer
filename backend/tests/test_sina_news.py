"""Sina's roll feed in routers/news.py: only finance.sina.com.cn articles of the last few days, from channels that
still carry finance. The fixture holds three items per channel as the feed answered on 2026-12-16: lid 2513 had
turned into film news (ent.sina.com.cn), 2514 into military news from 2023 (mil.news.sina.com.cn); 2516-2518
were finance. No network."""
import json
import pathlib

import pytest

import stubs
stubs.stub()

from routers import news  # noqa: E402

FIX = json.loads((pathlib.Path(__file__).parent / "fixtures" / "sina_roll_2026-12-16.json").read_text())["channels"]
NOW = 1797392400          # 2026-12-16 03:00 UTC, about when the fixture was captured


class Resp:
    def __init__(self, rows):
        self.rows = rows

    def json(self):
        return {"result": {"status": {"code": 0}, "data": self.rows}}


@pytest.fixture
def feed(monkeypatch):
    asked = []

    def get(url, params=None, **kw):
        asked.append(params["lid"])
        return Resp(FIX[str(params["lid"])])
    monkeypatch.setattr(news.requests, "get", get)
    monkeypatch.setattr(news.time, "time", lambda: NOW)
    return asked


def test_entertainment_and_old_military_items_are_dropped():
    for lid in ("2513", "2514"):
        assert all(news._sina_published(item, NOW) is None for item in FIX[lid]), lid
    for lid in ("2516", "2517", "2518"):
        assert all(news._sina_published(item, NOW) for item in FIX[lid]), lid


def test_every_sina_fetcher_reads_a_finance_channel(feed):
    items = news._fetch_sina_global(15) + news._fetch_sina_cn_stock() + news._fetch_em_market_flash()
    assert sorted(set(feed)) == [2516, 2517, 2518]
    assert len(items) == 9
    assert all(i["url"].startswith("https://finance.sina.com.cn/") for i in items)
    assert {i["source"] for i in items} == {"新浪财经", "新浪股市", "新浪财经要闻"}
    assert all(i["published_at"].startswith("2026-12-16") and i["published_at"].endswith("+08:00") for i in items)


def test_a_channel_that_turns_into_something_else_gives_nothing(monkeypatch, feed):
    monkeypatch.setattr(news, "SINA_GLOBAL_LID", 2513)
    assert news._fetch_sina_global(15) == []


def test_age_and_host_rules():
    ok = {"url": "https://finance.sina.com.cn/stock/usstock/c/2026-12-16/doc-x.shtml", "mtime": NOW - 3600, "ctime": NOW - 3600}
    assert news._sina_published(ok, NOW) == NOW - 3600
    assert news._sina_published({**ok, "ctime": NOW - 5 * 86400}, NOW) is None       # first published five days ago
    assert news._sina_published({**ok, "url": "https://finance.sina.com.cn.evil.example/x"}, NOW) is None
    assert news._sina_published({**ok, "url": "https://ent.sina.com.cn/m/c/x.shtml"}, NOW) is None
    assert news._sina_published({**ok, "mtime": "", "ctime": ""}, NOW) is None          # no date: not kept
    assert news._sina_published({**ok, "mtime": "x"}, NOW) == NOW - 3600              # falls back to ctime
