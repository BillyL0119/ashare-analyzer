"""
Build-your-own rules for the back-test page: /api/rules

  POST /api/rules/backtest/{symbol}   body {"rule", "period", "market"}: the rule on one stock. The answer has the
        shape of GET /api/stock/backtest/{symbol} (routers/backtest.py: equity curve, trades, buy-and-hold, the
        benchmark), with "strategy": "custom", the rule in its canonical form, and "halves": the same rule on the
        first and on the second half of the window, each next to buying and holding.
  POST /api/rules/many                body {"rule", "symbol"?}: the rule on every S&P 500 stock with five years of
        prices (the stocks and the window of /api/evidence/ma), and where `symbol` sits among them. US only.
  POST /api/rules/from-text           body {"text"}: a sentence turned into conditions by AI, for the reader to
        check (services/rule_text.py).

A rule is a list of conditions picked from services/rules.KINDS. The server looks every condition up in that list
and runs its own code for it; nothing a visitor sends is executed. A rule that is not made of those conditions is
answered with 400 and {"code", "where", "detail"}, which the page turns into a sentence.
POST throughout: a rule is a JSON body, and no crawler or cache should replay these.
"""
import json
import logging
import re
import threading
import time
from collections import OrderedDict
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from routers import backtest as bt
from services import backtest_engine as be
from services import rates, rule_text, rules

router = APIRouter()
logger = logging.getLogger("rule_lab")

_SYMBOL = re.compile(r"[A-Za-z0-9.\-]{1,12}")
_TTL = 3600
_kept: OrderedDict = OrderedDict()            # answers of the last hour, at most _MAX of them
_MAX = 120                                    # a ten-year answer is about 0.4 MB (three daily series and their dates)
_lock = threading.Lock()
_many_lock = threading.Lock()                 # one many-stock run at a time: each takes a fraction of a second of CPU


class RuleBody(BaseModel):
    rule: dict
    period: str = "5y"
    market: Optional[str] = None


class ManyBody(BaseModel):
    rule: dict
    symbol: Optional[str] = None


class TextBody(BaseModel):
    text: str


def _rule(raw) -> dict:
    try:
        return rules.validate(raw)
    except rules.BadRule as e:
        raise HTTPException(400, {"code": e.code, "where": e.where, "detail": e.detail})


def _get(key):
    with _lock:
        hit = _kept.get(key)
        if hit and time.time() - hit[0] < _TTL:
            _kept.move_to_end(key)
            return hit[1]
    return None


def _put(key, value):
    with _lock:
        _kept[key] = (time.time(), value)
        while len(_kept) > _MAX:
            _kept.popitem(last=False)
    return value


def _run(dates, closes, read, rule, start, mk, fund, st, upto=None) -> dict:
    """The rule over closes[start:upto]: read from `read`, the money counted on `closes`."""
    end = len(closes) if upto is None else upto
    kw = {**st, "cash_daily": None if st["cash_daily"] is None else st["cash_daily"][:end]}
    return be.run(dates[:end], closes[:end], rules.signals(read[:end], rule, start), mk == "cn", fund, start, **kw)


def _half(r) -> dict:
    """One half of the window. "buys" counts a position still open at the half's end: the rule did act there."""
    return {"rule": r["total_return"], "hold": r["hold_return"], "trades": r["total_trades"],
            "buys": r["total_trades"] + (1 if r["open_position"] else 0), "time_in_market": r["time_in_market"]}


