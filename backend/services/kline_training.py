"""
K-line training (/api/kline-training): a stretch of a real stock's history with its name, its dates and its price
level hidden. The reader says whether the close will be higher or lower N sessions later; only then are the
stock, the dates and the candles that followed sent.

A round is not stored anywhere. What it is (ticker, last visible day, sizes) travels with the reader as an
encrypted token, so the answer cannot be read out of the page before it is asked for, and either copy of the
backend can answer a round the other one dealt.

Prices are sent as an index: every price is divided by the last visible close and multiplied by 100. "Now" is
100, what follows reads directly as a percentage, and the price level gives the stock away no more than its name.
Volume is sent relative to the median of the visible candles.

The index is rounded to two decimals, which is what the page shows, and the outcome is worked out from those
rounded numbers: "the close was 122.76" and "22.76% higher" always agree, and a close that shows as 100.00
counts as unchanged.

Stocks are the ones behind the sector heat map (the S&P 500 and large foreign listings, data/us_gics_sectors.json).
Their daily bars are the quote pages' own (services.nasdaq: ten years, split-adjusted, not dividend-adjusted),
taken from the disk cache when it is there: a copy of any age will do, a round only needs days long past.

Pure functions first (tested without network), then the token, then the two entry points.
"""

import json
import logging
import os
import random
import re
import threading

from cryptography.fernet import Fernet, InvalidToken

from routers.quote_kline import clean_bar
from services import nasdaq

log = logging.getLogger(__name__)

HORIZONS = (5, 20, 60)                 # sessions ahead the reader is asked about: a week, a month, a quarter
VISIBLE_MIN, VISIBLE_MAX, VISIBLE_DEFAULT = 60, 160, 120
LEAD = 199                             # closes before the first candle, so the 200-day average exists from the first candle on
MAX_DAY_MOVE = 0.5                     # a close more than 50% from the one before: a data slip or a one-off, not a chart to read
TOKEN_TTL = 2 * 86400                  # a round can be answered for two days
TRIES = 12
PLACES = 2                             # decimals of the index; the outcome is judged on the numbers as shown
MAX_FETCHES = 2                        # histories fetched from Nasdaq for one round, and only when no cached one could be dealt

_DATA = os.path.join(os.path.dirname(__file__), "..", "data")
_KEY_PATH = os.path.join(_DATA, "kline_training", "key")


# ── The window ────────────────────────────────────────────────────────────────

def clean_days(rows) -> list:
    """(date, open, high, low, close, volume) for every day that can be drawn, oldest first."""
    return [b for b in (clean_bar(r) for r in rows or []) if b]


def cut_range(n_days: int, visible: int, horizon: int):
    """(first, last) index the last visible candle may have, or None when the history is too short.
    Before it: `visible` candles and LEAD closes. After it: `horizon` sessions."""
    lo, hi = LEAD + visible - 1, n_days - horizon - 1
    return (lo, hi) if hi >= lo else None


def usable(days: list, cut: int, visible: int, horizon: int) -> bool:
    """True when the window fits and no close in it jumps by more than MAX_DAY_MOVE."""
    first = cut - visible + 1 - LEAD
    if first < 0 or cut + horizon >= len(days):
        return False
    prev = days[first][4]
    for d in days[first + 1: cut + horizon + 1]:
        if abs(d[4] / prev - 1) > MAX_DAY_MOVE:
            return False
        prev = d[4]
    return True


def _median(values: list):
    s = sorted(values)
    if not s:
        return None
    m = len(s) // 2
    return s[m] if len(s) % 2 else (s[m - 1] + s[m]) / 2


def build(days: list, cut: int, visible: int, horizon: int) -> dict:
    """The window as the page draws it. `bars` are the visible candles and `future` the ones after them, each
    [open, high, low, close, volume]; `lead` the closes before the first visible candle; `dates` the days of
    bars + future. The last visible close is exactly 100."""
    base = days[cut][4]
    k = 100 / base
    vis = days[cut - visible + 1: cut + 1]
    fut = days[cut + 1: cut + 1 + horizon]
    vbase = _median([d[5] for d in vis if d[5]])

    def row(d):
        vol = None if not vbase or d[5] is None else round(d[5] / vbase, 3)
        return [round(d[1] * k, PLACES), round(d[2] * k, PLACES), round(d[3] * k, PLACES), round(d[4] * k, PLACES), vol]

    return {
        "bars": [row(d) for d in vis],
        "future": [row(d) for d in fut],
        "lead": [round(d[4] * k, PLACES) for d in days[cut - visible + 1 - LEAD: cut - visible + 1]],
        "dates": [d[0] for d in vis + fut],
        "price": base,
    }


def outcome(days: list, cut: int, horizon: int) -> dict:
    """What the closes did over the next `horizon` sessions, in % of the last visible close, read off the index
    as the page shows it. `up` is a strictly higher close at the end; an unchanged close counts as not higher."""
    k = 100 / days[cut][4]
    closes = [round(d[4] * k, PLACES) for d in days[cut + 1: cut + 1 + horizon]]
    pct = lambda c: round(c - 100, PLACES)   # noqa: E731
    return {"change_pct": pct(closes[-1]), "max_pct": pct(max(closes)), "min_pct": pct(min(closes)),
            "up": closes[-1] > 100}


# ── The token ─────────────────────────────────────────────────────────────────

_fernet = None
_key_lock = threading.Lock()


