"""
Rules that trade a paper account by themselves ("自动规则"): a rule built on the back-test page (services/rules.py:
conditions picked from a fixed list, never code) is kept in the reader's US paper account with a budget of its own
and, near each close, buys or sells one stock for it. Paper money only: nothing here can reach a broker.

How a day goes (the conventions of the back-test, so that a rule here does what its back-test did):
  - Conditions are read from completed daily closes, the quoted closes a chart shows. A signal read from one close
    is traded near the NEXT close: the pass runs in the last TRADE_MIN minutes of the session and fills at the price
    of that moment, because a paper order can only fill while the exchange is open.
  - What the rule should hold is found by running it from its first day over the closes so far (rules.positions),
    not from what the account happens to hold. A day the server missed, or a buy the account could not pay for, is
    made up at the next pass instead of being lost.
  - All in, all out, on its own money. The budget buys whole shares; what a sale brings back is what the next buy
    spends. The rest of the account is never touched: the rule spends no more than its own cash (and no more than
    the account can pay), and it sells only the shares it bought.
  - Next to the rule runs a plain comparison: the same budget put into the stock at the rule's first check and
    left there. Dividends are counted on both sides, splits rescale both.

A rule is a dict inside account["auto_rules"] (routers/paper_trading.py stores the account and runs the pass):
  id, market ("us"), symbol, name, rule (canonical), budget, cash, shares, cost (what the open position cost),
  paid (its price), status ("on" | "off"), why (None | "stopped" | "shares_missing" | "no_prices" | "idle"), created_at,
  first (the first session it may trade, a market-local date), last_day (the last session handled),
  base_day / base_price / hold_units / hold_cash (the buy-and-hold comparison), trades, checks (sessions settled),
  checked {day, state, price}, log (the last LOG_KEPT entries, oldest first), and once stopped: stopped_at,
  stopped_day, end {price, value, hold}.
"""
from __future__ import annotations

import secrets
from bisect import bisect_left
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

import numpy as np
from fastapi import HTTPException

from services import paper_engine as E
from services import rules

MARKET = "us"                # US stocks only: the market whose back-test reads the quoted closes a rule is read from
TRADE_MIN = 10               # the pass trades in the last ten minutes of the session
WARM_MIN = 30                # price histories are read in the twenty minutes before that
MAX_ON = 3                   # running rules per account
MAX_KEPT = 12                # running and stopped rules kept per account
MAX_SITE = 600               # running rules on the whole site: each stock costs one history read per day
MIN_BUDGET = 1000.0
LOG_KEPT = 60
GIVE_UP = 10                 # sessions without a usable price before a rule is stopped
IDLE_DAYS = 60               # days nobody opened the account before its rules stop: an abandoned rule must not run forever


class Refused(Exception):
    """A rule that cannot be started. `code` names the reason (the page has a sentence for each), `kw` its figures."""

    def __init__(self, code: str, **kw):
        super().__init__(code)
        self.code, self.kw = code, kw


# ── Sessions ──────────────────────────────────────────────────────────────────

def _day(d) -> date:
    return d if isinstance(d, date) else date.fromisoformat(d)


def prev_session(day) -> str:
    d = _day(day)
    for _ in range(30):
        d -= timedelta(days=1)
        if E.sessions_on(MARKET, d):
            break
    return d.isoformat()


def next_session(day) -> str:
    d = _day(day)
    for _ in range(30):
        d += timedelta(days=1)
        if E.sessions_on(MARKET, d):
            break
    return d.isoformat()


def sessions_between(a: str, b: str) -> int:
    """Trading days strictly between two dates."""
    d, end, n = _day(a) + timedelta(days=1), _day(b), 0
    while d < end and n < 400:
        n += 1 if E.sessions_on(MARKET, d) else 0
        d += timedelta(days=1)
    return n


def phase(now: Optional[datetime] = None) -> tuple:
    """("trade" | "warm" | None, the market-local date): where the clock stands in today's session."""
    t = E._local(MARKET, now)
    day = t.date().isoformat()
    ss = E.sessions_on(MARKET, t.date())
    if not ss:
        return None, day
    end, m = ss[-1][1], t.hour * 60 + t.minute
    if end - TRADE_MIN <= m < end:
        return "trade", day
    if end - WARM_MIN <= m < end - TRADE_MIN:
        return "warm", day
    return None, day


def window_opens(day) -> Optional[datetime]:
    """The moment (UTC) the trading window of the session `day` opens: TRADE_MIN minutes before that day's close, a
    half day's early close included. None when the exchange is shut that day."""
    d = _day(day)
    ss = E.sessions_on(MARKET, d)
    if not ss:
        return None
    local = datetime(d.year, d.month, d.day, tzinfo=ZoneInfo(E.SESSIONS[MARKET][0])) + timedelta(minutes=ss[-1][1] - TRADE_MIN)
    return local.astimezone(timezone.utc)


