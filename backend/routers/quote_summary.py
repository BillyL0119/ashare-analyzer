"""
Quote pages, Summary tab: /api/us/quote/{symbol}/live, /chart, /performance, /peers

Figures that the Statistics tab also shows (EPS, P/E, beta, average volume, previous close, 52-week range,
market cap, target, dividend) come from the shared functions in services/nasdaq.py so the two tabs agree.
Nothing is estimated: a value we cannot source is null and the page prints a dash.

The heavy routers (us_market, us_stocks, fundamentals, screener) are imported inside the functions that need
them: they pull in pandas, and the unit tests run without it.
"""

import json
import logging
import math
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import requests
from fastapi import APIRouter, HTTPException, Query

from services import nasdaq as nq
from services.company_names import same_company

router = APIRouter()
log = logging.getLogger("quote_summary")
_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="quote-summary")

RANGES = ("1d", "5d", "1m", "6m", "ytd", "1y", "5y", "10y")
_NAME_TAIL = re.compile(r"\s+(Class [A-C] )?(Common Stock|Ordinary Shares|American Deposit[ao]ry Shares?|Common Shares|"
                        r"Capital Stock|Shares of Beneficial Interest)\b.*$", re.I)
_OPEN_PAREN = re.compile(r"\s*\([^)]*$")
_STAMP = re.compile(r"([A-Z][a-z]{2} \d{1,2}, \d{4})(?:\D*?(\d{1,2}:\d{2} [AP]M))?")


def _symbol(symbol: str) -> str:
    sym = nq.clean_symbol(symbol)
    if not sym:
        raise HTTPException(status_code=400, detail="Invalid symbol")
    if not nq.asset_class(sym):
        # 404 only when Nasdaq said there is no such symbol: the page then tells the reader the stock was not found
        if nq.no_such_symbol(sym):
            raise HTTPException(status_code=404, detail=f"No quote for {sym}")
        # Nasdaq could not be reached: a price from Tencent shows the ticker is real (the pages then answer from
        # Tencent alone, see _tencent_live)
        if tencent_shown_quote(_tencent_quote(sym)):
            return sym
        raise HTTPException(status_code=502, detail="The quote source did not answer")
    return sym


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _now_et() -> datetime:
    return datetime.now(nq.ET)


def _tidy_name(name):
    name = " ".join((name or "").split())
    name = _OPEN_PAREN.sub("", _NAME_TAIL.sub("", name)).strip(" ,") or name
    m = re.match(r"^(.+?),?\s*\(The\)(.*)$", name)
    return f"The {m.group(1)}{m.group(2)}".strip() if m else name or None


def _int(v):
    return round(v) if v is not None else None


def _pair(s):
    """'$356.42/$351.47' -> (356.42, 351.47)."""
    if not isinstance(s, str) or "/" not in s:
        return None, None
    a, b = s.split("/", 1)
    return nq.num(a), nq.num(b)


def _stamp(text):
    """'Nov 18, 2026 11:52 AM ET' -> ('2026-11-18', '11:52 AM ET', '11:52 AM' as minutes since midnight)."""
    m = _STAMP.search(text or "") if isinstance(text, str) else None
    if not m:
        return None, None, None
    day = nq.parse_date(m.group(1))
    if not m.group(2):
        return day, None, None
    t = datetime.strptime(m.group(2), "%I:%M %p")
    return day, f"{m.group(2)} ET", t.hour * 60 + t.minute


_NIGHT = "night"
_unknown_words = set()


def _clock_session(now=None) -> str:
    """The session by the New York clock alone: pre (4:00-9:30), open (9:30-16:00) and post (16:00-20:00) on
    weekdays, night otherwise. The clock knows neither holidays nor half days."""
    t = now or _now_et()
    m = t.hour * 60 + t.minute
    if t.weekday() >= 5 or m < 4 * 60 or m >= 20 * 60:
        return _NIGHT
    return "pre" if m < 9 * 60 + 30 else "open" if m < 16 * 60 else "post"


def _status(raw, now=None, traded_now=True) -> str:
    """pre / open / post / closed from Nasdaq's words for the session.

    Nasdaq renamed the regular session "U.S. Trading Session" when it added overnight trading (first seen on
    2026-12-08; "Open" until then). The words were not recognised and were read as closed, so every quote page
    said "At close" through the whole session. Words that are not known are therefore no longer read as closed:
    the New York clock decides, and it says open only for a quote whose last trade is stamped today with a time
    of day (`traded_now`; it is not on a holiday). Known words still win over the clock (a half day closes at
    13:00), with one exception: pre-market and after-hours words are not believed at night or at a weekend. The
    overnight session is "Global Trading Session" (seen 2026-12-08 at 21:09 New York time); the pages show
    those hours as closed, with the close as the price and the overnight trade on its own line. Should the same
    words be in use at another hour, the clock decides, as for unknown words."""
    s = (raw or "").lower()
    if not s or "closed" in s:
        return "closed"
    clock = _clock_session(now)
    if "global trading" in s or "overnight" in s:
        return "closed" if clock == _NIGHT or (clock == "open" and not traded_now) else clock
    if "pre" in s or "after" in s or "post" in s:
        if clock == _NIGHT:
            return "closed"
        return "pre" if "pre" in s else "post"
    if "open" in s or "u.s. trading" in s or "regular" in s:
        return "open"
    if raw not in _unknown_words and len(_unknown_words) < 50:
        _unknown_words.add(raw)
        log.warning("Nasdaq market status not recognised: %r (the clock decides)", raw)
    if clock == _NIGHT or (clock == "open" and not traded_now):
        return "closed"
    return clock


def session_status(info, now=None) -> str:
    """_status for one quote/{sym}/info answer."""
    info = info or {}
    t = now or _now_et()
    day, tm, _ = _stamp((info.get("primaryData") or {}).get("lastTradeTimestamp"))
    return _status(info.get("marketStatus"), t, bool(tm) and day == t.strftime("%Y-%m-%d"))


