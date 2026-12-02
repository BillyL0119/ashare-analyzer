"""
JavaScript errors from visitors' browsers, so a broken page is noticed without someone writing in.

  POST /api/client-errors              the site reports an uncaught error, a failed promise or an error box
                                       (frontend/src/utils/errorReport.js): message, stack, page path, UI, build
  GET  /api/admin/client-errors        admin: the errors, grouped, newest first
  POST /api/admin/client-errors/clear  admin: forget them (after a fix is out)
  GET  /api/health/client-errors       counts only, public: how many visitors' pages hit an error in the last 24 hours
                                       (read by tools/maintenance_check.py, which opens an issue when it is high)

The same error from many visitors is one row (grouped by message and the first line of its stack) with a count,
first and last time, a few page paths and the kinds of browser it happened in. Nothing identifies a visitor: no
IP address, no account, no query string, only a browser family ("Chrome", "Safari on iPhone").
Stored in data/client_errors/errors.json (not in the repo), at most MAX_GROUPS groups.
"""

import fcntl
import hashlib
import json
import os
import re
import threading
import time
from collections import deque
from datetime import datetime, timezone

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from security import clean_text
from services import auth

router = APIRouter()
admin_router = APIRouter()
health_router = APIRouter()

DIR = os.path.join(os.path.dirname(__file__), "..", "data", "client_errors")
PATH = os.path.join(DIR, "errors.json")
MAX_GROUPS = 300
PER_IP_HOUR = 20
SITE_DAY = 3000
KINDS = ("error", "rejection", "boundary")

_lock = threading.Lock()
_per_ip: dict = {}
_site = deque()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "?"
    return (request.headers.get("x-real-ip") or peer) if peer in ("127.0.0.1", "::1") else peer


def _allowed(ip: str, now: float) -> bool:
    with _lock:
        while _site and now - _site[0] > 86400:
            _site.popleft()
        dq = _per_ip.setdefault(ip, deque())
        while dq and now - dq[0] > 3600:
            dq.popleft()
        if len(dq) >= PER_IP_HOUR or len(_site) >= SITE_DAY:
            return False
        dq.append(now)
        _site.append(now)
        if len(_per_ip) > 5000:
            for k in [k for k, d in _per_ip.items() if not d or now - d[-1] > 3600]:
                _per_ip.pop(k, None)
        return True


def browser_family(ua: str) -> str:
    ua = ua or ""
    if "bfs-browser-check" in ua:
        return "our own daily check"
    device = "iPhone" if "iPhone" in ua else "iPad" if "iPad" in ua else "Android" if "Android" in ua else ""
    app = next((n for n, pat in (("WeChat", "MicroMessenger"), ("Instagram", "Instagram"), ("TikTok", "musical_ly|BytedanceWebview|TikTok"),
                                 ("Facebook", "FBAN|FBAV")) if re.search(pat, ua)), None)
    name = app or ("Edge" if "Edg/" in ua else "Firefox" if "Firefox/" in ua else "Chrome" if "Chrome/" in ua or "CriOS" in ua
                   else "Safari" if "Safari/" in ua else "other")
    return f"{name} on {device}" if device else name


def _top_frame(stack: str) -> str:
    """The first stack line that names a file of ours, without the build's hash and position, so one bug keeps one
    group across builds."""
    for line in (stack or "").splitlines()[:6]:
        m = re.search(r"/assets/([A-Za-z0-9_]+)-[A-Za-z0-9_-]{6,}\.js", line)
        if m:
            return m.group(1)
    return ""


def fingerprint(kind: str, message: str, stack: str) -> str:
    msg = re.sub(r"\d+", "N", message)[:160]
    return hashlib.sha1(f"{kind}|{msg}|{_top_frame(stack)}".encode()).hexdigest()[:12]


def _read() -> dict:
    try:
        with open(PATH, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _update(fn):
    os.makedirs(DIR, exist_ok=True)
    with open(PATH + ".lock", "w") as lf:
        fcntl.flock(lf, fcntl.LOCK_EX)
        data = _read()
        out = fn(data)
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, PATH)
        return out


