"""
Trading rules a reader builds from a fixed list of conditions ("build your own" on the back-test page), and the
engine that runs such a rule on one stock or on hundreds at once.

A rule is data, never code:

    {"v": 1, "buy":  {"all": true,  "when": [condition, ...]},
             "sell": {"all": false, "when": [condition, ...]}}

Every condition is one of KINDS with its numbers inside fixed bounds ({"k": "ma_cross", "fast": 5, "slow": 20,
"dir": "up"}). validate() refuses everything else, so nothing a visitor types, and nothing the AI that turns a
sentence into a rule answers, is ever executed: the server only looks conditions up in this list.

How a rule is read (the same conventions as services/backtest_engine.py, whose simulation it feeds):
  - Conditions are read from each day's close of the quoted price (what a chart shows). Out of the market, the buy
    side is checked; in the market, the sell side. "all": every condition of the side must hold that day; otherwise
    one is enough.
  - A signal read from a close is traded at the NEXT day's close.
  - The indicators are the ones the K-line view draws and the built-in strategies use: simple moving averages (a
    window of 1 is the close itself), RSI with Wilder's smoothing over 14 days, MACD 12/26/9, Bollinger bands of
    20 days and two standard deviations.
  - Four conditions are about the position and exist on the sell side only. "The price paid" is the close of the
    day the buy was made. A stop is checked at the close like everything else and sold at the next close, so the
    loss taken can be larger than the stop says. held_days sells at the close n trading days after the buy (the
    day is known in advance, so nothing is read from a close that had not happened yet).

positions() does this for a whole matrix of stocks at once (days x stocks), fast_many() turns the positions into
each stock's result the way backtest_engine.fast_ma does for the crossover, and signals() gives one stock's signals
for backtest_engine.run. The built-in strategies can all be written as rules (PRESETS); the tests check that a preset
trades exactly like the built-in it copies.
"""
import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from services import backtest_engine as be

V = 1
MAX_CONDS = 4                       # conditions on one side of a rule
RSI_N, BOLL_N, BOLL_K = 14, 20, 2.0
INT, NUM, ONE = "int", "num", "one"

# kind -> its parameters: (INT | NUM, lowest, highest) or (ONE, the choices). The order is the canonical key order.
KINDS = {
    "ma_cross":    {"fast": (INT, 1, 200), "slow": (INT, 2, 250), "dir": (ONE, ("up", "down"))},
    "ma_side":     {"fast": (INT, 1, 200), "slow": (INT, 2, 250), "dir": (ONE, ("above", "below"))},
    "rsi_cross":   {"level": (INT, 1, 99), "dir": (ONE, ("up", "down"))},
    "rsi_side":    {"level": (INT, 1, 99), "dir": (ONE, ("above", "below"))},
    "macd_cross":  {"dir": (ONE, ("up", "down"))},
    "macd_side":   {"dir": (ONE, ("above", "below"))},
    "macd_zero":   {"dir": (ONE, ("above", "below"))},
    "boll":        {"band": (ONE, ("lower", "upper"))},
    "breakout":    {"n": (INT, 2, 260), "dir": (ONE, ("high", "low"))},       # 252 days: a 52-week high
    "change":      {"n": (INT, 1, 260), "pct": (NUM, 0.5, 90), "dir": (ONE, ("up", "down"))},
    "streak":      {"n": (INT, 2, 10), "dir": (ONE, ("up", "down"))},
    "stop_loss":   {"pct": (NUM, 0.5, 90)},
    "take_profit": {"pct": (NUM, 0.5, 500)},
    "trail_stop":  {"pct": (NUM, 0.5, 90)},
    "held_days":   {"n": (INT, 1, 500)},
}
POSITION = ("stop_loss", "take_profit", "trail_stop", "held_days")     # about the position held: sell side only


class BadRule(ValueError):
    """Not a rule this engine knows. `code` names what is wrong (the page has a sentence for each), `where` the
    side and the condition's place ("buy 2"), `detail` the offending part."""

    def __init__(self, code: str, where: str = "", detail: str = ""):
        super().__init__(" ".join(x for x in (code, where, detail) if x))
        self.code, self.where, self.detail = code, where, detail


