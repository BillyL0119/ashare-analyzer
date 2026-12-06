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


def test_idle_cash_earns_interest_and_sharpe_is_measured_against_it():
    dates = [f"d{i}" for i in range(253)]
    flat = [10.0] * 253
    daily = [(1.05) ** (1 / 252) - 1] * 253                              # 5% a year
    out = be.run(dates, flat, [0] * 253, False, cash_daily=daily)        # never invested: a year of interest
    assert abs(out["total_return"] - 5.0) < 0.05 and out["sharpe"] == 0.0
    assert be.run(dates, flat, [0] * 253, False)["total_return"] == 0.0  # no rate given: cash earns nothing
    invested = be.run(dates, flat, [1] + [0] * 252, False, cash_daily=daily)
    assert invested["total_return"] < 0                                  # fully invested in a flat stock: only the fee


def test_short_side_of_the_crossover():
    dates = [f"d{i}" for i in range(8)]
    falls = [100.0, 100.0, 90.0, 80.0, 70.0, 70.0, 70.0, 70.0]
    long_only = be.run(dates, falls, [-1, 0, 0, 0, 1, 0, 0, 0], False)
    assert long_only["total_trades"] == 0 and long_only["time_short"] == 0.0     # the sell signal does nothing; it buys at d5
    assert long_only["open_position"] and abs(long_only["total_return"] + 0.1) < 0.01
    short = be.run(dates, falls, [-1, 0, 0, 0, 1, 0, 0, 0], False, allow_short=True)
    t = short["trades"][0]                                               # sold short at d1 (100), bought back at d5 (70)
    assert (t["side"], t["buy_date"], t["sell_date"]) == ("short", "d1", "d5") and 29 < t["pnl_pct"] < 30
    assert short["open_position"] and short["time_short"] == 50.0        # then long from d5 on the same buy signal
    costly = be.run(dates, falls, [-1, 0, 0, 0, 1, 0, 0, 0], False, allow_short=True, borrow_annual=5.0)
    assert costly["trades"][0]["pnl_pct"] < t["pnl_pct"] - 5             # the borrowing fee comes off
    rockets = [10.0, 10.0, 15.0, 25.0, 40.0, 40.0]                       # a short that more than doubles against you
    bust = be.run([f"d{i}" for i in range(6)], rockets, [-1, 0, 0, 0, 0, 0], False, allow_short=True)
    assert bust["wiped_out"] and bust["equity"][-1] == 0 and bust["trades"][-1]["pnl_pct"] == -100.0
    assert bust["cagr"] == -100.0 and bust["max_drawdown"] == 100.0
    # A-shares: a sell signal never opens a short unless asked, and markets differ in fees
    assert be.FEES["hk"][0] > be.FEES["us"][0] > be.FEES["cn"][0]
    hk = be.run(dates, [10.0] * 8, [1, 0, -1, 0, 0, 0, 0, 0], False, fee=be.FEES["hk"])
    us = be.run(dates, [10.0] * 8, [1, 0, -1, 0, 0, 0, 0, 0], False)
    assert hk["trades"][0]["pnl"] < us["trades"][0]["pnl"] < 0


def test_ma_state_at_the_start_opens_long_or_short():
    down = list(np.linspace(30, 10, 300))
    dates = [f"d{i}" for i in range(300)]
    flat = be.run_ma(dates, down, 5, 20, False, start=100)
    assert flat["total_trades"] == 0 and flat["total_return"] == 0.0 and flat["time_in_market"] == 0.0
    short = be.run_ma(dates, down, 5, 20, False, start=100, allow_short=True)
    assert short["time_short"] == 100.0 and short["total_return"] > 20 and short["open_position"]


def test_vector_crossover_matches_the_share_by_share_engine():
    rng = np.random.default_rng(11)
    for seed, (fast, slow), start in ((1, (5, 20), 60), (2, (50, 200), 240), (3, (20, 60), 100), (4, (10, 50), 0)):
        rng = np.random.default_rng(seed)
        closes = list(80 * np.exp(np.cumsum(rng.standard_normal(1500) * 0.016 + 0.0002)))
        dates = [f"d{i:04d}" for i in range(1500)]
        cash = [0.00015] * 1500
        slow_run = be.run_ma(dates, closes, fast, slow, False, start=start, cash_daily=cash)
        quick = be.fast_ma(closes, fast, slow, start, be.FEES["us"], cash)
        assert abs(quick["total_return"] - slow_run["total_return"]) < 0.15, (fast, slow, quick["total_return"], slow_run["total_return"])
        assert abs(quick["max_drawdown"] - slow_run["max_drawdown"]) < 0.15
        assert abs(quick["hold_return"] - slow_run["hold_return"]) < 0.01
        assert abs(quick["time_in_market"] - slow_run["time_in_market"]) < 0.2


# ── The indicators are the ones the K-line view draws (frontend/src/components/quotepage/kline.js) ──

