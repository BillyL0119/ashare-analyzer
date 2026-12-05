"""
Price alerts, earnings reminders and the account watchlist (the bell in the site header, /alerts).

Per stock (US, A-shares, Hong Kong, Japan) a signed-in person can set:
  - a price target, "tell me when it reaches X". Rise-to or fall-to is fixed when the alert is made, from the price
    at that moment, so an alert never fires the minute it is created. It fires once and then stays in the list,
    marked as triggered, until it is removed.
  - a daily move, "tell me when it moves N% or more in a day": at most once per trading day, every day.
  - a moving-average alert (US stocks): "tell me when the close crosses its 50-day (or 200-day) average", either
    way, or "when the 50-day average crosses the 200-day one" (golden cross, death cross). Judged once a session
    on the closing price, after the close, with the averages the K-line view draws (services/ma_signals.py).
    It keeps watching after it fires.
For the whole watchlist there is an earnings reminder the evening before (US stocks, Nasdaq's earnings calendar).

A thread in the main backend copy (never the standby) wakes every 2 minutes. For each market that is trading (plus
a short tail after the close; Japan's quotes are 20 minutes late) it fetches one batch of Tencent quotes for every
stock someone has an alert on and checks the alerts. A hit goes into the person's notification list on the site
and, if they turned them on, out as a browser notification (services/webpush.py). Earnings reminders go out
between 17:00 and midnight New York time for the next US trading day. Moving-average alerts are judged from 16:10
New York time, ten minutes after the close.
"""

import bisect
import logging
import math
import os
import re
import secrets
import threading
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from security import clean_text
from services import ma_signals, us_calendar, user_data, webpush

log = logging.getLogger("alerts")

MARKETS = ("us", "cn", "hk", "jp")
MAX_WATCH = 200
MAX_ALERTS = 50          # in the list, triggered ones included
MAX_ACTIVE = 30
MAX_PUSH = 5             # browsers per account
INBOX_KEEP = 60
CHECK_EVERY = 120        # seconds
ET = ZoneInfo("America/New_York")

PRICE_KINDS = ("above", "below", "move")     # checked against live quotes while the market trades
MA_KINDS = ("ma", "cross")                   # checked once a session, on the close
MA_READY = (16, 10)      # New York time from which a session's close is judged (the closing print has settled)
MA_CLOSES = 260          # closes kept for one judgement: 200 for the long average, and room to look back
MA_TOLERANCE = 0.005     # the history's last close and the quote's previous close must agree this well
MA_RETRY = (15, 30, 60, 120, 240)   # minutes to wait after each failed attempt on a stock; then the next session
MA_SPLIT_WATCH = 10      # sessions after a split in which the history is checked for having been rewritten
MA_BATCH = 20            # stocks judged in one round

# Trading hours in exchange time, with a tail after the close so the closing price is checked too.
# The lunch breaks of Shanghai, Hong Kong and Tokyo are left in: the price simply does not move then.
_SESSIONS = {
    "us": (ET, (9, 30), (16, 15)),
    "cn": (ZoneInfo("Asia/Shanghai"), (9, 30), (15, 10)),
    "hk": (ZoneInfo("Asia/Hong_Kong"), (9, 30), (16, 20)),
    "jp": (ZoneInfo("Asia/Tokyo"), (9, 0), (15, 55)),         # quotes are about 20 minutes late
}
CUR = {"us": "$", "cn": "¥", "hk": "HK$", "jp": "¥"}


def now_iso(now: datetime = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="seconds")


def market_live(market: str, now: datetime = None) -> bool:
    tz, start, end = _SESSIONS[market]
    t = (now or datetime.now(timezone.utc)).astimezone(tz)
    if t.weekday() >= 5 or (market == "us" and not us_calendar.is_trading_day(t.date())):
        return False
    return start <= (t.hour, t.minute) < end


def closed_session(now: datetime = None) -> date:
    """The latest US session whose regular hours are over (16:00 New York time)."""
    t = (now or datetime.now(timezone.utc)).astimezone(ET)
    if us_calendar.is_trading_day(t.date()) and t.hour >= 16:
        return t.date()
    return us_calendar.prev_trading_day(t.date())