def first_day(now: Optional[datetime] = None) -> str:
    """The first session a rule saved now may trade in: today while today's trading window is still ahead."""
    t = E._local(MARKET, now)
    ss = E.sessions_on(MARKET, t.date())
    if ss and t.hour * 60 + t.minute < ss[-1][1] - TRADE_MIN:
        return t.date().isoformat()
    return next_session(t.date())


def next_check(r: dict, now: Optional[datetime] = None) -> str:
    t = E._local(MARKET, now)
    today = t.date().isoformat()
    ss = E.sessions_on(MARKET, t.date())
    ahead = bool(ss) and t.hour * 60 + t.minute < ss[-1][1] and r.get("last_day") != today
    return max(today if ahead else next_session(t.date()), r["first"])


# ── What the rule should hold ─────────────────────────────────────────────────

def completed(hist: dict, day: str) -> tuple:
    """(dates, closes) of the sessions before `day`: the quoted closes when the feed has them. A feed that already
    shows today's forming bar is cut there."""
    dates = hist.get("dates") or []
    closes = hist.get("signal_closes") or hist.get("closes") or []
    n = bisect_left(dates, day)
    return dates[:n], closes[:n]


def decide(dates: list, closes: list, rule: dict, first: str) -> tuple:
    """(hold after today's close?, yesterday's signal +1 / -1 / 0, held before it?): the rule run from the session
    `first` over the completed closes, exactly as a back-test whose window starts that day."""
    start = bisect_left(dates, first)
    sig, held = rules.positions(np.asarray(closes, dtype=float), rule, start)
    s, h = int(sig[-1, 0]), bool(held[-1, 0])
    return (h and s == 0) or s == 1, s, h


# ── One rule ──────────────────────────────────────────────────────────────────

def new(symbol: str, name: str, rule: dict, budget: float, now: Optional[datetime] = None) -> dict:
    now = now or datetime.now(timezone.utc)
    return {"id": "r" + secrets.token_hex(5), "market": MARKET, "symbol": symbol, "name": name, "rule": rule,
            "budget": budget, "cash": budget, "shares": 0, "cost": 0.0, "paid": None, "status": "on", "why": None,
            "created_at": now.isoformat(), "first": first_day(now), "last_day": None,
            "base_day": None, "base_price": None, "hold_units": 0, "hold_cash": budget,
            "trades": 0, "checks": 0, "checked": None, "log": [], "end": None}


def running(rs) -> list:
    return [r for r in rs or [] if r.get("status") == "on"]


def promised(rs, but: Optional[str] = None) -> float:
    """Cash the running rules have not spent yet: money of the account that is already spoken for."""
    return sum(float(r.get("cash") or 0) for r in running(rs) if r.get("id") != but)


def check_new(rs, symbol: str, budget, price: float, free: float, bars: int, rule: dict, site: int = 0) -> float:
    """The budget as a number, or Refused. `free` is the account's buying power not promised to other rules,
    `bars` the completed daily closes the stock has, `site` the rules running on the whole site."""
    on = running(rs)
    if len(on) >= MAX_ON:
        raise Refused("too_many", limit=MAX_ON)
    if any(r["symbol"] == symbol for r in on):
        raise Refused("same_stock", symbol=symbol)
    if site >= MAX_SITE:
        raise Refused("full")
    if isinstance(budget, bool) or not isinstance(budget, (int, float)) or not budget == budget or budget < MIN_BUDGET:
        raise Refused("budget", min=MIN_BUDGET)
    budget = round(float(budget), 2)
    if budget > free + 1e-9:
        raise Refused("no_cash", free=round(max(free, 0.0), 2))
    if price > budget:
        raise Refused("one_share", price=price)
    if bars < rules.warm_days(rule) + 30:
        raise Refused("no_history")
    return budget


def _log(r: dict, day: str, what: str, **kw) -> None:
    r.setdefault("log", []).append({"day": day, "what": what, **kw})
    del r["log"][:-LOG_KEPT]


def _value(r: dict, px) -> Optional[float]:
    if not px and r.get("shares"):
        return None
    return round(float(r["cash"]) + int(r["shares"]) * float(px or 0), 2)


def _hold(r: dict, px) -> Optional[float]:
    if r.get("base_price") is None or not px:
        return None
    return round(int(r["hold_units"]) * float(px) + float(r["hold_cash"]), 2)


