"""Support and resistance worked out by the program (services/levels.py): the swing points, the grouping, the
replay that tests the levels, and that nothing in it looks ahead."""
import numpy as np
import pytest

from services import levels as L


def series(n=900, seed=1, drift=0.0):
    """A random walk with daily highs and lows: no level means anything in it."""
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(drift, 0.012, n)))
    o = np.concatenate(([c[0]], c[:-1]))
    h = np.maximum(o, c) * np.exp(np.abs(rng.normal(0, 0.005, n)))
    l = np.minimum(o, c) * np.exp(-np.abs(rng.normal(0, 0.005, n)))
    return h, l, c


def test_swing_points_need_five_bars_on_each_side():
    h = [1, 2, 3, 4, 5, 9, 5, 4, 3, 2, 1, 2, 3, 4, 5, 6]
    l = [x - 0.5 for x in h]
    highs, lows = L.swings(h, l)
    assert highs == [5]                      # the 9, with five lower bars on each side
    assert lows == [10]                      # the low after it, five bars before the end
    assert L.swings(h[:10], l[:10]) == ([], [])          # the 9 is not known until five bars have followed it


def test_of_two_equal_tops_the_first_is_the_swing_point():
    h = [1, 2, 3, 4, 5, 9, 5, 9, 5, 4, 3, 2, 1, 0, 0, 0]
    highs, _ = L.swings(h, [x - 1 for x in h])
    assert highs == [5]


def test_too_short_a_series_has_no_swing_points():
    assert L.swings([1, 2, 3], [0, 1, 2]) == ([], [])


def test_fullest_group_is_taken_first():
    # 100.9, 101.1 and 101.2 lie within one unit; 100 would pair with 100.9 only if it were taken first
    pts = [(1, 100.0, "l"), (2, 100.9, "h"), (3, 101.1, "l"), (4, 101.2, "h"), (5, 110.0, "h")]
    out = L.cluster(pts, 1.0)
    assert len(out) == 1
    assert out[0]["points"] == 3 and out[0]["lo"] == 100.9 and out[0]["hi"] == 101.2
    assert out[0]["price"] == 101.1 and out[0]["highs"] == 2 and out[0]["lows"] == 1
    assert out[0]["first"] == 2 and out[0]["last"] == 4


def test_a_level_needs_two_swing_points_and_they_may_be_exactly_one_width_apart():
    assert L.cluster([(1, 50.0, "h")], 1.0) == []
    assert L.cluster([(1, 50.0, "h"), (2, 51.5, "l")], 1.0) == []
    out = L.cluster([(1, 50.0, "h"), (2, 51.0, "l")], 1.0)
    assert len(out) == 1 and out[0]["price"] == 50.5         # two points: halfway between them


def test_of_two_equally_full_groups_the_more_recent_goes_first_and_both_are_kept():
    pts = [(1, 10.0, "h"), (2, 10.4, "h"), (8, 10.8, "l"), (9, 11.2, "l")]
    out = L.cluster(pts, 0.5)
    # [10.0, 10.4], [10.4, 10.8] and [10.8, 11.2] all hold two: the one with bar 9 is taken, then [10.0, 10.4]
    assert [(v["lo"], v["hi"]) for v in out] == [(10.0, 10.4), (10.8, 11.2)]


def test_a_bar_knows_only_confirmed_and_recent_swing_points():
    pts = [(10, 1.0, "h"), (300, 2.0, "l"), (400, 3.0, "h")]
    assert L.known(pts, 404) == [(300, 2.0, "l")]            # 400 is confirmed at 405; 10 is older than 250 bars
    assert L.known(pts, 405) == [(300, 2.0, "l"), (400, 3.0, "h")]
    assert L.known(pts, 259) == [(10, 1.0, "h")] and L.known(pts, 260) == []


def test_following_a_test_bar():
    flat = [100.0] * 30
    up = flat[:]; up[3] = 102.0
    down = flat[:]; down[3] = 98.0
    assert L._follow(up, 0, 2.0, "S") == ("turn", 3) and L._follow(up, 0, 2.0, "R") == ("on", 3)
    assert L._follow(down, 0, 2.0, "S") == ("on", 3) and L._follow(down, 0, 2.0, "R") == ("turn", 3)
    assert L._follow(flat, 0, 2.0, "S") == ("none", L.HORIZON)
    late = flat[:]; late[L.HORIZON + 1] = 110.0                 # one bar too late to count
    assert L._follow(late, 0, 2.0, "S") == ("none", L.HORIZON)


def test_the_replay_never_looks_ahead():
    """Cutting the history short changes nothing about the tests that were already over by then."""
    h, l, c = series(1100, seed=3)
    whole = L.walk(h, l, c)
    assert len(whole) > 50
    for cut in (700, 900, 1000):
        part = L.walk(h[:cut], l[:cut], c[:cut])
        assert part == [t for t in whole if t[2] < cut - L.HORIZON]


def test_one_test_at_a_time_on_each_side():
    h, l, c = series(1500, seed=5)
    tests = L.walk(h, l, c)
    for kind in ("level", "control"):
        for side in ("S", "R"):
            bars = [t[2] for t in tests if t[0] == kind and t[1] == side]
            assert bars == sorted(bars) and len(set(bars)) == len(bars)
    assert all(L.START <= t[2] < 1500 - L.HORIZON for t in tests)


def test_in_a_random_walk_levels_turn_the_price_about_half_the_time():
    """No level means anything in a random walk: both the levels and the control lines must come out near one
    half, and near each other. This is the check that the test itself has no built-in lean."""
    level = {"turned": 0, "went_on": 0}
    control = {"turned": 0, "went_on": 0}
    for seed in range(12):
        t = L.tally(L.walk(*series(2600, seed=100 + seed)))
        for cell, kind in ((level, "level"), (control, "control")):
            both = L.both(t[kind])
            cell["turned"] += both["turned"]
            cell["went_on"] += both["went_on"]
    assert level["turned"] + level["went_on"] > 1500 and control["turned"] + control["went_on"] > 1000
    assert 46 < L.share(level) < 54
    assert 46 < L.share(control) < 54
    assert abs(L.z_of(level, control)) < 2.5