def record(kind: str, message: str, stack: str, path: str, ui: str, build: str, ua: str, now: str = None) -> str:
    now = now or _now()
    fp = fingerprint(kind, message, stack)
    family = browser_family(ua)

    def apply(data):
        g = data.get(fp)
        if g is None:
            if len(data) >= MAX_GROUPS:                         # make room: drop the group seen longest ago
                data.pop(min(data, key=lambda k: data[k]["last"]))
            g = data[fp] = {"kind": kind, "message": message, "stack": stack, "count": 0, "first": now, "paths": {},
                            "browsers": {}, "builds": []}
        g["count"] += 1
        g["last"] = now
        g["recent"] = ([now] + g.get("recent", []))[:200]       # times of the latest reports, for the 24-hour count
        for bucket, key in (("paths", path), ("browsers", f"{family} · {ui}" if ui else family)):
            if key and (key in g[bucket] or len(g[bucket]) < 12):
                g[bucket][key] = g[bucket].get(key, 0) + 1
        if build and build not in g["builds"]:
            g["builds"] = (g["builds"] + [build])[-5:]
    _update(apply)
    return fp


@router.post("")
def report(request: Request, body: dict = Body(...)):
    kind = body.get("kind") if body.get("kind") in KINDS else "error"
    message = clean_text(str(body.get("message") or ""))[:300].strip()
    if len(message) < 3:
        raise HTTPException(422, "message required")
    if not _allowed(_client_ip(request), time.time()):
        return JSONResponse({"ok": True}, status_code=202)      # over the limit: accepted and dropped
    stack = clean_text(str(body.get("stack") or ""), keep_newlines=True)[:1500]
    stack = re.sub(r"https?://[^/\s)]+", "", stack)             # file paths only, no hosts
    path = clean_text(str(body.get("path") or ""))[:120].split("?")[0]
    if not path.startswith("/"):
        path = ""
    ui = body.get("ui") if body.get("ui") in ("desktop", "mobile") else ""
    build = re.sub(r"[^A-Za-z0-9_.-]", "", str(body.get("build") or ""))[:24]
    record(kind, message, stack, path, ui, build, request.headers.get("user-agent", ""))
    return {"ok": True}


def _recent(g: dict, since: str) -> int:
    return sum(1 for t in g.get("recent", []) if t >= since)


@admin_router.get("")
def list_errors(_: dict = Depends(auth.require_admin)):
    data = _read()
    since = datetime.fromtimestamp(time.time() - 86400, timezone.utc).isoformat(timespec="seconds")
    rows = [{"id": k, **{x: g[x] for x in ("kind", "message", "stack", "count", "first", "last", "paths", "browsers", "builds")},
             "last_24h": _recent(g, since)} for k, g in data.items()]
    rows.sort(key=lambda r: r["last"], reverse=True)
    return JSONResponse({"errors": rows, "total": sum(r["count"] for r in rows), "last_24h": sum(r["last_24h"] for r in rows)},
                        headers={"Cache-Control": "no-store"})


@admin_router.post("/clear")
def clear_errors(_: dict = Depends(auth.require_admin)):
    _update(lambda data: data.clear())
    return {"ok": True}


@health_router.get("/client-errors")
def health():
    """Counts only (no messages): reports in the last 24 hours, not counting our own daily browser check."""
    data = _read()
    since = datetime.fromtimestamp(time.time() - 86400, timezone.utc).isoformat(timespec="seconds")
    real = [g for g in data.values() if set(g.get("browsers", {})) - {k for k in g.get("browsers", {}) if k.startswith("our own daily check")}]
    n = sum(_recent(g, since) for g in real)
    kinds = sum(1 for g in real if _recent(g, since))
    return JSONResponse({"reports_24h": n, "distinct_24h": kinds}, headers={"Cache-Control": "no-store"})
