"""
/api/me: what a signed-in person keeps on the server: the watchlist they see on every device, price alerts,
notifications and the browsers they get notifications in (services/alerts.py, services/user_data.py).

  GET    /watchlist            {exists, items, updated}
  POST   /watchlist            {items} replaces the list
  GET    /alerts?lang=zh       {alerts, inbox, unread, settings, push_key, devices}
  POST   /alerts               {market, code, name, kind: price|move|ma|cross, value, ref} -> the new alert
  DELETE /alerts/{id}
  POST   /alerts/settings      {earnings: bool}
  POST   /alerts/seen          every notification counts as read
  POST   /push                 {subscription}: the browser's PushSubscription.toJSON()
  POST   /push/remove          {endpoint}
  POST   /push/test            {endpoint}: a test notification to that browser (5 an hour)

Every route needs the Supabase token. The account is found by services.auth.uid_hash, never by e-mail.
"""

import time

from fastapi import APIRouter, Body, Depends, HTTPException, Query

from services import alerts, user_data, webpush
from services.auth import current_identity, uid_hash

router = APIRouter()


def _uid(ident: dict) -> str:
    return uid_hash(ident["id"])


def _view(doc: dict) -> dict:
    s = doc.get("settings") or {}
    return {
        "alerts": doc.get("alerts") or [],
        "inbox": doc.get("inbox") or [],
        "unread": alerts.unread(doc),
        "settings": {"earnings": s.get("earnings") is not False},
        "devices": len(doc.get("push") or []),
        "watch_us": sum(1 for i in (doc.get("watchlist") or {}).get("items") or [] if i.get("market") == "us"),
    }


# ── Watchlist ─────────────────────────────────────────────────────────────────

@router.get("/watchlist")
def get_watchlist(ident: dict = Depends(current_identity)):
    wl = user_data.read(_uid(ident)).get("watchlist")
    return {"exists": wl is not None, "items": (wl or {}).get("items") or [], "updated": (wl or {}).get("updated")}


@router.post("/watchlist")
def save_watchlist(body: dict = Body(...), ident: dict = Depends(current_identity)):
    if not isinstance(body.get("items"), list) or len(body["items"]) > alerts.MAX_WATCH * 2:
        raise HTTPException(422, "items must be a list")
    items = alerts.clean_watchlist(body["items"])
    stamp = alerts.now_iso()

    def apply(doc):
        doc["watchlist"] = {"items": items, "updated": stamp}
    user_data.update(_uid(ident), apply)
    return {"items": items, "updated": stamp}


# ── Alerts ────────────────────────────────────────────────────────────────────

@router.get("/alerts")
def get_alerts(lang: str = Query("en", max_length=5), ident: dict = Depends(current_identity)):
    uid = _uid(ident)
    lang = "zh" if lang == "zh" else "en"
    doc = user_data.read(uid)
    if doc.get("lang") != lang:                  # push messages are worded in the language the site was last used in
        doc = user_data.update(uid, lambda d: (d.__setitem__("lang", lang), d)[1])
    return {**_view(doc), "push_key": webpush.public_key()}


@router.post("/alerts")
def create_alert(body: dict = Body(...), ident: dict = Depends(current_identity)):
    market, code = body.get("market"), alerts.clean_code(body.get("market"), body.get("code"))
    price = alerts.live_price(market, code) if market in alerts.MARKETS and code and body.get("kind") == "price" else None
    try:
        alert = alerts.new_alert(body, price)
        user_data.update(_uid(ident), lambda doc: alerts.add_alert(doc, alert))
    except alerts.AlertError as e:
        raise HTTPException(409 if e.code in ("too_many", "duplicate") else 422, e.code)
    return alert


@router.delete("/alerts/{alert_id}")
def delete_alert(alert_id: str, ident: dict = Depends(current_identity)):
    def apply(doc):
        before = doc.get("alerts") or []
        doc["alerts"] = [a for a in before if a.get("id") != alert_id]
        return len(doc["alerts"]) != len(before)
    if not user_data.update(_uid(ident), apply):
        raise HTTPException(404, "not found")
    return {"ok": True}


@router.post("/alerts/settings")
def alert_settings(body: dict = Body(...), ident: dict = Depends(current_identity)):
    if not isinstance(body.get("earnings"), bool):
        raise HTTPException(422, "earnings must be true or false")
    user_data.update(_uid(ident), lambda doc: doc.setdefault("settings", {}).__setitem__("earnings", body["earnings"]))
    return {"settings": {"earnings": body["earnings"]}}


@router.post("/alerts/seen")
def alerts_seen(ident: dict = Depends(current_identity)):
    stamp = alerts.now_iso()
    user_data.update(_uid(ident), lambda doc: doc.__setitem__("seen", stamp) if doc.get("inbox") else None)
    return {"unread": 0}


# ── Browser notifications ─────────────────────────────────────────────────────

@router.post("/push")
def add_push(body: dict = Body(...), ident: dict = Depends(current_identity)):
    sub = webpush.clean_subscription(body.get("subscription"))
    if not sub:
        raise HTTPException(422, "not a browser push subscription")
    uid = _uid(ident)
    # One browser belongs to one account: on a shared computer the next person must not get the last one's alerts
    for other in user_data.all_ids():
        if other != uid and any(s.get("endpoint") == sub["endpoint"] for s in user_data.read(other).get("push") or []):
            user_data.update(other, lambda doc: alerts.remove_push(doc, sub["endpoint"]))
    user_data.update(uid, lambda doc: alerts.add_push(doc, sub))
    return {"ok": True}


@router.post("/push/remove")
def remove_push(body: dict = Body(...), ident: dict = Depends(current_identity)):
    endpoint = body.get("endpoint")
    if not isinstance(endpoint, str):
        raise HTTPException(422, "endpoint required")
    user_data.update(_uid(ident), lambda doc: alerts.remove_push(doc, endpoint))
    return {"ok": True}


@router.post("/push/test")
def test_push(body: dict = Body(...), ident: dict = Depends(current_identity)):
    uid, endpoint, now = _uid(ident), body.get("endpoint"), time.time()

    def apply(doc):
        sub = next((s for s in doc.get("push") or [] if s.get("endpoint") == endpoint), None)
        recent = [t for t in doc.get("push_tests") or [] if now - t < 3600]
        if sub and len(recent) < 5:
            doc["push_tests"] = recent + [now]
        return sub, len(recent)
    sub, recent = user_data.update(uid, apply)
    if not sub:
        raise HTTPException(404, "this browser is not registered")
    if recent >= 5:
        raise HTTPException(429, "too many tests")
    lang = user_data.read(uid).get("lang") or "en"
    result = webpush.send(sub, alerts.message({"kind": "test"}, lang))
    if result == "gone":
        user_data.update(uid, lambda doc: alerts.remove_push(doc, endpoint))
    return {"result": result}
