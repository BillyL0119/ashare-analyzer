"""
The desk's strategy board (admin only): the nine textbook rules of the report card run on every large US stock and
every coin the desk charts, ranked by what they made, and each figure set against luck.

A ranking of back-tests is the easiest thing in finance to misread. With thousands of entries the top of the list
looks brilliant whatever the rules are worth, because it is mostly a list of which instrument went up. So the
program answers, next to every figure of the board, the question a reader should ask: what would luck have made?

  An entry       one rule of strategy_evidence.CLASSIC (fixed on 2026-12-07 for the report card, nothing tuned) on
                 one instrument, over one window a market: US stocks the whole price history after the run-in
                 (about nine years), coins the last CRYPTO_DAYS days. The money rules are the back-test page's: a
                 signal read from a close is traded at the next close, a fee each way, dividends reinvested, idle
                 cash earns the T-bill rate on the US board and nothing on the coin board.
  A luck board   the same market with its days in another order. Every instrument keeps each day's move and all of
                 them still move together on a day (a day changes place as a whole, with its interest on cash);
                 only where a day sits in time is drawn again: the days of the window's first half among
                 themselves and those of the second half among themselves, so each half keeps what every
                 instrument made in it, and the run-in before the window keeps its order. The same rules are then
                 run again on that market. Buying and holding makes exactly what it really made; what is gone is
                 whatever the order of the days held that a rule could use: a trend, a rebound. BOARDS of them,
                 drawn from SEED, so the same prices always give the same file.
  Timing         of an entry: the share of the luck boards on which the same rule on the same instrument made less
                 than it really did. About 50 when the order of the days gave the rule nothing.
  Set against    what the real board shows beside what the luck boards show: the top of the list, how many entries
                 beat LEVEL% of their luck boards, each rule's middle timing, and whether the first half of the
                 window says anything about the second. A luck board's own entries are measured the same way (each
                 against the real board and the other luck boards), so that when the order of the days holds
                 nothing the real board is one more draw from the same hat: each comparison is then outside the
                 luck boards' 5%-95% range one time in ten, whatever the figure compared.

Futures are left out on purpose: the continuous contracts are not adjusted where one contract hands over to the
next, so a back-test would book every such step as a profit or a loss (services/desk_markets.py).

Nothing on the board is a candidate trading rule and nothing is chosen from it: the research record lists it
outside the count of trials. The rules and every number below were fixed on 2026-12-07; a change is a new VERSION.
Built by tools/strategy_board_build.py into data/strategy_board.json (it can be built again when the prices are
newer: the method stays what it is).

How the yardstick came to be this one, all of it on 2026-12-07 and before the board of the real US market was ever
built (trial boards of 47 stocks with stale local prices, and of the coins, were built while the page was being
made). It was first written as the entry's own pattern of days in and out of the market, moved as a whole to
other dates of the same instrument. That keeps the pattern but cuts it loose from the prices that made it, which
a rule's pattern never is. On made-up markets with nothing to find, a pattern moved by fewer days than its rule
looks back was holding on the very days whose prices had made its signals (the 50/200 pattern moved 20 to 120
days made about five times the money of the same pattern anywhere else). And with every move longer than any
look-back, on 400 markets of 150 instruments with clustered volatility, the 200-day rule's middle timing still fell
below the luck boards' range in 18% of the markets and RSI's above it in 16% (5% by design), and the lowest of
the nine rules was below the range in 19% (14% with 40 instruments: the lean grew with their number). Running
the rules again on shuffled days has neither fault. tools/strategy_board_size.py builds the board of made-up
markets with this module's own run() and counts how often each of the seven comparisons is outside the range: on
160 plain markets and 160 with clustered volatility it printed 10.1% and 10.0% for the seven together, and 11.3%
on 120 clustered markets of 150 instruments (10% by design; no lean in the nine rules' comparisons). The reason
for the change is the method, not a result.
"""
import json
import os
import threading
from datetime import date, datetime, timezone

import numpy as np

from services import backtest_engine as be
from services import rates, rules
from services import strategy_evidence as ev

