"""Contact form: stores messages server-side, ignores bots, limits floods, admins read them."""
import pytest

pytest.importorskip("fastapi.testclient")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from routers import contact  # noqa: E402
from services import auth  # noqa: E402


@pytest.fixture
def c(monkeypatch, tmp_path):
    monkeypatch.setattr(contact, "DIR", str(tmp_path))
    monkeypatch.setattr(contact, "PATH", str(tmp_path / "messages.jsonl"))
    monkeypatch.setattr(contact, "_per_ip", {})
    monkeypatch.setattr(contact, "_site", __import__("collections").deque())
    monkeypatch.setattr(auth, "verify_token", lambda tok: {"id": tok, "email": f"{tok}@x.com"} if tok else None)
    monkeypatch.setattr(auth, "role_for", lambda ident: "admin" if ident["id"] == "boss" else "user")
    app = FastAPI()
    app.include_router(contact.router, prefix="/api/contact")
    app.include_router(contact.admin_router, prefix="/api/admin/contact")
    return TestClient(app)


def test_send_read_and_mark_done(c):
    assert c.post("/api/contact", json={"topic": "data", "message": "AAPL price looks stale", "email": "kid@school.org"}).json() == {"ok": True}
    assert c.post("/api/contact", json={"message": "hi"}).status_code == 422                 # too short
    assert c.post("/api/contact", json={"message": "hello there", "email": "not-an-email"}).status_code == 422
    assert c.post("/api/contact", json={"message": "buy cheap pills", "website": "spam.example"}).json() == {"ok": True}
    assert c.get("/api/admin/contact").status_code == 401
    assert c.get("/api/admin/contact", headers={"Authorization": "Bearer kid"}).status_code == 403
    r = c.get("/api/admin/contact", headers={"Authorization": "Bearer boss"}).json()
    assert len(r["messages"]) == 1 and r["messages"][0]["topic"] == "data" and r["open"] == 1   # the bot's never stored
    mid = r["messages"][0]["id"]
    assert c.post(f"/api/admin/contact/{mid}/done", headers={"Authorization": "Bearer boss"}).json() == {"ok": True}
    assert c.get("/api/admin/contact", headers={"Authorization": "Bearer boss"}).json()["open"] == 0


def test_five_an_hour_per_address(c):
    codes = [c.post("/api/contact", json={"message": f"message number {i}"}).status_code for i in range(7)]
    assert codes[:5] == [200] * 5 and codes[5:] == [429, 429]