def _cipher():
    """The key is made once on the machine and kept in data/kline_training/key (never in the repo). Both copies of
    the backend read the same file; whichever needs it first creates it. The key is written to a file of its own
    and then linked into place, which fails rather than overwrites when the other copy got there a moment
    earlier, so the file is never there half-written and the two never end up with different keys."""
    global _fernet
    if _fernet is not None:
        return _fernet
    with _key_lock:
        if _fernet is None:
            if not os.path.exists(_KEY_PATH):
                os.makedirs(os.path.dirname(_KEY_PATH), exist_ok=True)
                mine = f"{_KEY_PATH}.{os.getpid()}.new"
                fd = os.open(mine, os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600)
                try:
                    with os.fdopen(fd, "wb") as f:
                        f.write(Fernet.generate_key())
                    os.link(mine, _KEY_PATH)
                except FileExistsError:
                    pass
                finally:
                    os.unlink(mine)
            with open(_KEY_PATH, "rb") as f:
                _fernet = Fernet(f.read().strip())
    return _fernet


def seal(sym: str, day: str, visible: int, horizon: int) -> str:
    return _cipher().encrypt(json.dumps([sym, day, visible, horizon]).encode()).decode()


def unseal(token: str):
    """(ticker, last visible day, visible candles, horizon) of a round, or None when the token is not ours,
    was changed, or is older than TOKEN_TTL."""
    try:
        sym, day, visible, horizon = json.loads(_cipher().decrypt(str(token).encode(), ttl=TOKEN_TTL))
    except (InvalidToken, ValueError, TypeError):
        return None
    if not (isinstance(sym, str) and isinstance(day, str) and horizon in HORIZONS
            and isinstance(visible, int) and VISIBLE_MIN <= visible <= VISIBLE_MAX):
        return None
    return sym, day, visible, horizon


# ── Stocks and their histories ────────────────────────────────────────────────

_pool = None


def is_stock(sym: str) -> bool:
    """A ticker made of letters, with at most one class letter after a dot (BRK.B). The sector list also holds
    the futures the sector funds own (IXTZ6 and the like): those have a digit and are not charts to read."""
    return isinstance(sym, str) and re.fullmatch(r"[A-Z]{1,5}(\.[A-Z])?", sym) is not None and nasdaq.clean_symbol(sym) == sym


def sectors() -> dict:
    """{ticker: sector} of the stocks rounds are drawn from."""
    global _pool
    if _pool is None:
        try:
            with open(os.path.join(_DATA, "us_gics_sectors.json"), encoding="utf-8") as f:
                _pool = {s: sec for s, sec in (json.load(f).get("sectors") or {}).items() if is_stock(s)}
        except (OSError, ValueError) as exc:
            log.warning("kline training: no stock list (%s)", exc)
            _pool = {}
    return _pool


def history(sym: str, fetch: bool = True) -> list:
    """The stock's cleaned daily bars: the cached copy of any age, else (with `fetch`) a fresh one from Nasdaq."""
    rows = nasdaq.cached_history(sym)
    if not rows and fetch:
        rows = nasdaq.daily_history(sym)
    return clean_days(rows)


# ── Entry points ──────────────────────────────────────────────────────────────

def _pick(days: list, visible: int, horizon: int, rng):
    """A usable last-visible day in this history, or None (too short, or every window tried has a jump in it)."""
    span = cut_range(len(days), visible, horizon)
    if not span:
        return None
    for _ in range(4):
        cut = rng.randint(*span)
        if usable(days, cut, visible, horizon):
            return cut
    return None


def _dealt(sym: str, days: list, cut: int, visible: int, horizon: int) -> dict:
    b = build(days, cut, visible, horizon)
    return {"id": seal(sym, days[cut][0], visible, horizon), "horizon": horizon, "visible": visible,
            "bars": b["bars"], "lead": b["lead"]}


def new_round(horizon: int = 20, visible: int = VISIBLE_DEFAULT, avoid=(), rng=None):
    """A random stock and a random day in its history, or None when none could be prepared.
    `avoid` are tickers the reader has just seen.

    Rounds are dealt from the histories already on this machine, so the reader never waits for Nasdaq: a stock
    without one is passed over (a few in the list have no data at all). Only when not one cached history could
    be dealt, as on a machine whose cache is still empty, are a few fetched."""
    rng = rng or random.Random()
    avoid = set(avoid)
    everything = list(sectors())
    # First among the stocks not just seen; if none of those can be dealt, among all of them
    groups = [[s for s in everything if s not in avoid], everything] if avoid else [everything]
    unfit, uncached = set(), []                    # tickers that cannot be dealt; of those, the ones with no history here
    for group in groups:
        syms = [s for s in group if s not in unfit]
        for _ in range(TRIES):
            if not syms:
                break
            sym = rng.choice(syms)
            days = history(sym, fetch=False)
            cut = _pick(days, visible, horizon, rng)
            if cut is not None:
                return _dealt(sym, days, cut, visible, horizon)
            syms.remove(sym)
            unfit.add(sym)
            if not days:
                uncached.append(sym)
    for sym in uncached[:MAX_FETCHES]:
        days = history(sym)
        cut = _pick(days, visible, horizon, rng)
        if cut is not None:
            return _dealt(sym, days, cut, visible, horizon)
    return None


def reveal(token: str, guess: str = None):
    """What a round was and what happened next, or None when the token cannot be read or its days are gone.
    `guess` is 'up', 'down' or None (the reader only wants to see)."""
    ident = unseal(token)
    if not ident:
        return None
    sym, day, visible, horizon = ident
    days = history(sym)
    cut = next((i for i, d in enumerate(days) if d[0] == day), None)
    if cut is None or not usable(days, cut, visible, horizon):
        return None
    b, o = build(days, cut, visible, horizon), outcome(days, cut, horizon)
    return {
        "symbol": sym, "sector": sectors().get(sym), "horizon": horizon, "visible": visible,
        "dates": b["dates"], "future": b["future"], "price": b["price"],
        **o,
        "guess": guess, "correct": None if guess is None else (guess == "up") == o["up"],
    }
