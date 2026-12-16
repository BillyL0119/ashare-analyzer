"""
Local dev server for the quote pages (/api/us/quote/*) and the events calendar (/api/events/*).

It runs the new routers plus the US routers they read from, without the production startup warmers, and
forwards every other GET under /api to production (read only), so the rest of the site works in the Vite
preview. Writes (POST, PUT, ...) to anything it does not serve itself are refused: a dev machine must never
send orders, sign-ups or analytics to production.

    cd backend
    .venv/bin/uvicorn tools.dev_quote_app:app --port 8001          # any free port
    cd ../frontend
    API_TARGET=http://localhost:8001 npx vite --port 5173

The minimal venv (backend/.venv) has fastapi, uvicorn, requests, pandas, numpy, httpx, pytest and pyflakes;
routers that need akshare (news, A-share data) are served by production through the forwarder.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))     # backend/ (routers, services)

import httpx  # noqa: E402
from fastapi import FastAPI, Request, Response  # noqa: E402

from routers import (  # noqa: E402
    events_calendar, factors, fundamentals, quote_history, quote_holders, quote_kline, quote_stats, quote_summary,
    screener, us_market, us_stocks,
)

PROD = os.getenv("DEV_FORWARD_TO", "https://bestfriendstock.com")

app = FastAPI(title="bestfriendstock dev: quote pages")
app.include_router(us_stocks.router, prefix="/api/us")
app.include_router(us_market.router, prefix="/api/us/market")
app.include_router(fundamentals.router, prefix="/api/us/fundamentals")
app.include_router(screener.router, prefix="/api/us/screener")
app.include_router(quote_summary.router, prefix="/api/us/quote")
app.include_router(quote_stats.router, prefix="/api/us/quote")
app.include_router(quote_history.router, prefix="/api/us/quote")
app.include_router(quote_kline.router, prefix="/api/us/quote")
app.include_router(quote_holders.router, prefix="/api/us/quote")
app.include_router(events_calendar.router, prefix="/api/events")
app.include_router(factors.router, prefix="/api/us/factors")
from routers import kline_training  # noqa: E402
app.include_router(kline_training.router, prefix="/api/kline-training")
# The chart story. A dev machine has no AI key, so the page would only ever show the facts: without a key a
# stand-in "AI" retells the first facts, which is enough to look at the panel. DEV_STORY=facts keeps it silent.
from routers import quote_story  # noqa: E402
from services import kline_story as _story  # noqa: E402
app.include_router(quote_story.router, prefix="/api/us/chart-story")


def _stand_in(messages):
    if os.getenv("DEV_STORY") == "facts":
        return None
    en, zh = messages[1]["content"].split("\n\nAnswer with")[0].split("\n\nFACTS (Chinese, the same facts)\n")

    def fit(lead, lines, joint, limit):          # as many of the first facts as a real answer is long
        text = lead
        for line in lines[1:]:
            if len(text) + len(line) > limit:
                break
            text += joint + line
        return text
    return {"zh": fit("（本机没有 AI 密钥，这是占位文字。）", zh.split("\n"), "", 240),
            "en": fit("(No AI key on this machine: stand-in text.)", en.split("\n")[1:], " ", 700)}


if not os.getenv("DEEPSEEK_API_KEY"):
    _story._ask = _stand_in

# Admin quant desk with the admin check stubbed out: only ever on a dev machine, which is the only place a fake
# session can reach it (production keeps services.auth.require_admin on every request).
from routers.quant import quant_router  # noqa: E402
from services import auth as _auth  # noqa: E402
app.include_router(quant_router, prefix="/api/admin/quant")
from routers.journal import journal_router  # noqa: E402
app.include_router(journal_router, prefix="/api/admin/journal")
app.dependency_overrides[_auth.require_admin] = lambda: {"email": "dev-admin@localhost"}
# Account routes (watchlist sync, alerts) for one fixed dev account; files go to backend/data/accounts as on the server.
# Delete data/accounts/ and data/push/ after testing.
from routers.me import router as me_router  # noqa: E402
from routers.pairs import router as pairs_router  # noqa: E402
app.include_router(pairs_router, prefix="/api/pairs")
# The strategy back-test (US symbols run here: Nasdaq prices; A-share ones need akshare and go to production) and the
# many-stock evidence (needs data/strategy_evidence.json: copy the server's, or leave it and see "not ready").
from routers.backtest import router as backtest_router  # noqa: E402
from routers.evidence import router as evidence_router  # noqa: E402
app.include_router(backtest_router, prefix="/api/stock/backtest")
app.include_router(evidence_router, prefix="/api/evidence")
# Build-your-own rules. "The rule on every stock" needs the factor lab's cached prices, which a dev machine does not
# have (the page then says so). Without a DeepSeek key a stand-in reads a few fixed words from the sentence, which is
# enough to look at the flow; the real translation is tried on the server.
from routers.rule_lab import router as rule_lab_router  # noqa: E402
from services import rule_text as _rule_text  # noqa: E402
app.include_router(rule_lab_router, prefix="/api/rules")


def _rule_stand_in(text):
    low = text.lower()
    buy, sell, missed = [], [], []
    if "金叉" in text or "golden cross" in low:
        buy.append({"k": "ma_cross", "fast": 5, "slow": 20, "dir": "up"})
    if "死叉" in text or "death cross" in low:
        sell.append({"k": "ma_cross", "fast": 5, "slow": 20, "dir": "down"})
    if "超卖" in text or "oversold" in low:
        buy.append({"k": "rsi_side", "level": 30, "dir": "below"})
    if "超买" in text or "overbought" in low:
        sell.append({"k": "rsi_side", "level": 70, "dir": "above"})
    if "止损" in text or "stop" in low:
        sell.append({"k": "stop_loss", "pct": 8})
    if "成交量" in text:
        missed.append("成交量")
    if "volume" in low:
        missed.append("volume")
    if "bad" in low:
        sell.append({"k": "moon_phase"})           # something outside the list: must be dropped and counted
    return {"buy": {"all": True, "when": buy}, "sell": {"all": False, "when": sell}, "missed": missed}


if not os.getenv("DEEPSEEK_API_KEY"):
    _rule_text._ask = _rule_stand_in
# Tencent's K-line feed often gives nothing outside China: on a dev machine fall back to production's history route
from routers import us_stocks as _us  # noqa: E402
_real_history = _us._tencent_history


def _history_or_production(sym, days=365, bars=0):
    rows = _real_history(sym, days, bars=bars)
    if rows:
        return rows
    import requests
    try:
        return requests.get(f"{PROD}/api/us/stock/{sym}/history", params={"count": 1000}, timeout=20).json().get("data") or []
    except Exception:
        return []


_us._tencent_history = _history_or_production
app.include_router(me_router, prefix="/api/me")
# Paper trading on local files (data/paper_trading/*.json: delete them after testing). The order matcher, the
# corporate-actions pass and the automatic-rules pass run here as on the server, on these local accounts only.
from routers import paper_trading as _paper  # noqa: E402
app.include_router(_paper.router, prefix="/api/paper")
from routers import simulation as _simulation  # noqa: E402      (US, HK and Japan run here; A-shares need akshare)
app.include_router(_simulation.router, prefix="/api/simulation")
app.dependency_overrides[_auth.current_identity] = lambda: {"id": "dev-user", "email": "dev-user@localhost", "confirmed": True}

_client = httpx.AsyncClient(timeout=40, follow_redirects=False)
_PASS_HEADERS = ("accept", "accept-language", "user-agent")


@app.api_route("/api/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"])
async def forward(path: str, request: Request):
    if request.method not in ("GET", "HEAD"):
        return Response(status_code=405, content="dev server: writes are not forwarded to production")
    headers = {k: v for k, v in request.headers.items() if k.lower() in _PASS_HEADERS}
    r = await _client.get(f"{PROD}/api/{path}", params=request.query_params, headers=headers)
    return Response(content=r.content, status_code=r.status_code, media_type=r.headers.get("content-type"))
