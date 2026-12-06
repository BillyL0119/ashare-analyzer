"""Security layer for the API: security headers, per-IP rate limiting, scanner auto-ban,
request size cap and generic error responses. Pure ASGI, no extra dependencies."""

import json
import logging
import os
import re
import time
from collections import defaultdict, deque

logger = logging.getLogger("security")

# ── Configuration ────────────────────────────────────────────────────────────

DEFAULT_ORIGINS = [
    "https://bestfriendstock.com",
    "https://www.bestfriendstock.com",
    "http://localhost:5173",
    "http://localhost:3000",
    "http://127.0.0.1:5173",
]


def allowed_origins() -> list[str]:
    extra = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
    return DEFAULT_ORIGINS + extra


MAX_BODY_BYTES = 256 * 1024          # no endpoint here takes more than a chat message
TRUSTED_PROXIES = {"127.0.0.1", "::1"}

# (path prefix, method or "*", max requests, window seconds) — first match wins
RATE_RULES = [
    # Limits are per IP and deliberately generous: a school or office shares one IP, and
    # the endpoints that spend LLM credits also keep their own per-device limits.
    ("/api/ai/chat",         "POST", 40, 60),    # each call spends LLM credits
    ("/api/study/ask",       "POST", 20, 60),    # study center AI tutor, also LLM credits
    ("/api/career",          "POST", 30, 60),
    ("/api/universities",    "POST", 30, 60),
    # Creating things that persist on disk: per hour, so a script cycling device ids cannot fill it
    ("/api/paper/games/create", "POST", 10, 3600),
    ("/api/paper/games/join", "POST", 120, 3600),
    ("/api/paper",           "POST", 120, 60),
    ("/api/time-machine",    "POST", 240, 60),   # a day per click when moving through a scenario
    ("/api/governor",        "POST", 120, 60),   # one quarter per decision
    ("/api/classes/create",  "POST", 10, 3600),
    ("/api/classes",         "POST", 120, 60),
    ("/api/moves",           "POST", 30, 60),    # AI explanation of a price move
    ("/api/us/chart-story",  "POST", 30, 60),    # AI telling of a stretch of the K-line chart
    ("/api/rules/from-text", "POST", 20, 60),    # a sentence turned into back-test conditions by AI
    ("/api/rules/many",      "POST", 30, 60),    # a built rule on every S&P 500 stock: CPU work per call
    ("/api/rules",           "POST", 60, 60),    # a built rule on one stock
    ("/api/comments",        "POST", 60, 3600),
    ("/api/export",          "*",    20, 60),    # PDF/Excel generation is CPU heavy
    ("/api/backtest",        "*",    40, 60),
    ("/api/simulation",      "POST", 30, 60),    # Monte Carlo: CPU work per call
    ("/api/me/push/test",    "POST", 10, 3600),  # each one sends a real notification
    ("/api/client-errors",   "POST", 30, 3600),  # browser error reports (the route also keeps its own limits)
    ("/api/me",              "*",   240, 60),    # watchlist sync, alerts, notifications
    ("/api/",                "*",   900, 60),    # everything else
]

# Site-wide budgets, counted over every caller together: a flood from many addresses still cannot run
# up the AI bill or keep the server busy exporting. Every matching rule must have room.
GLOBAL_RULES = [
    ("/api/ai/chat",                "POST", 60, 60),
    ("/api/ai/chat",                "POST", 3000, 86400),
    ("/api/study/ask",              "POST", 40, 60),
    ("/api/study/ask",              "POST", 1500, 86400),
    ("/api/career/mock-interview",  "POST", 30, 60),
    ("/api/career/mock-interview",  "POST", 1000, 86400),
    ("/api/universities/interview", "POST", 30, 60),
    ("/api/universities/interview", "POST", 1000, 86400),
    ("/api/analysis/kline-segment", "POST", 30, 60),
    ("/api/analysis/kline-segment", "POST", 1500, 86400),
    ("/api/moves",                  "POST", 60, 60),
    ("/api/us/chart-story",         "POST", 60, 60),
    ("/api/us/chart-story",         "POST", 3000, 86400),
    ("/api/rules/from-text",        "POST", 40, 60),
    ("/api/rules/from-text",        "POST", 2000, 86400),
    ("/api/rules/many",             "POST", 120, 60),
    ("/api/export",                 "*",    40, 60),
]

# Paths no legitimate client requests: hitting them marks the IP as a scanner.
HONEYPOT_FRAGMENTS = (
    "/.env", "/.git", "/wp-admin", "/wp-login", "/wp-content", "/xmlrpc.php", "/phpmyadmin",
    "/vendor/phpunit", "/cgi-bin", "/.aws", "/.ssh", "/actuator", "/boaform", "/shell",
    "/config.json", "/server-status", "/etc/passwd", "../",
)
STRIKES_TO_BAN = 3
BAN_SECONDS = 3600

# ── State (single process) ───────────────────────────────────────────────────

_hits: dict[tuple, deque] = defaultdict(deque)
_global_hits: dict[tuple, deque] = defaultdict(deque)
_strikes: dict[str, int] = defaultdict(int)
_banned_until: dict[str, float] = {}
_last_sweep = 0.0


def _sweep(now: float) -> None:
    global _last_sweep
    if now - _last_sweep < 300:
        return
    _last_sweep = now
    for key in [k for k, d in _hits.items() if not d or now - d[-1] > 300]:
        _hits.pop(key, None)
    for ip in [ip for ip, t in _banned_until.items() if t < now]:
        _banned_until.pop(ip, None)
        _strikes.pop(ip, None)


def client_ip(scope) -> str:
    peer = (scope.get("client") or ("unknown", 0))[0]
    if peer in TRUSTED_PROXIES:
        for name, value in scope.get("headers", []):
            if name == b"x-real-ip":
                return value.decode("latin-1").strip()[:64]
    return peer