def _extended(info, status):
    """The pre-market / after-hours / overnight line: Nasdaq's extended trade (see nq.regular_and_extended).
    Its session is pre-market before the open and after hours from the close; once the market has closed for
    the night it is "overnight" for a trade stamped between 20:00 and 4:00 New York time (the overnight session
    Nasdaq added on 2026-12-08), and still "post" for the last after-hours trade (stamped earlier, or with the
    date alone). Pages that do not know "overnight" show it as after hours."""
    _, ext = nq.regular_and_extended(info)
    if not isinstance(ext, dict):
        return None
    price = nq.num(ext.get("lastSalePrice"))
    if price is None:
        return None
    text = " ".join((ext.get("lastTradeTimestamp") or "").split()) or None
    _, _, minute = _stamp(text)
    night = status == "closed" and minute is not None and (minute >= 20 * 60 or minute < 4 * 60)
    return {"session": "pre" if status == "pre" else "overnight" if night else "post", "price": price,
            "change": nq.num(ext.get("netChange")), "change_pct": nq.num(ext.get("percentageChange")), "as_of_text": text}


CLOSE_TOLERANCE = 0.005      # the two feeds' previous closes may differ by rounding, not by more


def _after_bell(m, tm) -> bool:
    """Tencent's snapshot (`m`, the match of its stamp) was taken after the closing bell: the time in Nasdaq's
    "Closed at" stamp (`tm`, "1:00 PM ET" on a half day), and never later than 16:00. A snapshot stamped on the
    bell itself may still be the last trade before the closing auction."""
    bell = (16, 0)
    try:
        t = datetime.strptime((tm or "").replace(" ET", "").strip(), "%I:%M %p")
        bell = min(bell, (t.hour, t.minute))
    except ValueError:
        pass
    return (int(m.group(2)), int(m.group(3)), int(m.group(4) or 0)) > (*bell, 0)


def official_close(price, change, day, tm, status, ext, tq):
    """{price, change, change_pct} of the regular close for the hours when Nasdaq's figure is not the official one.

    During the after-hours session Nasdaq keeps a "Closed at ... 4:00 PM ET" block apart from the after-hours
    trade (nq.regular_and_extended), but that block is not always the official close: on 2026-12-15 it read
    AAPL 327.63, SPY 688.535 (no closing auction prints a fraction of a cent), NVDA 119.13, BRK.B 554.33 until
    20:00, while Nasdaq's own daily table later gave the closes 327.68, 688.57, 119.22 and 554.25, which are
    Tencent's prices stamped after the bell (11 of 11 tickers checked on 12-16, BRK.A's 829,700 among them;
    Tencent stamps Nasdaq listings 16:00:01 and NYSE ones 16:09:26). Once the after-hours session is over its
    "close" is the last after-hours trade. With no session running (a weekend) it is the price itself, stamped
    with the date alone: TSLA on 2026-12-04 closed at 410.65 and read 410.50 all weekend, under a line saying
    "At close". During the overnight session it sits in the block labelled "Closed at ... 4:00 PM ET" beside the
    overnight trade (`ext`); nq.with_official_close has already put the close back from the overnight trade's
    change, unless that trade had none (LCID on 2026-12-08: unchanged overnight, no change figure, 2.315 shown
    for a close of 2.32).

    Tencent's quote keeps the close; it is taken when it is of the same session and the two feeds measure from
    the same previous close; during the after-hours session only once its snapshot is stamped after the bell
    (before that it can be the last trade before the closing auction). None when Nasdaq's price is the regular
    one (a session in progress), when the two prices agree, or when the feeds cannot be matched: the answer then
    stays as Nasdaq gave it. `tm` is the time in Nasdaq's stamp: outside the after-hours session and without an
    extended trade beside it, a price stamped with a time of day is a trade of a running session and is left
    alone."""
    if price is None or change is None or not day:
        return None
    m = _TENCENT_STAMP.match(str((tq or {}).get("time") or ""))
    close, prev = (tq or {}).get("price"), (tq or {}).get("prev_close")
    if not m or m.group(1) != day:
        return None
    settled = status == "post" and _after_bell(m, tm)
    if not settled and (status not in ("closed", "pre") if ext is not None else (status != "closed" or tm)):
        return None
    if not all(isinstance(v, (int, float)) and v > 0 for v in (close, prev)):
        return None
    base = price - change
    from_close = status in ("closed", "pre") and abs(base - close) < PREV_CLOSE_TOLERANCE
    if abs(base / prev - 1) > CLOSE_TOLERANCE and not from_close:
        # they do not measure from the same previous close; unless the session is over and Nasdaq's figure is a
        # trade after the close measured from the close itself (MSFT at 00:05 on 2026-12-16: "Closed at ... 4:00 PM
        # ET" 424.98, +2.70 from the close of 422.28, and the overnight trade measured from the same 422.28)
        return None
    if round(close, 4) == round(price, 4):
        return None
    return {"price": close, "change": round(close - prev, 4), "change_pct": round((close / prev - 1) * 100, 2)}


def after_hours_line(last, close, text, session="post"):
    """The after-hours line once the market has closed for the night: the last after-hours trade (what Nasdaq
    shows as its price by then), measured from the close like the line shown during the after-hours session."""
    return {"session": session, "price": last, "change": round(last - close, 4),
            "change_pct": round((last / close - 1) * 100, 2), "as_of_text": text}


# Nasdaq's previous close and the base of its change are one figure; this much is rounding. Kept far below a cent:
# a one-dollar stock's close and previous close are often a cent apart (OPEN on 2026-12-08: 1.07 and 1.08).
PREV_CLOSE_TOLERANCE = 0.00051


def previous_close(price, change, listed):
    """The close the change shown is measured from. Nasdaq's own "Previous Close" (`listed`) while it is that
    figure. From 20:00 New York time its summary belongs to the next session and "Previous Close"
    is the close just shown (AAPL on 2026-12-08: price 354.05, +4.59, previous close 354.05): the base of the
    change is then worked out from the two figures above it."""
    base = round(price - change, 4) if price is not None and change is not None else None
    if base is None or base <= 0:
        return listed
    return listed if listed is not None and abs(listed - base) < PREV_CLOSE_TOLERANCE else base


