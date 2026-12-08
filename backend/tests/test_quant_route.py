"""The admin research desk route: admins only, 404 before anything is published, never cached."""
import json

import pytest

pytest.importorskip("fastapi.testclient")     # the CI stub fastapi has no test client: skip there
pytest.importorskip("httpx")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from routers import quant  # noqa: E402
from services import auth  # noqa: E402


@pytest.fixture
def client(monkeypatch, tmp_path):
    path = tmp_path / "signals.json"
    monkeypatch.setattr(quant, "SIGNALS", str(path))
    monkeypatch.setattr(quant, "_cache", {"mtime": None, "data": None})
    monkeypatch.setattr(auth, "verify_token", lambda tok: {"email": f"{tok}@x.com"} if tok else None)
    monkeypatch.setattr(auth, "role_for", lambda ident: "admin" if ident["email"].startswith("boss") else "user")
    app = FastAPI()
    app.include_router(quant.quant_router, prefix="/api/admin/quant")
    return TestClient(app), path


def test_needs_sign_in_and_admin(client):
    c, path = client
    path.write_text(json.dumps({"as_of": "2026-11-20"}))
    assert c.get("/api/admin/quant/signals").status_code == 401
    assert c.get("/api/admin/quant/signals", headers={"Authorization": "Bearer someone"}).status_code == 403


def test_admin_gets_the_file_uncached(client):
    c, path = client
    r = c.get("/api/admin/quant/signals", headers={"Authorization": "Bearer boss"})
    assert r.status_code == 404                                    # nothing published yet
    path.write_text(json.dumps({"as_of": "2026-11-20", "ranking": [{"ticker": "THC"}]}))
    r = c.get("/api/admin/quant/signals", headers={"Authorization": "Bearer boss"})
    assert r.status_code == 200 and r.json()["ranking"][0]["ticker"] == "THC"
    assert r.headers["cache-control"] == "no-store"


# ── The chart's routes ─────────────────────────────────────────────────────────

BOSS = {"Authorization": "Bearer boss"}


@pytest.fixture
def chart(client, monkeypatch, tmp_path):
    from datetime import date, timedelta

    from services import desk_markets as M
    monkeypatch.setattr(M, "_DIR", str(tmp_path / "desk"))
    monkeypatch.setattr(M, "_mem", M.OrderedDict())
    monkeypatch.setattr(M, "_key_locks", {})
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(330)]
    rows = [{"date": d.isoformat(), "open": 100 + i * .1, "high": 102 + i * .1, "low": 99 + i * .1, "close": 101 + i * .1, "volume": 0.0}
            for i, d in enumerate(days) if d.weekday() < 5]
    monkeypatch.setattr(M, "fetch_futures", lambda code, tries=3: rows if code == "GC" else [])
    return client[0], rows


def test_the_chart_routes_are_for_admins_only(chart):
    c, _ = chart
    for path in ("/markets", "/bars?inst=fut:GC", "/indicators?inst=fut:GC&ind=rsi"):
        assert c.get("/api/admin/quant" + path).status_code == 401
        assert c.get("/api/admin/quant" + path, headers={"Authorization": "Bearer someone"}).status_code == 403


def test_markets_lists_what_can_be_opened_and_the_indicators(chart):
    c, _ = chart
    r = c.get("/api/admin/quant/markets", headers=BOSS)
    j = r.json()
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert len(j["indicators"]) == 100 and j["max_indicators"] == 12 and len(j["categories"]) == 6
    assert sum(len(g["items"]) for g in j["futures"]) == 35 and len(j["crypto"]) == 20
    assert "fn" not in j["indicators"][0] and j["indicators"][0]["id"] == "sma"


def test_bars_and_indicators_agree_on_the_bars(chart):
    c, rows = chart
    r = c.get("/api/admin/quant/bars?inst=fut:gc", headers=BOSS)
    j = r.json()
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert j["inst"] == "fut:GC" and j["columns"] == ["date", "open", "high", "low", "close", "volume"]
    assert len(j["bars"]) == len(rows) and j["from"] == rows[0]["date"] and j["to"] == rows[-1]["date"]
    assert j["volume"] is None and j["source"] == "Sina" and j["bars"][0] == [rows[0]["date"], 100.0, 102.0, 99.0, 101.0, None]
    i = c.get("/api/admin/quant/indicators?inst=fut:GC&ind=rsi:14;macd;obv;zzz", headers=BOSS).json()
    assert i["stamp"] == j["stamp"] and [x["key"] for x in i["indicators"]] == ["rsi:14", "macd:12,26,9"]
    assert i["skipped"] == [{"id": "obv", "reason": "needs_volume"}, {"id": "zzz", "reason": "unknown"}]
    assert len(i["indicators"][0]["lines"]["v"]) == len(j["bars"]) and i["indicators"][0]["lines"]["v"][-1] == 100
    wk = c.get("/api/admin/quant/bars?inst=fut:GC&interval=1wk", headers=BOSS).json()
    assert wk["columns"][-1] == "end" and wk["to"] == rows[-1]["date"] and wk["stamp"] != j["stamp"]


