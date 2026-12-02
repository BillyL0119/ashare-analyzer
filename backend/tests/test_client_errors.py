"""Browser error reports: grouped, bounded, anonymous, admin-only to read (routers/client_errors.py)."""
import pytest

pytest.importorskip("fastapi.testclient")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from routers import client_errors as ce  # noqa: E402
from services import auth  # noqa: E402

STACK = "TypeError: x is undefined\n    at render (https://bestfriendstock.com/assets/QuoteSummary-Ce9DI6Eb.js:12:345)\n    at a (https://bestfriendstock.com/assets/index-Bu1241kq.js:1:2)"
CHROME = "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1"


@pytest.fixture
def c(monkeypatch, tmp_path):
    monkeypatch.setattr(ce, "DIR", str(tmp_path))
    monkeypatch.setattr(ce, "PATH", str(tmp_path / "errors.json"))
    monkeypatch.setattr(ce, "_per_ip", {})
    monkeypatch.setattr(ce, "_site", __import__("collections").deque())
    monkeypatch.setattr(auth, "verify_token", lambda tok: {"id": tok, "email": f"{tok}@x.com"} if tok else None)
    monkeypatch.setattr(auth, "role_for", lambda ident: "admin" if ident["id"] == "boss" else "user")
    app = FastAPI()
    app.include_router(ce.router, prefix="/api/client-errors")
    app.include_router(ce.admin_router, prefix="/api/admin/client-errors")
    app.include_router(ce.health_router, prefix="/api/health")
    return TestClient(app)


def test_reports_are_grouped_and_anonymous(c):
    body = {"kind": "error", "message": "x is undefined", "stack": STACK, "path": "/stock/us/AAPL?view=summary&token=abc", "ui": "desktop", "build": "2u52LjD7"}
    assert c.post("/api/client-errors", json=body, headers={"User-Agent": CHROME}).json() == {"ok": True}
    # the same bug from a phone, on another build (new file hash, new line numbers): still one group
    later = STACK.replace("Ce9DI6Eb", "ZZ99zz11").replace("12:345", "40:7")
    c.post("/api/client-errors", json={**body, "stack": later, "path": "/stock/us/KO", "ui": "mobile", "build": "next"}, headers={"User-Agent": IPHONE})
    c.post("/api/client-errors", json={"kind": "boundary", "message": "Cannot read properties of null (reading 'map')", "path": "/news"}, headers={"User-Agent": CHROME})
    assert c.post("/api/client-errors", json={"message": ""}).status_code == 422
    assert c.get("/api/admin/client-errors").status_code == 401
    assert c.get("/api/admin/client-errors", headers={"Authorization": "Bearer kid"}).status_code == 403
    d = c.get("/api/admin/client-errors", headers={"Authorization": "Bearer boss"}).json()
    assert d["total"] == 3 and d["last_24h"] == 3 and len(d["errors"]) == 2
    g = next(e for e in d["errors"] if e["kind"] == "error")
    assert g["count"] == 2 and g["paths"] == {"/stock/us/AAPL": 1, "/stock/us/KO": 1}             # no query strings kept
    assert g["browsers"] == {"Chrome · desktop": 1, "Safari on iPhone · mobile": 1} and g["builds"] == ["2u52LjD7", "next"]
    assert "bestfriendstock.com" not in g["stack"] and "/assets/QuoteSummary-Ce9DI6Eb.js" in g["stack"]
    saved = open(ce.PATH).read()
    assert "token=abc" not in saved and "testclient" not in saved and "Mozilla" not in saved        # nothing about the visitor
    assert c.get("/api/health/client-errors").json() == {"reports_24h": 3, "distinct_24h": 2}
    assert c.post("/api/admin/client-errors/clear", headers={"Authorization": "Bearer boss"}).json() == {"ok": True}
    assert c.get("/api/health/client-errors").json() == {"reports_24h": 0, "distinct_24h": 0}


def test_floods_are_dropped_and_groups_are_capped(c, monkeypatch):
    monkeypatch.setattr(ce, "PER_IP_HOUR", 3)
    for i in range(6):
        r = c.post("/api/client-errors", json={"message": f"flood number {i} happened", "path": "/"})
        assert r.status_code == (200 if i < 3 else 202)
    d = c.get("/api/admin/client-errors", headers={"Authorization": "Bearer boss"}).json()
    assert d["total"] == 3 and len(d["errors"]) == 1                # numbers do not split one message into many groups
    monkeypatch.setattr(ce, "MAX_GROUPS", 4)
    for i, word in enumerate(["alpha", "beta", "gamma", "delta", "epsilon", "zeta"]):
        ce.record("error", f"{word} failed to render", "", "/", "desktop", "", CHROME, now=f"2026-12-0{i + 1}T00:00:00+00:00")
    kept = {g["message"].split()[0] for g in ce._read().values()}
    assert len(kept) == 4 and {"epsilon", "zeta"} <= kept and "alpha" not in kept


def test_our_own_daily_check_does_not_raise_the_alarm(c):
    c.post("/api/client-errors", json={"message": "seen by the checker only", "path": "/"}, headers={"User-Agent": CHROME + " bfs-browser-check"})
    assert c.get("/api/health/client-errors").json() == {"reports_24h": 0, "distinct_24h": 0}
    assert ce.browser_family("... MicroMessenger/8.0 ... iPhone") == "WeChat on iPhone"