def day_figures(status, day, ext, bar, low, high, volume):
    """(low, high, volume) of the session whose close is the price shown.

    Nasdaq's day range and volume are those of the session in progress, also when that is the overnight session
    while the pages still show the 16:00 close: on 2026-12-08 at 21:15 AAPL read a range of 352.13 to 353.52
    around a price of 354.05 and a volume of 12,673 shares (38,083,153 that day), and SPY a range of 675 to 770
    from a few stray overnight trades. After hours it already holds stray extended-hours prints: on 2026-12-15
    at 18:00 NVDA read 117.64 to 219.74 for a session of 119.11 to 123.57, MSFT 421.42 to 566.83 for 421.42 to
    436.30. Tencent's snapshot of the session (`bar`, see session_bar) has that session's own figures; it is
    used from the close (after hours, once the market has closed for the night, and before the open) when it is
    of the day shown. During the session Nasdaq's figures stay. If the snapshot is missing while an after-hours
    or overnight trade is on the line, the figures are withheld: they may hold that trade's session."""
    if status in ("post", "closed", "pre") and bar and day and bar.get("date") == day:
        return bar["low"], bar["high"], bar.get("volume") if bar.get("volume") is not None else None
    if status in ("post", "closed") and ext is not None:
        return None, None, None
    return low, high, volume


def week52_range(high, low, bar):
    """(high, low) of the last 52 weeks with the session shown in them. Nasdaq builds its 52-week range from the
    daily lows and highs without the latest session, still the next morning: NVDA fell to 119.11 on 2026-12-15 and
    closed at 119.22, and at 03:30 on 12-16 its 52-week range still began at 123.54, above the price (the low of
    12-14). Tencent's bar of that session (`bar`, its regular hours only; None unless it is of the day shown)
    widens the range. A side Nasdaq does not give stays None: one session is not 52 weeks."""
    if not bar:
        return high, low
    h, lo_bar = bar.get("high"), bar.get("low")
    if high is not None and isinstance(h, (int, float)) and h > 0:
        high = max(high, h)
    if low is not None and isinstance(lo_bar, (int, float)) and lo_bar > 0:
        low = min(low, lo_bar)
    return high, low


# ── live ──────────────────────────────────────────────────────────────────────

def _tencent_quote(sym):
    """Tencent's real-time quote of the ticker (today's open, high, low, volume, stamped in New York time), or
    None. Shares the cache of get_us_realtime but skips its Polygon company lookup, which does not work from
    production."""
    try:
        from routers.us_market import _cached, _ttl, us_quotes
        return _cached("rt:" + sym, _ttl(), lambda: us_quotes([sym]).get(sym))
    except Exception as exc:
        log.debug("tencent quote %s failed: %s", sym, exc)
        return None


_TENCENT_STAMP = re.compile(r"(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})(?::(\d{2}))?")


def shown_quote(info, tq, now=None) -> dict:
    """The regular-session figures every quote tab shows, one place so the header, the line chart's ranges and the
    Statistics tab use the same close: {"price", "change", "change_pct", "status", "day", "tm", "as_of_text",
    "ext"}. Nasdaq's regular block (the close outside the session), put right with Tencent's close where Nasdaq's
    is not the official one (official_close); the extended line is then measured from that close."""
    info = info or {}
    reg, _ = nq.regular_and_extended(info)         # the regular-session price (the close after hours)
    price = nq.num(reg.get("lastSalePrice"))
    change, change_pct = nq.num(reg.get("netChange")), nq.num(reg.get("percentageChange"))
    status = session_status(info, now)
    day, tm, _ = _stamp(reg.get("lastTradeTimestamp"))
    as_of_text = " ".join((reg.get("lastTradeTimestamp") or "").split()) or None
    ext = _extended(info, status)
    close = official_close(price, change, day, tm, status, ext, tq)
    if close and ext is not None:                  # after hours and overnight: the line keeps its trade
        ext = after_hours_line(ext["price"], close["price"], ext["as_of_text"], ext["session"])
    elif close and status == "closed":             # a weekend: Nasdaq's price is the last after-hours trade
        ext = after_hours_line(price, close["price"], as_of_text)
    if close:
        price, change, change_pct = close["price"], close["change"], close["change_pct"]
    return {"price": price, "change": change, "change_pct": change_pct, "status": status, "day": day, "tm": tm,
            "as_of_text": as_of_text, "ext": ext}


def session_bar(q):
    """The day's bar so far from one Tencent quote: {"date", "open", "high", "low", "volume"}, or None.

    The K-line view draws the session in progress from it and closes the candle on the page's own price. It is
    one snapshot, so its open, high and low belong together; Nasdaq's day range is cached for minutes and can
    still be yesterday's just after the open. None unless the snapshot is stamped at 9:30 New York time or later
    and the open lies inside the range: before the open Tencent still carries the previous session's figures,
    and a candle is not drawn from figures that may belong to another day."""
    m = _TENCENT_STAMP.match(str((q or {}).get("time") or ""))
    if not m or (int(m.group(2)), int(m.group(3))) < (9, 30):
        return None
    o, h, l = q.get("open"), q.get("high"), q.get("low")
    if not all(isinstance(v, (int, float)) and v > 0 for v in (o, h, l)) or not l <= o <= h:
        return None
    vol = q.get("volume")
    return {"date": m.group(1), "open": o, "high": h, "low": l,
            "volume": round(vol) if isinstance(vol, (int, float)) and vol > 0 else None}


