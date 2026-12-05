"""
Quote pages, the K-line (candlestick) view of the summary chart: /api/us/quote/{symbol}/kline
and where the stock stands against its 50-day and 200-day averages: /api/us/quote/{symbol}/ma

Ten years of daily bars from Nasdaq (split-adjusted, not dividend-adjusted, completed sessions only), as they
are or gathered into weeks and months. The weeks and months are the ones of the Historical data tab
(quote_history.aggregate): a week runs Monday to Friday, a bar is dated with its first session.

Rows are short lists, oldest first, because a daily answer is about 2,500 bars:
    [date, open, high, low, close, volume]                 daily
    [date, open, high, low, close, volume, last session]   weekly and monthly

Today's bar and the moving averages are NOT in the answer. The page already holds the live quote, so it adds
the bar in progress and averages the closes itself (frontend/src/components/quotepage/kline.js): the last
candle, the averages and the price in the page header then always agree, and this answer can be cached.

Pure functions first (tested without network), the route at the bottom.
"""

from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Query

from services import ma_signals, nasdaq

router = APIRouter()

INTERVALS = ("1d", "1wk", "1mo")


def _r(v, n=4):
    return round(v, n)


def clean_bar(r: dict):
    """(date, open, high, low, close, volume) of one daily row, or None when the day cannot be drawn.

    A day needs a positive close. Where Nasdaq left the open, high or low empty, the missing one is taken from
    the close, so the day is drawn as what is known of it (a flat tick at the close when all three are empty)
    rather than invented or dropped. High and low are widened to hold the open and the close: a candle whose
    body pokes out of its own range is a data slip, and the chart library draws it wrongly."""
    close = r.get("close")
    if not r.get("date") or close is None or close <= 0:
        return None
    op = r.get("open")
    if op is None or op <= 0:
        op = close
    hi, lo = r.get("high"), r.get("low")
    high = max(op, close, hi) if hi is not None and hi > 0 else max(op, close)
    low = min(op, close, lo) if lo is not None and lo > 0 else min(op, close)
    vol = r.get("volume")
    return r["date"], op, high, low, close, (None if vol is None or vol < 0 else vol)


def period_key(day: str, interval: str) -> str:
    """The week (its Monday) or the month a session belongs to. Same rule as quote_history.aggregate."""
    d = date.fromisoformat(day)
    if interval == "1wk":
        return (d - timedelta(days=d.weekday())).isoformat()
    return d.replace(day=1).isoformat()


def bars(daily: list, interval: str) -> list:
    """The rows of the answer from daily bars (oldest first). Weekly and monthly: first open, highest high,
    lowest low, last close, summed volume, dated with the first session; the last session is the 7th value."""
    days = [b for b in (clean_bar(r) for r in daily) if b]
    if interval == "1d":
        return [[d, _r(o), _r(h), _r(l), _r(c), None if v is None else int(round(v))] for d, o, h, l, c, v in days]
    out, key = [], None
    for d, o, h, l, c, v in days:
        k = period_key(d, interval)
        if k != key:
            key = k
            out.append([d, o, h, l, c, v, d])
            continue
        b = out[-1]
        b[2], b[3], b[4], b[6] = max(b[2], h), min(b[3], l), c, d
        if v is not None:
            b[5] = v if b[5] is None else b[5] + v
    return [[b[0], _r(b[1]), _r(b[2]), _r(b[3]), _r(b[4]), None if b[5] is None else int(round(b[5])), b[6]]
            for b in out]


# ── Route ─────────────────────────────────────────────────────────────────────

@router.get("/{symbol}/kline")
def kline(symbol: str, interval: str = Query("1d")):
    sym = nasdaq.clean_symbol(symbol)
    if not sym:
        raise HTTPException(400, "Invalid ticker")
    if interval not in INTERVALS:
        raise HTTPException(400, f"interval must be one of {', '.join(INTERVALS)}")
    daily = nasdaq.daily_history(sym)
    rows = bars(daily, interval) if daily else []
    if not rows:
        raise HTTPException(404, "No price history for this ticker")
    return {
        "symbol": sym, "currency": "USD", "interval": interval,
        "columns": ["date", "open", "high", "low", "close", "volume"] + ([] if interval == "1d" else ["end"]),
        "bars": rows,
        "from": rows[0][0], "to": rows[-1][-1] if interval != "1d" else rows[-1][0],
        "adjusted": "splits", "source": "Nasdaq",
        "as_of": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


# Where the stock stands against its averages: worked out once per stock and last session (ten years of closes
# take a few hundredths of a second), kept in memory.
_ma_cache = {}
_MA_CACHE_MAX = 400


def ma_summary(sym: str, daily: list):
    """ma_signals.summary of the days the K-line view draws, rounded for the page; None when there are fewer than
    50 of them."""
    days = [b for b in (clean_bar(r) for r in daily or []) if b]
    if not days:
        return None
    key = (len(days), days[-1][0], days[-1][4])
    hit = _ma_cache.get(sym)
    if hit and hit[0] == key:
        return hit[1]
    out = ma_signals.summary([d[0] for d in days], [d[4] for d in days])
    if out:
        out = {**out, "ma50": _r(out["ma50"]), "ma200": None if out["ma200"] is None else _r(out["ma200"]),
               "sessions": len(days)}
    if len(_ma_cache) >= _MA_CACHE_MAX:
        _ma_cache.clear()
    _ma_cache[sym] = (key, out)
    return out


@router.get("/{symbol}/ma")
def ma(symbol: str):
    """The last completed session's close against the 50-day and 200-day averages, how often the close crossed
    each of them in the last year, and when each kind of cross last happened. Shown under the moving-average
    alert of a stock page, so that a reader knows what the alert watches and how often it is likely to speak."""
    sym = nasdaq.clean_symbol(symbol)
    if not sym:
        raise HTTPException(400, "Invalid ticker")
    out = ma_summary(sym, nasdaq.daily_history(sym))
    if not out:
        raise HTTPException(404, "Not enough price history for this ticker")
    return {"symbol": sym, "currency": "USD", **out, "adjusted": "splits", "source": "Nasdaq"}