# ── Checking a rule ───────────────────────────────────────────────────────────

def _number(v, kind: str, lo, hi):
    # the range first: it also turns away NaN, the infinities and integers too long to become a float
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        return None
    if kind == INT:
        if float(v) != int(v):
            return None
        v = int(v)
    else:
        v = round(float(v), 1)
        v = int(v) if v == int(v) else v
    return v if lo <= v <= hi else None


def _condition(c, side: str, place: int) -> dict:
    where = f"{side} {place}"
    if not isinstance(c, dict) or not isinstance(c.get("k"), str) or c["k"] not in KINDS:
        raise BadRule("unknown_condition", where, str(c.get("k"))[:40] if isinstance(c, dict) else "")
    kind = c["k"]
    if kind in POSITION and side == "buy":
        raise BadRule("sell_only", where, kind)
    out = {"k": kind}
    for name, (typ, *rest) in KINDS[kind].items():
        v = c.get(name)
        if typ == ONE:
            if not isinstance(v, str) or v not in rest[0]:
                raise BadRule("bad_choice", where, f"{name}: {' | '.join(rest[0])}")
            out[name] = v
        else:
            n = _number(v, typ, rest[0], rest[1])
            if n is None:
                raise BadRule("out_of_range", where, f"{name}: {rest[0]} to {rest[1]}")
            out[name] = n
    if kind in ("ma_cross", "ma_side") and out["fast"] >= out["slow"]:
        raise BadRule("fast_not_under_slow", where, f"{out['fast']} / {out['slow']}")
    return out


def validate(rule) -> dict:
    """The rule in its canonical form (known keys only, in a fixed order, numbers tidied, repeats dropped), or
    BadRule. Two rules that mean the same thing come out equal, so the canonical form can key a cache."""
    if not isinstance(rule, dict):
        raise BadRule("not_a_rule")
    out = {"v": V}
    for side, default_all in (("buy", True), ("sell", False)):
        part = rule.get(side)
        when = part.get("when") if isinstance(part, dict) else None
        if not isinstance(when, list) or not when:
            raise BadRule("no_conditions", side)
        if len(when) > MAX_CONDS:
            raise BadRule("too_many", side, str(MAX_CONDS))
        conds = []
        for i, c in enumerate(when, 1):
            c = _condition(c, side, i)
            if c not in conds:
                conds.append(c)
        every = part.get("all", default_all)
        if not isinstance(every, bool):
            raise BadRule("bad_choice", side, "all: true | false")
        out[side] = {"all": every if len(conds) > 1 else default_all, "when": conds}
    return out


def clean_side(part, side: str):
    """What can be kept of one side of a rule somebody else wrote (the AI that turns a sentence into conditions):
    ({"all", "when"} with the valid conditions, how many were dropped). A side with nothing valid is None."""
    when = part.get("when") if isinstance(part, dict) else None
    conds, dropped = [], 0
    for c in when if isinstance(when, list) else []:
        try:
            c = _condition(c, side, len(conds) + 1)
        except BadRule:
            dropped += 1
            continue
        if c not in conds:
            conds.append(c)
    dropped += max(0, len(conds) - MAX_CONDS)
    conds = conds[:MAX_CONDS]
    if not conds:
        return None, dropped
    default = side == "buy"
    every = part.get("all", default)
    return {"all": every if isinstance(every, bool) and len(conds) > 1 else default, "when": conds}, dropped


def warm_days(rule: dict) -> int:
    """Days needed before the tested window so that every indicator of the rule is already formed on its first day
    (the same run-in the built-in strategies get: the slow average plus five days, 60 days for RSI, MACD and bands)."""
    need = 0
    for side in ("buy", "sell"):
        for c in rule[side]["when"]:
            k = c["k"]
            if k in ("ma_cross", "ma_side"):
                need = max(need, c["slow"] + 5)
            elif k in ("rsi_cross", "rsi_side", "macd_cross", "macd_side", "macd_zero", "boll"):
                need = max(need, 60)
            elif k in ("breakout", "change", "streak"):
                need = max(need, c["n"] + 5)
    return need