def stop(r: dict, price=None, now: Optional[datetime] = None, why: str = "stopped", day: Optional[str] = None) -> None:
    """Switch a rule off and freeze its figures. Its shares stay in the account as an ordinary holding."""
    now = now or datetime.now(timezone.utc)
    px = price or (r.get("checked") or {}).get("price") or r.get("paid") or r.get("base_price")
    day = day or E._local(MARKET, now).date().isoformat()
    r.update(status="off", why=why, stopped_at=now.isoformat(), stopped_day=day,
             end={"price": px, "value": _value(r, px), "hold": _hold(r, px)})
    _log(r, day, "stopped", why=why)


def stale(r: dict, day: str) -> bool:
    """No usable price for GIVE_UP sessions in a row."""
    return sessions_between(r.get("last_day") or prev_session(r["first"]), day) >= GIVE_UP


def idle(r: dict, seen: Optional[str], day: str) -> bool:
    """Nobody has opened the account for IDLE_DAYS days. `seen` is the last day it was opened (the account's value
    history gets an entry on each such day); a rule younger than that counts from its own start."""
    last = max(seen or "", (r.get("created_at") or "")[:10])
    return bool(last) and (_day(day) - _day(last)).days >= IDLE_DAYS


def _order(r: dict, side: str, n: int, price: float, name: str, now: datetime) -> dict:
    """The fill as an order of the account, in the shape /order writes, so every client lists it."""
    at = now.isoformat()
    return {"id": E.new_order_id(), "market": MARKET, "side": side, "type": "market", "symbol": r["symbol"],
            "name": name, "lot": 1, "shares": n, "tif": "day", "status": "filled", "created_at": at,
            "created_date": E.beijing_today(), "ref_price": price, "filled_price": price, "filled_at": at,
            "rule_id": r["id"]}


