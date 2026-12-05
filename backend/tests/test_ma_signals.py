"""Moving-average signals on daily closes (services/ma_signals.py)."""
import math
import random
from datetime import date, timedelta

from services import ma_signals as ms


def naive_sides(closes, n):
    """close vs its n-day average for every index, worked out the slow, obvious way."""
    out = []
    for i in range(len(closes)):
        if i < n - 1:
            out.append(0)
            continue
        avg = sum(closes[i - n + 1: i + 1]) / n
        out.append(0 if math.isclose(closes[i], avg, rel_tol=1e-9) else 1 if closes[i] > avg else -1)
    return out


def naive_trend(closes):
    out = []
    for i in range(len(closes)):
        if i < 199:
            out.append(0)
            continue
        a, b = sum(closes[i - 49: i + 1]) / 50, sum(closes[i - 199: i + 1]) / 200
        out.append(0 if math.isclose(a, b, rel_tol=1e-9) else 1 if a > b else -1)
    return out


def naive_crosses(sides):
    """{index: +1 | -1} where the side differs from the last side before it."""
    out, before = {}, 0
    for i, s in enumerate(sides):
        if not s:
            continue
        if before and s != before:
            out[i] = s
        before = s
    return out


def walk(n, seed, drift=0.0003, vol=0.02, start=100.0):
    rng = random.Random(seed)
    out, p = [], start
    for _ in range(n):
        p *= math.exp(rng.gauss(drift, vol))
        out.append(round(p, 2))
    return out


def days(n, first=date(2020, 1, 1)):
    return [(first + timedelta(days=i)).isoformat() for i in range(n)]


def test_average_and_side():
    closes = [1, 2, 3, 4, 5]
    assert ms.average(closes, 2, 4) == 4.5 and ms.average(closes, 5, 4) == 3
    assert ms.average(closes, 5, 3) is None and ms.average(closes, 2, 9) is None
    assert ms.side(2, 1) == 1 and ms.side(1, 2) == -1 and ms.side(1, 1) == 0
    assert ms.side(100, 100 + 1e-12) == 0                  # rounding noise is not a side
    assert ms.side(None, 1) == 0 and ms.side(1, None) == 0


def test_too_little_history_says_nothing():
    assert ms.at_close([]) == {"close": None, "ma": {50: None, 200: None}, "side": {50: 0, 200: 0}, "trend": 0,
                               "price": {50: None, 200: None}, "cross": None}
    short = ms.at_close(walk(49, 1))
    assert short["ma"] == {50: None, 200: None} and short["price"] == {50: None, 200: None} and short["cross"] is None
    # exactly 50 closes: the average exists, but there is no day before to have crossed from
    assert ms.at_close([100.0] * 49 + [120.0])["price"][50] is None
    mid = ms.at_close(walk(120, 2))
    assert mid["ma"][50] is not None and mid["ma"][200] is None and mid["trend"] == 0 and mid["cross"] is None


def test_close_crossing_its_average():
    base = [100.0] * 60
    up = ms.at_close(base + [99.0, 101.0])                 # below the line, then above it
    assert up["price"][50] == "up" and up["side"][50] == 1
    down = ms.at_close(base + [101.0, 99.0])
    assert down["price"][50] == "down" and down["side"][50] == -1
    assert ms.at_close(base + [99.0, 98.0])["price"][50] is None        # stayed below
    assert ms.at_close(base + [101.0, 102.0])["price"][50] is None      # stayed above


def test_leaving_a_line_it_sat_on_is_not_a_cross():
    flat = [100.0] * 80                                    # the close equals its average: no side
    assert ms.at_close(flat)["side"][50] == 0
    assert ms.at_close(flat + [101.0])["price"][50] is None            # was never below
    # above, back onto the line exactly, above again: it never changed side
    touch = (48 * 100.0 + 101.0) / 49.0                    # the close that equals the 50-day average it joins
    seq = [100.0] * 50 + [101.0, touch]
    assert ms.at_close(seq)["side"][50] == 0
    assert ms.at_close(seq + [103.0])["price"][50] is None
    # above, onto the line, then below: that is a cross, counted on the day it lands below
    assert ms.at_close(seq + [90.0])["price"][50] == "down"


