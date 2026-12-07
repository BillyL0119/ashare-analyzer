"""
Support and resistance for the desk's chart, worked out by a program from the bars the chart draws. No AI gives a
price here: services/level_story.py only puts these figures into words.

A level is a price where the market has turned at least twice. The program finds the swing highs and swing lows of
the last LOOK bars (a swing high is a bar whose high is above the SPAN bars before it and not below the SPAN bars
after it; a swing low the same upside down) and groups the ones whose prices lie within one ATR of each other,
the fullest group first. A group of MIN_POINTS or more is a level: its price is the middle one of the group's
prices and its zone runs from the lowest to the highest of them. A level under the last close is called support,
one above it resistance.

What such a level is worth is measured, not assumed. walk() replays the history bar by bar. On each bar it knows
only what was known the bar before: the swing points confirmed by then, the ATR, the close. A bar that reaches
the nearest support (its low is at or under the level) is one test. From that bar's close the price is followed
for HORIZON bars: did it first close MOVE ATRs higher (it turned at the level) or first close MOVE ATRs lower (it
went on through)? Resistance is tested the same way upside down. If a level meant nothing the two would be about
equally likely, so about half the tests would turn.
Beside the levels a control line is tested in exactly the same way: the price halfway between the nearest support
and the nearest resistance, where no swing points gather (used only when the two are at least two ATRs apart, so
that no level lies within an ATR of it). What the levels add is the difference between the two shares.

Every number below was fixed on 2026-12-07 before any result was looked at, and nothing is tuned to a result. A
change to one of them changes what the desk says: raise VERSION, rebuild data/level_evidence.json and say so.
Pure functions on lists and numpy arrays: no network, no clock.
"""
import math

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from services import indicator_lib as lib

VERSION = 1
SPAN = 5            # bars on each side of a swing point
LOOK = 250          # bars whose swing points make the levels (a trading year of daily bars)
ATR_N = 14
WIDTH = 1.0         # ATRs: the swing points of one level lie no further apart than this
MIN_POINTS = 2      # a price that turned the market once is not a level yet
MOVE = 1.0          # ATRs the price has to close away from the test bar's close, either way, to decide a test
HORIZON = 20        # bars after the test bar in which that has to happen
START = 300         # the first bar tested: LOOK bars of swing points, with room for the ATR to settle
MIN_DECIDED = 30    # with fewer decided tests than this no share is compared
Z_BAR = 1.96        # a gap this many standard errors wide is beyond what chance usually gives

METHOD = {"version": VERSION, "span": SPAN, "look": LOOK, "atr": ATR_N, "width": WIDTH, "min_points": MIN_POINTS,
          "move": MOVE, "horizon": HORIZON, "start": START, "min_decided": MIN_DECIDED, "z_bar": Z_BAR}


def swings(h, l, span: int = SPAN):
    """(indices of swing highs, indices of swing lows). A bar is a swing high when its high is above every high of
    the `span` bars before it and not below any of the `span` bars after it (of two equal tops the first counts),
    so it is known `span` bars later. Lows the same upside down."""
    h, l = np.asarray(h, dtype=float), np.asarray(l, dtype=float)
    n = len(h)
    if n < 2 * span + 1:
        return [], []
    i = np.arange(span, n - span)
    before_h, after_h = sliding_window_view(h, span).max(axis=1), sliding_window_view(h, span).max(axis=1)
    before_l, after_l = sliding_window_view(l, span).min(axis=1), sliding_window_view(l, span).min(axis=1)
    # the window that starts at k covers k .. k+span-1: the bars before i start at i-span, the bars after at i+1
    highs = i[(h[i] > before_h[i - span]) & (h[i] >= after_h[i + 1])]
    lows = i[(l[i] < before_l[i - span]) & (l[i] <= after_l[i + 1])]
    return highs.tolist(), lows.tolist()


def points_of(h, l, highs, lows) -> list:
    """The swing points as (bar index, price, "h" | "l"), oldest first."""
    return sorted([(i, float(h[i]), "h") for i in highs] + [(i, float(l[i]), "l") for i in lows])