def test_rsi_is_wilders():
    # The same closes and expectations as kline.test.js, so the chart's line and the back-test's rule cannot drift apart
    closes = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28,
              46.00, 46.03, 46.41, 46.22, 45.64]
    r = be.rsi_series(closes)
    assert np.isnan(r[13]) and abs(r[14] - 70.46) < 0.01 and abs(r[15] - 66.25) < 0.01 and abs(r[16] - 66.48) < 0.01
    d = np.diff(closes[:15])
    assert abs(r[14] - (100 - 100 / (1 + d[d > 0].sum() / -d[d < 0].sum()))) < 1e-9          # straight from the definition
    assert be.rsi_series(list(range(10, 40)))[-1] == 100.0 and be.rsi_series(list(range(100, 70, -1)))[-1] == 0.0
    assert be.rsi_series([5.0] * 30)[-1] == 50.0 and np.isnan(be.rsi_series([1, 2, 3])).all()


def test_rsi_rule_buys_under_30_and_sells_over_70():
    closes = [100.0] * 15 + [99.0, 98.0, 97.0, 96.0, 95.0] + [96.0 + 1.5 * i for i in range(30)]
    r, sig = be.rsi_series(closes), be.sig_rsi(closes)
    buys, sells = [i for i, s in enumerate(sig) if s == 1], [i for i, s in enumerate(sig) if s == -1]
    assert buys and all(r[i] < 30 <= r[i - 1] for i in buys)
    assert sells and all(r[i] > 70 >= r[i - 1] for i in sells)
    assert buys[0] < sells[0]
    assert sum(1 for i in range(15, len(closes)) if r[i] < 30 <= r[i - 1]) == len(buys)       # every crossing, nothing else


def test_bollinger_bands_use_twenty_closes():
    closes = [100.0] * 19 + [90.0] + [100.0] * 5
    sig = be.sig_boll(closes)
    # day 19: the 20 closes are 19 x 100 and one 90 -> mean 99.5, deviation 2.18, lower band 95.14: a close of 90 is under it
    assert sig[19] == 1 and sig[:19] == [0] * 19
    win = np.array(closes[1:21])                                  # day 20 looks at days 1..20 only
    assert sig[20] == (-1 if closes[20] >= win.mean() + 2 * win.std() else 0)
    assert be.sig_boll([50.0] * 40) == [1] * 0 + [0] * 19 + [1] * 21     # no width: every close sits on both bands, the buy comes first


def test_macd_rule_matches_its_lines():
    rng = np.random.default_rng(5)
    closes = list(60 * np.exp(np.cumsum(rng.standard_normal(400) * 0.02)))
    line = np.array(be.ema(closes, 12)) - np.array(be.ema(closes, 26))
    signal = np.array(be.ema(list(line), 9))
    sig = be.sig_macd(closes)
    for i in range(1, 400):
        want = 1 if line[i] > signal[i] and line[i - 1] <= signal[i - 1] else -1 if line[i] < signal[i] and line[i - 1] >= signal[i - 1] else 0
        assert sig[i] == want


def test_a_rule_reads_the_quoted_closes_and_the_money_earns_the_total_return():
    n = 400
    dates = [f"d{i:04d}" for i in range(n)]
    quoted = [100.0 - 0.1 * i for i in range(200)] + [80.0 + 0.2 * i for i in range(200)]     # falls, then rises: one cross up
    paid = [100.0 * 1.001 ** i for i in range(n)]                                              # with dividends it only rises
    own = be.run_ma(dates, paid, 5, 20, False, start=60)
    assert own["total_trades"] == 0 and own["time_in_market"] == 100.0                         # read from itself: always invested
    r = be.run_ma(dates, paid, 5, 20, False, start=60, signal_closes=quoted)
    cross = next(i for i, s in enumerate(be.sig_ma(quoted, 5, 20)) if s == 1)
    assert r["open_trade"] == {"side": "long", "buy_date": dates[cross + 1], "buy_price": round(paid[cross + 1], 4)}
    assert r["open_position"] and r["total_trades"] == 0
    assert r["time_in_market"] == round((n - cross - 1) / (n - 60) * 100, 1)
    assert abs(r["total_return"] - ((paid[-1] / paid[cross + 1]) / 1.001 - 1) * 100) < 0.05    # earned on the total-return price
    quick = be.fast_ma(paid, 5, 20, 60, be.FEES["us"], None, signal_closes=quoted)
    assert abs(quick["total_return"] - r["total_return"]) < 0.05 and abs(quick["time_in_market"] - r["time_in_market"]) < 0.2
    grid = be.ma_grid(dates, paid, False, start=201, signal_closes=quoted)
    assert grid["cells"] and all(c["trades"] == 0 for c in grid["cells"])                      # the grid passes the quoted closes on
    flat = be.run(dates, paid, [0] * n, False)
    assert flat["open_trade"] is None