def test_tally_share_and_verdict():
    tests = [("level", "S", 1, "turn")] * 40 + [("level", "S", 2, "on")] * 20 + [("level", "R", 3, "none")] * 5 \
        + [("control", "S", 4, "turn")] * 30 + [("control", "R", 5, "on")] * 30
    rec = L.record(tests)
    assert rec["support"] == {"tests": 60, "turned": 40, "went_on": 20, "undecided": 0, "share": 66.7}
    assert rec["resistance"]["tests"] == 5 and rec["resistance"]["share"] is None
    assert rec["both"]["level"]["share"] == 66.7 and rec["both"]["control"]["share"] == 50.0
    assert rec["both"]["gap"] == 16.7 and rec["both"]["verdict"] == "same"          # z about 1.86: within chance
    assert L.record(tests[:10])["both"]["verdict"] == "few"
    big = [("level", "S", 1, "turn")] * 400 + [("level", "S", 2, "on")] * 200 + [("control", "S", 4, "turn")] * 300 + [("control", "R", 5, "on")] * 300
    assert L.record(big)["both"]["verdict"] == "more"
    assert L.record([(("control" if k == "level" else "level"), s, j, o) for k, s, j, o in big])["both"]["verdict"] == "less"
    assert L.record([])["both"] == {"level": {"tests": 0, "turned": 0, "went_on": 0, "undecided": 0, "share": None},
                                    "control": {"tests": 0, "turned": 0, "went_on": 0, "undecided": 0, "share": None},
                                    "gap": None, "z": None, "verdict": "few"}


def test_analyse_names_the_sides_and_measures_the_distance():
    h, l, c = series(900, seed=7)
    dates = [f"d{i}" for i in range(900)]
    out = L.analyse(dates, h, l, c)
    assert out["as_of"] == "d899" and out["close"] == pytest.approx(float(c[-1])) and out["atr"] > 0
    lv = out["levels"]
    assert len(lv) >= 2 and [v["price"] for v in lv] == sorted((v["price"] for v in lv), reverse=True)
    for v in lv:
        assert v["side"] == ("support" if v["price"] < out["close"] else "resistance")
        assert v["points"] == v["highs"] + v["lows"] >= 2 and v["lo"] <= v["price"] <= v["hi"]
        assert v["hi"] - v["lo"] <= out["atr"] + 1e-9
        assert v["dist_atr"] == pytest.approx((v["price"] - out["close"]) / out["atr"], abs=0.051)
        assert v["first"].startswith("d") and int(v["last"][1:]) <= 899 - L.SPAN and int(v["first"][1:]) >= 899 - L.LOOK + 1
    below = [v["price"] for v in lv if v["side"] == "support"]
    above = [v["price"] for v in lv if v["side"] == "resistance"]
    if below and above and min(above) - max(below) >= 2 * L.MOVE * out["atr"]:
        assert out["control"] == pytest.approx((max(below) + min(above)) / 2)
    else:
        assert out["control"] is None
    hist = out["history"]
    assert hist["from"] == f"d{L.START}" and hist["to"] == f"d{899 - L.HORIZON}" and hist["bars"] == 900 - L.START - L.HORIZON
    assert hist["support"]["tests"] > 0 and hist["both"]["verdict"] in {"few", "same", "more", "less"}
    assert out["method"]["span"] == 5 and out["method"]["look"] == 250 and out["method"]["version"] == L.VERSION


def test_a_short_series_has_levels_but_no_record():
    h, l, c = series(200, seed=9)
    out = L.analyse([str(i) for i in range(200)], h, l, c)
    assert out["history"] is None and isinstance(out["levels"], list)


def test_the_control_line_of_the_last_bar_is_the_one_the_next_bar_would_be_tested_on():
    """analyse() places the control line where walk() would for the bar after the last one: on many series it is
    there exactly when the nearest support and resistance are two ATRs apart or more, and it is their midpoint."""
    seen = {"with": 0, "without": 0}
    for seed in range(30):
        h, l, c = series(700, seed=300 + seed)
        out = L.analyse([str(i) for i in range(700)], h, l, c)
        below = [v["price"] for v in out["levels"] if v["side"] == "support"]
        above = [v["price"] for v in out["levels"] if v["side"] == "resistance"]
        apart = below and above and min(above) - max(below) >= 2 * L.MOVE * out["atr"]
        if apart:
            assert max(below) < out["control"] < min(above)
            assert out["control"] == pytest.approx((max(below) + min(above)) / 2)
            seen["with"] += 1
        else:
            assert out["control"] is None
            seen["without"] += 1
    assert seen["with"] > 3 and seen["without"] > 3


def test_the_gap_is_the_difference_of_the_two_shares_as_written():
    """48.46% against 45.76% is 2.70 points apart, but the page writes 48.5% and 45.8%: the gap beside them has
    to be the 2.7 a reader gets by subtracting, whatever the unrounded figures say."""
    assert L.gap_of(48.46, 45.76) == 2.7
    assert L.gap_of(50.04, 49.96) == 0.0          # written as 50.0 and 50.0
    assert L.gap_of(None, 50.0) is None and L.gap_of(50.0, None) is None
    for a, b in ((33.333, 66.667), (12.349, 12.351), (99.95, 0.05)):
        assert L.gap_of(a, b) == pytest.approx(round(a, 1) - round(b, 1), abs=1e-9)
