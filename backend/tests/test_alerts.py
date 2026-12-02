"""Account watchlist, price alerts, earnings reminders and browser push (services/alerts.py, webpush.py, routers/me.py)."""
import json
from datetime import datetime, timezone

import pytest

pytest.importorskip("cryptography")
from cryptography.hazmat.primitives import hashes  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature  # noqa: E402

from services import alerts, user_data, webpush  # noqa: E402

UTC = timezone.utc
US_OPEN = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)        # Tuesday 10:00 in New York
SUB = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc123",
       "keys": {"p256dh": "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4",
                "auth": "BTBZMqHH6r4Tts7J_aSIgg"}}


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    user_data.set_dir(str(tmp_path / "accounts"))
    monkeypatch.setattr(webpush, "_DIR", str(tmp_path / "push"))
    monkeypatch.setattr(webpush, "_KEY_PATH", str(tmp_path / "push" / "vapid.json"))
    monkeypatch.setattr(webpush, "_key", None)
    monkeypatch.setattr(webpush, "_jwt_cache", {})
    sent = []
    monkeypatch.setattr(webpush, "send", lambda sub, msg, **kw: sent.append((sub["endpoint"], msg)) or "ok")
    yield sent


# ── Push encryption and signing ──────────────────────────────────────────────

def test_encryption_matches_rfc8291_example():
    sender = ec.derive_private_key(int.from_bytes(webpush.unb64u("yfWPiYE-n46HLnH0KqZOF1fJJU3MYrct3AELtAQ-oRw"), "big"),
                                   ec.SECP256R1())
    out = webpush.encrypt(b"When I grow up, I want to be a watermelon", SUB["keys"]["p256dh"], SUB["keys"]["auth"],
                          salt=webpush.unb64u("DGv6ra1nlYgDCS1FRnbzlw"), sender=sender)
    assert webpush.b64u(out) == (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml"
        "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT"
        "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN")


def test_vapid_header_is_a_valid_es256_jwt(tmp_path):
    h = webpush.vapid_header("https://fcm.googleapis.com/fcm/send/abc")
    t, k = h[len("vapid t="):].split(", k=")
    head, claims, sig = t.split(".")
    assert json.loads(webpush.unb64u(claims)) | {"exp": 0} == {"aud": "https://fcm.googleapis.com", "exp": 0,
                                                              "sub": webpush.SUBJECT}
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), webpush.unb64u(k))
    raw = webpush.unb64u(sig)
    pub.verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")),
               f"{head}.{claims}".encode(), ec.ECDSA(hashes.SHA256()))
    # the key is kept: a second process (or a restart) reads the same one
    first = webpush.public_key()
    webpush._key = None
    assert webpush.public_key() == first == k
    assert (tmp_path / "push" / "vapid.json").stat().st_mode & 0o077 == 0


def test_only_push_service_endpoints_are_accepted():
    ok = ["https://fcm.googleapis.com/fcm/send/x", "https://updates.push.services.mozilla.com/wpush/v2/x",
          "https://web.push.apple.com/QG", "https://wns2-par02p.notify.windows.com/w/?token=x"]
    bad = ["http://fcm.googleapis.com/x", "https://fcm.googleapis.com.evil.com/x", "https://127.0.0.1/x",
           "https://user:pw@fcm.googleapis.com/x", "https://fcm.googleapis.com:8443/x", "https://evilnotify.windows.com/x",
           "https://example.com/", "javascript:alert(1)", None]
    assert all(webpush.allowed_endpoint(u) for u in ok)
    assert not any(webpush.allowed_endpoint(u) for u in bad)
    assert webpush.clean_subscription(SUB) == SUB
    assert webpush.clean_subscription({**SUB, "keys": {"p256dh": "AAAA", "auth": SUB["keys"]["auth"]}}) is None
    assert webpush.clean_subscription({**SUB, "endpoint": "https://example.com/push"}) is None


# ── Watchlists and alerts ────────────────────────────────────────────────────

def test_clean_watchlist():
    items = [{"code": "aapl", "name": "Apple", "market": "us"}, {"code": "AAPL", "name": "dup", "market": "us"},
             {"code": "600519", "name": "贵州茅台"}, {"code": "700", "name": "腾讯", "market": "hk"},
             {"code": "7203", "market": "jp"}, {"code": "<script>", "market": "us"}, "junk", {"code": "BRK.B", "market": "us"}]
    assert alerts.clean_watchlist(items) == [
        {"code": "AAPL", "name": "Apple", "market": "us"}, {"code": "600519", "name": "贵州茅台", "market": "cn"},
        {"code": "00700", "name": "腾讯", "market": "hk"}, {"code": "7203", "name": "7203", "market": "jp"},
        {"code": "BRK.B", "name": "BRK.B", "market": "us"}]
    assert len(alerts.clean_watchlist([{"code": f"{i:06d}"} for i in range(300)])) == alerts.MAX_WATCH