def test_matches_the_slow_way_on_random_walks():
    for seed in range(12):
        closes = walk(700, seed)
        for n in (50, 200):
            want = naive_crosses(naive_sides(closes, n))
            for end in range(n, len(closes), 7):
                got = ms.at_close(closes[: end + 1])["price"][n]
                assert got == ({1: "up", -1: "down"}.get(want.get(end))), (seed, n, end)
        want = naive_crosses(naive_trend(closes))
        for end in list(want) + list(range(200, len(closes), 11)):
            got = ms.at_close(closes[: end + 1])["cross"]
            assert got == ({1: "golden", -1: "death"}.get(want.get(end))), (seed, end)


def naive_since(sides, end, back):
    """The side at `end` against the last side at or before end - back."""
    now = sides[end]
    for j in range(end - back, -1, -1):
        if sides[j]:
            return now if now and sides[j] != now else 0
    return 0


def test_looking_back_over_several_sessions():
    base = [100.0] * 60
    seq = base + [99.0, 101.0, 102.0]                      # below, above, above
    assert ms.at_close(seq)["price"][50] is None           # against the session before: nothing new
    assert ms.at_close(seq, back=2)["price"][50] == "up"   # against two sessions ago: it went above
    assert ms.at_close(base + [99.0, 101.0, 98.0], back=2)["price"][50] is None      # crossed and crossed back
    assert ms.at_close(seq, back=500)["price"][50] is None                            # further back than the history
    assert ms.at_close(seq, back=0) == ms.at_close(seq, back=1) == ms.at_close(seq)
    for seed in range(6):
        closes = walk(520, seed + 40)
        trend = naive_trend(closes)
        for n in (50, 200):
            sides = naive_sides(closes, n)
            for end in range(n + 5, len(closes), 13):
                for back in (1, 2, 3, 7):
                    got = ms.at_close(closes[: end + 1], back)
                    assert got["price"][n] == {1: "up", -1: "down"}.get(naive_since(sides, end, back)), (seed, n, end, back)
                    if n == 200:
                        assert got["cross"] == {1: "golden", -1: "death"}.get(naive_since(trend, end, back)), (seed, end, back)


def test_golden_and_death_cross_on_a_made_series():
    fall = [200.0 - 0.3 * i for i in range(260)]           # a long fall: the short average is under the long one
    rise = [fall[-1] + 1.5 * i for i in range(1, 200)]
    closes = fall + rise
    trend = naive_trend(closes)
    first_up = next(i for i in range(260, len(closes)) if trend[i] == 1)
    assert ms.at_close(closes[:first_up])["cross"] is None and ms.at_close(closes[:first_up])["trend"] == -1
    hit = ms.at_close(closes[: first_up + 1])
    assert hit["cross"] == "golden" and hit["trend"] == 1 and hit["ma"][50] > hit["ma"][200]
    assert ms.at_close(closes[: first_up + 2])["cross"] is None        # reported once, on the day it happens
    mirror = [400.0 - c for c in closes]
    assert ms.at_close(mirror[: first_up + 1])["cross"] == "death"


def test_summary_counts_the_last_year_and_remembers_the_latest():
    closes = walk(900, 7)
    dates = days(900)
    s = ms.summary(dates, closes)
    last = len(closes) - 1
    assert s["day"] == dates[-1] and s["close"] == closes[-1]
    assert s["ma50"] == sum(closes[-50:]) / 50 or math.isclose(s["ma50"], sum(closes[-50:]) / 50)
    for n in (50, 200):
        crosses = naive_crosses(naive_sides(closes, n))
        assert s["crossed_1y"][str(n)] == sum(1 for i in crosses if i >= last - 251)
        latest = max(crosses) if crosses else None
        assert s["last"][str(n)] == (None if latest is None else
                                     {"dir": "up" if crosses[latest] > 0 else "down", "day": dates[latest]})
        assert s[f"side{n}"] == naive_sides(closes, n)[-1]
    trend = naive_crosses(naive_trend(closes))
    latest = max(trend) if trend else None
    assert s["last"]["cross"] == (None if latest is None else
                                  {"dir": "golden" if trend[latest] > 0 else "death", "day": dates[latest]})
    assert s["trend"] == naive_trend(closes)[-1]


def test_summary_of_a_short_history():
    assert ms.summary(days(40), walk(40, 3)) is None
    assert ms.summary(days(10), walk(12, 3)) is None       # dates and closes must pair up
    s = ms.summary(days(120), walk(120, 3))
    assert s["ma200"] is None and s["side200"] == 0 and s["trend"] == 0
    assert s["crossed_1y"]["200"] is None and s["last"]["200"] is None and s["last"]["cross"] is None
    assert isinstance(s["crossed_1y"]["50"], int)
