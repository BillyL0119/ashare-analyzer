"""
Admin research desk: serves the file research/signals.py builds on Billy's Mac and tools/quant_publish.py uploads.

  /api/admin/quant/signals  GET  admin only: trend state, large-cap factor ranking, walk-forward record; the split
                                 trend rule's check-day decisions are read live from SPY's closes
  /api/admin/quant/markets  GET  what the desk's chart can open (futures, crypto) and its hundred indicators
  /api/admin/quant/bars     GET  ?inst=us:AAPL|fut:GC|crypto:BTC &interval=1d|1wk|1mo: the bars
  /api/admin/quant/indicators GET the same, plus &ind=rsi:14;macd:12,26,9: those indicators on the same bars
  /api/admin/quant/levels   GET  the same bars' support and resistance, computed (services/levels.py), with the
                                 record of such levels; POST /levels/explain: an AI puts those figures into words
  /api/admin/quant/board    GET  ?market=us|crypto &sort=cagr|lead|timing &rule= &q= &offset= &limit=: one page of the
                                 strategy board (services/strategy_board.py): textbook rules on every large US stock
                                 or coin, ranked, each beside what luck would have made

The chart's data is public market data (Nasdaq, Sina, Binance: services/desk_markets.py), not Sharadar's; it sits
behind the admin check because Billy asked for these tools on his own desk only.

The numbers derive from Sharadar data under a personal licence, so the route sits behind services.auth.require_admin
(checked on every request) and the response is never cached by a browser or proxy.
"""
import json
import os

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import JSONResponse

from services import auth

quant_router = APIRouter()
health_router = APIRouter()         # public, mounted at /api/health: only ages in days, nothing from the desk itself
SIGNALS = os.path.join(os.path.dirname(__file__), "..", "data", "quant", "signals.json")
_cache = {"mtime": None, "data": None}


def _load():
    try:
        mtime = os.path.getmtime(SIGNALS)
    except OSError:
        return None
    if _cache["mtime"] != mtime:
        with open(SIGNALS) as fh:
            _cache["data"] = json.load(fh)
        _cache["mtime"] = mtime
    return _cache["data"]


@quant_router.get("/signals")
def signals(_: dict = Depends(auth.require_admin)):
    data = _load()
    if data is None:
        raise HTTPException(404, "No research file has been published yet")
    split = (data.get("trend") or {}).get("split")
    if split:
        # today's reading of the split trend rule from SPY's closes (between weekly files)
        try:
            from services import nasdaq as nq
            from services.trend_split_live import live_status
            live = live_status(split, nq.daily_history("SPY"))
            data = {**data, "trend": {**data["trend"], "split": {**split, "live": live}}}
        except Exception:
            pass
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


# ── AI 解读 (plain-language reading of the desk; explains, never advises) ──────────────────────────────────────
EXPLAIN = os.path.join(os.path.dirname(__file__), "..", "data", "quant", "explain.json")
_explain_lock = __import__("threading").Lock()