def test_new_alert_direction_and_checks():
    a = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "price", "value": 250}, live_price=230)
    assert (a["kind"], a["value"], a["ref"], a["active"]) == ("above", 250, 230, True)
    b = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "price", "value": 200, "ref": 230}, live_price=None)
    assert b["kind"] == "below"
    for body, price, code in [
        ({"market": "us", "code": "AAPL", "kind": "price", "value": 230.05}, 230, "at_price"),
        ({"market": "us", "code": "AAPL", "kind": "price", "value": 9000}, 230, "too_far"),
        ({"market": "us", "code": "AAPL", "kind": "price", "value": 250}, None, "no_price"),
        ({"market": "us", "code": "AAPL", "kind": "move", "value": 0.5}, None, "bad_value"),
        ({"market": "xx", "code": "AAPL", "kind": "move", "value": 5}, None, "bad_stock"),
        ({"market": "cn", "code": "AAPL", "kind": "move", "value": 5}, None, "bad_stock"),
    ]:
        with pytest.raises(alerts.AlertError) as e:
            alerts.new_alert(body, live_price=price)
        assert e.value.code == code
    doc = {}
    alerts.add_alert(doc, a)
    with pytest.raises(alerts.AlertError):
        alerts.add_alert(doc, dict(a, id="other"))          # the same alert twice


def test_price_alert_fires_once_and_move_alert_once_a_day():
    up = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "price", "value": 250}, live_price=230)
    move = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "move", "value": 5}, None)
    q = {"price": 251.2, "pct": 5.4, "day": "2026-12-01"}
    assert alerts.triggered(up, q) and alerts.triggered(move, q)
    n = alerts.fire(up, q, US_OPEN)
    assert (n["kind"], n["price"], up["active"]) == ("above", 251.2, False)
    assert not alerts.triggered(up, {**q, "price": 260})
    alerts.fire(move, q, US_OPEN)
    assert move["active"] and not alerts.triggered(move, {**q, "pct": 6})                  # same day: once
    assert alerts.triggered(move, {**q, "pct": -7.0, "day": "2026-12-02"})                # next day: again
    assert not alerts.triggered(move, {**q, "pct": 2.0, "day": "2026-12-02"})
    assert alerts.quote_day("20261201150003") == alerts.quote_day("2026/12/01 16:08:00") == "2026-12-01"


def test_check_prices_only_in_trading_hours_and_notifies(store):
    uid = "0123456789abcdef"
    up = alerts.new_alert({"market": "us", "code": "AAPL", "kind": "price", "value": 250}, live_price=230)
    hk = alerts.new_alert({"market": "hk", "code": "00700", "kind": "move", "value": 3}, None)
    user_data.update(uid, lambda d: (alerts.add_alert(d, up), alerts.add_alert(d, hk), alerts.add_push(d, SUB),
                                     d.__setitem__("lang", "zh")))
    asked = []

    def quotes(m, codes):
        asked.append((m, sorted(codes)))
        return {"AAPL": {"price": 252.0, "pct": 1.2, "day": "2026-12-01"}} if m == "us" else {}
    sat = datetime(2026, 12, 5, 15, 0, tzinfo=UTC)
    assert alerts.check_prices(sat, quotes) == 0 and asked == []                        # weekend: nothing asked
    assert alerts.check_prices(US_OPEN, quotes) == 1
    assert asked == [("us", ["AAPL"])]                                                   # Hong Kong is closed then
    doc = user_data.read(uid)
    assert doc["inbox"][0]["kind"] == "above" and alerts.unread(doc) == 1
    assert store == [(SUB["endpoint"], {"title": "AAPL 涨到了 $252.00", "body": "你设的提醒：涨到 $250.00。今天 +1.20%。",
                                        "url": "/stock/us/AAPL", "tag": "above-us-AAPL"})]
    assert alerts.check_prices(US_OPEN, quotes) == 0                                     # fired once only


def test_earnings_reminder_evening_before(store):
    uid = "fedcba9876543210"
    user_data.update(uid, lambda d: d.update(watchlist={"items": [
        {"code": "AAPL", "name": "Apple", "market": "us"}, {"code": "MSFT", "name": "Microsoft", "market": "us"},
        {"code": "600519", "name": "贵州茅台", "market": "cn"}]}, lang="en", push=[SUB]))
    rows = lambda d: [{"symbol": "AAPL", "name": "Apple Inc.", "timing": "after_close"},          # noqa: E731
                      {"symbol": "XOM", "name": "Exxon", "timing": "before_open"}]
    before = datetime(2026, 12, 1, 21, 0, tzinfo=UTC)                                    # 16:00 New York
    evening = datetime(2026, 12, 1, 23, 0, tzinfo=UTC)                                   # 18:00 New York
    assert alerts.send_earnings(before, rows) == 0
    assert alerts.send_earnings(evening, rows) == 1
    assert alerts.send_earnings(evening, rows) == 0                                      # once per stock and day
    note = user_data.read(uid)["inbox"][0]
    assert note["day"] == "2026-12-02" and [i["code"] for i in note["items"]] == ["AAPL"]
    assert store[-1][1]["title"] == "Earnings tomorrow: AAPL"
    assert store[-1][1]["body"] == "AAPL after the close."
    # a stock added later the same evening still gets its reminder; turning reminders off stops them
    rows2 = lambda d: rows(d) + [{"symbol": "MSFT", "name": "Microsoft", "timing": None}]       # noqa: E731
    assert alerts.send_earnings(evening, rows2) == 1
    user_data.update(uid, lambda d: d.update(settings={"earnings": False}, earn=None))
    assert alerts.send_earnings(evening, rows2) == 0
    # Friday evening reminds about Monday
    fri = datetime(2026, 12, 4, 23, 0, tzinfo=UTC)
    user_data.update(uid, lambda d: d.update(settings={}))
    alerts.send_earnings(fri, rows)
    assert store[-1][1]["title"] == "Earnings on Monday: AAPL"


