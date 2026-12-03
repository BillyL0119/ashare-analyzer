"""
"我的投资记录" API (admin only; the admin's own real account).

  GET    /api/admin/journal                 entries + computed summary (holdings, return vs SPY, warnings, review)
  POST   /api/admin/journal/entries         add one entry
  PUT    /api/admin/journal/entries/{id}    change one entry
  DELETE /api/admin/journal/entries/{id}    remove one entry
  GET    /api/admin/journal/export.csv      all entries as CSV (a backup the owner keeps)
  GET    /api/admin/journal/plan            执行清单: the desk's rule applied to this account, in shares (services/rebalance.py)
  POST   /api/admin/journal/plan/done       record that the quarterly review was carried out today
  GET    /api/admin/journal/settings        broker settings for the action list and the pre-trade check
  PUT    /api/admin/journal/settings        {broker: other | wealthsimple_usd | wealthsimple_cad, whole_only: [tickers]}
  POST   /api/admin/journal/check           notes about a planned trade (nothing saved)

Entries are stored per signed-in account in backend/data/journal/<hashed user id>.json on the server only (gitignored),
written atomically. Every change re-plays the whole list (services.journal.ledger) so an impossible sell or a buy
without the cash is refused with a plain message. The maths lives in services/journal.py.
"""
import csv
import io
import json
import os
import shutil
import threading
import time
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Body, Depends, HTTPException
from fastapi.responses import JSONResponse, Response

from services import auth
from services import journal as J

journal_router = APIRouter()
DIR = os.path.join(os.path.dirname(__file__), "..", "data", "journal")
_lock = threading.Lock()
_GICS = os.path.join(os.path.dirname(__file__), "..", "data", "us_gics_sectors.json")
_SIGNALS = os.path.join(os.path.dirname(__file__), "..", "data", "quant", "signals.json")


def _path(ident):
    uid = ident.get("sub") or ident.get("id") or ident.get("email") or "admin"
    return os.path.join(DIR, f"{auth.uid_hash(str(uid))}.json")


