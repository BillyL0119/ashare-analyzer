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