# The built-in strategies of the back-test page, written as rules.
def ma_rule(fast: int, slow: int) -> dict:
    return validate({"buy": {"when": [{"k": "ma_side", "fast": fast, "slow": slow, "dir": "above"}]},
                     "sell": {"when": [{"k": "ma_side", "fast": fast, "slow": slow, "dir": "below"}]}})


PRESETS = {
    "rsi": validate({"buy": {"when": [{"k": "rsi_cross", "level": 30, "dir": "down"}]},
                     "sell": {"when": [{"k": "rsi_cross", "level": 70, "dir": "up"}]}}),
    "macd": validate({"buy": {"when": [{"k": "macd_cross", "dir": "up"}]},
                      "sell": {"when": [{"k": "macd_cross", "dir": "down"}]}}),
    "boll": validate({"buy": {"when": [{"k": "boll", "band": "lower"}]},
                      "sell": {"when": [{"k": "boll", "band": "upper"}]}}),
}


# ── Indicators on a matrix: one row a day, one column a stock ─────────────────

def sma(P: np.ndarray, n: int) -> np.ndarray:
    """The n-day average of each column, NaN until n days exist. n = 1 is the price itself."""
    if n == 1:
        return P.astype(float)
    out = np.full(P.shape, np.nan)
    if len(P) >= n:
        cs = np.concatenate([np.zeros((1, P.shape[1])), np.cumsum(P, axis=0)])
        out[n - 1:] = (cs[n:] - cs[:-n]) / n
    return out


def rsi(P: np.ndarray, period: int = RSI_N) -> np.ndarray:
    """Wilder's RSI of each column (backtest_engine.rsi_series, column by column), NaN until `period` changes exist."""
    out = np.full(P.shape, np.nan)
    if len(P) <= period:
        return out
    d = np.diff(P, axis=0)
    gain, loss = np.where(d > 0, d, 0.0), np.where(d < 0, -d, 0.0)

    def value(g, l):
        with np.errstate(divide="ignore", invalid="ignore"):
            v = 100 - 100 / (1 + g / l)
        return np.where((g == 0) & (l == 0), 50.0, np.where(l == 0, 100.0, v))

    g, l = gain[:period].mean(axis=0), loss[:period].mean(axis=0)
    out[period] = value(g, l)
    for i in range(period + 1, len(P)):
        g = (g * (period - 1) + gain[i - 1]) / period
        l = (l * (period - 1) + loss[i - 1]) / period
        out[i] = value(g, l)
    return out


def _ema(X: np.ndarray, span: int) -> np.ndarray:
    k = 2 / (span + 1)
    out = np.empty(X.shape)
    out[0] = X[0]
    for i in range(1, len(X)):
        out[i] = X[i] * k + out[i - 1] * (1 - k)
    return out


def macd(P: np.ndarray):
    """(MACD line, its signal line) of each column: 12/26/9, exponential averages started on the first close."""
    line = _ema(P, 12) - _ema(P, 26)
    return line, _ema(line, 9)


def bands(P: np.ndarray, period: int = BOLL_N, k: float = BOLL_K):
    """(lower, upper) Bollinger band of each column: the average of the last `period` closes, that day's included,
    minus and plus k of their standard deviations. NaN until `period` days exist."""
    lower, upper = np.full(P.shape, np.nan), np.full(P.shape, np.nan)
    if len(P) >= period:
        for a in range(0, P.shape[1], 64):                            # a block of stocks at a time: std() copies its windows
            win = sliding_window_view(P[:, a:a + 64], period, axis=0)             # (days - period + 1, stocks, period)
            mid, sd = win.mean(axis=-1), win.std(axis=-1)
            lower[period - 1:, a:a + 64], upper[period - 1:, a:a + 64] = mid - k * sd, mid + k * sd
    return lower, upper


def _crossed(above: np.ndarray, known: np.ndarray, up: bool) -> np.ndarray:
    """Days on which `above` turned true (up) or false (down), both that day and the day before being known."""
    out = np.zeros(above.shape, dtype=bool)
    now, before = (above[1:], ~above[:-1]) if up else (~above[1:], above[:-1])
    out[1:] = now & before & known[1:] & known[:-1]
    return out


