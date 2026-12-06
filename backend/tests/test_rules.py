"""Build-your-own rules (services/rules.py): what counts as a rule, the indicators, how a rule is read, the money."""
import numpy as np
import pytest

from services import backtest_engine as be
from services import rules


def walk(n=900, seed=1, vol=0.02, start=50.0):
    rng = np.random.default_rng(seed)
    return start * np.exp(np.cumsum(rng.standard_normal(n) * vol))


def days(n):
    out, d = [], np.datetime64("2020-01-01")
    while len(out) < n:
        if np.is_busday(d):
            out.append(str(d))
        d += 1
    return out


def rule(buy, sell, buy_all=True, sell_all=False):
    return rules.validate({"buy": {"all": buy_all, "when": buy}, "sell": {"all": sell_all, "when": sell}})


UP = {"k": "ma_cross", "fast": 5, "slow": 20, "dir": "up"}
DOWN = {"k": "ma_cross", "fast": 5, "slow": 20, "dir": "down"}


# ── What counts as a rule ─────────────────────────────────────────────────────

def test_a_rule_comes_out_in_one_canonical_form():
    r = rules.validate({"sell": {"when": [{"dir": "down", "slow": 20.0, "k": "ma_cross", "fast": 5, "junk": "x"}, DOWN,
                                          {"k": "stop_loss", "pct": 8.04}]},
                        "buy": {"when": [UP], "all": False}, "name": "mine"})
    assert r == {"v": 1, "buy": {"all": True, "when": [UP]},              # one condition: "all" means nothing, set back
                 "sell": {"all": False, "when": [DOWN, {"k": "stop_loss", "pct": 8}]}}
    assert list(r["sell"]["when"][0]) == ["k", "fast", "slow", "dir"]     # key order is fixed too
    assert rules.validate(r) == r
    assert rule([UP], [DOWN, {"k": "take_profit", "pct": 12.5}], sell_all=True)["sell"]["all"] is True


@pytest.mark.parametrize("bad, code", [
    ("buy AAPL", "not_a_rule"),
    ({"buy": {"when": [UP]}}, "no_conditions"),
    ({"buy": {"when": []}, "sell": {"when": [DOWN]}}, "no_conditions"),
    ({"buy": {"when": [UP] * 2 + [DOWN] * 3}, "sell": {"when": [DOWN]}}, "too_many"),
    ({"buy": {"when": [{"k": "moon_phase"}]}, "sell": {"when": [DOWN]}}, "unknown_condition"),
    ({"buy": {"when": ["__import__('os')"]}, "sell": {"when": [DOWN]}}, "unknown_condition"),
    ({"buy": {"when": [{"k": "stop_loss", "pct": 5}]}, "sell": {"when": [DOWN]}}, "sell_only"),
    ({"buy": {"when": [{**UP, "fast": 20, "slow": 20}]}, "sell": {"when": [DOWN]}}, "fast_not_under_slow"),
    ({"buy": {"when": [{**UP, "slow": 9999}]}, "sell": {"when": [DOWN]}}, "out_of_range"),
    ({"buy": {"when": [{**UP, "fast": 5.5}]}, "sell": {"when": [DOWN]}}, "out_of_range"),
    ({"buy": {"when": [{**UP, "fast": True}]}, "sell": {"when": [DOWN]}}, "out_of_range"),
    ({"buy": {"when": [{**UP, "fast": "5"}]}, "sell": {"when": [DOWN]}}, "out_of_range"),
    ({"buy": {"when": [{**UP, "dir": "sideways"}]}, "sell": {"when": [DOWN]}}, "bad_choice"),
    ({"buy": {"when": [UP], "all": "yes"}, "sell": {"when": [DOWN]}}, "bad_choice"),
    ({"buy": {"when": [UP]}, "sell": {"when": [{"k": "stop_loss", "pct": float("nan")}]}}, "out_of_range"),
    ({"buy": {"when": [UP]}, "sell": {"when": [{"k": "held_days", "n": 0}]}}, "out_of_range"),
    # values JSON can carry that would trip a careless check: none of them may end in anything but a refusal
    ({"buy": {"when": [UP]}, "sell": {"when": [{"k": "stop_loss", "pct": float("inf")}]}}, "out_of_range"),
    ({"buy": {"when": [{**UP, "slow": 10 ** 400}]}, "sell": {"when": [DOWN]}}, "out_of_range"),
    ({"buy": {"when": [{**UP, "fast": [5]}]}, "sell": {"when": [DOWN]}}, "out_of_range"),
    ({"buy": {"when": [{"k": ["ma_cross"]}]}, "sell": {"when": [DOWN]}}, "unknown_condition"),
    ({"buy": {"when": [{"k": {"ma_cross": 1}}]}, "sell": {"when": [DOWN]}}, "unknown_condition"),
    ({"buy": {"when": [{**UP, "dir": ["up"]}]}, "sell": {"when": [DOWN]}}, "bad_choice"),
    ({"buy": {"when": [UP] * 100000}, "sell": {"when": [DOWN]}}, "too_many"),
    ({"buy": [UP], "sell": [DOWN]}, "no_conditions"),
    ({"buy": {"when": {"0": UP}}, "sell": {"when": [DOWN]}}, "no_conditions"),
])
def test_anything_else_is_refused(bad, code):
    with pytest.raises(rules.BadRule) as err:
        rules.validate(bad)
    assert err.value.code == code


