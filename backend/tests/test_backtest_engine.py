"""The strategy back-test engine (services/backtest_engine.py): next-day trading, buy-and-hold, the MA grid."""
import numpy as np

from services import backtest_engine as be


def test_a_signal_trades_at_the_next_days_close():
    dates = [f"d{i}" for i in range(6)]
    closes = [10.0, 10.0, 12.0, 12.0, 9.0, 9.0]
    r = be.run(dates, closes, [0, 1, 0, -1, 0, 0], False)       # buy signal at d1's close, sell signal at d3's
    t = r["trades"][0]
    assert (t["buy_date"], t["buy_price"], t["sell_date"], t["sell_price"]) == ("d2", 12.0, "d4", 9.0)
    assert r["total_return"] < -24                               # bought at 12, sold at 9: the old same-close rule showed +20%
    assert r["time_in_market"] == round(2 / 6 * 100, 1) and not r["open_position"]
    assert r["hold_return"] == round((9 / 10 / 1.001 - 1) * 100, 2) and r["hold_max_drawdown"] == 25.0
    late = be.run(dates, closes, [0, 0, 0, 0, 0, 1], False)      # a signal on the last day is never traded
    assert late["total_trades"] == 0 and late["equity"][-1] == be.INIT


def test_a_share_rules_fees_and_t_plus_one():
    dates = ["d1", "d2", "d3", "d4", "d5"]
    stock = be.run(dates, [10.0] * 5, [1, 0, -1, 0, 0], True)
    fund = be.run(dates, [10.0] * 5, [1, 0, -1, 0, 0], True, fund=True)
    assert stock["trades"][0]["pnl"] < fund["trades"][0]["pnl"] < 0      # fees only; a fund pays no stamp duty
    quick = be.run(dates, [10.0] * 5, [1, -1, 0, 0, 0], True)             # orders land on d2 and d3: a day apart, allowed
    assert quick["trades"][0]["buy_date"] == "d2" and quick["trades"][0]["sell_date"] == "d3"


def test_moving_average_state_and_start():
    up = list(np.linspace(10, 30, 300))
    st = be.ma_state(up, 5, 20)
    assert list(st[:19]) == [0] * 19 and set(st[19:]) == {1}             # a steady rise: fast above slow once both exist
    assert sum(abs(x) for x in be.sig_ma(up, 5, 20)) == 0                # never crosses
    dates = [f"d{i}" for i in range(300)]
    r = be.run_ma(dates, up, 5, 20, False, start=100)                    # already "above" when the window opens: invested
    assert r["time_in_market"] == 100.0 and r["warmup_days"] == 100 and len(r["equity"]) == 200
    assert abs(r["total_return"] - r["hold_return"]) < 0.3
    vee = list(np.linspace(30, 10, 150)) + list(np.linspace(10, 30, 150))
    r = be.run_ma(dates, vee, 5, 20, False, start=50)                    # falling at first: stays out, buys after the turn
    assert r["total_return"] > 100 > r["hold_return"] > 0 and r["open_position"]   # bought near the low, not at 23
    assert r["equity"][80] == be.INIT


def test_grid_and_the_two_halves():
    rng = np.random.default_rng(3)
    closes = list(50 * np.exp(np.cumsum(rng.standard_normal(1500) * 0.015)))
    dates = [f"d{i:04d}" for i in range(1500)]
    g = be.ma_grid(dates, closes, False, start=240)
    assert len(g["cells"]) == 21 and g["bars"] == 1260                   # every fast < slow pair of the grid
    assert all(type(c["total_return"]) is float for c in g["cells"])
    wf = g["walk_forward"]
    best_first = max(c["first_half"] for c in g["cells"])
    assert wf["first_half"] == best_first and 1 <= wf["rank_second"] <= wf["of"] == 21
    assert g["spread"]["best"] >= g["spread"]["worst"] and 0 <= g["beat_hold"] <= 21
    short = be.ma_grid(dates[:400], closes[:400], False, start=60)       # too little warm-up for the long averages
    assert {c["slow"] for c in short["cells"]} == {20, 50}
    assert be.ma_grid(dates[:300], closes[:300], False, start=0)["cells"] == []