def _next_earnings(sym):
    """{date, timing, eps_estimate} for a report still ahead; {date: None, announced: False} when Nasdaq answers
    that its vendor (Zacks) has no date yet (AAPL two months before it reports); None when the request failed.
    One small Nasdaq call, cached 6 h (a failure is not cached)."""
    def fetch():
        d = nq.get(f"analyst/{sym}/earnings-date")
        if d is None:
            return None
        text = d.get("announcement") or ""
        report = d.get("reportText") or ""
        day = nq.parse_date(text) or nq.parse_date(report)
        if not day:
            return {"date": None, "timing": None, "eps_estimate": None, "announced": False}
        est = re.search(r"consensus EPS forecast for the quarter is \$(-?\d+(?:\.\d+)?)", report)
        timing = ("after_close" if "after market close" in report
                  else "before_open" if "before market open" in report else None)
        return {"date": day, "timing": timing, "eps_estimate": float(est.group(1)) if est else None, "announced": True}
    e = nq.cached(f"qs_earn2_{sym}", 6 * 3600, fetch)
    if not e:
        return None
    if e["date"] and e["date"] < datetime.now(nq.ET).date().isoformat():
        return {"date": None, "timing": None, "eps_estimate": None, "announced": False}   # reported: next not set
    return e


def _pos(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0 else None


def tencent_shown_quote(tq, now=None):
    """shown_quote's figures from Tencent's quote alone, for when Nasdaq cannot be reached, or None when the quote
    has no price. Tencent's quote is of the regular session (no pre-market, after-hours or overnight trades, so
    `ext` is None): outside the session its price is the close of the day in its stamp. The status is "open" when
    the New York clock says the session is running and the quote is stamped today (not on a holiday), else
    "closed"; the stamp is written like Nasdaq's ("Dec 17, 2026 4:00 PM ET")."""
    if not isinstance(tq, dict) or _pos(tq.get("price")) is None:
        return None
    price, prev = tq["price"], _pos(tq.get("prev_close"))
    change, pct = tq.get("change"), tq.get("pct")
    if prev:
        change = change if isinstance(change, (int, float)) else round(price - prev, 4)
        pct = pct if isinstance(pct, (int, float)) else round((price / prev - 1) * 100, 2)
    t = now or _now_et()
    m = _TENCENT_STAMP.match(str(tq.get("time") or ""))
    day = tm = as_of_text = None
    if m:
        day, hh, mm = m.group(1), int(m.group(2)), int(m.group(3))
        tm = f"{hh % 12 or 12}:{mm:02d} {'AM' if hh < 12 else 'PM'} ET"
        try:
            d = date.fromisoformat(day)
            as_of_text = f"{d.strftime('%b')} {d.day}, {d.year} {tm}"
        except ValueError:
            day = tm = None
    status = "open" if _clock_session(t) == "open" and day == t.strftime("%Y-%m-%d") else "closed"
    return {"price": price, "change": change, "change_pct": pct, "status": status, "day": day, "tm": tm,
            "as_of_text": as_of_text, "ext": None}


def _slow_jobs(sym):
    return {
        "eps": _pool.submit(nq.eps_ttm, sym),
        "beta": _pool.submit(nq.beta_5y_monthly, sym),
        "avgvol": _pool.submit(nq.avg_volume, sym, 63),
        "earn": _pool.submit(_next_earnings, sym),
        "divs": _pool.submit(nq.dividends, sym),
    }


def _results(sym, jobs) -> dict:
    got = {}
    for k, f in jobs.items():
        try:
            got[k] = f.result(timeout=40)
        except Exception as exc:
            log.warning("live %s %s failed: %s", sym, k, exc)
            got[k] = None
    return got


def _tencent_live(sym: str, fast: bool, jobs: dict) -> dict:
    """build_live's answer from Tencent's quote alone, for when Nasdaq cannot be reached (it stopped answering on
    2026-12-17/18 and every US quote page stayed blank). The same fields: those only Nasdaq has (bid and ask, the
    extended-hours line, the exchange, the one-year target, the next earnings date) are null and the page prints
    a dash. Beta, average volume, EPS and the dividend come from the shared helpers as usual: they answer from
    their caches, or not at all, while Nasdaq is out (the breaker in services/nasdaq.py keeps that quick)."""
    try:
        tq = jobs["tq"].result(timeout=15) or {}
    except Exception:
        tq = {}
    q = tencent_shown_quote(tq)
    if not q:
        raise HTTPException(status_code=502, detail="The quote source did not answer")
    got = _results(sym, {k: f for k, f in jobs.items() if k not in ("tq", "summary")}) if not fast else {}
    price, day = q["price"], q["day"]
    bar = session_bar(tq)
    wk_high, wk_low = week52_range(_pos(tq.get("high52")), _pos(tq.get("low52")),
                                   bar if bar and bar.get("date") == day else None)
    vol = _pos(tq.get("volume"))
    eps = got.get("eps")
    fwd = ({"rate": None, "yield": None, "ex_date": None} if fast
           else nq.forward_dividend({}, got.get("divs") or [], price))
    out = {
        "symbol": sym,
        "name": _tidy_name(tq.get("name")),
        "exchange": None,
        "asset_class": nq.known_asset_class(sym) or "stocks",
        "currency": "USD",
        "price": price,
        "change": q["change"],
        "change_pct": q["change_pct"],
        "prev_close": _pos(tq.get("prev_close")),
        "open": _pos(tq.get("open")),
        "day_low": _pos(tq.get("low")), "day_high": _pos(tq.get("high")),
        "week52_low": wk_low, "week52_high": wk_high,
        "volume": round(vol) if vol is not None else None,
        "avg_volume_3m": got.get("avgvol"),
        "bid": None, "bid_size": None,
        "ask": None, "ask_size": None,
        "market_cap": round(tq["market_cap"]) if _pos(tq.get("market_cap")) else None,    # in units of 100 million: 3306480000000.0005
        "beta_5y_monthly": got.get("beta"),
        "pe_ttm": nq.pe_ttm(price, eps),
        "eps_ttm": eps,
        "earnings": got.get("earn"),
        "dividend_rate": fwd["rate"],
        "dividend_yield": fwd["yield"],
        "ex_dividend_date": fwd["ex_date"],
        "target_1y": None,
        "market_status": q["status"],
        "as_of": _now_iso(),
        "as_of_text": q["as_of_text"],
        "trade_date": day,
        "trade_time": q["tm"],
        "extended": None,
        "session_bar": bar,
        "source": "Tencent",
        "partial": fast,
    }
    if out["pe_ttm"] is not None and out["pe_ttm"] < 1:
        out["eps_ttm"] = out["pe_ttm"] = None
    if out["asset_class"] == "etf":
        out["earnings"] = out["eps_ttm"] = out["pe_ttm"] = None
    return out


def build_live(sym: str, fast: bool = False) -> dict:
    """The live quote. `fast` skips the figures that need ten years of prices or other slow calls (EPS and P/E,
    beta, average volume, dividend, next earnings): the header, price, ranges, market cap and target are back
    in about a second and `partial` is true, so a page can draw at once and fill the rest from the full answer.
    When Nasdaq cannot be reached the answer comes from Tencent alone (_tencent_live)."""
    # Start every call at once: the first answer used to wait for the quote before the others began
    jobs = {
        "summary": _pool.submit(nq.summary, sym),
        "tq": _pool.submit(_tencent_quote, sym),
    }
    if not fast:
        jobs.update(_slow_jobs(sym))
    info = nq.info(sym)
    if not info:              # the symbol is known (_symbol): no quote now means Nasdaq could not be reached
        return _tencent_live(sym, fast, jobs)
    got = _results(sym, jobs)
    summ = got["summary"] or {}
    tq = got["tq"] or {}
    p = info.get("primaryData") or {}             # the latest trade: bid / ask / volume
    q = shown_quote(info, tq)
    price, change, change_pct, status = q["price"], q["change"], q["change_pct"], q["status"]
    day, tm, as_of_text, ext = q["day"], q["tm"], q["as_of_text"], q["ext"]

    bar = session_bar(tq)
    day_high, day_low = _pair(nq.val(summ, "TodayHighLow"))
    wk_high, wk_low = _pair(nq.val(summ, "FiftTwoWeekHighLow"))
    day_low, day_high, vol = day_figures(status, day, ext, bar, day_low, day_high, nq.num(p.get("volume")))
    wk_high, wk_low = week52_range(wk_high, wk_low, bar if bar and bar.get("date") == day else None)
    eps = got.get("eps")
    fwd = ({"rate": None, "yield": None, "ex_date": None} if fast
           else nq.forward_dividend(summ, got.get("divs") or [], price))
    out = {
        "symbol": sym,
        "name": _tidy_name(info.get("companyName")),
        "exchange": info.get("exchange") or nq.val(summ, "Exchange"),
        "asset_class": "etf" if str(info.get("assetClass", "")).lower() == "etf" else "stocks",
        "currency": p.get("currency") or "USD",
        "price": price,
        "change": change,
        "change_pct": change_pct,
        "prev_close": previous_close(price, change, nq.num(nq.val(summ, "PreviousClose"))),
        "open": tq.get("open"),
        "day_low": day_low, "day_high": day_high,
        "week52_low": wk_low, "week52_high": wk_high,
        "volume": round(vol) if vol is not None else None,
        "avg_volume_3m": got.get("avgvol"),
        "bid": nq.num(p.get("bidPrice")), "bid_size": _int(nq.num(p.get("bidSize"))),
        "ask": nq.num(p.get("askPrice")), "ask_size": _int(nq.num(p.get("askSize"))),
        "market_cap": nq.num(nq.val(summ, "MarketCap")),
        "beta_5y_monthly": got.get("beta"),
        "pe_ttm": nq.pe_ttm(price, eps),
        "eps_ttm": eps,
        "earnings": got.get("earn"),
        "dividend_rate": fwd["rate"],
        "dividend_yield": fwd["yield"],
        "ex_dividend_date": fwd["ex_date"],
        "target_1y": nq.num(nq.val(summ, "OneYrTarget")),
        "market_status": status,
        "as_of": _now_iso(),
        "as_of_text": as_of_text,
        "trade_date": day,
        "trade_time": tm,
        "extended": ext,
        "session_bar": bar,
        "source": "Nasdaq, Tencent",
        "partial": fast,
    }
    if out["pe_ttm"] is not None and out["pe_ttm"] < 1:
        # Nasdaq reports EPS per share of the company's first class (BRK.B shows 53,762 = a Class A share's
        # earnings): against another class's price it gives a P/E of 0.01, so neither figure is shown
        out["eps_ttm"] = out["pe_ttm"] = None
    if out["asset_class"] == "etf":      # an ETF has no earnings, EPS or P/E, whatever the helpers say
        out["earnings"] = out["eps_ttm"] = out["pe_ttm"] = None
    return out


@router.get("/{symbol}/live")
def live(symbol: str, fast: bool = Query(False)):
    sym = _symbol(symbol)
    if not fast:
        note_view(sym)                                 # one page opening = one fast + one full request
    if fast:
        # the complete answer when it is already cached, else the quick one (never waits on the slow figures)
        full = nq.peek(f"qs_live_{sym}", nq.live_ttl() + 300)
        if full is not None:
            return full
        return nq.cached(f"qs_live_fast_{sym}", nq.live_ttl(), lambda: build_live(sym, fast=True), stale=300)
    return nq.cached(f"qs_live_{sym}", nq.live_ttl(), lambda: build_live(sym), stale=300)


# ── chart ─────────────────────────────────────────────────────────────────────

_TENCENT_URL = "https://web.ifzq.gtimg.cn/appstock/app/dayus/query"
_FALLBACK_SUFFIX = {}


def _suffix_map() -> dict:
    """The learned ticker -> exchange suffix map shared with routers/us_stocks (so a suffix found by the
    history chart is reused here); a private map when that module cannot be imported."""
    try:
        from routers.us_stocks import _TENCENT_SUFFIX
        return _TENCENT_SUFFIX
    except Exception:
        return _FALLBACK_SUFFIX


def _suffix_order(sym: str, exchange: str) -> list:
    known = _suffix_map().get(sym)
    if known:
        return [known]
    ex = (exchange or "").upper()
    first = ".OQ" if ex.startswith("NASDAQ") else ".N" if ex.startswith("NYSE") and "AMERICAN" not in ex else ".AM"
    return [first] + [s for s in (".OQ", ".N", ".AM") if s != first]


def parse_minute_feed(payload: dict) -> list:
    """Tencent dayus answer -> [{date, prev_close, points: [[ms, price], ...]}] oldest day first."""
    data = (payload or {}).get("data")
    if not isinstance(data, dict) or not data:
        return []
    node = next(iter(data.values()))
    days = []
    for d in (node or {}).get("data") or []:
        try:
            iso = f"{d['date'][:4]}-{d['date'][4:6]}-{d['date'][6:8]}"
            y, mo, dd = int(d["date"][:4]), int(d["date"][4:6]), int(d["date"][6:8])
        except (KeyError, ValueError, TypeError):
            continue
        pts = []
        for row in d.get("data") or []:
            parts = row.split()
            if len(parts) < 2:
                continue
            try:
                hh, mm, price = int(parts[0][:2]), int(parts[0][2:4]), float(parts[1])
            except ValueError:
                continue
            ms = int(datetime(y, mo, dd, hh, mm, tzinfo=nq.ET).timestamp() * 1000)
            pts.append([ms, price])
        if pts:
            days.append({"date": iso, "prev_close": nq.num(d.get("prec")), "points": pts})
    days.sort(key=lambda x: x["date"])
    return days


def _tencent_days(sym: str, exchange: str) -> list:
    def fetch():
        for suf in _suffix_order(sym, exchange):
            try:
                r = requests.get(_TENCENT_URL, params={"code": f"us{sym}{suf}"}, timeout=8)
                days = parse_minute_feed(r.json())
            except Exception as exc:
                log.debug("tencent minute %s%s failed: %s", sym, suf, exc)
                continue
            if days:
                _suffix_map()[sym] = suf
                return days
        return []
    return nq.cached(f"qs_min_{sym}", 60, fetch) or []


def _month_back(iso: str, months: int) -> str:
    d = date.fromisoformat(iso)
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    m += 1
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(d.day, last)).isoformat()