PATH = os.path.join(os.path.dirname(__file__), "..", "data", "strategy_board.json")
VERSION = 1
FIXED = "2026-12-07"
BOARDS = 400                       # luck boards: the market with its days in another order, the rules run again on it
SEED = 20261207                    # the orders are drawn from it, so the same prices always give the same file
MIN_DAYS = 500                     # a window shorter than this has no two halves worth comparing
TOP = 10                           # "the top of the board": its first entries
LEVEL = 95.0                       # an entry beat its luck when it did better than this share of its luck boards
CRYPTO_DAYS = 1826                 # the coin board's window: five years of days
MIN_COINS = 5
FEES = {"us": be.FEES["us"], "crypto": (0.001, 0.001)}     # each way; Binance's standard spot fee is the same 0.1%
MAX_DROP = 0.03                    # as in strategy_evidence: a build counting clearly fewer stocks waits for the prices
SORTS = ("cagr", "lead", "timing")
TOL = 1e-9
_mem = {"mtime": 0.0, "data": None}
_lock = threading.Lock()


# ── Small tools ───────────────────────────────────────────────────────────────

def _years(a: str, b: str) -> float:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days / 365.25


def _annual(log_growth, years: float):
    """Percent a year from the logarithm of what one unit of money became."""
    return np.expm1(np.asarray(log_growth, dtype=float) / years) * 100


def _r(x, d=1):
    return None if x is None or not np.isfinite(x) else round(float(x), d)


def _ranks(a: np.ndarray) -> np.ndarray:
    """Ranks from 0, ties sharing their average."""
    a = np.asarray(a, dtype=float)
    _, inverse, counts = np.unique(a, return_inverse=True, return_counts=True)
    first = np.concatenate([[0], np.cumsum(counts)[:-1]])
    return (first + (counts - 1) / 2)[inverse]


def spearman(a, b):
    """Rank correlation of two lists, None when one of them does not vary."""
    a, b = _ranks(a), _ranks(b)
    if len(a) < 3 or a.std() == 0 or b.std() == 0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def _spread(values) -> dict:
    """The middle and the range nine in ten luck boards fall in (5th to 95th percentile)."""
    v = np.asarray([x for x in values if x is not None and np.isfinite(x)], dtype=float)
    if not len(v):
        return {"median": None, "lo": None, "hi": None}
    lo, mid, hi = np.percentile(v, [5, 50, 95])
    return {"median": float(mid), "lo": float(lo), "hi": float(hi)}


def _where(real, luck: dict) -> str:
    """Where the real board's figure sits among the luck boards': 'within' their 5%-95% range, 'above' or 'below'."""
    if real is None or luck["lo"] is None:
        return "unknown"
    return "above" if real > luck["hi"] + TOL else "below" if real < luck["lo"] - TOL else "within"


def _rounded(luck: dict, d: int = 1) -> dict:
    return {k: _r(v, d) for k, v in luck.items()}


# ── Luck: the same days in another order ──────────────────────────────────────

def growth(inp: np.ndarray, x: np.ndarray, lc: np.ndarray, fee, mid: int):
    """What holding on the days `inp` (days x instruments, True = held after that day's close) made, as the
    logarithm of what one unit of money became in each half of the window: (L1, L2), one figure an instrument.
    It is rules.fast_many's money (the tests check it): a buy costs fee[0] and a sell fee[1] on the day the
    position changes, a position on the first day is bought that day, one still open at the end is not sold.

    x: the day-to-day log return of each instrument less the day's log interest on cash (one row fewer than `inp`);
    lc: that log interest; `mid`: the first row of the second half (the money at row `mid` ends the first half)."""
    was = np.concatenate([np.zeros((1, inp.shape[1]), dtype=bool), inp[:-1]])
    cost = (inp & ~was) * -np.log1p(fee[0]) + (~inp & was) * np.log1p(-fee[1])
    made = inp[:-1] * x
    return (made[:mid].sum(axis=0) + lc[:mid].sum() + cost[:mid + 1].sum(axis=0),
            made[mid:].sum(axis=0) + lc[mid:].sum() + cost[mid + 1:].sum(axis=0))