def test_message_wording():
    n = {"kind": "move", "market": "cn", "code": "600519", "name": "贵州茅台", "value": 5.0, "price": 1688.5, "pct": -5.32}
    assert alerts.message(n, "zh")["title"] == "贵州茅台 (600519) 今天下跌 5.3%"
    assert alerts.message(n, "en")["body"] == "Now ¥1,688.50. Your alert: a move of 5% or more in a day."
    jp = {"kind": "below", "market": "jp", "code": "7203", "name": "Toyota", "value": 2800, "price": 2795, "pct": None}
    assert alerts.message(jp, "en")["title"] == "Toyota (7203) fell to ¥2,795"


# ── The routes ───────────────────────────────────────────────────────────────

@pytest.fixture
def client(monkeypatch):
    pytest.importorskip("fastapi.testclient")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from routers import me
    from services import auth
    monkeypatch.setattr(auth, "verify_token", lambda tok: {"id": tok, "email": f"{tok}@x.com"} if tok else None)
    monkeypatch.setattr(alerts, "live_price", lambda m, c: 230.0)
    app = FastAPI()
    app.include_router(me.router, prefix="/api/me")
    tc = TestClient(app)
    tc.as_user = lambda name: {"Authorization": f"Bearer {name}"}
    return tc


def test_routes_watchlist_alerts_and_push(client, store):
    kid, sis = client.as_user("kid"), client.as_user("sister")
    assert client.get("/api/me/watchlist").status_code == 401
    assert client.get("/api/me/watchlist", headers=kid).json()["exists"] is False
    r = client.post("/api/me/watchlist", headers=kid, json={"items": [{"code": "nvda", "name": "NVIDIA", "market": "us"}]})
    assert r.json()["items"] == [{"code": "NVDA", "name": "NVIDIA", "market": "us"}]
    w = client.get("/api/me/watchlist", headers=kid).json()
    assert w["exists"] and w["items"][0]["code"] == "NVDA"
    assert client.get("/api/me/watchlist", headers=sis).json()["exists"] is False       # accounts are separate

    a = client.post("/api/me/alerts", headers=kid, json={"market": "us", "code": "NVDA", "name": "NVIDIA",
                                                         "kind": "price", "value": 250}).json()
    assert a["kind"] == "above"
    assert client.post("/api/me/alerts", headers=kid, json={"market": "us", "code": "NVDA", "kind": "price",
                                                            "value": 230.01}).json()["detail"] == "at_price"
    v = client.get("/api/me/alerts?lang=zh", headers=kid).json()
    assert [x["id"] for x in v["alerts"]] == [a["id"]] and v["settings"] == {"earnings": True} and v["push_key"]
    assert client.post("/api/me/alerts/settings", headers=kid, json={"earnings": False}).status_code == 200
    assert client.delete(f"/api/me/alerts/{a['id']}", headers=sis).status_code == 404   # not hers
    assert client.delete(f"/api/me/alerts/{a['id']}", headers=kid).status_code == 200

    # one browser belongs to one account: registering it for the sister removes it from the kid
    assert client.post("/api/me/push", headers=kid, json={"subscription": SUB}).status_code == 200
    assert client.post("/api/me/push", headers=kid, json={"subscription": {"endpoint": "https://evil.example/x",
                                                                           "keys": SUB["keys"]}}).status_code == 422
    assert client.post("/api/me/push", headers=sis, json={"subscription": SUB}).status_code == 200
    assert client.get("/api/me/alerts", headers=kid).json()["devices"] == 0
    assert client.get("/api/me/alerts", headers=sis).json()["devices"] == 1
    for _ in range(5):
        assert client.post("/api/me/push/test", headers=sis, json={"endpoint": SUB["endpoint"]}).json() == {"result": "ok"}
    assert client.post("/api/me/push/test", headers=sis, json={"endpoint": SUB["endpoint"]}).status_code == 429
    assert store[0][1]["title"] == "Notifications are on"
    assert client.post("/api/me/push/remove", headers=sis, json={"endpoint": SUB["endpoint"]}).status_code == 200
    assert client.get("/api/me/alerts", headers=sis).json()["devices"] == 0