def range_start(rng: str, latest: str) -> str:
    """First calendar day of a daily-based range; its base is the close on or before that day (YTD: the last
    close of the previous year)."""
    if rng == "ytd":
        return f"{int(latest[:4]) - 1}-12-31"
    return _month_back(latest, {"1m": 1, "6m": 6, "1y": 12, "5y": 60, "10y": 120}[rng])


def base_bar(rows: list, start: str, tolerance_days: int = 7):
    """The bar a range is measured from: the last bar on or before `start`. When history begins after `start`
    (a younger stock) the first bar counts only within a week of it; otherwise None, never a guess."""
    if not rows:
        return None
    b = nq.close_on_or_before(rows, start)
    if b:
        return b
    first = rows[0]
    return first if (date.fromisoformat(first["date"]) - date.fromisoformat(start)).days <= tolerance_days else None


def _close_ms(iso: str) -> int:
    y, m, d = map(int, iso.split("-"))
    return int(datetime(y, m, d, 16, 0, tzinfo=nq.ET).timestamp() * 1000)


def _weekly(rows: list) -> list:
    """Last bar of each ISO week (rows oldest first)."""
    out = {}
    for r in rows:
        y, w, _ = date.fromisoformat(r["date"]).isocalendar()
        out[(y, w)] = r
    return [out[k] for k in sorted(out)]