def ma_session(now: datetime = None):
    """The US session whose close can be judged now, or None while the market is open or has only just closed.
    From MA_READY on a trading day it is that day; before the open, at weekends and on holidays it is the last
    session, so a round missed while the server was down is made up any time before the next open."""
    t = (now or datetime.now(timezone.utc)).astimezone(ET)
    if not us_calendar.is_trading_day(t.date()):
        return us_calendar.prev_trading_day(t.date())
    if (t.hour, t.minute) >= MA_READY:
        return t.date()
    if (t.hour, t.minute) < (9, 30):
        return us_calendar.prev_trading_day(t.date())
    return None


# ── Codes, watchlists ─────────────────────────────────────────────────────────

_US = re.compile(r"^[A-Z][A-Z0-9]{0,5}([.\-][A-Z0-9]{1,3})?$")


def guess_market(code: str) -> str:
    """The same guess the website makes for watchlist entries saved before they carried a market."""
    if re.fullmatch(r"\d{6}", code):
        return "cn"
    if re.fullmatch(r"\d{5}", code):
        return "hk"
    if re.fullmatch(r"\d{4}|\d{3}[A-Z]", code):
        return "jp"
    return "us"


def clean_code(market: str, code) -> str | None:
    s = str(code or "").strip().upper()
    if market == "us":
        return s if _US.match(s) else None
    if market == "cn":
        return s if re.fullmatch(r"\d{6}", s) else None
    if market == "hk":
        s = re.sub(r"\.HK$", "", s)
        return s.zfill(5) if re.fullmatch(r"\d{1,5}", s) else None
    if market == "jp":
        s = re.sub(r"\.(T|JP)$", "", s)
        return s if re.fullmatch(r"\d{4}|\d{3}[A-Z]", s) else None
    return None


def _name(v, code: str) -> str:
    return clean_text(str(v or "")).strip()[:80] or code


def clean_watchlist(items) -> list:
    """[{code, name, market}], in the order given, without duplicates or unknown codes, at most MAX_WATCH."""
    out, seen = [], set()
    for it in items if isinstance(items, list) else []:
        if not isinstance(it, dict):
            continue
        raw = str(it.get("code") or "").strip().upper()
        market = it.get("market") if it.get("market") in MARKETS else guess_market(raw)
        code = clean_code(market, raw)
        if not code or (market, code) in seen:
            continue
        seen.add((market, code))
        out.append({"code": code, "name": _name(it.get("name"), code), "market": market})
        if len(out) >= MAX_WATCH:
            break
    return out


# ── Alerts ────────────────────────────────────────────────────────────────────

class AlertError(ValueError):
    """`code` is what the website shows a message for."""
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) != float("inf") else None


def new_alert(body: dict, live_price=None, now: datetime = None) -> dict:
    """An alert from what the website sent. `live_price` is a fresh quote (None when the feed did not answer;
    then the price the page showed, body["ref"], decides the direction)."""
    market = body.get("market")
    if market not in MARKETS:
        raise AlertError("bad_stock")
    code = clean_code(market, body.get("code"))
    if not code:
        raise AlertError("bad_stock")
    kind, value = body.get("kind"), _num(body.get("value"))
    alert = {"id": "a" + secrets.token_hex(5), "market": market, "code": code, "name": _name(body.get("name"), code),
             "created": now_iso(now), "active": True}
    if kind == "price":
        ref = live_price if live_price and live_price > 0 else _num(body.get("ref"))
        if not ref or ref <= 0:
            raise AlertError("no_price")
        if value is None or value <= 0:
            raise AlertError("bad_value")
        if value > ref * 20 or value < ref / 20:
            raise AlertError("too_far")
        if abs(value - ref) / ref < 0.0005:
            raise AlertError("at_price")
        alert.update(kind="above" if value > ref else "below", value=round(value, 4), ref=round(ref, 4))
    elif kind == "move":
        if value is None or not 1 <= value <= 50:
            raise AlertError("bad_value")
        alert.update(kind="move", value=round(value, 1))
    elif kind in MA_KINDS:
        if market != "us":
            raise AlertError("us_only")
        if kind == "ma" and value not in ma_signals.WINDOWS:
            raise AlertError("bad_value")
        # A close that was already made when the alert is set does not count: the first session judged is the
        # next one to close, so an alert never fires the minute it is created.
        alert.update(kind=kind, value=int(value) if kind == "ma" else None, last_day=closed_session(now).isoformat())
    else:
        raise AlertError("bad_kind")
    return alert