def orders(moves: int, mid: int, count: int, seed: int = SEED):
    """`count` other orders of a window's day-to-day moves (move t leads from day t of the window to day t + 1):
    the moves of the first half among themselves, then those of the second half among themselves."""
    rng = np.random.default_rng(seed)
    for _ in range(count):
        yield np.concatenate([rng.permutation(mid), mid + rng.permutation(moves - mid)])


def _standing(table: np.ndarray) -> np.ndarray:
    """For every row of `table` (rows x columns) the share (0-100) of the other rows it did better than, column by
    column; a tie counts for half. Row 0 is the real board and the rest are the luck boards: each is measured
    against all the others, the real one included, so that when the order of the days held nothing every row has
    the same chance of any standing."""
    srt = np.sort(table, axis=0)
    out = np.empty(table.shape)
    others = max(1, len(table) - 1)
    for j in range(table.shape[1]):
        lo = np.searchsorted(srt[:, j], table[:, j] - TOL, side="left")
        hi = np.searchsorted(srt[:, j], table[:, j] + TOL, side="right")
        out[:, j] = 100.0 * (lo + 0.5 * (hi - lo - 1)) / others
    return out


def trades_of(eq: np.ndarray, inp: np.ndarray, fee) -> tuple:
    """(trades bought and sold again, of them sold for more than was paid, fees included) of each column."""
    n, S = inp.shape
    was = np.concatenate([np.zeros((1, S), dtype=bool), inp[:-1]])
    closed, won = np.zeros(S, dtype=int), np.zeros(S, dtype=int)
    for j in range(S):
        sells = np.flatnonzero(~inp[:, j] & was[:, j])
        if not len(sells):
            continue
        buys = np.flatnonzero(inp[:, j] & ~was[:, j])[:len(sells)]
        paid = eq[buys, j] * (1 + fee[0])                  # the money just before the buy's fee was taken
        closed[j] = len(sells)
        won[j] = int((eq[sells, j] > paid * (1 + 1e-12)).sum())
    return closed, won


# ── One market's board ────────────────────────────────────────────────────────

