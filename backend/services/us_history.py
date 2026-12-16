"""
Daily US price history behind /api/us/stock/{symbol} and /api/us/stock/{symbol}/history (the older Chart tab,
the phone K-line, the iOS app): when a cached copy is out of date, weekly and monthly candles, and what Tencent's
quote feed says about a ticker it does not know. Pure functions (tested without network); routers/us_stocks.py
does the fetching.
"""
from datetime import date, datetime
from zoneinfo import ZoneInfo

from services import us_calendar

ET = ZoneInfo("America/New_York")

LIVE_TTL = 60            # seconds a copy is used while the day's bar is still forming
RETRY = LIVE_TTL         # seconds an out-of-date copy keeps answering after a refresh that failed or was refused
OPEN = (9, 30)           # New York time
SETTLED = (16, 15)       # the closing prints are in by then (Tencent's last quote of a session is stamped about 16:09)


def _at(day: date, hm: tuple) -> datetime:
    return datetime(day.year, day.month, day.day, hm[0], hm[1], tzinfo=ET)


def history_fresh(fetched_at: float, now: float) -> bool:
    """Whether daily bars fetched at `fetched_at` (epoch seconds) still hold what the feed has at `now`.

    From the open until the close has settled the day's bar is still forming: a copy is good for LIVE_TTL seconds.
    At other times nothing changes until the next open, so a copy is good if it was fetched after the last session
    had settled. (The copy used to be kept until the next calendar day of the server, which is in Hong Kong: the
    first fetch after midnight there, 11:00 New York time, froze a half-made bar for the rest of the session and
    the evening, e.g. SPY closing at 693.97 on 20 M shares on a day that closed at 688.57 on 75.8 M.)
    Early closes (13:00) are treated as full days: the copy is then fetched again for a few more hours, no harm."""
    t = datetime.fromtimestamp(now, ET)
    day = t.date()
    trading = us_calendar.is_trading_day(day)
    if trading and _at(day, OPEN) <= t < _at(day, SETTLED):
        return now - fetched_at < LIVE_TTL
    last = day if trading and t >= _at(day, SETTLED) else us_calendar.prev_trading_day(day)
    return fetched_at >= _at(last, SETTLED).timestamp()


def refreshed(cached: list, fresh: list):
    """The copy that replaces `cached` (daily bars, oldest first) once a refresh has brought `fresh`, or None to keep
    `cached`.

    A refresh asks for as many bars as the copy has plus one, room for a session that started since, and keeps them
    from the copy's first day on: the copy's own span, never a longer one. (The first in-session refreshes asked for
    the age of the first bar plus a week. Tencent turns days into bars with a margin, so each refresh reached about
    10% further back: NVDA's copy grew from 282 bars to 629 in one morning, AAPL's to Tencent's 1,340-bar limit,
    five years downloaded and rewritten every minute.) `fresh` is refused when it is empty, ends on an earlier day
    than the copy, or, cut at the copy's first day, is more than one bar short of it (a cut-off answer; one bar may
    go when the feed drops a bad one)."""
    if not fresh or not cached:
        return None
    out = [c for c in fresh if c.get("date") and c["date"] >= cached[0]["date"]]
    if not out or out[-1]["date"] < cached[-1]["date"] or len(out) < len(cached) - 1:
        return None
    return out


def resample(daily: list, period: str) -> list:
    """Weekly or monthly candles from daily ones (oldest first): first open, highest high, lowest low, last close,
    summed volume (and summed amount when the days carry one). A candle is dated with its last trading day, so a
    week or month still in progress ends on its latest session and never on a date still to come. Any other
    period returns the daily candles as they are."""
    if period not in ("weekly", "monthly"):
        return list(daily)
    out, key = [], None
    for c in daily:
        d = date.fromisoformat(c["date"])
        k = d.isocalendar()[:2] if period == "weekly" else (d.year, d.month)
        if k != key:
            key = k
            out.append(dict(c))
            continue
        b = out[-1]
        b["high"], b["low"] = max(b["high"], c["high"]), min(b["low"], c["low"])
        b["close"], b["date"] = c["close"], c["date"]
        b["volume"] = (b.get("volume") or 0) + (c.get("volume") or 0)
        if "amount" in b:
            b["amount"] = (b["amount"] or 0) + (c.get("amount") or 0)
    return out


def quote_feed_knows(text: str):
    """What an answer of Tencent's quote feed (qt.gtimg.cn/q=us<TICKER>, or several codes at once such as
    q=sh920799,sz920799,bj920799) says: True when it carries a quote for any of them, False when it has none of
    them (v_pv_none_match="1"; codes it does not know are left out of an answer that has others), None when it is
    neither (garbage, empty)."""
    text = text or ""
    for line in text.split(";"):
        parts = line.split('"')
        if len(parts) > 1 and "pv_none_match" not in parts[0] and len(parts[1].split("~")) > 3:
            return True
    return False if "pv_none_match" in text else None