def _static(P: np.ndarray, c: dict, cache: dict) -> np.ndarray:
    """One condition that depends on prices only: a true/false matrix, false where it cannot be known yet."""
    k = c["k"]

    def once(name, fn):
        if name not in cache:
            cache[name] = fn()
        return cache[name]

    with np.errstate(invalid="ignore", divide="ignore"):
        if k in ("ma_cross", "ma_side"):
            f = once(("sma", c["fast"]), lambda: sma(P, c["fast"]))
            s = once(("sma", c["slow"]), lambda: sma(P, c["slow"]))
            known = np.isfinite(f) & np.isfinite(s)
            above = (f - s > 0) & known                               # a tie counts as below, as in ma_state
            if k == "ma_side":
                return above if c["dir"] == "above" else ~above & known
            return _crossed(above, known, c["dir"] == "up")
        if k in ("rsi_cross", "rsi_side"):
            r = once("rsi", lambda: rsi(P))
            known = np.isfinite(r)
            if k == "rsi_side":
                return (r > c["level"]) & known if c["dir"] == "above" else (r < c["level"]) & known
            out = np.zeros(P.shape, dtype=bool)
            if c["dir"] == "up":                                      # rose over the level: over it today, not yesterday
                out[1:] = (r[1:] > c["level"]) & (r[:-1] <= c["level"])
            else:                                                     # fell under the level
                out[1:] = (r[1:] < c["level"]) & (r[:-1] >= c["level"])
            return out
        if k in ("macd_cross", "macd_side", "macd_zero"):
            line, sig = once("macd", lambda: macd(P))
            if len(P) < 35:                                           # too short for the slow average to mean anything
                return np.zeros(P.shape, dtype=bool)
            if k == "macd_zero":
                return line > 0 if c["dir"] == "above" else line < 0
            if k == "macd_side":
                return line > sig if c["dir"] == "above" else line < sig
            out = np.zeros(P.shape, dtype=bool)
            if c["dir"] == "up":
                out[1:] = (line[1:] > sig[1:]) & (line[:-1] <= sig[:-1])
            else:
                out[1:] = (line[1:] < sig[1:]) & (line[:-1] >= sig[:-1])
            return out
        if k == "boll":
            lower, upper = once("bands", lambda: bands(P))
            return P <= lower if c["band"] == "lower" else P >= upper
        n = c["n"]
        out = np.zeros(P.shape, dtype=bool)
        if k == "breakout":                                           # beyond every close of the n days before
            if len(P) > n:
                win = sliding_window_view(P[:-1], n, axis=0)          # window j covers days j .. j + n - 1
                out[n:] = P[n:] > win.max(axis=-1) if c["dir"] == "high" else P[n:] < win.min(axis=-1)
            return out
        if k == "change":
            if len(P) > n:
                move = P[n:] / P[:-n] - 1
                out[n:] = move >= c["pct"] / 100 if c["dir"] == "up" else move <= -c["pct"] / 100
            return out
        if k == "streak":
            if len(P) > n:
                step = (P[1:] > P[:-1]) if c["dir"] == "up" else (P[1:] < P[:-1])
                run = sliding_window_view(step, n, axis=0).all(axis=-1)       # run j: steps j .. j + n - 1
                out[n:] = run
            return out
    raise BadRule("unknown_condition", "", k)


def _side(P: np.ndarray, part: dict, cache: dict):
    """(what the price-only conditions of a side say together, or None when it has none; its position conditions)."""
    static = [_static(P, c, cache) for c in part["when"] if c["k"] not in POSITION]
    held = [c for c in part["when"] if c["k"] in POSITION]
    if not static:
        return None, held
    return (np.logical_and if part["all"] else np.logical_or).reduce(static), held


