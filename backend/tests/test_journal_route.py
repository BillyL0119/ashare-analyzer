"""Journal API: admins only, refuses impossible entries, edit/delete re-check the whole list, CSV export."""
import pytest

pytest.importorskip("fastapi.testclient")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from routers import journal  # noqa: E402
from services import auth  # noqa: E402

H = {"Authorization": "Bearer boss"}


@pytest.fixture
def c(monkeypatch, tmp_path):
    monkeypatch.setattr(journal, "DIR", str(tmp_path))
    monkeypatch.setattr(journal, "summarize", lambda entries: {"n": len(entries)})
    monkeypatch.setattr(auth, "verify_token", lambda tok: {"id": tok, "email": f"{tok}@x.com"} if tok else None)
    monkeypatch.setattr(auth, "role_for", lambda ident: "admin" if ident["id"] == "boss" else "user")
    app = FastAPI()
    app.include_router(journal.journal_router, prefix="/api/admin/journal")
    return TestClient(app)


def test_only_admins(c):
    assert c.get("/api/admin/journal").status_code == 401
    assert c.get("/api/admin/journal", headers={"Authorization": "Bearer kid"}).status_code == 403


def test_add_edit_delete_and_checks(c):
    r = c.post("/api/admin/journal/entries", headers=H, json={"type": "buy", "date": "2026-11-02", "ticker": "AAPL",
                                                               "shares": 1, "price": 200, "reason": "test buy"})
    assert r.status_code == 422 and "deposit" in r.json()["detail"]            # no cash yet
    dep = c.post("/api/admin/journal/entries", headers=H, json={"type": "deposit", "date": "2026-11-02", "amount": 500}).json()["entry"]
    buy = c.post("/api/admin/journal/entries", headers=H, json={"type": "buy", "date": "2026-11-02", "ticker": "aapl",
                                                                 "shares": 1, "price": 200, "reason": "test buy"}).json()["entry"]
    assert buy["ticker"] == "AAPL"
    r = c.put(f"/api/admin/journal/entries/{dep['id']}", headers=H, json={"type": "deposit", "date": "2026-11-02", "amount": 50})
    assert r.status_code == 422                                                  # would leave the buy unpaid
    assert c.delete(f"/api/admin/journal/entries/{dep['id']}", headers=H).status_code == 422
    r = c.get("/api/admin/journal", headers=H).json()
    assert r["summary"] == {"n": 2} and r["entries"][0]["type"] == "buy"
    assert "AAPL" in c.get("/api/admin/journal/export.csv", headers=H).text
    assert c.delete(f"/api/admin/journal/entries/{buy['id']}", headers=H).status_code == 200


def test_accounts_are_separate(c, monkeypatch):
    c.post("/api/admin/journal/entries", headers=H, json={"type": "deposit", "date": "2026-11-02", "amount": 5})
    monkeypatch.setattr(auth, "role_for", lambda ident: "admin")
    other = c.get("/api/admin/journal", headers={"Authorization": "Bearer other"}).json()
    assert other["entries"] == []


def test_import_dry_run_then_commit(c):
    rows = [{"type": "deposit", "date": "2026-11-02", "amount": 500},
            {"type": "buy", "date": "2026-11-03", "ticker": "MSFT", "shares": 1, "price": 400}]
    short = [{"type": "buy", "date": "2026-11-03", "ticker": "MSFT", "shares": 1, "price": 400}]
    r = c.post("/api/admin/journal/import", headers=H, json={"rows": short, "dry_run": True}).json()
    assert r["problem"] and r["counts"]["ok"] == 1                               # no cash: reported, nothing saved
    assert c.post("/api/admin/journal/import", headers=H, json={"rows": short, "dry_run": False}).status_code == 422
    r = c.post("/api/admin/journal/import", headers=H, json={"rows": rows, "dry_run": True}).json()
    assert r["problem"] is None and r["needs_reason"] == 1
    assert c.get("/api/admin/journal", headers=H).json()["summary"] == {"n": 0}  # a dry run writes nothing
    r = c.post("/api/admin/journal/import", headers=H, json={"rows": rows, "dry_run": False}).json()
    assert r["added"] == 2
    again = c.post("/api/admin/journal/import", headers=H, json={"rows": rows, "dry_run": True}).json()
    assert again["counts"] == {"ok": 0, "duplicate": 2, "error": 0}
    assert c.post("/api/admin/journal/import", headers={"Authorization": "Bearer kid"}, json={"rows": rows}).status_code == 403


def test_every_change_keeps_the_previous_version(c, tmp_path):
    import json
    import os
    c.post("/api/admin/journal/entries", headers=H, json={"type": "deposit", "date": "2026-11-02", "amount": 500})
    hist = tmp_path / "history"
    assert not hist.exists() or not os.listdir(hist)          # the first write had nothing to keep
    e = c.post("/api/admin/journal/entries", headers=H, json={"type": "deposit", "date": "2026-11-03", "amount": 100}).json()["entry"]
    assert c.delete(f"/api/admin/journal/entries/{e['id']}", headers=H).status_code == 200
    versions = sorted(os.listdir(hist))
    assert len(versions) == 2
    # the oldest copy is the state before the second deposit, the newest the state before the delete
    assert [len(json.load(open(hist / v))["entries"]) for v in versions] == [1, 2]


def test_broker_settings_are_kept_next_to_the_entries(c):
    assert c.get("/api/admin/journal/settings", headers=H).json() == {"broker": "other", "whole_only": []}
    assert c.put("/api/admin/journal/settings", headers=H, json={"broker": "nope"}).status_code == 422
    c.post("/api/admin/journal/entries", headers=H, json={"type": "deposit", "date": "2026-11-02", "amount": 500})
    r = c.put("/api/admin/journal/settings", headers=H, json={"broker": "wealthsimple_usd", "whole_only": ["thc", "bad ticker!"]})
    assert r.json() == {"broker": "wealthsimple_usd", "whole_only": ["THC"]}
    assert c.get("/api/admin/journal/settings", headers=H).json()["broker"] == "wealthsimple_usd"
    assert len(c.get("/api/admin/journal", headers=H).json()["entries"]) == 1           # entries untouched
    c.post("/api/admin/journal/entries", headers=H, json={"type": "deposit", "date": "2026-11-03", "amount": 5})
    assert c.get("/api/admin/journal/settings", headers=H).json()["whole_only"] == ["THC"]  # survives a new entry
    assert c.get("/api/admin/journal/settings", headers={"Authorization": "Bearer kid"}).status_code == 403


def test_the_fewer_names_estimate_is_read_from_the_desk_file():
    sig = {"exposure": {"fewer": {"20": 5.4, "30": 3.6}, "risk": {"bias": 1.1}}}
    assert journal._fewer_gap(sig, 20) == 6 and journal._fewer_gap(sig, 30) == 4      # the model runs about 10% low
    assert journal._fewer_gap(sig, 50) is None and journal._fewer_gap({}, 20) is None  # an older file: plain warning
    assert journal._fewer_gap({"exposure": {"fewer": {"20": 5.4}}}, 20) == 5           # no bias figure: as estimated
    assert journal._fewer_gap({"exposure": {"fewer": {"20": "x"}, "risk": None}}, 20) is None