def _read_explain():
    try:
        with open(EXPLAIN, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


@quant_router.get("/explain")
def explain_cached(_: dict = Depends(auth.require_admin)):
    """The explanation for the file now published, if one was made (never calls the model)."""
    from services.quant_explain import cache_key
    data = _load()
    if data is None:
        raise HTTPException(404, "No research file has been published yet")
    hit = _read_explain().get(cache_key(data))
    return JSONResponse(hit or {"available": False}, headers={"Cache-Control": "no-store"})


@quant_router.post("/explain")
def explain_make(_: dict = Depends(auth.require_admin)):
    """Make the explanation for the published file (one model call, then kept until the next weekly file)."""
    from services.quant_explain import cache_key, generate
    data = _load()
    if data is None:
        raise HTTPException(404, "No research file has been published yet")
    key = cache_key(data)
    with _explain_lock:
        store = _read_explain()
        if key in store:
            return JSONResponse(store[key], headers={"Cache-Control": "no-store"})
    res = generate(data)
    if res is None:
        raise HTTPException(503, "The explanation could not be written right now. Try again later.")
    with _explain_lock:
        store = {key: res}                                   # only the current week's explanation is kept
        tmp = EXPLAIN + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(store, fh, ensure_ascii=False)
        os.replace(tmp, EXPLAIN)
    return JSONResponse(res, headers={"Cache-Control": "no-store"})


# ── 图表 (the desk's chart: US stocks, futures, crypto and the indicator library) ─────────────────────────────
NO_STORE = {"Cache-Control": "no-store"}


def _series(inst: str, interval: str):
    from services import desk_markets
    if interval not in desk_markets.INTERVALS:
        raise HTTPException(400, {"code": "bad_interval"})
    if not desk_markets.parse(inst):
        raise HTTPException(400, {"code": "bad_instrument"})
    s = desk_markets.series(inst, interval)
    if not s:
        raise HTTPException(404, {"code": "no_data"})
    return s


@quant_router.get("/markets")
def markets(_: dict = Depends(auth.require_admin)):
    from services import desk_markets, indicator_lib
    return JSONResponse({**desk_markets.catalogue(),
                         "categories": [{"id": c, "zh": zh, "en": en} for c, zh, en in indicator_lib.CATEGORIES],
                         "indicators": indicator_lib.catalogue(), "max_indicators": indicator_lib.MAX_PER_CALL},
                        headers=NO_STORE)


@quant_router.get("/bars")
def desk_bars(inst: str = Query(..., max_length=24), interval: str = Query("1d", max_length=4),
              _: dict = Depends(auth.require_admin)):
    from services import desk_markets
    s = _series(inst, interval)
    rows = desk_markets.page_rows(s)
    out = {k: v for k, v in s.items() if k != "bars"}
    out.update({"columns": ["date", "open", "high", "low", "close", "volume"] + ([] if interval == "1d" else ["end"]),
                "bars": rows, "from": rows[0][0], "to": rows[-1][-1] if interval != "1d" else rows[-1][0],
                "stamp": desk_markets.stamp(s)})
    return JSONResponse(out, headers=NO_STORE)


@quant_router.get("/indicators")
def desk_indicators(inst: str = Query(..., max_length=24), interval: str = Query("1d", max_length=4),
                    ind: str = Query("", max_length=800), _: dict = Depends(auth.require_admin)):
    """The indicators asked for, computed on the bars /bars serves. `stamp` is the same in both answers while the
    bars are the same, so the page can tell when it has to read the bars again."""
    from services import desk_markets, indicator_lib
    s = _series(inst, interval)
    done, skipped = desk_markets.indicators_for(s, indicator_lib.parse_request(ind))
    return JSONResponse({"inst": s["inst"], "interval": interval, "stamp": desk_markets.stamp(s),
                         "indicators": done, "skipped": skipped}, headers=NO_STORE)


@quant_router.get("/levels")
def desk_levels(inst: str = Query(..., max_length=24), interval: str = Query("1d", max_length=4),
                _: dict = Depends(auth.require_admin)):
    """Support and resistance of the bars /bars serves, worked out by the program (services/levels.py), with the
    record of such levels on this history and, for US stocks on daily candles, on many stocks."""
    from services import level_story
    return JSONResponse(level_story.view(_series(inst, interval)), headers=NO_STORE)


@quant_router.post("/levels/explain")
def desk_levels_explain(inst: str = Query(..., max_length=24), interval: str = Query("1d", max_length=4),
                        lang: str = Query("zh", max_length=8), _: dict = Depends(auth.require_admin)):
    """The AI's explanation of those figures (it is given nothing else and its text is checked against them)."""
    from services import level_story
    return JSONResponse(level_story.story(_series(inst, interval), "zh" if lang == "zh" else "en"), headers=NO_STORE)


# ── 策略广场 (the strategy board: textbook rules ranked by return, each figure set against luck) ────────────────

@quant_router.get("/board")
def desk_board(market: str = Query("us", max_length=8), sort: str = Query("cagr", max_length=8), rule: str = Query("all", max_length=16),
               q: str = Query("", max_length=12), offset: int = Query(0, ge=0, le=100000), limit: int = Query(50, ge=1, le=200),
               _: dict = Depends(auth.require_admin)):
    """One page of the board of a market, with the market's summary. {"ready": false} until the file has been built
    (tools/strategy_board_build.py)."""
    from services import strategy_board
    if market not in ("us", "crypto"):
        raise HTTPException(400, {"code": "bad_market"})
    return JSONResponse(strategy_board.view(market, sort, rule, q, offset, limit), headers=NO_STORE)


@health_router.get("/quant-freshness")
def quant_freshness():
    """How old the admin desk's files are, in days (None = never published). Read by the daily maintenance check
    (tools/maintenance_check.py) so a weekly update that silently stopped (Mac off, Sharadar subscription ended) is noticed
    from outside the Mac. Public on purpose: it carries no figures from the desk."""
    now = __import__("time").time()

    def age(path):
        try:
            return round((now - os.path.getmtime(path)) / 86400, 2)
        except OSError:
            return None
    return JSONResponse({"desk_age_days": age(SIGNALS), "live_record_age_days": age(os.path.join(os.path.dirname(SIGNALS), "live_state.json"))},
                        headers={"Cache-Control": "no-store"})