def add_alert(doc: dict, alert: dict) -> None:
    alerts = doc.setdefault("alerts", [])
    if len(alerts) >= MAX_ALERTS:
        raise AlertError("too_many")
    if sum(1 for a in alerts if a.get("active")) >= MAX_ACTIVE:
        raise AlertError("too_many")
    same = [a for a in alerts if a.get("active") and a["market"] == alert["market"] and a["code"] == alert["code"]
            and a["kind"] == alert["kind"] and a["value"] == alert["value"]]
    if same:
        raise AlertError("duplicate")
    alerts.insert(0, alert)


def quote_day(t) -> str | None:
    """The trading day of a Tencent quote time: '20261201150003', '2026/12/01 16:08:00', '2026-12-01 16:00:01'."""
    d = re.sub(r"\D", "", str(t or ""))
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) >= 8 else None


def triggered(alert: dict, q: dict) -> bool:
    """Does quote q ({price, pct, day}) set off this alert? Changes nothing."""
    if not alert.get("active") or not q or not q.get("price"):
        return False
    p, k, v = q["price"], alert.get("kind"), alert.get("value")
    if k == "above":
        return p >= v
    if k == "below":
        return p <= v
    if k == "move":
        pct = q.get("pct")
        return pct is not None and abs(pct) >= v and bool(q.get("day")) and alert.get("last_day") != q["day"]
    return False


def fire(alert: dict, q: dict, now: datetime = None) -> dict:
    """Mark the alert as fired and return its notification."""
    ts = now_iso(now)
    if alert["kind"] in ("above", "below"):
        alert["active"] = False                       # a price target fires once
    else:
        alert["last_day"] = q.get("day")              # a daily move fires at most once a day
    alert["fired"] = ts
    alert["fired_price"] = q["price"]
    return {"id": "n" + secrets.token_hex(5), "ts": ts, "kind": alert["kind"], "market": alert["market"],
            "code": alert["code"], "name": alert.get("name"), "value": alert["value"], "price": q["price"],
            "pct": None if q.get("pct") is None else round(q["pct"], 2), "alert": alert["id"]}


def add_note(doc: dict, note: dict) -> None:
    inbox = doc.setdefault("inbox", [])
    inbox.insert(0, note)
    del inbox[INBOX_KEEP:]


def unread(doc: dict) -> int:
    seen = doc.get("seen") or ""
    return sum(1 for n in doc.get("inbox") or [] if n.get("ts", "") > seen)


# ── Notification text (push messages; the site words them itself from the same fields) ──

def money(market: str, p, decimals: int = None) -> str:
    if p is None:
        return "—"
    if decimals is not None:
        s = f"{p:,.{decimals}f}"
    elif market == "jp" and p >= 100:
        s = f"{p:,.0f}" if float(p).is_integer() else f"{p:,.1f}"
    else:
        s = f"{p:,.4f}" if p < 1 else f"{p:,.2f}"
    return CUR.get(market, "") + s


def money_apart(market: str, a, b) -> tuple:
    """Two amounts that are compared in one sentence ("close $5.02, average $5.017"), written with as many
    decimals, up to four, as it takes for them to read differently: a close a fraction of a cent above its
    average must not be reported as "$5.02 above $5.02". Same rule as moneyApart in the site's alertText.js."""
    out = money(market, a), money(market, b)
    for decimals in (3, 4):
        if out[0] != out[1] or a is None or b is None:
            break
        out = money(market, a, decimals), money(market, b, decimals)
    return out


def _label(n: dict) -> str:
    if n["market"] == "us" or not n.get("name") or n.get("name") == n["code"]:
        return n["code"]
    return f"{n['name']} ({n['code']})"