def _read_doc(ident):
    try:
        with open(_path(ident), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _read(ident):
    return _read_doc(ident).get("entries", [])


HISTORY_KEEP = 60           # previous versions kept per account (every add / edit / delete / import saves one)


def _keep_previous(p):
    """Copy the file about to be replaced into data/journal/history/ (a bad edit or delete can be undone from there)."""
    if not os.path.exists(p):
        return
    hist = os.path.join(DIR, "history")
    try:
        os.makedirs(hist, exist_ok=True)
        base = os.path.basename(p)[:-len(".json")]
        shutil.copy2(p, os.path.join(hist, f"{base}-{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns()}.json"))
        old = sorted(f for f in os.listdir(hist) if f.startswith(base + "-"))
        for f in old[:-HISTORY_KEEP]:
            os.remove(os.path.join(hist, f))
    except OSError:
        pass                                      # a failed copy must never block saving the entry


def _write(ident, entries, **extra):
    """Save the entries; other keys already in the file (rule_reviews) are kept unless given in `extra`."""
    os.makedirs(DIR, exist_ok=True)
    p = _path(ident)
    doc = {k: v for k, v in _read_doc(ident).items() if k not in ("entries", "updated_at")}
    doc.update(extra)
    _keep_previous(p)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({**doc, "entries": entries, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S")}, fh, ensure_ascii=False)
    os.replace(tmp, p)


def _today():
    # the latest calendar day anywhere (UTC+14): a trade dated "today" in Asia must not count as the future
    return (datetime.utcnow() + timedelta(hours=14)).date().isoformat()


def _check(entries):
    try:
        J.ledger(entries)
    except J.JournalError as e:
        raise HTTPException(422, str(e)) from None


# ── summary ──────────────────────────────────────────────────────────────────

def _sector_map():
    try:
        with open(_GICS) as fh:
            return json.load(fh).get("sectors", {})
    except (OSError, ValueError):
        return {}


def _model_return(start, end):
    """The desk's live model (top 50) over [start, end] from its weekly record, when the windows overlap."""
    try:
        with open(_SIGNALS) as fh:
            live = (json.load(fh).get("live") or {}).get("series") or []
    except (OSError, ValueError):
        return None
    pts = [p for p in live if start <= p["date"] <= end]
    if len(pts) < 2:
        return None
    return {"from": pts[0]["date"], "to": pts[-1]["date"], "pct": round((pts[-1]["model"] / pts[0]["model"] - 1) * 100, 2)}


def summarize(entries):
    from services import nasdaq
    if not entries:
        return {"empty": True}
    syms = sorted({e["ticker"] for e in entries if e.get("ticker")})
    hist = {s: nasdaq.daily_history(s) for s in syms + ["SPY"]}
    splits = {s: nasdaq.splits(s) for s in syms}
    factor = lambda sym, day: nasdaq.split_factor_after(splits.get(sym) or [], day)   # noqa: E731
    first = min(e["date"] for e in entries)
    days = [r["date"] for r in hist["SPY"] if r["date"] >= first]
    if not days:
        days = [first]
    values = J.daily_values(entries, days, hist, factor)
    curve = J.time_weighted(values)
    spy = J.total_return_index(hist["SPY"], nasdaq.dividends("SPY"), days)
    lg = J.ledger(entries, factor)

    # value the holdings at live prices where available, else the last close
    try:
        from routers.us_market import us_quotes
        quotes = us_quotes(list(lg["positions"])) if lg["positions"] else {}
    except Exception:
        quotes = {}
    sectors_gics = _sector_map()
    holdings, total = [], lg["cash"]
    for sym, p in lg["positions"].items():
        q = quotes.get(sym) or {}
        last = (hist.get(sym) or [{}])[-1].get("close") if hist.get(sym) else None
        price = q.get("price") or last or (p["cost"] / p["shares"])
        value = p["shares"] * price
        total += value
        ac = None
        try:
            ac = nasdaq.asset_class(sym)
        except Exception:
            pass
        sector = "ETF / fund" if ac == "etf" else sectors_gics.get(sym)
        if not sector:
            try:
                sector = ((nasdaq.summary(sym) or {}).get("Sector") or {}).get("value") or "Other"
            except Exception:
                sector = "Other"
        holdings.append({"ticker": sym, "name": q.get("name") or sym, "name_zh": q.get("name_zh"), "shares": round(p["shares"], 6),
                         "avg_cost": round(p["cost"] / p["shares"], 4), "price": round(price, 4), "value": round(value, 2),
                         "gain": round(value - p["cost"], 2), "gain_pct": round((value / p["cost"] - 1) * 100, 2) if p["cost"] > 0 else None,
                         "sector": sector, "first_buy": p["first_buy"], "reasons": p["reasons"][-3:]})
    for h in holdings:
        h["weight"] = round(h["value"] / total * 100, 2) if total > 0 else 0
    holdings.sort(key=lambda h: -h["value"])
    sectors = {}
    for h in holdings:
        sectors[h["sector"]] = round(sectors.get(h["sector"], 0) + h["weight"], 2)
    sectors["cash"] = round(lg["cash"] / total * 100, 2) if total > 0 else 0
    net_dep = sum(a for _, a in lg["flows"])
    dd = J.max_drawdown(curve) * 100
    cutoff = (date.fromisoformat(_today()) - timedelta(days=30)).isoformat()
    trades_30d = sum(1 for e in entries if e["type"] in ("buy", "sell") and e["date"] >= cutoff)
    step = max(1, len(days) // 120)
    series = [{"date": days[i], "account": round(curve[i] * 100, 2), "spy": round(spy[i] * 100, 2)}
              for i in range(0, len(days), step)]
    if series and series[-1]["date"] != days[-1]:
        series.append({"date": days[-1], "account": round(curve[-1] * 100, 2), "spy": round(spy[-1] * 100, 2)})
    return {
        "empty": False, "as_of": days[-1], "first_date": first,
        "total_value": round(total, 2), "cash": round(lg["cash"], 2), "net_deposits": round(net_dep, 2),
        "total_gain": round(total - net_dep, 2),
        "return_pct": round((curve[-1] - 1) * 100, 2), "spy_pct": round((spy[-1] - 1) * 100, 2),
        "model": _model_return(first, days[-1]),
        "max_drawdown_pct": round(dd, 2), "holdings": holdings, "sectors": sectors,
        "realised": list(reversed(lg["realised"])), "realised_total": round(sum(r["gain"] for r in lg["realised"]), 2),
        "warnings": J.warnings_for(holdings, total, sectors, dd, trades_30d), "trades_30d": trades_30d,
        "series": series,
    }


# ── routes ───────────────────────────────────────────────────────────────────

@journal_router.get("")
def get_journal(ident: dict = Depends(auth.require_admin)):
    entries = _read(ident)
    try:
        summary = summarize(entries)
    except J.JournalError as e:
        summary = {"empty": False, "error": str(e)}
    return JSONResponse({"entries": J._sorted(entries)[::-1], "summary": summary}, headers={"Cache-Control": "no-store"})


@journal_router.post("/entries")
def add_entry(body: dict = Body(...), ident: dict = Depends(auth.require_admin)):
    try:
        e = J.new_entry(body, _today())
    except J.JournalError as err:
        raise HTTPException(422, str(err)) from None
    e["created_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    with _lock:
        entries = _read(ident) + [e]
        _check(entries)
        _write(ident, entries)
    return {"ok": True, "entry": e}


@journal_router.put("/entries/{entry_id}")
def edit_entry(entry_id: str, body: dict = Body(...), ident: dict = Depends(auth.require_admin)):
    try:
        cleaned = J.clean_entry(body, _today())
    except J.JournalError as err:
        raise HTTPException(422, str(err)) from None
    with _lock:
        entries = _read(ident)
        hit = next((x for x in entries if x.get("id") == entry_id), None)
        if not hit:
            raise HTTPException(404, "entry not found")
        new = {**cleaned, "id": entry_id, "created_at": hit.get("created_at"), "edited_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
               **({"imported": True} if hit.get("imported") else {})}       # a real reason clears needs_reason
        entries = [new if x.get("id") == entry_id else x for x in entries]
        _check(entries)
        _write(ident, entries)
    return {"ok": True, "entry": new}


@journal_router.delete("/entries/{entry_id}")
def delete_entry(entry_id: str, ident: dict = Depends(auth.require_admin)):
    with _lock:
        entries = _read(ident)
        rest = [x for x in entries if x.get("id") != entry_id]
        if len(rest) == len(entries):
            raise HTTPException(404, "entry not found")
        _check(rest)
        _write(ident, rest)
    return {"ok": True}


@journal_router.post("/import")
def import_entries(body: dict = Body(...), ident: dict = Depends(auth.require_admin)):
    """{"rows": [...form-shaped rows parsed from a broker CSV in the browser], "dry_run": true|false}. A dry run only
    reports what would happen; otherwise every new row is added in one go, or none if the whole list would sell more
    than was held or spend cash the account did not have."""
    rows = body.get("rows")
    if not isinstance(rows, list) or not rows:
        raise HTTPException(422, "no rows to import")
    with _lock:
        existing = _read(ident)
        add, report = J.plan_import(existing, rows, _today())
        problem = None
        try:
            J.ledger(existing + add)
        except J.JournalError as e:
            problem = str(e)
        counts = {k: sum(1 for r in report if r["status"] == k) for k in ("ok", "duplicate", "error")}
        if body.get("dry_run", True) is not False:
            return {"dry_run": True, "counts": counts, "report": report, "problem": problem,
                    "needs_reason": sum(1 for e in add if e.get("needs_reason"))}
        if problem:
            raise HTTPException(422, problem)
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S")
        for e in add:
            e["created_at"] = stamp
        if add:
            _write(ident, existing + add)
    return {"dry_run": False, "counts": counts, "added": len(add)}


@journal_router.get("/export.csv")
def export_csv(ident: dict = Depends(auth.require_admin)):
    cols = ["date", "type", "ticker", "shares", "price", "fee", "amount", "tag", "reason", "needs_reason", "id", "created_at"]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    w.writeheader()
    for e in J._sorted(_read(ident)):
        w.writerow(e)
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=investing-journal.csv", "Cache-Control": "no-store"})


# ── 执行清单 (the desk's rule applied to this account) ─────────────────────────

def _us_today():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/New_York")).date()
    except Exception:
        return datetime.utcnow().date()


def _prices(symbols):
    """Live prices (Tencent), else the last Nasdaq close for the few it missed."""
    out = {}
    try:
        from routers.us_market import us_quotes
        for i in range(0, len(symbols), 60):
            for s, q in us_quotes(symbols[i:i + 60]).items():
                if q.get("price"):
                    out[s] = float(q["price"])
    except Exception:
        pass
    missing = [s for s in symbols if s not in out]
    if missing and len(missing) <= 10:
        from services import nasdaq
        for s in missing:
            try:
                rows = nasdaq.daily_history(s)
                if rows:
                    out[s] = float(rows[-1]["close"])
            except Exception:
                pass
    return out


def _settings(doc):
    from services.rebalance import BROKERS
    s = doc.get("settings") or {}
    broker = s.get("broker") if s.get("broker") in BROKERS else "other"
    return {"broker": broker, "whole_only": sorted({str(t).upper() for t in s.get("whole_only") or []})}


@journal_router.get("/settings")
def get_settings(ident: dict = Depends(auth.require_admin)):
    return JSONResponse(_settings(_read_doc(ident)), headers={"Cache-Control": "no-store"})


@journal_router.put("/settings")
def put_settings(body: dict = Body(...), ident: dict = Depends(auth.require_admin)):
    from services.rebalance import BROKERS
    broker = body.get("broker")
    if broker not in BROKERS:
        raise HTTPException(422, "unknown broker")
    whole = body.get("whole_only") or []
    if not isinstance(whole, list) or len(whole) > 200:
        raise HTTPException(422, "whole_only must be a list of tickers")
    whole = sorted({str(t).strip().upper() for t in whole if J._TICKER.match(str(t).strip().upper())})
    with _lock:
        doc = _read_doc(ident)
        _write(ident, doc.get("entries", []), settings={"broker": broker, "whole_only": whole})
    return {"broker": broker, "whole_only": whole}


def _fewer_gap(sig: dict, n: int):
    """The desk's estimate (research/exposure.py `fewer`) of how far a year with only the top n lands from a year
    with all 50, in whole points, with the risk model's known shortfall added; None when the file has no figure."""
    ex = sig.get("exposure") or {}
    gap = (ex.get("fewer") or {}).get(str(n))
    if not isinstance(gap, (int, float)) or gap <= 0:
        return None
    bias = (ex.get("risk") or {}).get("bias")
    return round(gap * (bias if isinstance(bias, (int, float)) and bias > 1 else 1))


@journal_router.get("/plan")
def rule_plan(amount: float = None, n: int = 50, fractional: int = 1, review: int = 0,
              ident: dict = Depends(auth.require_admin)):
    """amount: money given to the rule (default: the rule's holdings + the account's cash); n: names (50, or fewer for
    a small account); fractional: 1 if the broker sells fractions of a share; review=1 shows what a review today would
    do even before the quarter is up."""
    from services import rebalance as RB
    try:
        with open(_SIGNALS) as fh:
            sig = json.load(fh)
    except (OSError, ValueError):
        raise HTTPException(404, "No research file has been published yet") from None
    doc = _read_doc(ident)
    entries = doc.get("entries", [])
    try:
        lg = J.ledger(entries)
    except J.JournalError as e:
        raise HTTPException(422, str(e)) from None
    held = {s: p["shares"] for s, p in lg["positions"].items() if p["reasons"] and p["reasons"][-1].get("tag") == "model"}
    ranking = sig.get("ranking") or []

    split = (sig.get("trend") or {}).get("split")
    live = {}
    if split:
        try:
            from services import nasdaq as nq
            from services.trend_split_live import live_status
            live = live_status(split, nq.daily_history("SPY"))
        except Exception:
            live = {}
    trend = RB.parts_now(split, live)

    today = _us_today()
    reviews = sorted(doc.get("rule_reviews") or [])
    if reviews:
        last_review = reviews[-1]
    elif held:
        last_review = min(lg["positions"][s]["first_buy"] for s in held)
    else:
        last_review = None
    days_since = (today - date.fromisoformat(last_review)).days if last_review else None
    mode = RB.choose_mode(bool(held), days_since, bool(review))

    top_n = max(1, min(int(n or 50), 50))
    wanted = list(dict.fromkeys([r["ticker"] for r in ranking[:top_n]] + list(held)))
    prices = _prices(wanted)
    held_value = sum(sh * prices.get(s, 0) for s, sh in held.items())
    default_budget = round(held_value + max(0.0, lg["cash"]), 2)
    budget = float(amount) if amount and amount > 0 else default_budget
    if budget <= 0:
        return JSONResponse({"needs_amount": True, "mode": mode, "trend": trend}, headers={"Cache-Control": "no-store"})

    st = _settings(doc)
    broker = RB.BROKERS[st["broker"]]
    res = RB.plan(ranking=ranking, held=held, prices=prices, budget=budget, parts_in=trend["parts_in"],
                  parts_n=trend["parts_n"], mode=mode, n_names=top_n, fractional=bool(fractional),
                  whole_only=st["whole_only"], fx_pct=broker["fx_pct"], fewer_gap=_fewer_gap(sig, top_n))
    res.update({
        "broker": st["broker"], "broker_info": broker, "whole_only_list": st["whole_only"],
        "as_of": sig.get("as_of"), "generated_at": sig.get("generated_at"), "today": today.isoformat(), "trend": trend,
        "default_budget": default_budget, "budget_from": "amount" if amount and amount > 0 else "journal",
        "last_review": last_review, "days_since_review": days_since, "review_days": RB.REVIEW_DAYS,
        "next_review": (date.fromisoformat(last_review) + timedelta(days=RB.REVIEW_DAYS)).isoformat() if last_review else None,
        "forced_review": bool(review) and mode == "review" and (days_since or 0) < RB.REVIEW_DAYS,
        "next_checks": [c for c in (split or {}).get("calendar", []) if c["date"] >= today.isoformat()][:5],
    })
    return JSONResponse(res, headers={"Cache-Control": "no-store"})


@journal_router.post("/plan/done")
def rule_review_done(ident: dict = Depends(auth.require_admin)):
    """Mark today's review (or first purchase) under the rule as done: the next one falls due 91 days later."""
    day = _us_today().isoformat()
    with _lock:
        doc = _read_doc(ident)
        reviews = sorted(set((doc.get("rule_reviews") or []) + [day]))[-40:]
        _write(ident, doc.get("entries", []), rule_reviews=reviews)
    return {"ok": True, "rule_reviews": reviews}


# ── 组合风险 (portfolio Monte Carlo on the real holdings; services/holdings_risk.py) ─────────────────────
_risk_cache: dict = {}
_risk_lock = threading.Lock()


def _history(sym):
    from services import nasdaq
    return nasdaq.daily_history(sym)


def _account(entries):
    """({symbol: value at current prices}, cash) of the journal's account."""
    lg = J.ledger(entries)
    prices = _prices(sorted(lg["positions"]))
    return {s: p["shares"] * (prices.get(s) or p["cost"] / p["shares"]) for s, p in lg["positions"].items()}, lg["cash"]


@journal_router.get("/risk")
def holdings_risk(ident: dict = Depends(auth.require_admin)):
    """Ranges, worst drop, each holding's share of the bad cases and the crash replays for the current holdings."""
    from services import holdings_risk as HR
    try:
        positions, cash = _account(_read(ident))
    except J.JournalError:
        positions, cash = {}, 0.0
    if not positions:
        return JSONResponse({"empty": True}, headers={"Cache-Control": "no-store"})
    key = json.dumps([sorted((s, round(v, -1)) for s, v in positions.items()), round(cash, -1), _us_today().isoformat()])
    with _risk_lock:
        hit = _risk_cache.get(key)
    if hit is None:
        try:
            hit = HR.analyse(positions, cash, _history)
        except HR.RiskError as e:
            return JSONResponse({"empty": True, "reason": str(e)}, headers={"Cache-Control": "no-store"})
        with _risk_lock:
            if len(_risk_cache) >= 8:
                _risk_cache.clear()
            _risk_cache[key] = hit
    return JSONResponse(hit, headers={"Cache-Control": "no-store"})


# ── 买入前检查 (notes shown under the form before a trade is saved; they never block it) ─────────────────

def _sector_of(sym, ranking_row, gics):
    if gics.get(sym):
        return gics[sym]
    if ranking_row and ranking_row.get("sector"):
        return ranking_row["sector"]
    return None


def trade_notes(entries, trade, ranking, prices, gics, earnings=None, today=None):
    """Plain notes about one planned trade (codes + numbers; the page words them). Pure apart from its inputs."""
    sym = trade["ticker"]
    notes = []
    rows = {r["ticker"]: r for r in ranking}
    size = len(ranking)
    r = rows.get(sym)
    level = None
    if r:
        level = "A" if r.get("top") else "B" if r.get("keep") else ("D" if r["rank"] > size * 0.7 else "C")
    lg = J.ledger(entries)
    pos = lg["positions"].get(sym)

    if trade["type"] == "buy":
        if r is None:
            notes.append({"code": "not_rated", "level": "info"})
        else:
            notes.append({"code": "level", "level": "warn" if level == "D" else "info", "grade": level, "rank": r["rank"], "of": size})
            if trade.get("tag") == "model" and level not in ("A", "B"):
                notes.append({"code": "model_tag_mismatch", "level": "warn", "grade": level})
            if r.get("flags"):
                notes.append({"code": "profit_peak", "level": "warn", "flags": r["flags"]})
            m = r.get("metrics") or {}
            if m.get("short_pct") is not None and m["short_pct"] >= 10:
                notes.append({"code": "short", "level": "warn", "pct": m["short_pct"]})
            if m.get("return_1y") is not None and (m["return_1y"] >= 60 or m["return_1y"] <= -30):
                notes.append({"code": "big_move", "level": "info", "pct": m["return_1y"]})
            # moving-average state and the spread against the closest peer: both failed the desk's one-off test
            # (research/timing_study.py), so they are shown as information and never change the grade
            tm = r.get("timing") or {}
            if tm.get("ma_gap") is not None and tm["ma_gap"] < 0:
                notes.append({"code": "ma_below", "level": "info", "pct": tm["ma_gap"]})
            pair = tm.get("pair")
            if pair and pair.get("z") is not None and pair["z"] >= 2:
                notes.append({"code": "pair_rich", "level": "info", "with": pair["ticker"], "z": pair["z"], "corr": pair["corr"]})
        if earnings and earnings.get("date") and today:
            days = (date.fromisoformat(earnings["date"]) - date.fromisoformat(today)).days
            if 0 <= days <= 14:
                notes.append({"code": "earnings_soon", "level": "warn", "date": earnings["date"], "days": days,
                              "timing": earnings.get("timing")})
        cost = trade["shares"] * trade["price"] + trade.get("fee", 0)
        if cost > lg["cash"] + 0.01:
            notes.append({"code": "cash_short", "level": "warn", "cash": round(lg["cash"], 2), "cost": round(cost, 2)})
        # weights after the trade, valued at today's prices (the trade at its own price)
        values = {s: p["shares"] * (prices.get(s) or p["cost"] / p["shares"]) for s, p in lg["positions"].items()}
        values[sym] = values.get(sym, 0) + trade["shares"] * trade["price"]
        total = sum(values.values()) + max(0.0, lg["cash"] - cost)
        if total > 0 and cost <= lg["cash"] + 0.01:         # with the cash missing, weights would only say "100%"
            sec = _sector_of(sym, r, gics)
            w = values[sym] / total * 100
            if w >= 20 and sec != "ETF / fund":
                notes.append({"code": "big_position", "level": "warn", "pct": round(w, 1)})
            if sec and sec not in ("ETF / fund", "Other"):
                same = sum(v for s, v in values.items() if _sector_of(s, rows.get(s), gics) == sec)
                if same / total * 100 >= 40:
                    notes.append({"code": "big_sector", "level": "warn", "sector": sec, "pct": round(same / total * 100, 1)})
    else:
        if pos:
            held = (date.fromisoformat(today) - date.fromisoformat(pos["first_buy"])).days if today else None
            if held is not None and held < 30:
                notes.append({"code": "short_hold", "level": "info", "days": held})
            tag = pos["reasons"][-1].get("tag") if pos["reasons"] else None
            if tag == "model" and r is not None and r.get("keep"):
                notes.append({"code": "rule_still_holds", "level": "info", "grade": level, "rank": r["rank"]})
            px = prices.get(sym) or trade["price"]
            avg = pos["cost"] / pos["shares"] if pos["shares"] else 0
            if avg and px < avg * 0.85:
                notes.append({"code": "selling_at_loss", "level": "info", "pct": round((px / avg - 1) * 100, 1)})
    return notes


@journal_router.post("/check")
def check_trade(body: dict = Body(...), ident: dict = Depends(auth.require_admin)):
    """{type: buy|sell, ticker, shares, price, fee?, tag?} -> {notes: [...]}. Nothing is saved."""
    t = str(body.get("type") or "")
    sym = str(body.get("ticker") or "").strip().upper()
    try:
        shares, price = float(body.get("shares")), float(body.get("price"))
        fee = float(body.get("fee") or 0)
    except (TypeError, ValueError):
        return {"notes": []}
    if t not in ("buy", "sell") or not J._TICKER.match(sym) or shares <= 0 or price <= 0:
        return {"notes": []}
    try:
        with open(_SIGNALS) as fh:
            ranking = json.load(fh).get("ranking") or []
    except (OSError, ValueError):
        ranking = []
    entries = _read(ident)
    try:
        lg = J.ledger(entries)
    except J.JournalError:
        return {"notes": []}
    prices = _prices(sorted(set(lg["positions"]) | {sym}))
    gics = dict(_sector_map())
    ranked = {r["ticker"] for r in ranking}
    for s in set(lg["positions"]) | {sym}:              # index funds count as spread out, not as a sector
        if s not in gics and s not in ranked:
            try:
                from services import nasdaq
                if nasdaq.asset_class(s) == "etf":
                    gics[s] = "ETF / fund"
            except Exception:
                pass
    earnings = None
    if t == "buy":
        try:
            from routers.quote_summary import _next_earnings
            earnings = _next_earnings(sym)
        except Exception:
            earnings = None
    notes = trade_notes(entries, {"type": t, "ticker": sym, "shares": shares, "price": price, "fee": fee,
                                  "tag": body.get("tag")}, ranking, prices, gics, earnings, _us_today().isoformat())
    if t == "buy":
        try:
            from services import holdings_risk as HR
            values = {s_: p["shares"] * (prices.get(s_) or p["cost"] / p["shares"]) for s_, p in lg["positions"].items()}
            cmp = HR.compare(values, lg["cash"], sym, shares * price + fee, _history)
            heavy = cmp["tail_share"] is not None and cmp["tail_share"] >= 35 and cmp["weight"] < cmp["tail_share"] - 5
            notes.append({"code": "mc_risk", "level": "warn" if heavy else "info", **cmp})
        except Exception:                      # no history, no cash for it, the feed down: the other notes still stand
            pass
    from services.rebalance import BROKERS
    fx = BROKERS[_settings(_read_doc(ident))["broker"]]["fx_pct"]
    if fx:
        notes.append({"code": "fx_fee", "level": "info", "pct": fx, "fee": round(shares * price * fx / 100, 2)})
    return JSONResponse({"notes": notes}, headers={"Cache-Control": "no-store"})
