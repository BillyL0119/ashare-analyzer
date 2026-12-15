"""
"联系我们" — the site's contact form, in place of a personal e-mail address on the pages.

  POST /api/contact                 {topic, message, email?, name?, page?, lang?, website (must stay empty)}
  GET  /api/admin/contact           admin only: the latest messages, newest first
  POST /api/admin/contact/{id}/done admin only: mark one as handled

Messages are stored on the server only (data/contact/messages.jsonl, gitignored). An e-mail address is optional and
used only to reply. Spam guards: a hidden field that people never fill, 5 messages an hour per address, 300 a day for
the whole site, length limits.
"""
import json
import os
import re
import threading
import time
import uuid
from collections import deque

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from services import auth

router = APIRouter()
admin_router = APIRouter()
DIR = os.path.join(os.path.dirname(__file__), "..", "data", "contact")
PATH = os.path.join(DIR, "messages.jsonl")
TOPICS = ("bug", "data", "idea", "privacy", "school", "report", "other")   # report: a nickname reported in the iOS app
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")
_lock = threading.Lock()
_per_ip: dict = {}
_site = deque()


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else ""
    if peer in ("127.0.0.1", "::1"):                  # behind nginx: the real address is in X-Real-IP
        return request.headers.get("x-real-ip", peer)
    return peer


def _allowed(ip: str) -> bool:
    now = time.time()
    with _lock:
        while _site and now - _site[0] > 86400:
            _site.popleft()
        hits = [t for t in _per_ip.get(ip, []) if now - t < 3600]
        if len(hits) >= 5 or len(_site) >= 300:
            _per_ip[ip] = hits
            return False
        hits.append(now)
        _per_ip[ip] = hits
        _site.append(now)
        return True


def _clean(s, n):
    from security import clean_text
    return clean_text(str(s or ""), keep_newlines=True).strip()[:n]


@router.post("")
def send(request: Request, body: dict = Body(...)):
    if body.get("website"):                            # the hidden field: only bots fill it
        return {"ok": True}
    message = _clean(body.get("message"), 3000)
    if len(message) < 5:
        raise HTTPException(422, "message too short")
    topic = body.get("topic") if body.get("topic") in TOPICS else "other"
    email = _clean(body.get("email"), 254)
    if email and not _EMAIL.match(email):
        raise HTTPException(422, "e-mail address looks wrong")
    if not _allowed(_client_ip(request)):
        raise HTTPException(429, "too many messages, try again later")
    row = {"id": uuid.uuid4().hex[:12], "ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "topic": topic, "message": message,
           "email": email or None, "name": _clean(body.get("name"), 80) or None, "page": _clean(body.get("page"), 200) or None,
           "lang": _clean(body.get("lang"), 5) or None, "done": False}
    os.makedirs(DIR, exist_ok=True)
    with _lock, open(PATH, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
    return {"ok": True}


def _read_all():
    try:
        with open(PATH, encoding="utf-8") as fh:
            rows = [json.loads(line) for line in fh if line.strip()]
    except OSError:
        return []
    done = {r["id"] for r in rows if r.get("mark_done")}
    return [{**r, "done": r.get("done") or r["id"] in done} for r in rows if not r.get("mark_done")]


@admin_router.get("")
def latest(_: dict = Depends(auth.require_admin)):
    rows = _read_all()[::-1][:300]
    return JSONResponse({"messages": rows, "open": sum(1 for r in rows if not r["done"])}, headers={"Cache-Control": "no-store"})


@admin_router.post("/{mid}/done")
def mark_done(mid: str, _: dict = Depends(auth.require_admin)):
    if not re.fullmatch(r"[0-9a-f]{12}", mid):
        raise HTTPException(404, "not found")
    with _lock, open(PATH, "a", encoding="utf-8") as fh:
        fh.write(json.dumps({"id": mid, "mark_done": True}) + "\n")
    return {"ok": True}