def run(days: list, C: np.ndarray, P: np.ndarray, codes: list, cash_daily, fee, start: int, rule_list=None,
        boards: int = None, progress=None) -> dict:
    """The board of one market. days, C (the prices the money is counted on) and P (the prices the rules read) cover
    the run-in and the window: the window is days[start:]. cash_daily: what cash earns each day (None: nothing).
    boards: how many luck boards (BOARDS); progress(done, of): called now and then while they are made.

    Returns the market's block of the file (see build), without what only build knows (names, the sample)."""
    rule_list = rule_list or ev.CLASSIC
    boards = BOARDS if boards is None else boards
    C, P = np.asarray(C, dtype=float), np.asarray(P, dtype=float)
    w, win = C[start:], days[start:]
    n, S = w.shape
    if n < MIN_DAYS or S < 1:
        raise ValueError("the window is too short for a board")
    mid = (n - 1) // 2                                     # the money at row `mid` ends the first half
    idle = np.asarray(cash_daily[start + 1: start + n], dtype=float) if cash_daily is not None else np.zeros(n - 1)
    lc = np.log1p(idle)
    x = np.log(w[1:] / w[:-1]) - lc[:, None]
    seen = np.log(P[start + 1:] / P[start:-1])             # the same days' moves of the prices the rules read
    years, y1, y2 = _years(win[0], win[-1]), _years(win[0], win[mid]), _years(win[mid], win[-1])

    cols = {k: [] for k in ("rule", "code", "L", "L1", "L2", "dd", "time", "buys", "closed", "won")}
    hold = None
    for k, (_, _, rule) in enumerate(rule_list):
        _, held = rules.positions(P, rule, start)
        m = rules.fast_many(C, held, start, fee, cash_daily, paths=True)
        inp = held[start:]
        L1, L2 = growth(inp, x, lc, fee, mid)
        closed, won = trades_of(m["equity"], inp, fee)
        if hold is None:                                   # the same under every rule
            hold = {"L": np.log(m["hold_equity"][-1]), "dd": m["hold_max_drawdown"]}
        cols["rule"].append(np.full(S, k))
        cols["code"].append(np.arange(S))
        cols["L"].append(L1 + L2)
        cols["L1"].append(L1)
        cols["L2"].append(L2)
        cols["dd"].append(m["max_drawdown"])
        cols["time"].append(m["time_in_market"])
        cols["buys"].append(m["buys"])
        cols["closed"].append(closed)
        cols["won"].append(won)
    e = {k: np.concatenate(v) for k, v in cols.items()}
    N = len(e["L"])

    # the luck boards: the same days in another order, and the same rules run on them
    B = {"L1": np.empty((boards, N)), "L2": np.empty((boards, N))}
    for i, shuffled in enumerate(orders(n - 1, mid, boards)):
        Pi = np.concatenate([P[:start + 1], P[start] * np.exp(np.cumsum(seen[shuffled], axis=0))])
        xi, lci = x[shuffled], lc[shuffled]
        for k, (_, _, rule) in enumerate(rule_list):
            _, held = rules.positions(Pi, rule, start)
            B["L1"][i, k * S:(k + 1) * S], B["L2"][i, k * S:(k + 1) * S] = growth(held[start:], xi, lci, fee, mid)
        if progress and (i + 1) % 20 == 0:
            progress(i + 1, boards)
    B["L"] = B["L1"] + B["L2"]
    for name in ("", "1", "2"):                            # everyone's standing among the real board and the luck boards
        both = _standing(np.vstack([e["L" + name][None], B["L" + name]]))
        e["pct" + name], B["pct" + name] = both[0], both[1:]
    e["luck"] = np.median(B["L"], axis=0) if boards else e["L"]
    e["ok"] = np.ptp(np.vstack([e["L"][None], B["L"]]), axis=0) > TOL      # the same on every board: nothing to time
    ok = e["ok"]
    cagr = _annual(e["L"], years)
    order = np.argsort(-cagr, kind="stable")

    # the top of the board, real and by luck
    top_n = min(TOP, N)
    B_cagr = _annual(B["L"], years)
    luck_top = np.sort(B_cagr, axis=1)[:, -top_n:]
    top = {"n": top_n, "real": _r(cagr[order[:top_n]].mean()), "luck": _rounded(_spread(luck_top.mean(axis=1))),
           "best": {"real": _r(cagr[order[0]]), "luck": _rounded(_spread(luck_top[:, -1]))}}
    top["where"] = _where(top["real"], top["luck"])

    # how many entries beat LEVEL% of their luck boards
    n_ok = int(ok.sum())
    real_beat = int((e["pct"][ok] >= LEVEL).sum())
    luck_beat = _spread((B["pct"][:, ok] >= LEVEL).sum(axis=1))
    beat = {"defined": n_ok, "real": real_beat, "expected": _r(n_ok * (100 - LEVEL) / 100, 0),
            "luck": _rounded(luck_beat, 0), "where": _where(real_beat, luck_beat)}

    # each rule's timing over its instruments. Nine rules are nine chances to stand out, so the verdict is not
    # given rule by rule: the best (and the worst) of the nine is set against the best (and the worst) of the nine
    # on each luck board.
    by_rule, real_mid, luck_mid = [], [], []
    in_top = e["rule"][order[:100]]
    for k, (rid, family, _) in enumerate(rule_list):
        mine = (e["rule"] == k) & ok
        row = {"id": rid, "family": family, "n": int(mine.sum()), "top100": int((in_top == k).sum()),
               "median_cagr": _r(np.median(cagr[e["rule"] == k])), "median_time": _r(np.median(e["time"][e["rule"] == k]), 0)}
        if mine.any():
            real = float(np.median(e["pct"][mine]))
            null = np.median(B["pct"][:, mine], axis=1)
            real_mid.append((real, rid))
            luck_mid.append(null)
            row.update({"median_pct": _r(real), "share_beat": _r(100 * (e["pct"][mine] >= LEVEL).mean()), "luck": _rounded(_spread(null))})
        else:
            row.update({"median_pct": None, "share_beat": None, "luck": _rounded(_spread([]))})
        by_rule.append(row)
    of_nine = None
    if real_mid:
        table = np.column_stack(luck_mid)                  # (luck boards, rules)
        hi, lo = max(real_mid), min(real_mid)
        luck_hi, luck_lo = _spread(table.max(axis=1)), _spread(table.min(axis=1))
        of_nine = {"best": {"id": hi[1], "real": _r(hi[0]), "luck": _rounded(luck_hi), "where": _where(hi[0], luck_hi)},
                   "worst": {"id": lo[1], "real": _r(lo[0]), "luck": _rounded(luck_lo), "where": _where(lo[0], luck_lo)}}

    # does the first half say anything about the second?
    tenth = max(1, int(np.ceil(N / 10)))

    def stay(a, b):                                        # of the best tenth by a, the share also in the best tenth by b
        return 100.0 * len(np.intersect1d(np.argsort(-a, kind="stable")[:tenth], np.argsort(-b, kind="stable")[:tenth])) / tenth
    rho_ret = spearman(e["L1"], e["L2"])
    rho_tim = spearman(e["pct1"][ok], e["pct2"][ok]) if n_ok >= 3 else None
    luck_ret = _spread([spearman(B["L1"][i], B["L2"][i]) for i in range(boards)])
    luck_tim = _spread([spearman(B["pct1"][i, ok], B["pct2"][i, ok]) for i in range(boards)]) if n_ok >= 3 else _spread([])
    real_stay = stay(e["L1"], e["L2"])
    luck_stay = _spread([stay(B["L1"][i], B["L2"][i]) for i in range(boards)])
    first = np.argsort(-e["L1"], kind="stable")
    rank2 = 100.0 * _ranks(e["L2"]) / max(1, N - 1)        # 100 = the best of the second half
    deciles = []
    for g, part in enumerate(np.array_split(first, 10 if N >= 10 else N), 1):
        deciles.append({"group": g, "n": len(part), "first": _r(np.median(_annual(e["L1"][part], y1))),
                        "second": _r(np.median(_annual(e["L2"][part], y2))), "rank2": _r(np.median(rank2[part]), 0)})
    memory = {
        "halves": [{"from": win[0], "to": win[mid]}, {"from": win[mid], "to": win[-1]}],
        "ret": {"real": _r(rho_ret, 2), "luck": _rounded(luck_ret, 2), "where": _where(rho_ret, luck_ret)},
        "timing": {"real": _r(rho_tim, 2), "luck": _rounded(luck_tim, 2), "where": _where(rho_tim, luck_tim)},
        "stay": {"tenth": tenth, "real": _r(real_stay), "chance": 10.0, "luck": _rounded(luck_stay), "where": _where(real_stay, luck_stay)},
        "deciles": deciles,
    }

    hold_cagr = _annual(hold["L"], years)
    luck_cagr = _annual(e["luck"], years)
    rows = []
    for rank, i in enumerate(order, 1):
        j = int(e["code"][i])
        rows.append([rank, int(e["rule"][i]), codes[j], _r(cagr[i]), _r(np.expm1(e["L"][i]) * 100), _r(e["dd"][i]), _r(e["time"][i], 0),
                     int(e["buys"][i]), int(e["closed"][i]), int(e["won"][i]), _r(hold_cagr[j]), _r(hold["dd"][j]),
                     _r(luck_cagr[i]), _r(e["pct"][i], 0) if ok[i] else None])
    return {
        "as_of": win[-1], "from": win[0], "to": win[-1], "days": n, "years": round(years, 1), "run_in": start,
        "instruments": S, "entries": N, "boards": int(boards),
        "fee_pct": [round(fee[0] * 100, 3), round(fee[1] * 100, 3)],
        "cash": _r(np.expm1(lc.sum()) * 100) if cash_daily is not None else None,
        "rules": [{"id": rid, "family": family} for rid, family, _ in rule_list],
        "columns": ["rank", "rule", "code", "cagr", "ret", "dd", "time", "buys", "closed", "won", "hold_cagr", "hold_dd", "luck_cagr", "pct"],
        "rows": rows, "top": top, "beat": beat, "by_rule": by_rule, "of_nine": of_nine, "memory": memory,
    }