def cluster(points: list, width: float) -> list:
    """Levels from swing points [(index, price, kind)], lowest price first. The fullest group of prices no wider
    than `width` is taken first (of two equally full ones, the one with the more recent swing point), then the
    fullest of what is left, until no group has MIN_POINTS."""
    left = sorted(points, key=lambda p: (p[1], p[0]))
    out = []
    while len(left) >= MIN_POINTS:
        best, b = None, 0                                   # best: (count, latest index, start, end)
        for a in range(len(left)):
            if b < a:
                b = a
            while b + 1 < len(left) and left[b + 1][1] - left[a][1] <= width:
                b += 1
            count = b - a + 1
            if best is None or count >= best[0]:
                latest = max(p[0] for p in left[a:b + 1])
                if best is None or (count, latest) > (best[0], best[1]):
                    best = (count, latest, a, b)
        if best is None or best[0] < MIN_POINTS:
            break
        group = left[best[2]:best[3] + 1]
        left = left[:best[2]] + left[best[3] + 1:]
        prices = [p[1] for p in group]                      # already in price order
        k = len(prices)
        out.append({"price": prices[k // 2] if k % 2 else (prices[k // 2 - 1] + prices[k // 2]) / 2,
                    "lo": prices[0], "hi": prices[-1], "points": k,
                    "highs": sum(1 for p in group if p[2] == "h"), "lows": sum(1 for p in group if p[2] == "l"),
                    "first": min(p[0] for p in group), "last": max(p[0] for p in group)})
    return sorted(out, key=lambda v: v["price"])


def known(points: list, t: int) -> list:
    """The swing points bar t knows of: confirmed by then, and not older than LOOK bars."""
    return [p for p in points if p[0] + SPAN <= t and p[0] >= t - LOOK + 1]


def atr_of(h, l, c):
    """Wilder's ATR as the chart's own indicator computes it."""
    return lib.atr(lib.Bars(c, h, l, c), ATR_N)


def _follow(c, j: int, a: float, side: str):
    """What the closes did in the HORIZON bars after test bar j: ("turn" | "on" | "none", the bar that decided
    it). At support a close MOVE ATRs above the test bar's close is a turn; at resistance one that far below."""
    p0 = c[j]
    for k in range(j + 1, j + HORIZON + 1):
        up, down = c[k] >= p0 + MOVE * a, c[k] <= p0 - MOVE * a
        if up or down:
            return ("turn" if up == (side == "S") else "on"), k
    return "none", j + HORIZON


def walk(h, l, c, atr=None, points=None, start: int = START) -> list:
    """Every test in the history as (kind "level" | "control", side "S" | "R", the test bar, "turn" | "on" |
    "none"). One test per kind and side at a time: while one is being followed, further touches on that side are
    not counted again. The last HORIZON bars start no test: there is not enough after them to follow one."""
    h, l, c = (np.asarray(x, dtype=float) for x in (h, l, c))
    n = len(c)
    if n <= start:
        return []
    atr = atr_of(h, l, c) if atr is None else atr
    pts = points_of(h, l, *swings(h, l)) if points is None else points
    tests, busy = [], {}
    first, upto = 0, 0
    for j in range(start, n - HORIZON):
        t = j - 1
        a = atr[t]
        if not a > 0:
            continue
        while upto < len(pts) and pts[upto][0] + SPAN <= t:
            upto += 1
        while first < upto and pts[first][0] < t - LOOK + 1:
            first += 1
        prices = [v["price"] for v in cluster(pts[first:upto], WIDTH * a)]
        ct = c[t]
        below, above = [p for p in prices if p < ct], [p for p in prices if p > ct]
        s, r = (max(below) if below else None), (min(above) if above else None)
        lines = [("level", "S", s)] if s is not None else []
        if r is not None:
            lines.append(("level", "R", r))
        if s is not None and r is not None and r - s >= 2 * MOVE * a:
            mid = (s + r) / 2
            if ct != mid:
                lines.append(("control", "S" if ct > mid else "R", mid))
        for kind, side, line in lines:
            if j <= busy.get((kind, side), -1):
                continue
            if (l[j] <= line) if side == "S" else (h[j] >= line):
                outcome, busy[(kind, side)] = _follow(c, j, a, side)
                tests.append((kind, side, j, outcome))
    return tests


def tally(tests: list) -> dict:
    """{"level": {"S": {...}, "R": {...}}, "control": {...}}, each {"tests", "turned", "went_on", "undecided"}."""
    out = {k: {s: {"tests": 0, "turned": 0, "went_on": 0, "undecided": 0} for s in ("S", "R")} for k in ("level", "control")}
    name = {"turn": "turned", "on": "went_on", "none": "undecided"}
    for kind, side, _, outcome in tests:
        cell = out[kind][side]
        cell["tests"] += 1
        cell[name[outcome]] += 1
    return out


def share(cell: dict):
    """Of the tests that were decided, the percentage that turned (None when none was decided)."""
    decided = cell["turned"] + cell["went_on"]
    return 100.0 * cell["turned"] / decided if decided else None


def both(side_cells: dict) -> dict:
    """Support and resistance of one kind added up."""
    return {k: side_cells["S"][k] + side_cells["R"][k] for k in ("tests", "turned", "went_on", "undecided")}


def z_of(a: dict, b: dict):
    """How many standard errors the share of `a` lies above that of `b` (two proportions, pooled), or None."""
    n1, n2 = a["turned"] + a["went_on"], b["turned"] + b["went_on"]
    if not n1 or not n2:
        return None
    p = (a["turned"] + b["turned"]) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    return (a["turned"] / n1 - b["turned"] / n2) / se if se > 0 else None


def verdict(level: dict, control: dict, z) -> str:
    """"few" (too few decided tests to compare), "more" / "less" (beyond chance), "same" (within it)."""
    if min(level["turned"] + level["went_on"], control["turned"] + control["went_on"]) < MIN_DECIDED or z is None:
        return "few"
    return "more" if z >= Z_BAR else "less" if z <= -Z_BAR else "same"


def record(tests: list) -> dict:
    """The tests of one history as the page shows them: the four rows, the two kinds added up, and the gap."""
    t = tally(tests)
    rows = {}
    for key, kind, side in (("support", "level", "S"), ("resistance", "level", "R"),
                            ("control_support", "control", "S"), ("control_resistance", "control", "R")):
        rows[key] = {**t[kind][side], "share": _r1(share(t[kind][side]))}
    lv, ct = both(t["level"]), both(t["control"])
    z = z_of(lv, ct)
    sl, sc = share(lv), share(ct)
    rows["both"] = {"level": {**lv, "share": _r1(sl)}, "control": {**ct, "share": _r1(sc)},
                    "gap": gap_of(sl, sc), "z": _r1(z), "verdict": verdict(lv, ct, z)}
    return rows


def gap_of(level_share, control_share):
    """The gap in percentage points as the page writes it: between the two shares as they are written (one
    decimal each), so a reader who subtracts them gets this figure."""
    if level_share is None or control_share is None:
        return None
    return _r1(_r1(level_share) - _r1(control_share))


def _r1(x):
    return None if x is None else round(x, 1) + 0.0


def analyse(dates, h, l, c) -> dict:
    """Everything the desk shows for one series: the levels as of the last bar (nearest to the close first on
    each side), and how such levels did on this series' own history.

    {"as_of", "close", "atr", "levels": [{"price", "lo", "hi", "points", "highs", "lows", "first", "last" (dates),
     "side" "support" | "resistance", "inside" (the close is in its zone), "dist_pct", "dist_atr"}], highest
     price first, "control": the control line as of the last bar (halfway between the nearest support and the
     nearest resistance) or None when there is none, "history": {"from", "to", "bars", "support", "resistance",
     "control_support", "control_resistance", "both"} or None when the series is too short to test}"""
    h, l, c = (np.asarray(x, dtype=float) for x in (h, l, c))
    n = len(c)
    atr = atr_of(h, l, c)
    pts = points_of(h, l, *swings(h, l))
    t = n - 1
    a = float(atr[t]) if n and atr[t] > 0 else None
    levels, control = [], None
    if a:
        close = float(c[t])
        for v in cluster(known(pts, t), WIDTH * a):
            levels.append({**v, "first": dates[v["first"]], "last": dates[v["last"]],
                           "side": "support" if v["price"] < close else "resistance",
                           "inside": v["lo"] <= close <= v["hi"],
                           "dist_pct": round((v["price"] / close - 1) * 100, 1) + 0.0,
                           "dist_atr": round((v["price"] - close) / a, 1) + 0.0})
        levels.sort(key=lambda v: -v["price"])
        below = [v["price"] for v in levels if v["price"] < close]
        above = [v["price"] for v in levels if v["price"] > close]
        # the line the next bar would be compared on, exactly as walk() places it
        if below and above and min(above) - max(below) >= 2 * MOVE * a:
            control = (max(below) + min(above)) / 2
    history = None
    if n > START + HORIZON:
        history = {"from": dates[START], "to": dates[n - 1 - HORIZON], "bars": n - START - HORIZON,
                   **record(walk(h, l, c, atr, pts))}
    return {"as_of": dates[t] if n else None, "close": float(c[t]) if n else None, "atr": a, "levels": levels,
            "control": control, "history": history, "method": METHOD}