def run_day(r: dict, book: E.Book, quotes: dict, hist: Optional[dict], day: str, now: Optional[datetime] = None) -> str:
    """One rule's step for the session `day`, with the account's lock held.
    "skip": not this rule's day. "again": a price is missing, try at the next pass. "done": the day is settled
    (r["last_day"] is set), with or without an order."""
    if r.get("status") != "on" or r.get("last_day") == day or day < r["first"]:
        return "skip"
    sym = r["symbol"]
    q = (quotes or {}).get(sym)
    if not q or not q.get("price") or not hist:
        return "again"
    dates, closes = completed(hist, day)
    if not dates or dates[-1] != prev_session(day) or len(dates) < rules.warm_days(r["rule"]) + 2:
        return "again"                                        # yesterday's close is not in yet
    now = now or datetime.now(timezone.utc)
    price = float(q["price"])
    name = q.get("name") or r.get("name") or sym
    gap = sessions_between(r.get("last_day") or prev_session(r["first"]), day)
    if gap:
        _log(r, day, "missed", n=gap)
    if r.get("base_price") is None:
        # The first check: buying and holding starts here, in whole shares, as the rule itself buys
        units = int(r["budget"] // price)
        r.update(base_day=day, base_price=price, hold_units=units, hold_cash=round(r["budget"] - units * price, 4))

    have = int((book.portfolio.get(sym) or {}).get("shares", 0))
    if have < int(r["shares"]):
        # Shares the rule bought were sold by hand: its books no longer match the account, so it stops here
        r["last_day"] = day
        stop(r, price, now, "shares_missing", day)
        return "done"

    want, sig, was = decide(dates, closes, r["rule"], r["first"])
    today = E.beijing_today()
    if want and not r["shares"]:
        prices = {s: v["price"] for s, v in quotes.items() if v.get("price")}
        spend = min(float(r["cash"]), max(book.buying_power(prices), 0.0))
        n = int(spend // price)
        while n > 0 and n * price + E.fee(MARKET, "buy", n * price, n) > spend + 1e-9:
            n -= 1
        wanted = int(float(r["cash"]) // price)
        if n < 1:
            _log(r, day, "no_cash", price=price, have=round(spend, 2))
        else:
            o = _order(r, "buy", n, price, name, now)
            try:
                res = E.execute(book, "buy", sym, n, price, name, 1, today, o["id"])
            except HTTPException as e:
                _log(r, day, "rejected", side="buy", why=str(e.detail)[:120])
            else:
                book.transactions[-1]["rule_id"] = r["id"]
                book.orders.append(o)
                del book.orders[:-200]
                r.update(cash=round(float(r["cash"]) - res["total_cost"], 4), shares=n, cost=res["total_cost"],
                         paid=price, trades=int(r.get("trades") or 0) + 1)
                # late: the rule was already meant to hold (a missed day or an unpaid buy), bought now to catch up
                _log(r, day, "buy", shares=n, price=price, **({"late": True} if sig != 1 else {}),
                     **({"short": wanted - n} if wanted > n else {}))
    elif not want and r["shares"]:
        n = int(r["shares"])
        o = _order(r, "sell", n, price, name, now)
        try:
            res = E.execute(book, "sell", sym, n, price, name, 1, today, o["id"])
        except HTTPException as e:
            _log(r, day, "rejected", side="sell", why=str(e.detail)[:120])
        else:
            book.transactions[-1]["rule_id"] = r["id"]
            book.orders.append(o)
            del book.orders[:-200]
            pl = round(res["net_proceeds"] - float(r.get("cost") or 0), 2)
            r.update(cash=round(float(r["cash"]) + res["net_proceeds"], 4), shares=0, cost=0.0, paid=None,
                     trades=int(r.get("trades") or 0) + 1)
            _log(r, day, "sell", shares=n, price=price, pl=pl, **({"late": True} if sig != -1 else {}))
    r["last_day"] = day
    r["checks"] = int(r.get("checks") or 0) + 1
    r["checked"] = {"day": day, "state": "in" if r["shares"] else "out", "price": price, "at": now.isoformat()}
    return "done"


# ── Dividends and splits ──────────────────────────────────────────────────────

def _scaled(n: int, ratio: float, px: float) -> tuple:
    """(shares after a split or bonus issue, cash paid for the fraction left over at the price before it)."""
    exact = n * ratio
    new = int(exact + 1e-9)
    return new, (round((exact - new) * px / ratio, 4) if px else 0.0)


def on_action(rs, a: dict) -> bool:
    """Carry one corporate action (services/corporate_actions) into the running rules on that stock: the rule's own
    shares and the buy-and-hold comparison beside it. Call it once per action (the caller checks the account's
    applied keys). Returns True when a rule changed."""
    changed = False
    for r in running(rs):
        if r.get("market", MARKET) != MARKET or r["symbol"] != a["symbol"]:
            continue
        if a["type"] == "dividend":
            cash = float(a["cash"])
            if r["shares"]:
                got = round(int(r["shares"]) * cash, 4)
                r["cash"] = round(float(r["cash"]) + got, 4)
                _log(r, a["date"], "dividend", amount=round(got, 2))
                changed = True
            if r.get("base_price") is not None and r.get("hold_units"):
                r["hold_cash"] = round(float(r["hold_cash"]) + int(r["hold_units"]) * cash, 4)
                changed = True
        elif a["type"] in ("split", "bonus"):
            ratio = a["new"] / a["old"] if a["type"] == "split" else 1 + float(a["bonus"])
            px = float(a.get("price") or 0)
            if r["shares"]:
                new, lieu = _scaled(int(r["shares"]), ratio, px)
                r.update(shares=new, cash=round(float(r["cash"]) + lieu, 4),
                         paid=round(float(r["paid"]) / ratio, 4) if r.get("paid") else r.get("paid"))
                _log(r, a["date"], "split", shares=new)
                changed = True
            if r.get("base_price") is not None:
                units, lieu = _scaled(int(r["hold_units"]), ratio, px)
                r.update(hold_units=units, hold_cash=round(float(r["hold_cash"]) + lieu, 4),
                         base_price=round(float(r["base_price"]) / ratio, 4))
                changed = True
            if r.get("checked") and r["checked"].get("price"):
                r["checked"]["price"] = round(float(r["checked"]["price"]) / ratio, 4)
    return changed


# ── What a client shows ───────────────────────────────────────────────────────

def view(r: dict, price=None, now: Optional[datetime] = None) -> dict:
    on = r.get("status") == "on"
    if on:
        px = price or (r.get("checked") or {}).get("price") or r.get("paid")
        value, hold = _value(r, px), _hold(r, px)
    else:
        end = r.get("end") or {}
        px, value, hold = end.get("price"), end.get("value"), end.get("hold")
    budget = float(r["budget"])
    nxt = next_check(r, now) if on else None
    at = window_opens(nxt) if nxt else None

    def pct(v):
        return None if v is None else round((v / budget - 1) * 100, 2)

    return {"id": r["id"], "market": r.get("market", MARKET), "symbol": r["symbol"], "name": r.get("name") or r["symbol"],
            "rule": r["rule"], "status": r.get("status"), "why": r.get("why"), "budget": budget,
            "cash": round(float(r["cash"]), 2), "shares": int(r["shares"]), "paid": r.get("paid"), "price": px,
            "value": value, "return_pct": pct(value), "hold": hold, "hold_pct": pct(hold),
            "first": r["first"], "base_day": r.get("base_day"), "last_day": r.get("last_day"),
            "next": nxt, "next_at": at.isoformat() if at else None, "trades": int(r.get("trades") or 0),
            "checks": int(r.get("checks") or 0), "checked": r.get("checked"), "created_at": r.get("created_at"),
            "stopped_at": r.get("stopped_at"), "stopped_day": r.get("stopped_day"),
            "log": list(reversed(r.get("log") or []))[:30]}