# ── The prices of each market ─────────────────────────────────────────────────

def _start() -> int:
    return max([ev.WARM] + [rules.warm_days(rule) for _, _, rule in ev.CLASSIC])


def us_market(world: dict, progress=None) -> dict:
    """The US board from the factor lab's price world (routers/factors._world): every stock with prices all
    through it, the rules read from the quoted closes and the money counted with dividends."""
    dates, start = world["dates"], _start()
    prices = world.get("prices")
    cols = list(ev._usable(world["symbols"], world["closes"], prices, ("SPY", *ev.NOT_STOCKS)))
    if not cols or len(dates) < start + MIN_DAYS:
        return None
    C = np.column_stack([c for _, c, _ in cols])
    P = np.column_stack([c if seen is None else seen for _, c, seen in cols])
    cash = rates.daily_returns(dates)
    out = run(dates, C, P, [sym for sym, _, _ in cols], cash, FEES["us"], start, progress=progress)
    out.update({"market": "us", "sample": ev.made_of([sym for sym, _, _ in cols], world.get("members")),
                "signal_prices": "quoted" if prices is not None else "same", "cash_rule": "tbill" if any(cash) else "none",
                "left_out": [], "names": {}})
    return out


def coin_closes(now: datetime = None) -> dict:
    """{coin: {day: close}} of the desk's coins, completed UTC days only (Binance, through services/desk_markets)."""
    from services import desk_markets as dm
    out = {}
    for code in dm.COIN:
        s = dm.series(f"crypto:{code}", "1d", now)
        if not s:
            continue
        bars = s["bars"][:-1] if s["forming"] else s["bars"]
        out[code] = {b[0]: b[4] for b in bars}
    return out