def _rule_for(path: str, method: str):
    for prefix, m, limit, window in RATE_RULES:
        if path.startswith(prefix) and (m == "*" or m == method):
            return prefix, m, limit, window
    return None


def check_rate(ip: str, path: str, method: str) -> int:
    """Return 0 if allowed, otherwise seconds to wait."""
    rule = _rule_for(path, method)
    if rule is None:
        return 0
    prefix, m, limit, window = rule
    now = time.time()
    dq = _hits[(ip, prefix, m)]
    while dq and now - dq[0] > window:
        dq.popleft()
    if len(dq) >= limit:
        return max(1, int(window - (now - dq[0])))
    dq.append(now)
    return 0


def check_global(path: str, method: str) -> int:
    """Site-wide budget (GLOBAL_RULES): 0 if allowed, otherwise seconds until there is room."""
    rules = [r for r in GLOBAL_RULES if path.startswith(r[0]) and (r[1] == "*" or r[1] == method)]
    if not rules:
        return 0
    now = time.time()
    for prefix, m, limit, window in rules:
        dq = _global_hits[(prefix, m, window)]
        while dq and now - dq[0] > window:
            dq.popleft()
        if len(dq) >= limit:
            return max(1, int(window - (now - dq[0])))
    for prefix, m, _, window in rules:
        _global_hits[(prefix, m, window)].append(now)
    return 0


# ── Responses ────────────────────────────────────────────────────────────────

async def _send_json(send, status: int, body: dict, extra_headers=()):
    payload = json.dumps(body).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())]
    headers += list(extra_headers)
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": payload})


SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    (b"strict-transport-security", b"max-age=31536000; includeSubDomains"),
    (b"permissions-policy", b"camera=(), microphone=(), geolocation=(), payment=()"),
    (b"cross-origin-resource-policy", b"same-site"),
]
API_CSP = (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'")


class SecurityMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        now = time.time()
        _sweep(now)
        ip = client_ip(scope)
        path = scope.get("path", "")
        method = scope.get("method", "GET")

        # 1. banned scanners
        until = _banned_until.get(ip)
        if until and until > now:
            return await _send_json(send, 403, {"detail": "Forbidden"})

        # 2. honeypot paths -> strike -> temporary ban
        lowered = path.lower()
        if any(f in lowered for f in HONEYPOT_FRAGMENTS):
            _strikes[ip] += 1
            if _strikes[ip] >= STRIKES_TO_BAN:
                _banned_until[ip] = now + BAN_SECONDS
                logger.warning("banned scanner %s for %ss (last path %s)", ip, BAN_SECONDS, path[:80])
            return await _send_json(send, 404, {"detail": "Not Found"})

        # 3. request size cap
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    if int(value) > MAX_BODY_BYTES:
                        return await _send_json(send, 413, {"detail": "Request too large"})
                except ValueError:
                    return await _send_json(send, 400, {"detail": "Bad request"})

        # 4. rate limit per real client IP
        wait = check_rate(ip, path, method)
        if wait:
            logger.info("rate limited %s %s %s", ip, method, path[:60])
            return await _send_json(
                send, 429, {"detail": "Too many requests. Please slow down."},
                [(b"retry-after", str(wait).encode())],
            )

        # 5. site-wide budgets (AI, exports): busy for everyone rather than an unbounded bill
        wait = check_global(path, method)
        if wait:
            logger.warning("site-wide budget reached for %s %s", method, path[:60])
            return await _send_json(
                send, 503, {"detail": "This feature is busy right now. Please try again in a little while."},
                [(b"retry-after", str(min(wait, 3600)).encode())],
            )

        started = False
        too_large = False
        is_api = path.startswith("/api/")

        async def send_with_headers(message):
            nonlocal started
            if too_large:
                # FastAPI turned the oversized read into its own 400; answer 413 instead
                if message["type"] == "http.response.start" and not started:
                    started = True
                    await _send_json(send, 413, {"detail": "Request too large"}, SECURITY_HEADERS)
                return
            if message["type"] == "http.response.start":
                started = True
                existing = {k.lower() for k, _ in message.get("headers", [])}
                headers = list(message.get("headers", []))
                for k, v in SECURITY_HEADERS + ([API_CSP] if is_api else []):
                    if k not in existing:
                        headers.append((k, v))
                message["headers"] = headers
            await send(message)

        # The Content-Length check above does not cover chunked uploads: count what is actually read
        received = 0

        async def capped_receive():
            nonlocal received, too_large
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > MAX_BODY_BYTES:
                    too_large = True
                    raise _BodyTooLarge()
            return message

        try:
            await self.app(scope, capped_receive, send_with_headers)
        except _BodyTooLarge:
            if not started:
                await _send_json(send, 413, {"detail": "Request too large"}, SECURITY_HEADERS)
        except Exception:
            logger.exception("unhandled error on %s %s", method, path[:80])
            if not started:
                await _send_json(send, 500, {"detail": "Internal server error"},
                                 SECURITY_HEADERS)


_INVISIBLE = re.compile("[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")


def clean_text(text: str | None, keep_newlines: bool = False) -> str:
    """Strip control characters, zero-width characters and bidi overrides from user text, so a
    nickname or comment cannot hide text or flip how the text around it is displayed."""
    t = _INVISIBLE.sub("", text or "")
    return t if keep_newlines else t.replace("\n", " ").replace("\t", " ")


class _BodyTooLarge(Exception):
    pass


def internal_error():
    """Log the active exception server-side and return a generic 500 for the client."""
    from fastapi import HTTPException
    logger.exception("internal error")
    return HTTPException(status_code=500, detail="Internal server error")