_WEEKDAY = {"zh": "周一 周二 周三 周四 周五 周六 周日".split(),
            "en": "Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()}
_TIMING = {"zh": {"before_open": "盘前", "after_close": "盘后", None: "时间未定"},
           "en": {"before_open": "before the open", "after_close": "after the close", None: "time not set"}}


def message(n: dict, lang: str = "en", today: date = None) -> dict:
    """{title, body, url, tag} for one notification, in Chinese or English."""
    zh = lang == "zh"
    k = n["kind"]
    if k == "earnings":
        day = date.fromisoformat(n["day"])
        made = datetime.fromisoformat(n["ts"]) if n.get("ts") else datetime.now(timezone.utc)
        today = today or made.astimezone(ET).date()          # "tomorrow" as seen when the reminder was made
        if day == today + timedelta(days=1):
            when = "明天" if zh else "tomorrow"
        else:
            when = _WEEKDAY["zh" if zh else "en"][day.weekday()]
            when = when if zh else f"on {when}"
        items = n.get("items") or []
        codes = [i["code"] for i in items]
        shown = ("、" if zh else ", ").join(codes[:4]) + (("等" if zh else " and more") if len(codes) > 4 else "")
        tl = _TIMING["zh" if zh else "en"]
        body = ("，" if zh else ", ").join(f"{i['code']} {tl.get(i.get('timing'), tl[None])}" for i in items[:6])
        title = f"{when}发财报：{shown}" if zh else f"Earnings {when}: {shown}"
        return {"title": title, "body": body + ("。" if zh else "."), "url": "/alerts", "tag": f"earnings-{n['day']}"}
    if k == "test":
        return {"title": "通知已开启" if zh else "Notifications are on",
                "body": "价格和财报提醒会这样出现。" if zh else "Price and earnings alerts will show up like this.",
                "url": "/alerts", "tag": "test"}
    label, m = _label(n), n["market"]
    if k == "ma":
        days, up = n["value"], n.get("dir") == "up"
        close, line = money_apart(m, n.get("price"), n.get("ma"))
        if zh:
            title = f"{label} 收盘{'站上' if up else '跌破'} {days} 日均线"
            body = f"收盘 {close}，{days} 日均线 {line}。你设的提醒：收盘价穿过 {days} 日均线。"
        else:
            title = f"{label} closed {'above' if up else 'below'} its {days}-day average"
            body = f"Close {close}, {days}-day average {line}. Your alert: the close crosses the {days}-day average."
        return {"title": title, "body": body, "url": f"/stock/{m}/{n['code']}?chart=k", "tag": f"ma{days}-{m}-{n['code']}"}
    if k == "cross":
        golden = n.get("dir") == "golden"
        close, (a50, a200) = money(m, n.get("price")), money_apart(m, n.get("ma50"), n.get("ma200"))
        if zh:
            title = f"{label} 出现{'金叉' if golden else '死叉'}"
            body = f"50 日均线（{a50}）{'升到了' if golden else '跌到了'} 200 日均线（{a200}）{'上方' if golden else '下方'}。收盘 {close}。"
        else:
            title = f"{label}: {'golden' if golden else 'death'} cross"
            body = (f"The 50-day average ({a50}) {'rose above' if golden else 'fell below'} the 200-day average "
                    f"({a200}). Close {close}.")
        return {"title": title, "body": body, "url": f"/stock/{m}/{n['code']}?chart=k", "tag": f"cross-{m}-{n['code']}"}
    price, target = money(m, n.get("price")), money(m, n.get("value"))
    pct = n.get("pct")
    today_txt = "" if pct is None else (f"今天 {pct:+.2f}%。" if zh else f" Today {pct:+.2f}%.")
    url, tag = f"/stock/{m}/{n['code']}", f"{k}-{m}-{n['code']}"
    if k == "above":
        title = f"{label} 涨到了 {price}" if zh else f"{label} rose to {price}"
        body = f"你设的提醒：涨到 {target}。{today_txt}" if zh else f"Your alert: rises to {target}.{today_txt}"
    elif k == "below":
        title = f"{label} 跌到了 {price}" if zh else f"{label} fell to {price}"
        body = f"你设的提醒：跌到 {target}。{today_txt}" if zh else f"Your alert: falls to {target}.{today_txt}"
    else:
        up = (pct or 0) >= 0
        if zh:
            title = f"{label} 今天{'上涨' if up else '下跌'} {abs(pct or 0):.1f}%"
            body = f"现价 {price}。你设的提醒：单日涨跌 {n['value']:g}% 以上。"
        else:
            title = f"{label} is {'up' if up else 'down'} {abs(pct or 0):.1f}% today"
            body = f"Now {price}. Your alert: a move of {n['value']:g}% or more in a day."
    return {"title": title, "body": body.strip(), "url": url, "tag": tag}


# ── Push subscriptions ────────────────────────────────────────────────────────

def _browser(endpoint: str) -> str:
    e = endpoint.lower()
    return ("firefox" if "mozilla" in e else "safari" if "apple" in e else "edge" if "windows" in e
            else "chrome" if "googleapis" in e else "other")


def add_push(doc: dict, sub: dict, now: datetime = None) -> None:
    subs = [s for s in doc.get("push") or [] if s.get("endpoint") != sub["endpoint"]]
    subs.insert(0, {**sub, "added": now_iso(now), "browser": _browser(sub["endpoint"])})
    doc["push"] = subs[:MAX_PUSH]


def remove_push(doc: dict, endpoint: str) -> bool:
    subs = doc.get("push") or []
    keep = [s for s in subs if s.get("endpoint") != endpoint]
    if len(keep) != len(subs):
        doc["push"] = keep
        return True
    return False


def deliver(uid: str, notes: list) -> int:
    """Send notifications to every browser the account turned them on in. Returns how many were delivered."""
    doc = user_data.read(uid)
    subs = doc.get("push") or []
    if not subs or not notes:
        return 0
    lang = doc.get("lang") or "en"
    msgs = [message(n, lang) for n in notes[:5]]
    ok, gone = 0, set()
    for s in subs:
        for m in msgs:
            r = webpush.send(s, m)
            if r == "gone":
                gone.add(s["endpoint"])
                break
            ok += r == "ok"
    if gone:
        user_data.update(uid, lambda d: [remove_push(d, e) for e in gone])
    return ok


# ── Quotes ────────────────────────────────────────────────────────────────────

def _cn_prefix(code: str) -> str:
    """Exchange prefix of an A-share code (as services/stock_service._get_sina_symbol)."""
    if code.startswith(("4", "8", "92")):
        return "bj"
    if code.startswith(("6", "9", "5", "11")):
        return "sh"
    return "sz"


def fetch_quotes(market: str, codes) -> dict:
    """{code: {price, pct, day}} from Tencent, one batched request per 60-80 stocks."""
    codes = sorted(set(codes))
    if not codes:
        return {}
    if market in ("us", "cn"):
        from routers.us_market import tencent_quotes
        keys = {("us" + c if market == "us" else _cn_prefix(c) + c): c for c in codes}
        raw = tencent_quotes(list(keys))
        return {keys[k]: {"price": q["price"], "pct": q.get("pct"), "day": quote_day(q.get("time"))}
                for k, q in raw.items() if k in keys and q.get("price")}
    from routers.global_stocks import tencent_quotes as intl_quotes
    raw = intl_quotes(market, codes)
    return {c: {"price": q["price"], "pct": q.get("change_pct"), "day": quote_day(q.get("time"))}
            for c, q in raw.items() if c in codes and q.get("price")}


def live_price(market: str, code: str):
    try:
        return (fetch_quotes(market, [code]).get(code) or {}).get("price")
    except Exception as e:                   # the feed being down must not stop someone saving an alert
        log.warning("quote for new alert failed: %s", e)
        return None


# ── The checker ───────────────────────────────────────────────────────────────

def check_prices(now: datetime = None, quotes_fn=fetch_quotes) -> int:
    """One round over every account's active alerts in markets that are trading. Returns notifications made."""
    now = now or datetime.now(timezone.utc)
    live = {m for m in MARKETS if market_live(m, now)}
    if not live:
        return 0
    ids, wanted = [], {m: set() for m in live}
    for uid in user_data.all_ids():
        mine = [a for a in user_data.read(uid).get("alerts") or []
                if a.get("active") and a.get("market") in live and a.get("kind") in PRICE_KINDS]
        if mine:
            ids.append(uid)
            for a in mine:
                wanted[a["market"]].add(a["code"])
    quotes = {}
    for m, codes in wanted.items():
        if codes:
            try:
                quotes[m] = quotes_fn(m, codes)
            except Exception as e:
                log.warning("alert quotes for %s failed: %s", m, e)
    made = 0

    def apply(doc):
        out = []
        for a in doc.get("alerts") or []:
            q = quotes.get(a.get("market"), {}).get(a.get("code"))
            if triggered(a, q):
                note = fire(a, q, now)
                add_note(doc, note)
                out.append(note)
        return out

    for uid in ids:
        notes = user_data.update(uid, apply)
        if notes:
            made += len(notes)
            deliver(uid, notes)
    return made


# ── Moving-average alerts: once a session, on the close ───────────────────────

def us_close_quotes(symbols) -> dict:
    """{symbol: {price, prev_close, day}} from Tencent. After the close `price` is the closing price (Tencent
    keeps after-hours trades apart) and `day` the session it belongs to."""
    from routers.us_market import tencent_quotes
    keys = {"us" + s: s for s in sorted(set(symbols))}
    raw = tencent_quotes(list(keys)) if keys else {}
    return {keys[k]: {"price": q["price"], "prev_close": q.get("prev_close"), "day": quote_day(q.get("time"))}
            for k, q in raw.items() if k in keys and q.get("price")}


def history_rewritten(rows: list, splits: list) -> bool:
    """False when a split of the last MA_SPLIT_WATCH sessions still shows in the history as a jump.

    Nasdaq rewrites its history on a split, so that old prices are per today's share. Should it be late, the
    closes on the two sides of the split are per different shares and an average across them means nothing: a
    4-for-1 split would read as a fall of 75% and "cross" every line. rows: history, oldest first;
    splits: [{"date", "ratio"}], ratio = new shares per old one, date = first session at the new price."""
    recent = rows[-(MA_SPLIT_WATCH + 1):]
    for sp in splits or []:
        ratio = sp.get("ratio")
        if not ratio or ratio <= 0 or not sp.get("date"):
            continue
        for before, after in zip(recent, recent[1:]):
            if before["date"] < sp["date"] <= after["date"]:
                move = after["close"] / before["close"]
                # not rewritten: the move is about 1 / ratio, so move * ratio is nearer to 1 than the move itself
                if abs(math.log(move * ratio)) < abs(math.log(move)):
                    return False
    return True


def session_closes(sym: str, day: str, quote: dict, history_fn, splits_fn=None):
    """The stock's sessions up to `day`, oldest first, as (dates, closes); None when they cannot be trusted today.

    The days before come from the ten-year history (completed sessions, split-adjusted) and the last one from
    the quote. The two must fit together: the history has to end on the session before `day`, and its last
    close has to be the quote's previous close. They do not while a split is in one and not yet in the other,
    or when the history is behind; judging then would report crosses that never happened. A recent split must
    also have reached the whole history (history_rewritten)."""
    if not quote or quote.get("day") != day or not quote.get("price"):
        return None
    rows = [r for r in history_fn(sym) or [] if r.get("close") and r["close"] > 0 and r.get("date") and r["date"] < day]
    if not rows:
        return None
    prev = quote.get("prev_close")
    if rows[-1]["date"] != us_calendar.prev_trading_day(day).isoformat() or not prev or prev <= 0:
        return None
    if abs(rows[-1]["close"] / prev - 1) > MA_TOLERANCE:
        return None
    rows = rows[-(MA_CLOSES - 1):]
    if splits_fn is not None and not history_rewritten(rows, splits_fn(sym)):
        return None
    return [r["date"] for r in rows] + [day], [r["close"] for r in rows] + [quote["price"]]


def ma_note(alert: dict, ev: dict, day: str, now: datetime = None):
    """The notification for what the close did to this alert, or None when nothing it watches happened."""
    base = {"id": "n" + secrets.token_hex(5), "ts": now_iso(now), "kind": alert["kind"], "market": alert["market"],
            "code": alert["code"], "name": alert.get("name"), "value": alert.get("value"), "price": ev["close"],
            "day": day, "alert": alert["id"]}
    if alert["kind"] == "ma":
        n = alert.get("value")
        if not ev["price"].get(n):
            return None
        return {**base, "dir": ev["price"][n], "ma": round(ev["ma"][n], 4)}
    if not ev.get("cross"):
        return None
    return {**base, "dir": ev["cross"], "ma50": round(ev["ma"][50], 4), "ma200": round(ev["ma"][200], 4)}


# What is known about the session being judged: its day, the closes of the stocks judged so far, what those
# closes did (per stock and number of sessions looked back), and the failed attempts.
_ma_memo = {"day": None, "series": {}, "events": {}, "tries": {}, "tried_at": {}}


def _ma_event(memo: dict, sym: str, last_day) -> dict:
    """What the stock's close did since the session `last_day`, the last one this alert was judged on (or the one
    that had closed when it was set). Normally that is the session before, and the question is "did today's close
    cross"; after a session that could not be judged, the sessions since are taken together."""
    dates, closes = memo["series"][sym]
    back = max(1, len(dates) - bisect.bisect_right(dates, last_day or ""))
    if (sym, back) not in memo["events"]:
        memo["events"][(sym, back)] = ma_signals.at_close(closes, back)
    return memo["events"][(sym, back)]


def check_ma(now: datetime = None, quotes_fn=None, history_fn=None, splits_fn=None) -> int:
    """One round over the moving-average alerts that have not been judged on the latest close yet.
    Returns notifications made.

    A stock's closes are put together once per session and kept for every account watching it. One whose closes
    cannot be trusted is tried again after 15, 30, 60, 120 and 240 minutes; its alerts then wait for the next
    session, which looks back over the one that was missed, so a line crossed in between is still reported."""
    now = now or datetime.now(timezone.utc)
    session = ma_session(now)
    if not session:
        return 0
    day = session.isoformat()
    memo = _ma_memo
    if memo["day"] != day:
        memo.update(day=day, series={}, events={}, tries={}, tried_at={})

    def waiting(a):
        return (a.get("active") and a.get("kind") in MA_KINDS and a.get("market") == "us"
                and (a.get("last_day") or "") < day)

    watchers = {}
    for uid in user_data.all_ids():
        mine = {a["code"] for a in user_data.read(uid).get("alerts") or [] if waiting(a)}
        if mine:
            watchers[uid] = mine
    if not watchers:
        return 0
    stamp = now.timestamp()

    def due(sym):
        n = memo["tries"].get(sym, 0)
        return n == 0 or (n <= len(MA_RETRY) and stamp - memo["tried_at"][sym] >= MA_RETRY[n - 1] * 60)

    todo = [s for s in sorted(set().union(*watchers.values())) if s not in memo["series"] and due(s)][:MA_BATCH]
    if todo:
        if history_fn is None or splits_fn is None:
            from services import nasdaq
            history_fn, splits_fn = history_fn or nasdaq.daily_history, splits_fn or nasdaq.splits
        try:
            quotes = (quotes_fn or us_close_quotes)(todo)
        except Exception as e:
            log.warning("closing quotes for moving-average alerts failed: %s", e)
            quotes = {}
        for sym in todo:
            try:
                series = session_closes(sym, day, quotes.get(sym), history_fn, splits_fn)
            except Exception as e:
                log.warning("closes of %s for moving-average alerts failed: %s", sym, e)
                series = None
            if series:
                memo["series"][sym] = series
                continue
            memo["tries"][sym] = memo["tries"].get(sym, 0) + 1
            memo["tried_at"][sym] = stamp
            if memo["tries"][sym] > len(MA_RETRY):
                log.warning("moving-average alerts: %s not judged on %s (its closes do not fit together); "
                            "left for the next session", sym, day)

    def apply(doc):
        out = []
        for a in doc.get("alerts") or []:
            if not waiting(a) or a["code"] not in memo["series"]:
                continue
            ev = _ma_event(memo, a["code"], a.get("last_day"))
            a["last_day"] = day
            note = ma_note(a, ev, day, now)
            if note:
                a["fired"], a["fired_price"] = note["ts"], ev["close"]
                add_note(doc, note)
                out.append(note)
        return out

    made = 0
    for uid, codes in watchers.items():
        if not any(c in memo["series"] for c in codes):
            continue
        notes = user_data.update(uid, apply)
        if notes:
            made += len(notes)
            deliver(uid, notes)
    return made


def earnings_target(now: datetime = None):
    """The US trading day to remind about: the next one, from 17:00 New York time; None before 17:00."""
    t = (now or datetime.now(timezone.utc)).astimezone(ET)
    return us_calendar.next_trading_day(t.date()) if t.hour >= 17 else None


def send_earnings(now: datetime = None, rows_fn=None) -> int:
    """Evening reminders: US watchlist stocks that report on the next trading day. Each stock once per day."""
    now = now or datetime.now(timezone.utc)
    target = earnings_target(now)
    if not target:
        return 0
    day = target.isoformat()
    waiting = {}                                           # account -> US stocks not yet reminded about
    for uid in user_data.all_ids():
        doc = user_data.read(uid)
        if (doc.get("settings") or {}).get("earnings") is False:
            continue
        syms = {i["code"] for i in (doc.get("watchlist") or {}).get("items") or [] if i.get("market") == "us"}
        sent = set((doc.get("earn") or {}).get("sent") or []) if (doc.get("earn") or {}).get("day") == day else set()
        if syms - sent:
            waiting[uid] = syms - sent
    if not waiting:
        return 0
    if rows_fn is None:
        from routers.events_calendar import _day_rows
        rows_fn = lambda d: _day_rows("earnings", d)       # noqa: E731
    rows = rows_fn(target)                                 # cached for an hour, so every round does not ask
    if rows is None:                                       # Nasdaq did not answer: try again next round
        return 0
    by_sym = {r["symbol"]: r for r in rows}
    todo = [uid for uid, syms in waiting.items() if syms & by_sym.keys()]
    made = 0

    def apply(doc):
        if (doc.get("settings") or {}).get("earnings") is False:
            return None
        items = (doc.get("watchlist") or {}).get("items") or []
        earn = doc.get("earn") if (doc.get("earn") or {}).get("day") == day else {"day": day, "sent": []}
        new = [i for i in items if i.get("market") == "us" and i["code"] in by_sym and i["code"] not in earn["sent"]]
        if not new:
            return None
        earn["sent"] = earn["sent"] + [i["code"] for i in new]
        doc["earn"] = earn
        note = {"id": "n" + secrets.token_hex(5), "ts": now_iso(now), "kind": "earnings", "day": day,
                "items": [{"code": i["code"], "name": i.get("name") or by_sym[i["code"]].get("name"),
                           "timing": by_sym[i["code"]].get("timing")} for i in new[:20]]}
        add_note(doc, note)
        return note

    for uid in todo:
        note = user_data.update(uid, apply)
        if note:
            made += 1
            deliver(uid, [note])
    return made


def _loop():
    time.sleep(60)                                         # let the server finish starting
    while True:
        try:
            check_prices()
        except Exception:
            log.exception("price alert round failed")
        try:
            check_ma()
        except Exception:
            log.exception("moving-average alert round failed")
        try:
            send_earnings()
        except Exception:
            log.exception("earnings reminders failed")
        time.sleep(CHECK_EVERY)


_started = False


def start() -> None:
    global _started
    from services.runtime import standby
    if _started or standby() or os.environ.get("BFS_NO_ALERTS") == "1":
        return
    _started = True
    threading.Thread(target=_loop, daemon=True, name="alerts").start()
    # print, not log.info: the backend has no logging config, so INFO lines never reach the pm2 log
    print(f"alerts checker started: prices every {CHECK_EVERY} s while a market trades, moving averages after the "
          "US close, earnings reminders from 17:00 ET", flush=True)