def test_every_kind_has_bounds_and_the_run_in_follows_the_slowest_indicator():
    for kind, params in rules.KINDS.items():
        for name, spec in params.items():
            assert spec[0] in (rules.INT, rules.NUM, rules.ONE), (kind, name)
    assert set(rules.POSITION) <= set(rules.KINDS)
    assert rules.warm_days(rules.ma_rule(50, 200)) == 205 and rules.warm_days(rules.ma_rule(5, 20)) == 25
    assert rules.warm_days(rules.PRESETS["rsi"]) == rules.warm_days(rules.PRESETS["boll"]) == 60
    assert rules.warm_days(rule([{"k": "breakout", "n": 120, "dir": "high"}], [{"k": "held_days", "n": 400}])) == 125
    assert rules.warm_days(rule([{"k": "streak", "n": 3, "dir": "down"}], [{"k": "take_profit", "pct": 5}])) == 8


# ── Indicators: the same figures as the single-stock engine ───────────────────

def test_matrix_indicators_match_the_one_stock_ones():
    cols = [walk(400, s) for s in (1, 2, 3)]
    P = np.column_stack(cols)
    r = rules.rsi(P)
    line, sig = rules.macd(P)
    lower, upper = rules.bands(P)
    for j, c in enumerate(cols):
        np.testing.assert_allclose(r[:, j], be.rsi_series(c), equal_nan=True)
        m = [a - b for a, b in zip(be.ema(list(c), 12), be.ema(list(c), 26))]
        np.testing.assert_allclose(line[:, j], m)
        np.testing.assert_allclose(sig[:, j], be.ema(m, 9))
        for i in (19, 20, 250, 399):
            win = c[i - 19: i + 1]
            assert lower[i, j] == pytest.approx(np.mean(win) - 2 * np.std(win)) and upper[i, j] == pytest.approx(np.mean(win) + 2 * np.std(win))
        assert np.isnan(lower[:19, j]).all() and np.isnan(r[:14, j]).all() and np.isfinite(r[14:, j]).all()
        np.testing.assert_allclose(rules.sma(P, 20)[19:, j], [c[i - 19: i + 1].mean() for i in range(19, 400)])
    assert np.isnan(rules.sma(P, 20)[:19]).all() and (rules.sma(P, 1) == P).all()
    flat = np.full((40, 1), 7.0)
    assert (rules.rsi(flat)[14:] == 50).all()                              # no move at all: neither bought nor sold out


# ── The built-in strategies written as rules trade exactly like the built-ins ─

@pytest.mark.parametrize("seed", [1, 2, 3, 4])
@pytest.mark.parametrize("cn", [False, True])
def test_presets_trade_like_the_built_in_strategies(seed, cn):
    c = walk(2000, seed, vol=0.03)
    d = days(len(c))
    for name, start in (("rsi", 60), ("macd", 60), ("boll", 60)):
        own = be.run(d, c, be.SIGNALS[name](c), cn, False, start)
        mine = be.run(d, c, rules.signals(c, rules.PRESETS[name], start), cn, False, start)
        assert own["total_trades"] >= 3, name
        assert mine["trades"] == own["trades"] and mine["equity"] == own["equity"], name
    for fast, slow in be.MA_PRESETS:
        own = be.run_ma(d, c, fast, slow, cn, False, slow + 5)
        mine = be.run(d, c, rules.signals(c, rules.ma_rule(fast, slow), slow + 5), cn, False, slow + 5)
        assert mine["trades"] == own["trades"] and mine["equity"] == own["equity"], (fast, slow)
        assert mine["open_trade"] == own["open_trade"]