def crypto_market(closes: dict, progress=None) -> dict:
    """The coin board: the last CRYPTO_DAYS days (after the run-in) that most coins have, on the coins that have
    a close on every one of those days. A coin listed too recently is left out and named."""
    from services import desk_markets as dm
    start = _start()
    need = CRYPTO_DAYS + start
    lasts = sorted(max(v) for v in closes.values() if v)
    if len(lasts) < MIN_COINS:
        return None
    last = date.fromisoformat(lasts[len(lasts) // 2])                 # the day most coins reach, not the freshest one
    days = [date.fromordinal(last.toordinal() - need + 1 + i).isoformat() for i in range(need)]
    kept, left_out = [], []
    for code in dm.COIN:
        col = np.array([closes.get(code, {}).get(d, np.nan) for d in days], dtype=float)
        col = ev._filled(col)
        if col is None:
            left_out.append(code)
        else:
            kept.append((code, col))
    if len(kept) < MIN_COINS:
        return None
    M = np.column_stack([c for _, c in kept])
    out = run(days, M, M, [code for code, _ in kept], None, FEES["crypto"], start, progress=progress)
    out.update({"market": "crypto", "sample": None, "signal_prices": "same", "cash_rule": "none", "left_out": left_out,
                "names": {code: {"zh": dm.COIN[code]["zh"], "en": dm.COIN[code]["en"]} for code, _ in kept}})
    return out


# ── The file ──────────────────────────────────────────────────────────────────

def method() -> dict:
    return {"version": VERSION, "fixed": FIXED, "boards": BOARDS, "seed": SEED, "top": TOP, "level": LEVEL,
            "crypto_days": CRYPTO_DAYS, "run_in": _start(), "rules": len(ev.CLASSIC)}


def build(world: dict = None, closes: dict = None, progress=None) -> dict:
    """{"version", "built", "method", "markets": {"us": ..., "crypto": ...}}; a market without prices is absent.
    progress(market, done, of): called now and then while a market's luck boards are made."""
    def tick(name):
        return (lambda done, of: progress(name, done, of)) if progress else None
    markets = {}
    if world:
        us = us_market(world, tick("us"))
        if us:
            markets["us"] = us
    if closes:
        coins = crypto_market(closes, tick("crypto"))
        if coins:
            markets["crypto"] = coins
    return {"version": VERSION, "built": datetime.now(timezone.utc).isoformat(timespec="seconds"), "method": method(), "markets": markets}


def load():
    """The board's file, or None when it has not been built or is of another version. Re-read when the file changes."""
    try:
        m = os.path.getmtime(PATH)
    except OSError:
        return None
    with _lock:
        if _mem["data"] is None or _mem["mtime"] != m:
            try:
                with open(PATH, encoding="utf-8") as f:
                    _mem.update(mtime=m, data=json.load(f))
            except (OSError, ValueError):
                return None
        return _mem["data"] if _mem["data"].get("version") == VERSION else None


class FewerStocks(Exception):
    """The prices at hand would put clearly fewer stocks on the US board than the file on disk has."""

    def __init__(self, now: int, before: int):
        super().__init__(f"{now} stocks have prices all through the window; the file on disk has {before}")
        self.now, self.before = now, before


def refresh(fewer_ok: bool = False, us: bool = True, crypto: bool = True, progress=None) -> dict:
    """Build the file again from the prices at hand and return it. A market that is not asked for, or cannot be
    built, keeps the block the file already has. Raises FewerStocks (and writes nothing) when the US board would
    lose over MAX_DROP of its stocks: almost always the price cache is behind, and the stocks lost that way are
    mostly companies that left the index."""
    old = load() or {}
    world = closes = None
    if us:
        from routers.factors import _world
        world = _world()
    if crypto:
        closes = coin_closes()
    data = build(world, closes, progress)
    before = ((old.get("markets") or {}).get("us") or {}).get("instruments") or 0
    now = (data["markets"].get("us") or {}).get("instruments") or 0
    if us and now and not fewer_ok and now < before * (1 - MAX_DROP):
        raise FewerStocks(now, before)
    for name, block in (old.get("markets") or {}).items():
        data["markets"].setdefault(name, block)
    if not data["markets"]:
        return data
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"), ensure_ascii=False)
    os.replace(PATH + ".tmp", PATH)
    return data


# ── What the route serves ─────────────────────────────────────────────────────

def view(market: str = "us", sort: str = "cagr", rule: str = "all", q: str = "", offset: int = 0, limit: int = 50, data: dict = None) -> dict:
    """One page of a market's board: its entries in the order asked for (cagr: what the rule made a year; lead: by
    how much it led buying and holding; timing: the share of its luck boards it beat), filtered by rule and by the
    start of a ticker, with the market's summary. {"ready": False} when the file or the market is not there."""
    data = data if data is not None else load()
    block = ((data or {}).get("markets") or {}).get(market)
    if not block:
        return {"ready": False, "market": market, "markets": sorted(((data or {}).get("markets") or {}))}
    sort = sort if sort in SORTS else "cagr"
    ids = [r["id"] for r in block["rules"]]
    c = {name: i for i, name in enumerate(block["columns"])}
    rows = block["rows"]
    if rule in ids:
        k = ids.index(rule)
        rows = [r for r in rows if r[c["rule"]] == k]
    else:
        rule = "all"
    q = (q or "").strip().upper()[:12]
    if q:
        names = block.get("names") or {}
        rows = [r for r in rows if r[c["code"]].startswith(q)
                or any(q in str(v).upper() for v in (names.get(r[c["code"]]) or {}).values())]
    if sort == "lead":
        rows = sorted(rows, key=lambda r: -((r[c["cagr"]] or 0) - (r[c["hold_cagr"]] or 0)))
    elif sort == "timing":
        rows = sorted(rows, key=lambda r: (r[c["pct"]] is None, -(r[c["pct"]] or 0), r[c["rank"]]))
    offset, limit = max(0, int(offset)), max(1, min(200, int(limit)))
    page = [{"rank": r[c["rank"]], "rule": ids[r[c["rule"]]], "code": r[c["code"]], "cagr": r[c["cagr"]], "ret": r[c["ret"]],
             "dd": r[c["dd"]], "time": r[c["time"]], "buys": r[c["buys"]], "closed": r[c["closed"]], "won": r[c["won"]],
             "hold_cagr": r[c["hold_cagr"]], "hold_dd": r[c["hold_dd"]], "luck_cagr": r[c["luck_cagr"]], "pct": r[c["pct"]]}
            for r in rows[offset:offset + limit]]
    out = {k: v for k, v in block.items() if k not in ("rows", "columns")}
    out.update({"ready": True, "built": data["built"], "method": data["method"], "markets": sorted(data["markets"]),
                "sort": sort, "rule": rule, "q": q, "offset": offset, "limit": limit, "total": len(rows), "rows": page})
    return out