def test_bad_requests_get_a_code(chart):
    c, _ = chart
    assert c.get("/api/admin/quant/bars?inst=fut:ZZ", headers=BOSS).json() == {"detail": {"code": "bad_instrument"}}
    assert c.get("/api/admin/quant/bars?inst=fut:GC&interval=5m", headers=BOSS).json() == {"detail": {"code": "bad_interval"}}
    r = c.get("/api/admin/quant/bars?inst=fut:SI", headers=BOSS)                  # a real code, nothing from the source
    assert r.status_code == 404 and r.json() == {"detail": {"code": "no_data"}}
    assert c.get("/api/admin/quant/bars", headers=BOSS).status_code == 422
    assert c.get("/api/admin/quant/indicators?inst=crypto:TON", headers=BOSS).status_code == 400


def test_levels_are_for_admins_only_and_computed_on_the_same_bars(chart, monkeypatch):
    from services import level_evidence, level_story
    monkeypatch.setattr(level_story, "_views", {})
    monkeypatch.setattr(level_story, "_kept", {})
    monkeypatch.setattr(level_evidence, "load", lambda: None)
    c, rows = chart
    assert c.get("/api/admin/quant/levels?inst=fut:GC").status_code == 401
    assert c.get("/api/admin/quant/levels?inst=fut:GC", headers={"Authorization": "Bearer someone"}).status_code == 403
    assert c.post("/api/admin/quant/levels/explain?inst=fut:GC").status_code == 401
    assert c.post("/api/admin/quant/levels/explain?inst=fut:GC", headers={"Authorization": "Bearer someone"}).status_code == 403
    r = c.get("/api/admin/quant/levels?inst=fut:GC", headers=BOSS)
    j = r.json()
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert j["stamp"] == c.get("/api/admin/quant/bars?inst=fut:GC", headers=BOSS).json()["stamp"]
    assert j["inst"] == "fut:GC" and j["as_of"] == rows[-1]["date"] and j["close"] == rows[-1]["close"] and j["pooled"] is None
    assert j["levels"] == [] and j["history"] is None                # a straight line up has no swing points; 236 bars are too few to test
    assert j["method"]["span"] == 5 and j["method"]["horizon"] == 20
    assert c.get("/api/admin/quant/levels?inst=fut:ZZ", headers=BOSS).json() == {"detail": {"code": "bad_instrument"}}
    # no AI key in the tests: the route answers, with no text
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    e = c.post("/api/admin/quant/levels/explain?inst=fut:GC&lang=en", headers=BOSS)
    assert e.status_code == 200 and e.headers["cache-control"] == "no-store"
    assert e.json() == {"inst": "fut:GC", "interval": "1d", "stamp": j["stamp"], "lang": "en", "text": None}


def test_the_strategy_board_is_for_admins_only(client, monkeypatch, tmp_path):
    from services import strategy_board as B
    monkeypatch.setattr(B, "PATH", str(tmp_path / "board.json"))
    monkeypatch.setattr(B, "_mem", {"mtime": 0.0, "data": None})
    c, _ = client
    assert c.get("/api/admin/quant/board").status_code == 401
    assert c.get("/api/admin/quant/board", headers={"Authorization": "Bearer someone"}).status_code == 403
    r = c.get("/api/admin/quant/board?market=crypto", headers=BOSS)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json() == {"ready": False, "market": "crypto", "markets": []}          # nothing built yet
    assert c.get("/api/admin/quant/board?market=fut", headers=BOSS).json() == {"detail": {"code": "bad_market"}}   # no futures board
    assert c.get("/api/admin/quant/board?limit=500", headers=BOSS).status_code == 422
    block = {"rules": [{"id": "macd", "family": "trend"}], "names": {},
             "columns": ["rank", "rule", "code", "cagr", "ret", "dd", "time", "buys", "closed", "won", "hold_cagr", "hold_dd", "luck_cagr", "pct"],
             "rows": [[1, 0, "AAA", 12.0, 80.0, 30.0, 55.0, 9, 8, 4, 15.0, 40.0, 9.5, 71.0], [2, 0, "BBB", 3.0, 20.0, 25.0, 50.0, 7, 7, 3, 1.0, 35.0, 2.0, None]]}
    (tmp_path / "board.json").write_text(json.dumps({"version": B.VERSION, "built": "2026-12-07T00:00:00+00:00", "method": B.method(), "markets": {"us": block}}))
    j = c.get("/api/admin/quant/board?sort=lead", headers=BOSS).json()
    assert j["ready"] and j["total"] == 2 and [r["code"] for r in j["rows"]] == ["BBB", "AAA"] and j["rows"][0]["pct"] is None
    assert j["rows"][1] == {"rank": 1, "rule": "macd", "code": "AAA", "cagr": 12.0, "ret": 80.0, "dd": 30.0, "time": 55.0, "buys": 9, "closed": 8,
                            "won": 4, "hold_cagr": 15.0, "hold_dd": 40.0, "luck_cagr": 9.5, "pct": 71.0}
    assert c.get("/api/admin/quant/board?q=aa", headers=BOSS).json()["total"] == 1