def test_a_cross_is_one_day_and_a_side_is_every_day():
    c = np.concatenate([np.linspace(100, 60, 60), np.linspace(60, 120, 60), np.linspace(120, 80, 60)])
    cache = {}
    up = rules._static(c[:, None], UP, cache)[:, 0]
    above = rules._static(c[:, None], {**UP, "k": "ma_side", "dir": "above"}, cache)[:, 0]
    below = rules._static(c[:, None], {**UP, "k": "ma_side", "dir": "below"}, cache)[:, 0]
    down = rules._static(c[:, None], DOWN, cache)[:, 0]
    assert up.sum() == 1 and down.sum() == 1 and np.argmax(up) < np.argmax(down)
    assert list(np.where(np.array(be.sig_ma(c, 5, 20)) == 1)[0]) == list(np.where(up)[0])
    assert list(np.where(np.array(be.sig_ma(c, 5, 20)) == -1)[0]) == list(np.where(down)[0])
    assert not above[:19].any() and not below[:19].any()                    # the slow average does not exist yet
    assert (above[19:] ^ below[19:]).all() and above.sum() > 30 and below.sum() > 30
    price_over = rules._static(c[:, None], {"k": "ma_side", "fast": 1, "slow": 20, "dir": "above"}, {})[:, 0]
    assert price_over[70] and not price_over[30]                             # a window of 1 is the close itself


def test_price_conditions_read_only_the_days_before():
    c = np.array([10, 11, 12, 11, 10, 9, 9.5, 12.5, 12.4, 12.3, 12.2, 13.0, 6.0, 6.1])
    P = c[:, None]
    high = rules._static(P, {"k": "breakout", "n": 5, "dir": "high"}, {})[:, 0]
    low = rules._static(P, {"k": "breakout", "n": 5, "dir": "low"}, {})[:, 0]
    assert list(np.where(high)[0]) == [7, 11] and list(np.where(low)[0]) == [5, 12]
    up = rules._static(P, {"k": "change", "n": 2, "pct": 30, "dir": "up"}, {})[:, 0]
    down = rules._static(P, {"k": "change", "n": 1, "pct": 50, "dir": "down"}, {})[:, 0]
    assert list(np.where(up)[0]) == [7, 8] and list(np.where(down)[0]) == [12]
    falls = rules._static(P, {"k": "streak", "n": 3, "dir": "down"}, {})[:, 0]
    rises = rules._static(P, {"k": "streak", "n": 2, "dir": "up"}, {})[:, 0]
    assert list(np.where(falls)[0]) == [5, 10] and list(np.where(rises)[0]) == [2, 7]   # day 13 follows a fall


# ── The position: stops, targets, a set number of days ───────────────────────

JUMP = {"k": "change", "n": 1, "pct": 5, "dir": "up"}


def run_one(closes, sell, **kw):
    sig, held = rules.positions(np.array(closes, dtype=float), rule([JUMP], sell, **kw), 1)
    return [int(x) for x in sig[:, 0]], [bool(x) for x in held[:, 0]]


def test_a_stop_is_read_at_the_close_and_sold_the_day_after():
    #        0    1    2    3    4    5     6    7   8
    closes = [100, 100, 106, 107, 105, 100, 96, 90, 91]
    sig, held = run_one(closes, [{"k": "stop_loss", "pct": 10}])
    # the jump on day 2 buys at day 3's close (107 paid); 96 on day 6 is the first close 10% under it; sold on day 7 at 90
    assert sig == [0, 0, 1, 0, 0, 0, -1, 0, 0] and held == [False, False, False, True, True, True, True, False, False]
    d = days(len(closes))
    res = be.run(d, closes, sig, False, False, 1)
    assert res["trades"][0]["buy_date"] == d[3] and res["trades"][0]["sell_date"] == d[7]
    assert res["trades"][0]["pnl_pct"] < -15                                 # the stop said 10%: the gap took more


def test_target_trailing_stop_and_days_held():
    closes = [100, 100, 106, 107, 110, 118, 119, 113, 105, 104, 103]
    sig, _ = run_one(closes, [{"k": "take_profit", "pct": 10}])
    assert sig.index(-1) == 5                                                # 118 is the first close 10% over 107
    sig, _ = run_one(closes, [{"k": "trail_stop", "pct": 10}])
    assert sig.index(-1) == 8                                                # 105 is 10% under the 119 peak, 113 is not
    sig, held = run_one(closes, [{"k": "held_days", "n": 3}])
    assert sig.index(-1) == 5 and held[3:7] == [True, True, True, False]     # bought day 3, sold day 6: three days held
    sig, held = run_one(closes, [{"k": "held_days", "n": 1}])
    assert sig[3] == -1 and held[3:5] == [True, False]