@router.post("/backtest/{symbol}")
def rule_backtest(symbol: str, body: RuleBody):
    if not _SYMBOL.fullmatch(symbol or ""):
        raise HTTPException(400, "symbol")
    if body.period not in bt.PERIODS:
        raise HTTPException(400, "period must be one of: 1y 2y 3y 5y 10y")
    rule = _rule(body.rule)
    mk = bt._market(symbol, body.market)
    key = ("one", mk, symbol.upper(), body.period, json.dumps(rule, sort_keys=True))
    hit = _get(key)
    if hit:
        return hit
    limit, warm = bt.PERIODS[body.period], rules.warm_days(rule)
    try:
        dates, closes, fund, src = bt._load(symbol, mk, limit + warm)
        if len(closes) < 30:
            raise HTTPException(400, "Insufficient price data for backtest")
        start = bt._window(len(closes), limit, warm)
        st = bt._settings(mk, fund, dates, False)
        seen = bt._seen(src, closes)
        read = seen or closes
        result = _run(dates, closes, read, rule, start, mk, fund, st)
        if seen:
            bt._add_quotes(result, dict(zip(dates, seen)))

        # The same rule on each half of the window: a rule that only worked in one of them is not much of a rule
        n = len(closes) - start
        halves = None
        if n >= 120:
            mid = start + n // 2
            first = _run(dates, closes, read, rule, start, mk, fund, st, upto=mid)
            second = _run(dates, closes, read, rule, mid, mk, fund, st)
            halves = {"split": dates[mid], "first": _half(first), "second": _half(second)}

        bm = bt._benchmark_closes(mk, dates[start:])
        dates, closes = dates[start:], closes[start:]
        if bm and len(bm) >= len(closes) * 0.8:
            bm = bm[-len(closes):]
            result["benchmark_equity"] = [round(1_000_000.0 * v / bm[0], 2) for v in bm]
            result["benchmark_return"] = round((bm[-1] - bm[0]) / bm[0] * 100, 2)
        else:
            result["benchmark_equity"], result["benchmark_return"] = [], None
        name_zh, name_en = bt.BENCHMARK.get(mk, (None, None))
        result.update({
            "dates": dates, "symbol": symbol, "market": mk, "strategy": "custom", "rule": rule, "halves": halves,
            "period": body.period, "fast": None, "slow": None, "short": False, "is_cn": mk == "cn",
            "benchmark_name": name_zh, "benchmark_name_en": name_en,
            "fee_pct": [round(x * 100, 3) for x in st["fee"]],
            "cash_rate": rates.average_annual(dates) if st["cash_daily"] is not None else None,
            "borrow_pct": None, "total_return_prices": bool(src.get("total_return")),
            "signal_prices": "quoted" if seen else "same", "source": src.get("source"),
        })
        logger.info("Rule back-test %s %s -> %.1f%% %d trades", symbol, body.period, result["total_return"], result["total_trades"])
        return _put(key, result)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Rule back-test error %s", symbol)
        from security import internal_error
        raise internal_error()


@router.post("/many")
def rule_on_many(body: ManyBody):
    rule = _rule(body.rule)
    sym = (body.symbol or "").upper()
    if sym and not _SYMBOL.fullmatch(sym):
        raise HTTPException(400, "symbol")
    try:
        from routers.factors import _world
        from services import strategy_evidence as ev
        world = _world()
        if not world or world.get("prices") is None:
            return {"ready": False}
        dates = world["dates"]
        key = ("many", dates[-1], len(world["symbols"]), json.dumps(rule, sort_keys=True))
        data = _get(key)
        if data is None:
            with _many_lock:
                data = _get(key)
                if data is None:
                    cash = rates.daily_returns(dates)
                    data = _put(key, ev.rule_on_stocks(world, rule, cash if any(cash) else None) or {})
        if not data:
            return {"ready": False}
        today = world.get("today") or set()
        out = {"ready": True, "as_of": dates[-1], "from": data["from"], "to": data["to"], "bars": data["bars"],
               "summary": data["summary"], "stock": None,
               "universe": {"today": sum(1 for s in data["stocks"] if s in today),
                            "past_members": sum(1 for s in data["stocks"] if s not in today),
                            "sample": ev.made_of(data["stocks"], world.get("members"))}}
        mine = data["stocks"].get(sym)
        if mine:
            gaps = [v[0] - v[1] for v in data["stocks"].values()]
            out["stock"] = {"symbol": sym, "rule": mine[0], "hold": mine[1], "dd_rule": mine[2], "dd_hold": mine[3], "steady": mine[4],
                            "percentile": round(100 * sum(1 for g in gaps if g < mine[0] - mine[1]) / max(1, len(gaps)))}
        return out
    except HTTPException:
        raise
    except Exception:
        logger.exception("Rule on many stocks failed")
        from security import internal_error
        raise internal_error()


@router.post("/from-text")
def rule_from_text(body: TextBody):
    try:
        return rule_text.from_text(body.text)
    except rule_text.BadText as e:
        raise HTTPException(400, {"code": "bad_text", "where": "", "detail": str(e)})
    except rule_text.Unavailable:
        raise HTTPException(503, {"code": "ai_unavailable", "where": "", "detail": ""})
    except Exception:
        logger.exception("Rule from text failed")
        from security import internal_error
        raise internal_error()