def positions(P: np.ndarray, rule: dict, start: int = 0):
    """Run a (validated) rule over the price matrix P (days x stocks, no gaps), out of the market until the window
    that begins on day `start`.

    Returns (signals, held): signals[i] is +1 / -1 / 0, read from day i's close and traded at day i + 1's close;
    held[i] says whether the stock is held after day i's close. The first signal is read on the day before the
    window, so a rule whose buy side already holds there is invested from the window's first day (as the built-in
    crossover is)."""
    P = np.asarray(P, dtype=float)
    if P.ndim == 1:
        P = P[:, None]
    T, N = P.shape
    cache: dict = {}
    buy, _ = _side(P, rule["buy"], cache)
    sell, exits = _side(P, rule["sell"], cache)
    sell_all = rule["sell"]["all"]
    signals = np.zeros((T, N), dtype=np.int8)
    held = np.zeros((T, N), dtype=bool)
    inside = np.zeros(N, dtype=bool)
    order = np.zeros(N, dtype=np.int8)
    paid, peak = np.full(N, np.nan), np.full(N, np.nan)
    days = np.zeros(N, dtype=np.int64)
    for i in range(max(0, start - 1), T):
        price = P[i]
        bought, sold = (order == 1) & ~inside, (order == -1) & inside
        if bought.any():
            inside = inside | bought
            paid = np.where(bought, price, paid)
            peak = np.where(bought, price, peak)
            days = np.where(bought, 0, days)
        if sold.any():
            inside = inside & ~sold
        held[i] = inside
        if exits:
            peak = np.where(inside, np.fmax(peak, price), peak)
        out = sell[i] if sell is not None else None
        for c in exits:
            with np.errstate(invalid="ignore"):
                if c["k"] == "stop_loss":
                    hit = price <= paid * (1 - c["pct"] / 100)
                elif c["k"] == "take_profit":
                    hit = price >= paid * (1 + c["pct"] / 100)
                elif c["k"] == "trail_stop":
                    hit = price <= peak * (1 - c["pct"] / 100)
                else:                                                 # held_days: sold at the close n days after the buy
                    hit = days >= c["n"] - 1
            out = hit if out is None else (out & hit if sell_all else out | hit)
        order = np.where(inside, np.where(out, -1, 0), np.where(buy[i], 1, 0)).astype(np.int8)
        signals[i] = order
        days = days + inside
    return signals, held


def signals(closes, rule: dict, start: int = 0) -> list:
    """One stock's signals for backtest_engine.run(dates, closes, signals, ..., start=start)."""
    return [int(x) for x in positions(np.asarray(closes, dtype=float), rule, start)[0][:, 0]]


def fast_many(closes: np.ndarray, held: np.ndarray, start: int, fee=be.FEES["us"], cash_daily=None, paths: bool = False) -> dict:
    """What holding each stock on the days `held` says would have made over closes[start:], as arrays with one figure
    a stock, in percent. No share rounding, the same money rules as backtest_engine.fast_ma: all the cash in on a
    buy, everything out on a sell, a fee on each, idle cash earning `cash_daily`. `closes` is the series the money
    is counted on (with dividends), which need not be the one the rule was read from.

    `paths` adds the money day by day (one row a day of the window, one column a stock, 1 before the first trade):
    "equity" for the rule and "hold_equity" for buying on the first day and holding."""
    C = np.asarray(closes, dtype=float)
    if C.ndim == 1:
        C, held = C[:, None], np.asarray(held)[:, None] if np.asarray(held).ndim == 1 else held
    w, inp = C[start:], np.asarray(held, dtype=bool)[start:]
    n = len(w)
    r = w[1:] / w[:-1] - 1
    idle = np.asarray(cash_daily[start + 1: start + n], dtype=float) if cash_daily is not None else np.zeros(n - 1)
    growth = np.where(inp[:-1], 1 + r, 1 + idle[:, None])
    was = np.concatenate([np.zeros((1, w.shape[1]), dtype=bool), inp[:-1]])
    cost = np.where(inp & ~was, 1 / (1 + fee[0]), 1.0) * np.where(~inp & was, 1 - fee[1], 1.0)
    eq = np.cumprod(np.concatenate([np.ones((1, w.shape[1])), growth]) * cost, axis=0)
    hold = w / w[0] / (1 + fee[0])

    def worst(v):
        return np.max(1 - v / np.maximum.accumulate(v, axis=0), axis=0) * 100

    out = {"total_return": (eq[-1] - 1) * 100, "max_drawdown": worst(eq),
           "hold_return": (hold[-1] - 1) * 100, "hold_max_drawdown": worst(hold),
           "time_in_market": inp.mean(axis=0) * 100, "buys": (inp & ~was).sum(axis=0)}
    if paths:
        out.update(equity=eq, hold_equity=hold)
    return out