def test_all_and_any_on_both_sides():
    closes = [100, 100, 106, 107, 110, 118, 119, 113, 105, 104, 103]
    any_ = run_one(closes, [{"k": "take_profit", "pct": 10}, {"k": "held_days", "n": 4}])[0]
    all_ = run_one(closes, [{"k": "take_profit", "pct": 10}, {"k": "held_days", "n": 4}], sell_all=True)[0]
    assert any_.index(-1) == 5 and all_.index(-1) == 6                       # the target alone; the target and four days
    never = run_one(closes, [{"k": "take_profit", "pct": 10}, {"k": "held_days", "n": 5}], sell_all=True)[0]
    assert -1 not in never                                                   # by the fifth day the price is under the target
    c = walk(600, 5, vol=0.03)
    one = rules.positions(c, rule([{"k": "rsi_side", "level": 35, "dir": "below"}], [{"k": "held_days", "n": 5}]), 60)[0]
    both = rules.positions(c, rule([{"k": "rsi_side", "level": 35, "dir": "below"},
                                    {"k": "ma_side", "fast": 1, "slow": 50, "dir": "above"}], [{"k": "held_days", "n": 5}]), 60)[0]
    either = rules.positions(c, rule([{"k": "rsi_side", "level": 35, "dir": "below"},
                                      {"k": "ma_side", "fast": 1, "slow": 50, "dir": "above"}], [{"k": "held_days", "n": 5}],
                                     buy_all=False), 60)[0]
    assert (both == 1).sum() < (one == 1).sum() < (either == 1).sum()


def test_out_of_the_market_until_the_window_and_in_from_its_first_day_when_the_rule_already_holds():
    c = np.linspace(50, 150, 400)                                            # always rising: the fast average is above
    sig, held = rules.positions(c, rules.ma_rule(5, 20), 100)
    assert not sig[:99].any() and sig[99, 0] == 1 and not held[:100].any() and held[100:].all()
    sig, held = rules.positions(c, rules.ma_rule(5, 20), 0)                  # no run-in: in as soon as the averages exist
    assert int(np.argmax(sig[:, 0] == 1)) == 19 and held[20:].all() and not held[:20].any()


def test_many_stocks_at_once_give_what_each_gives_alone():
    cols = [walk(700, s, vol=0.03) for s in range(6)]
    P = np.column_stack(cols)
    r = rule([{"k": "rsi_side", "level": 40, "dir": "below"}, {"k": "ma_side", "fast": 1, "slow": 100, "dir": "above"}],
             [{"k": "trail_stop", "pct": 8}, {"k": "take_profit", "pct": 15}, {"k": "macd_cross", "dir": "down"}])
    sig, held = rules.positions(P, r, 105)
    assert (sig == 1).sum() > 6
    for j, c in enumerate(cols):
        s1, h1 = rules.positions(c, r, 105)
        assert (s1[:, 0] == sig[:, j]).all() and (h1[:, 0] == held[:, j]).all(), j
        assert rules.signals(c, r, 105) == [int(x) for x in sig[:, j]]


# ── The money ─────────────────────────────────────────────────────────────────

def test_fast_many_agrees_with_the_engine_and_with_fast_ma():
    cols = [walk(900, s, vol=0.025) for s in (11, 12, 13)]
    P = np.column_stack(cols)                                                # what the rule reads
    C = P * np.cumprod(np.full(P.shape, 1.00008), axis=0)                    # what the money earns: a little more each day
    cash = [0.0001] * len(P)
    d = days(len(P))
    r = rule([{"k": "breakout", "n": 20, "dir": "high"}], [{"k": "breakout", "n": 10, "dir": "low"}, {"k": "stop_loss", "pct": 7}])
    sig, held = rules.positions(P, r, 60)
    fast = rules.fast_many(C, held, 60, be.FEES["us"], cash)
    for j in range(3):
        slow = be.run(d, C[:, j], [int(x) for x in sig[:, j]], False, False, 60, fee=be.FEES["us"], cash_daily=cash)
        assert slow["total_trades"] > 3
        assert fast["total_return"][j] == pytest.approx(slow["total_return"], abs=0.3)      # whole shares against fractions
        assert fast["hold_return"][j] == pytest.approx(slow["hold_return"], abs=0.01)
        assert fast["max_drawdown"][j] == pytest.approx(slow["max_drawdown"], abs=0.3)
        assert fast["time_in_market"][j] == pytest.approx(slow["time_in_market"], abs=0.2)
        assert fast["buys"][j] == slow["total_trades"] + (1 if slow["open_position"] else 0)
    for fast_n, slow_n in ((5, 20), (50, 200)):
        _, held = rules.positions(P, rules.ma_rule(fast_n, slow_n), 205)
        many = rules.fast_many(C, held, 205, be.FEES["us"], cash)
        for j in range(3):
            one = be.fast_ma(C[:, j], fast_n, slow_n, 205, be.FEES["us"], cash, signal_closes=P[:, j])
            for key in ("total_return", "hold_return", "max_drawdown", "hold_max_drawdown", "time_in_market"):
                assert many[key][j] == pytest.approx(one[key], rel=1e-9, abs=1e-9), (fast_n, key)