def info_open(info) -> bool:
    return session_status(info) == "open"


def _live_price(sym: str):
    info = nq.info(sym) or {}
    tq = _tencent_quote(sym)
    # ranges measure the close the header shows, not after hours; Tencent's own figures while Nasdaq cannot be
    # reached, as in the header (_tencent_live)
    q = shown_quote(info, tq) if info else (tencent_shown_quote(tq) or shown_quote(info, tq))
    return q["price"], q["change_pct"], q["day"], info


def _five_day_base(prior: list, tdays: list, latest: str):
    """Close before the first of the last five sessions (Tencent's own prior close; daily bars if the feed is down)."""
    last5 = [d for d in tdays if d["date"] <= latest][-5:]
    if len(last5) == 5 and last5[-1]["date"] == latest and last5[0]["prev_close"]:
        return last5[0]["prev_close"]
    # prior = completed sessions before the latest one; the latest is in progress or just closed
    return prior[-5]["close"] if len(prior) >= 5 else None


def build_ranges(sym: str, price, pct_1d, latest, prior, tdays) -> dict:
    out = {"1d": pct_1d}
    out["5d"] = nq.pct_change(price, _five_day_base(prior, tdays, latest))
    for rng in ("1m", "6m", "ytd", "1y", "5y", "10y"):
        b = base_bar(prior, range_start(rng, latest))
        out[rng] = nq.pct_change(price, b["close"]) if b else None
    return out


def _prior_bars(sym: str, latest: str) -> list:
    """Completed sessions before the latest trade date (today's bar, if Nasdaq already has it, is replaced by
    the live price so the line ends exactly on the header price)."""
    return [r for r in nq.page_history(sym) if r["date"] < latest]


