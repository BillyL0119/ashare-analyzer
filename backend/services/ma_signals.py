"""
Moving-average signals on daily closes: the close crossing its 50-day or 200-day average, and the 50-day average
crossing the 200-day one (golden cross, death cross).

Used by the alerts (services/alerts.py: what happened at the close just made) and by the line under the alert
form that says where a stock stands today (routers/quote_kline.py: /api/us/quote/{symbol}/ma).

Rules, the same everywhere:
  - closes of completed sessions only, simple averages: the lines the K-line view of a stock page draws;
  - a cross is a change of side between two sessions. A day on which the two values are equal has no side and
    is skipped, so touching a line and leaving on the side it came from is not a cross.

Pure functions, no network.
"""

from math import fsum

WINDOWS = (50, 200)
YEAR = 252                     # sessions
_EPS = 1e-9                    # relative: values this close count as equal


def average(closes: list, n: int, i: int):
    """The mean of the n closes ending at index i, or None when there are fewer than n."""
    if i < n - 1 or i >= len(closes):
        return None
    return fsum(closes[i - n + 1: i + 1]) / n


def side(a, b) -> int:
    """+1 when a is above b, -1 below, 0 when equal (or when either is missing)."""
    if a is None or b is None:
        return 0
    if abs(a - b) <= _EPS * max(abs(a), abs(b)):
        return 0
    return 1 if a > b else -1


def _price_side(closes: list, n: int, i: int) -> int:
    return side(closes[i], average(closes, n, i))


def _trend_side(closes: list, i: int) -> int:
    return side(average(closes, WINDOWS[0], i), average(closes, WINDOWS[1], i))


def _crossed(side_at, i: int, first: int, back: int = 1) -> int:
    """+1 / -1 when the side at i differs from the last side at or before i - back (down to index `first`), else 0.
    back = 1 is "against the session before"."""
    now = side_at(i)
    if not now:
        return 0
    for j in range(i - back, first - 1, -1):
        before = side_at(j)
        if before:
            return now if before != now else 0
    return 0


def at_close(closes: list, back: int = 1) -> dict:
    """What the last close did, and where things stand after it.

    {"close", "ma": {50, 200}, "side": {50, 200}, "trend", "price": {50, 200}, "cross"}
      ma      the averages at the last close (None when the history is too short)
      side    +1 the close is above that average, -1 below, 0 on it or unknown
      trend   +1 the 50-day average is above the 200-day one, -1 below, 0 equal or unknown
      price   "up" / "down" when the close crossed that average at this session, else None
      cross   "golden" / "death" when the 50-day average crossed the 200-day one at this session, else None

    `back` widens "at this session" to the last `back` sessions taken together: the side now against the side
    `back` sessions ago. It is how a watcher that missed a session catches up: a line crossed while it was away
    and still crossed is reported, one crossed and crossed back is not.
    """
    i = len(closes) - 1
    back = max(1, int(back))
    out = {"close": closes[i] if i >= 0 else None, "ma": {}, "side": {}, "trend": 0, "price": {}, "cross": None}
    for n in WINDOWS:
        out["ma"][n] = average(closes, n, i) if i >= 0 else None
        out["side"][n] = _price_side(closes, n, i) if i >= n - 1 else 0
        c = _crossed(lambda j, n=n: _price_side(closes, n, j), i, n - 1, back) if i >= n else 0
        out["price"][n] = "up" if c > 0 else "down" if c < 0 else None
    long = WINDOWS[1]
    if i >= long - 1:
        out["trend"] = _trend_side(closes, i)
        c = _crossed(lambda j: _trend_side(closes, j), i, long - 1, back) if i >= long else 0
        out["cross"] = "golden" if c > 0 else "death" if c < 0 else None
    return out


def summary(dates: list, closes: list) -> dict | None:
    """Where a stock stands at its last close, and how often these signals came: for the alert form.

    {"day", "close", "ma50", "ma200", "side50", "side200", "trend",
     "crossed_1y": {"50": n, "200": n},           crosses of the close in the last 252 sessions
     "last": {"50": {"dir", "day"}, "200": {...}, "cross": {"dir", "day"}}}   the latest of each, or None
    None when there are fewer than 50 closes."""
    if len(closes) != len(dates) or len(closes) < WINDOWS[0]:
        return None
    last = len(closes) - 1
    now = at_close(closes)
    out = {
        "day": dates[last], "close": closes[last], "ma50": now["ma"][50], "ma200": now["ma"][200],
        "side50": now["side"][50], "side200": now["side"][200], "trend": now["trend"],
        "crossed_1y": {}, "last": {"cross": None},
    }
    year_from = max(0, last - YEAR + 1)
    for n in WINDOWS:
        count, latest, before = 0, None, 0
        for i in range(n - 1, last + 1):
            s = _price_side(closes, n, i)
            if not s:
                continue
            if before and s != before:
                latest = {"dir": "up" if s > 0 else "down", "day": dates[i]}
                if i >= year_from:
                    count += 1
            before = s
        out["crossed_1y"][str(n)] = count if last >= n else None
        out["last"][str(n)] = latest
    before = 0
    for i in range(WINDOWS[1] - 1, last + 1):
        s = _trend_side(closes, i)
        if not s:
            continue
        if before and s != before:
            out["last"]["cross"] = {"dir": "golden" if s > 0 else "death", "day": dates[i]}
        before = s
    return out