def _downsample_5m(days: list) -> list:
    pts = []
    for d in days:
        rows = d["points"]
        keep = [p for p in rows if (p[0] // 60000) % 5 == 0]
        if rows and (not keep or keep[-1][0] != rows[-1][0]):
            keep.append(rows[-1])
        pts.extend(keep)
    return pts


def build_chart(sym: str, rng: str):
    price, pct_1d, last_day, info = _live_price(sym)
    if price is None:
        return None
    exchange = info.get("exchange") or ""
    tdays = _tencent_days(sym, exchange)
    latest = last_day or (tdays[-1]["date"] if tdays else None) or (nq.page_history(sym) or [{}])[-1].get("date")
    if not latest:
        return None
    prior = _prior_bars(sym, latest)
    ranges = build_ranges(sym, price, pct_1d, latest, prior, tdays)
    out = {"symbol": sym, "range": rng, "interval": "1d", "points": [], "prev_close": None, "session": None,
           "change": None, "change_pct": ranges.get(rng), "ranges": ranges, "as_of": _now_iso(),
           "source": "Nasdaq, Tencent"}
    if rng == "1d":
        day = next((d for d in reversed(tdays) if d["date"] == latest), tdays[-1] if tdays else None)
        if not day:
            return out
        pts = [list(p) for p in day["points"]]
        close_ms = _close_ms(day["date"])
        now_ms = int(time.time() * 1000)
        if day["date"] == latest and pts[-1][0] < min(now_ms, close_ms) and info_open(info):
            pts.append([min(now_ms, close_ms), price])      # the feed lags a few minutes: end on the header price
        gap = (pts[1][0] - pts[0][0]) // 60000 if len(pts) > 1 else 5
        out.update(interval="1m" if gap <= 1 else "5m", points=pts, prev_close=day["prev_close"],
                   session={"open_ms": close_ms - 390 * 60000, "close_ms": close_ms})
        base = day["prev_close"]
        out["change_pct"] = pct_1d
        out["change"] = round(price - base, 4) if base else None
    elif rng == "5d":
        days = [d for d in tdays if d["date"] <= latest][-5:]
        out.update(interval="5m", points=_downsample_5m(days))
        base = _five_day_base(prior, tdays, latest)
        out["change"] = round(price - base, 4) if base else None
    else:
        b = base_bar(prior, range_start(rng, latest))
        if b:
            bars = [r for r in prior if r["date"] >= b["date"]]
            out["change"] = round(price - b["close"], 4)
        elif prior:
            # A stock younger than the range (ANT, listed 2026-11-19, has no 6M): the line draws the history it has,
            # from its first session. The range's change stays null, as on the range buttons: there is no price
            # at the start of the period to measure from. `starts` lets the page say where the line begins.
            bars = prior
            out["starts"] = prior[0]["date"]
        else:
            return out
        if rng in ("5y", "10y") and len(bars) > 520:    # a young stock's few months stay day by day
            bars = _weekly(bars)
            out["interval"] = "1wk"
        pts = [[_close_ms(r["date"]), r["close"]] for r in bars]
        pts.append([min(int(time.time() * 1000), _close_ms(latest)), price])
        out["points"] = pts
    return out


@router.get("/{symbol}/chart")
def chart(symbol: str, range: str = Query("1d")):
    sym = _symbol(symbol)
    rng = range.lower()
    if rng not in RANGES:
        raise HTTPException(status_code=400, detail="Unknown range")
    ttl = 60 if rng in ("1d", "5d") else 600
    res = nq.cached(f"qs_chart_{sym}_{rng}", ttl, lambda: _only_if_drawn(build_chart(sym, rng)))
    return res or {"symbol": sym, "range": rng, "interval": None, "points": [], "prev_close": None,
                   "session": None, "change": None, "change_pct": None, "ranges": {}, "as_of": _now_iso(),
                   "source": "Nasdaq, Tencent"}


def _only_if_drawn(payload):
    """An answer without a line is not worth keeping: the next request tries the sources again."""
    return payload if payload and payload["points"] else None


# ── performance vs the S&P 500 ────────────────────────────────────────────────

def performance_rows(stock: list, bench: list) -> tuple:
    """Price change of the stock and of SPY over YTD, 1, 3 and 5 years up to the last session both have.
    Returns (rows, as_of date). A period the stock's history does not cover is null for the stock."""
    if not stock or not bench:
        return [], None
    last = min(stock[-1]["date"], bench[-1]["date"])
    s_end, b_end = nq.close_on_or_before(stock, last), nq.close_on_or_before(bench, last)
    rows = []
    for key, start in (("ytd", f"{int(last[:4]) - 1}-12-31"), ("1y", _month_back(last, 12)),
                       ("3y", _month_back(last, 36)), ("5y", _month_back(last, 60))):
        sb, bb = base_bar(stock, start), base_bar(bench, start)
        rows.append({"key": key,
                     "stock": nq.pct_change(s_end["close"], sb["close"]) if sb and s_end else None,
                     "benchmark": nq.pct_change(b_end["close"], bb["close"]) if bb and b_end else None})
    return rows, last


@router.get("/{symbol}/performance")
def performance(symbol: str):
    sym = _symbol(symbol)

    def build():
        rows, as_of = performance_rows(nq.page_history(sym), nq.page_history(nq.BENCHMARK))
        if not rows:
            return None
        return {"symbol": sym, "benchmark": {"symbol": nq.BENCHMARK, "name": "S&P 500"}, "basis": "price",
                "as_of": as_of, "rows": rows, "source": "Nasdaq"}
    res = nq.cached(f"qs_perf_{sym}", 3600, build)
    return res or {"symbol": sym, "benchmark": {"symbol": nq.BENCHMARK, "name": "S&P 500"}, "basis": "price",
                   "as_of": None, "rows": [], "source": "Nasdaq"}


# ── peers ─────────────────────────────────────────────────────────────────────

def pick_peers(universe: list, sym: str, limit: int = 6) -> tuple:
    """(basis, group, rows): same industry when at least 3 others share it, else the sector; nearest market cap
    first by log distance. ([] when the ticker is not a listed common stock, e.g. an ETF.)"""
    me = next((r for r in universe if r["symbol"] == sym), None)
    if not me or not me.get("market_cap"):
        return None, None, []
    for basis in ("industry", "sector"):
        group = me.get(basis)
        if not group:
            continue
        # the company's other share classes (GOOG beside GOOGL) carry its own market cap: the company, not a peer
        pool = [r for r in universe if r.get(basis) == group and r["symbol"] != sym and r.get("market_cap")
                and not same_company(r, me)]
        if len(pool) >= 3 or basis == "sector":
            pool.sort(key=lambda r: abs(math.log(r["market_cap"] / me["market_cap"])))
            picked = []
            for r in pool:                          # one listing a company: FWONK, not FWONK and FWONA
                if not any(same_company(r, p) for p in picked):
                    picked.append(r)
                    if len(picked) == limit:
                        break
            return basis, group, picked
    return None, None, []


@router.get("/{symbol}/peers")
def peers(symbol: str):
    sym = _symbol(symbol)
    from routers import screener
    basis, group, rows = pick_peers(screener._universe(), sym)
    return {
        "symbol": sym, "basis": basis, "group": group,
        "peers": [{"symbol": r["symbol"], "name": r["name"], "price": r["price"], "change_pct": round(r["change_pct"], 2) if r["change_pct"] is not None else None,
                   "market_cap": r["market_cap"], "pe": r.get("pe")} for r in rows],
        "as_of": _now_iso(), "source": "Nasdaq, Tencent",
    }


# ── text (for the iOS app) ────────────────────────────────────────────────────

_TEXT_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "dist", "quote-text.json")
_text_cache = {"mtime": 0.0, "data": None}


@router.get("/text")
def quote_text(lang: str = Query("en")):
    """Every string of the quote pages and the events calendar in one language, with the glossary: the website's
    own wording, exported by frontend/tools/quote_text.mjs at each build, so the iOS app says the same thing."""
    try:
        mtime = os.path.getmtime(_TEXT_PATH)
        if mtime != _text_cache["mtime"]:
            with open(_TEXT_PATH, encoding="utf-8") as f:
                _text_cache["data"] = json.load(f)
            _text_cache["mtime"] = mtime
    except (OSError, ValueError):
        raise HTTPException(status_code=503, detail="Quote text not built yet")
    langs = (_text_cache["data"] or {}).get("langs") or {}
    body = langs.get(lang) or langs.get("en")
    if not body:
        raise HTTPException(status_code=503, detail="Quote text not built yet")
    return {"lang": lang if lang in langs else "en", "generated": _text_cache["data"].get("generated"), **body}


# ── warm-up ───────────────────────────────────────────────────────────────────

_VIEWS_PATH = os.path.join(nq._CACHE_DIR, "quote_views.json")
_views = {}                                          # ticker -> pages opened (kept on disk, so a restart keeps it)
_views_lock = threading.Lock()
_views_saved = [0.0]


def note_view(sym: str) -> None:
    """Count one page view of `sym`; the warm-up caches the most opened tickers first. Saved at most once a minute."""
    with _views_lock:
        if not _views:
            try:
                with open(_VIEWS_PATH, encoding="utf-8") as f:
                    _views.update(json.load(f))
            except (OSError, ValueError):
                pass
        _views[sym] = _views.get(sym, 0) + 1
        if time.time() - _views_saved[0] < 60:
            return
        _views_saved[0] = time.time()
        snapshot = dict(_views)
    try:
        os.makedirs(os.path.dirname(_VIEWS_PATH), exist_ok=True)
        tmp = _VIEWS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(snapshot, f)
        os.replace(tmp, _VIEWS_PATH)
    except OSError as exc:
        log.debug("could not save quote views: %s", exc)


def _most_viewed(limit: int = 150) -> list:
    with _views_lock:
        if not _views:
            try:
                with open(_VIEWS_PATH, encoding="utf-8") as f:
                    _views.update(json.load(f))
            except (OSError, ValueError):
                pass
        ranked = sorted(_views.items(), key=lambda kv: -kv[1])
    return [k for k, _ in ranked[:limit]]


def _sp500() -> list:
    try:
        with open(os.path.join(os.path.dirname(__file__), "..", "data", "us_gics_sectors.json"), encoding="utf-8") as f:
            return sorted(json.load(f).get("sectors") or {})
    except (OSError, ValueError):
        return []


def _largest(limit: int = 300) -> list:
    """The largest listed companies by market cap (covers the Nasdaq 100 and beyond)."""
    try:
        from routers import screener
        rows = [r for r in screener._universe() if r.get("market_cap")]
        rows.sort(key=lambda r: -r["market_cap"])
        return [r["symbol"] for r in rows[:limit]]
    except Exception as exc:
        log.debug("largest companies unavailable: %s", exc)
        return []


def warm_tickers() -> list:
    """The tickers most pages lead to, most important first: what visitors actually open, the S&P 500 fund and
    the mega caps, the movers universe, then the whole S&P 500 and the 300 largest companies."""
    from routers.us_market import MEGA_CAPS, US_UNIVERSE
    return list(dict.fromkeys([*_most_viewed(), "SPY", *MEGA_CAPS, *US_UNIVERSE, *_sp500(), *_largest()]))


def past_member_tickers(skip=()) -> list:
    """Companies that left the S&P 500 and still trade: the ones whose ten years of prices are on disk
    (tools/build_sp500_history.py --prices put them there) and that `skip` does not already cover.

    Nobody opens their pages, yet the factor lab and the many-stock evidence read their prices from the cache and
    never fetch. Left alone the cached prices stop on the day they were first fetched, the evidence then leaves
    the stock out, and a count without the companies that fell out of the index flatters every result."""
    try:
        from routers.factors import _membership
        seen = set(skip)
        return [t for t in (_membership().get("members") or {}) if t not in seen and nq.cached_history(t)]
    except Exception as exc:
        log.debug("past members unavailable: %s", exc)
        return []


def warmup(pause: float = 2.0, cycle_hours: float = 6.0) -> None:
    """Fill the slow shared caches (ten years of prices, splits and dividends, quarterly results) for the most
    viewed tickers, one at a time in the background, so a first visit to their quote page does not wait ~10 s
    on Nasdaq and Tencent. Then bring the prices and dividends of the past S&P 500 members up to date
    (past_member_tickers). Runs every `cycle_hours`; the disk copies make a restart instant. Blocks: call it from
    a worker thread."""
    time.sleep(30)                                  # let the server finish starting first
    while True:
        started = time.time()
        main = warm_tickers()
        for sym in main:
            try:
                nq.daily_history(sym)
                nq.quarterly_results(sym)
                nq.dividends(sym)                   # also fetches the splits (Tencent notes)
            except Exception as exc:                # one bad ticker must not stop the loop
                log.debug("warm-up %s failed: %s", sym, exc)
            time.sleep(pause)
        past = past_member_tickers(skip=main)
        for sym in past:
            try:
                nq.daily_history(sym)
                nq.dividends(sym)
            except Exception as exc:
                log.debug("warm-up %s failed: %s", sym, exc)
            time.sleep(pause)
        log.info("quote warm-up: %d tickers and %d past index members in %.0fs", len(main), len(past), time.time() - started)
        time.sleep(cycle_hours * 3600)
