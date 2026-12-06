"""
The engine behind the strategy back-test page (routers/backtest.py). Pure numpy, so it can be tested without the
data feeds.

Rules of the simulation, the same for every strategy:
  - A signal is read from a day's CLOSE and traded at the NEXT day's close. (Until 2026-12-02 it traded at the same
    close that produced the signal: a price nobody could have traded on yet, which flattered every result.)
  - The price a rule READS and the price the money EARNS can be two series. A rule is stated on the price a chart
    shows ("the 50-day average crosses the 200-day one", "RSI under 30"): the quoted close, adjusted for splits
    only. What the position earns includes dividends. So the callers pass `signal_closes` (quoted closes) next to
    `closes` (total-return closes) where they have both (US stocks). A mark on the K-line chart, a moving-average
    alert and a back-test trade then all mean the same crossing. (Until 2026-12-05 the rules read the total-return
    series: on a stock with a large dividend every 50/200 crossing came days or weeks away from the one on the chart.)
  - The indicators are the textbook ones, the same the K-line view draws (frontend .../quotepage/kline.js): RSI with
    Wilder's smoothing over 14 days, MACD 12/26/9 from exponential averages started on the first close, Bollinger
    bands from the 20-day average and two population standard deviations of those 20 closes.
  - All the cash goes in on a buy, everything is sold on a sell; fees are charged on both sides.
  - A-shares: T+1 (what is bought cannot be sold the same day).
  - Idle cash earns the cash rate when one is given (US: the 3-month Treasury bill, services/rates.py).
  - Optional short side for the crossover: on a sell signal the same amount is also sold short and bought back on the
    next buy signal; borrowing the shares costs BORROW_ANNUAL a year.
  - The back-test window starts after a warm-up stretch, so averages are already formed on its first day. A moving-
    average strategy that is already in its "fast above slow" state on that day starts invested: the rule is "hold
    while the fast average is above the slow one", not "wait for the next crossing".
Next to the strategy the result always carries buying the same stock on the first day and holding it: that, not an
index, is what a timing rule has to beat.

ma_grid() runs the crossover for a grid of window pairs and then does the honest experiment: pick the pair that
did best on the first half of the window, and see what it did on the second half.
"""
import numpy as np

INIT = 1_000_000.0
MA_PRESETS = ((5, 20), (10, 50), (20, 60), (50, 200))
GRID_FAST = (5, 10, 20, 30, 50)
GRID_SLOW = (20, 50, 100, 150, 200)


def ema(data: list, span: int) -> list:
    k = 2 / (span + 1)
    out = [data[0]]
    for x in data[1:]:
        out.append(x * k + out[-1] * (1 - k))
    return out


def rsi_series(closes, period: int = 14) -> np.ndarray:
    """Wilder's RSI for every day, NaN until `period` daily changes exist: the average gain against the average loss,
    each smoothed by (period - 1) / period. 100 with no losses, 0 with no gains, 50 when the price has not moved."""
    c = np.asarray(closes, dtype=float)
    out = np.full(len(c), np.nan)
    if len(c) <= period:
        return out
    d = np.diff(c)
    gain, loss = np.where(d > 0, d, 0.0), np.where(d < 0, -d, 0.0)

    def value(g, l):
        return 50.0 if g == 0 and l == 0 else 100.0 if l == 0 else 100 - 100 / (1 + g / l)

    g, l = float(gain[:period].mean()), float(loss[:period].mean())
    out[period] = value(g, l)
    for i in range(period + 1, len(c)):
        g = (g * (period - 1) + gain[i - 1]) / period
        l = (l * (period - 1) + loss[i - 1]) / period
        out[i] = value(g, l)
    return out


# ── Signals: +1 buy / -1 sell / 0 nothing, read from each day's close ──────────

def ma_state(closes, fast: int = 5, slow: int = 20) -> np.ndarray:
    """+1 where the fast average is above the slow one, -1 where below, 0 before the slow average exists."""
    c = np.asarray(closes, dtype=float)
    out = np.zeros(len(c), dtype=int)
    if len(c) < slow:
        return out
    cs = np.concatenate([[0.0], np.cumsum(c)])
    f = (cs[fast:] - cs[:-fast]) / fast                # f[k] = mean of c[k : k+fast], ends at day k+fast-1
    s = (cs[slow:] - cs[:-slow]) / slow
    i = np.arange(slow - 1, len(c))
    diff = f[i - fast + 1] - s[i - slow + 1]
    out[i] = np.where(diff > 0, 1, -1)
    return out


def sig_ma(closes, fast: int = 5, slow: int = 20) -> list:
    st = ma_state(closes, fast, slow)
    out = [0] * len(st)
    for i in range(1, len(st)):
        if st[i] == 1 and st[i - 1] == -1:
            out[i] = 1
        elif st[i] == -1 and st[i - 1] == 1:
            out[i] = -1
    return out


def sig_rsi(closes, period: int = 14) -> list:
    """Buy on the day RSI falls under 30, sell on the day it rises over 70."""
    r = rsi_series(closes, period)
    out = [0] * len(r)
    for i in range(period + 1, len(r)):
        if r[i] < 30 <= r[i - 1]:
            out[i] = 1
        elif r[i] > 70 >= r[i - 1]:
            out[i] = -1
    return out


def sig_macd(closes) -> list:
    n = len(closes)
    if n < 35:
        return [0] * n
    macd = [a - b for a, b in zip(ema(list(closes), 12), ema(list(closes), 26))]
    sig = ema(macd, 9)
    out = [0] * n
    for i in range(1, n):
        if macd[i] > sig[i] and macd[i - 1] <= sig[i - 1]:
            out[i] = 1
        elif macd[i] < sig[i] and macd[i - 1] >= sig[i - 1]:
            out[i] = -1
    return out


def sig_boll(closes, period: int = 20, k: float = 2.0) -> list:
    """Buy on a close at or under the lower band, sell on a close at or over the upper one. The bands of a day
    are built from that day's close and the period - 1 before it."""
    n = len(closes)
    out = [0] * n
    for i in range(period - 1, n):
        win = closes[i - period + 1: i + 1]
        mid, std = np.mean(win), np.std(win)
        if closes[i] <= mid - k * std:
            out[i] = 1
        elif closes[i] >= mid + k * std:
            out[i] = -1
    return out


SIGNALS = {"ma": sig_ma, "rsi": sig_rsi, "macd": sig_macd, "boll": sig_boll}


# ── The simulation ────────────────────────────────────────────────────────────

# (buy, sell) as a share of the traded value
FEES = {
    "us": (0.001, 0.001),
    "cn": (0.0003, 0.0013),          # stamp duty on selling
    "cn_fund": (0.0003, 0.0003),     # exchange-traded funds pay no stamp duty
    "hk": (0.002, 0.002),            # 0.1% stamp duty each way plus commission and levies
    "jp": (0.001, 0.001),
}
BORROW_ANNUAL = 0.01                 # what borrowing shares to sell short costs a year (easy-to-borrow large caps)


def fees(is_cn: bool, fund: bool = False):
    """(buy, sell) for the two original cases. A-shares pay stamp duty on selling; funds do not."""
    return FEES["cn_fund" if fund else "cn"] if is_cn else FEES["us"]


def _drawdown(values) -> float:
    v = np.asarray(values, dtype=float)
    return float(np.max(1 - v / np.maximum.accumulate(v))) if len(v) else 0.0


def run(dates, closes, signals, is_cn: bool, fund: bool = False, start: int = 0, invested_at_start: bool = False, *,
        fee=None, t_plus_one=None, cash_daily=None, allow_short: bool = False, short_at_start: bool = False,
        borrow_annual: float = BORROW_ANNUAL) -> dict:
    """Trade `signals` (aligned with closes) one day late, over closes[start:].
    invested_at_start / short_at_start: open on the first day of the window (a moving-average rule already in that
    state). fee: (buy, sell), default by market. cash_daily: what cash earns each day (aligned with dates); None = 0.
    allow_short: a sell signal also opens a short position of the same size (closed by the next buy signal); the
    borrowed shares cost `borrow_annual` a year. A short that loses the whole account is closed and trading stops."""
    n_all = len(closes)
    orders = [0] + list(signals[:-1])                  # the order placed on day i comes from day i-1's close
    cash_daily = list(cash_daily[start:]) if cash_daily is not None else None
    dates, closes, orders = list(dates[start:]), [float(c) for c in closes[start:]], orders[start:]
    if orders and orders[0] == 0:
        orders[0] = 1 if invested_at_start else -1 if (short_at_start and allow_short) else 0
    n = len(closes)
    fee_buy, fee_sell = fee if fee is not None else fees(is_cn, fund)
    t1 = is_cn if t_plus_one is None else t_plus_one
    cash, shares = INIT, 0                             # shares < 0: sold short
    entry_price, entry_date, entry_idx, entry_equity = 0.0, "", -1, INIT
    trades, equity, days_long, days_short, wiped = [], [0.0] * n, 0, 0, False

    def close_position(i, price):
        nonlocal cash, shares
        side = "long" if shares > 0 else "short"
        cash += shares * price * (1 - fee_sell) if shares > 0 else shares * price * (1 + fee_buy)   # shares < 0: pay to buy back
        value = cash
        trades.append({"side": side, "buy_date": entry_date, "buy_price": round(entry_price, 4), "sell_date": dates[i],
                       "sell_price": round(price, 4), "pnl": round(value - entry_equity, 2),
                       "pnl_pct": round((value / entry_equity - 1) * 100, 2), "win": value > entry_equity})
        shares = 0

    for i in range(n):
        price, order = closes[i], orders[i]
        if i > 0:
            if cash > 0 and cash_daily is not None:
                cash *= 1 + cash_daily[i]              # interest on idle cash (also on a short sale's proceeds)
            if shares < 0:
                cash -= -shares * price * borrow_annual / 252
        if not wiped and shares < 0 and cash + shares * price <= 0:      # the short lost everything
            shares, cash, wiped = 0, 0.0, True
            trades.append({"side": "short", "buy_date": entry_date, "buy_price": round(entry_price, 4), "sell_date": dates[i],
                           "sell_price": round(price, 4), "pnl": round(-entry_equity, 2), "pnl_pct": -100.0, "win": False})
        if not wiped:
            if order == 1:
                if shares < 0:
                    close_position(i, price)
                if shares == 0 and cash > price:
                    size = int(cash / (price * (1 + fee_buy)))
                    if size > 0:
                        entry_equity = cash
                        cash -= size * price * (1 + fee_buy)
                        shares, entry_price, entry_date, entry_idx = size, price, dates[i], i
            elif order == -1:
                if shares > 0 and not (t1 and i == entry_idx):           # T+1 for A-shares
                    close_position(i, price)
                if allow_short and shares == 0 and cash > price:
                    size = int(cash / (price * (1 + fee_sell)))
                    if size > 0:
                        entry_equity = cash
                        cash += size * price * (1 - fee_sell)
                        shares, entry_price, entry_date, entry_idx = -size, price, dates[i], i
        equity[i] = cash + shares * price
        days_long += shares > 0
        days_short += shares < 0

    final = equity[-1] if n else INIT
    n_years = n / 252
    eq = np.array(equity, dtype=float)
    with np.errstate(all="ignore"):
        daily = np.diff(eq) / eq[:-1] if n > 1 else np.array([0.0])
    daily = np.nan_to_num(daily, nan=0.0, posinf=0.0, neginf=0.0)
    excess = daily - np.asarray(cash_daily[1:]) if cash_daily is not None and n > 1 else daily
    std = float(np.std(excess))
    hold = [INIT / (1 + fee_buy) * c / closes[0] for c in closes] if n else []      # bought on day one and held
    wins = [t for t in trades if t["win"]]
    return {
        "equity": [round(v, 2) for v in equity], "trades": trades,
        "total_return": round((final - INIT) / INIT * 100, 2),
        "cagr": round(((final / INIT) ** (1 / n_years) - 1) * 100, 2) if n_years > 0 and final > 0 else (-100.0 if n_years > 0 else 0),
        "max_drawdown": round(_drawdown(eq) * 100, 2),
        "sharpe": round(float(np.mean(excess) / std * np.sqrt(252)), 2) if std > 1e-9 else 0.0,
        "win_rate": round(len(wins) / len(trades) * 100, 2) if trades else 0.0,
        "total_trades": len(trades), "open_position": bool(shares != 0), "wiped_out": wiped,
        # the position still held on the last day: it has an entry and no exit yet, so it is not among the trades
        "open_trade": {"side": "long" if shares > 0 else "short", "buy_date": entry_date,
                       "buy_price": round(entry_price, 4)} if shares != 0 else None,
        "time_in_market": round((days_long + days_short) / n * 100, 1) if n else 0.0,
        "time_short": round(days_short / n * 100, 1) if n else 0.0,
        "hold_equity": [round(v, 2) for v in hold],
        "hold_return": round((hold[-1] / INIT - 1) * 100, 2) if hold else None,
        "hold_max_drawdown": round(_drawdown(hold) * 100, 2) if hold else None,
        "warmup_days": start, "bars_loaded": n_all,
    }


def run_ma(dates, closes, fast: int, slow: int, is_cn: bool, fund: bool = False, start: int = 0, *,
           signal_closes=None, **kw) -> dict:
    """The crossover. The averages are read from `signal_closes` (the quoted closes) when given, else from `closes`."""
    seen = closes if signal_closes is None else signal_closes
    st = ma_state(seen, fast, slow)
    before = st[start - 1] if start > 0 else 0
    return run(dates, closes, sig_ma(seen, fast, slow), is_cn, fund, start,
               invested_at_start=before == 1, short_at_start=before == -1, **kw)


def fast_ma(closes, fast: int, slow: int, start: int, fee=FEES["us"], cash_daily=None, signal_closes=None) -> dict:
    """The long-or-cash crossover as one vector computation (no share rounding), for running it on hundreds of stocks
    (services/strategy_evidence.py). Same rules as run_ma: the position after day k's close is the average's state at
    day k-1, and the averages are read from `signal_closes` when given. Returns percent figures; tests check it
    against run_ma."""
    c = np.asarray(closes, dtype=float)
    st = ma_state(c if signal_closes is None else np.asarray(signal_closes, dtype=float), fast, slow)
    w = c[start:]
    n = len(w)
    prev = np.concatenate([[st[start - 1] if start > 0 else 0], st[start: start + n - 1]])
    inp = prev == 1                                            # invested after the close of window day k
    r = w[1:] / w[:-1] - 1
    idle = np.asarray(cash_daily[start + 1: start + n], dtype=float) if cash_daily is not None else np.zeros(n - 1)
    growth = np.where(inp[:-1], 1 + r, 1 + idle)
    was = np.concatenate([[False], inp[:-1]])
    cost = np.where(inp & ~was, 1 / (1 + fee[0]), 1.0) * np.where(~inp & was, 1 - fee[1], 1.0)
    eq = np.cumprod(np.concatenate([[1.0], growth]) * cost)
    hold = w / w[0] / (1 + fee[0])
    return {"total_return": float((eq[-1] - 1) * 100), "max_drawdown": float(_drawdown(eq) * 100),
            "hold_return": float((hold[-1] - 1) * 100), "hold_max_drawdown": float(_drawdown(hold) * 100),
            "time_in_market": float(inp.mean() * 100), "switches": int((inp != was).sum())}


def ma_grid(dates, closes, is_cn: bool, fund: bool = False, start: int = 0, **kw) -> dict:
    """Every (fast, slow) pair of the grid on closes[start:], and the first-half / second-half experiment."""
    n = len(closes) - start
    mid = start + n // 2
    cash = kw.pop("cash_daily", None)
    seen = kw.pop("signal_closes", None)                   # the quoted closes the averages are read from, if any
    cells = []
    for fast in GRID_FAST:
        for slow in GRID_SLOW:
            if fast >= slow or slow > start + 1:           # the slow average must exist before the window starts
                continue
            whole = run_ma(dates, closes, fast, slow, is_cn, fund, start, cash_daily=cash, signal_closes=seen, **kw)
            first = run_ma(dates[:mid], closes[:mid], fast, slow, is_cn, fund, start,
                           cash_daily=None if cash is None else cash[:mid],
                           signal_closes=None if seen is None else seen[:mid], **kw)
            second = run_ma(dates, closes, fast, slow, is_cn, fund, mid, cash_daily=cash, signal_closes=seen, **kw)
            cells.append({"fast": fast, "slow": slow, "total_return": whole["total_return"], "max_drawdown": whole["max_drawdown"],
                          "trades": whole["total_trades"], "time_in_market": whole["time_in_market"],
                          "first_half": first["total_return"], "second_half": second["total_return"]})
    if not cells:
        return {"cells": [], "bars": n}
    base = run(dates, closes, [0] * len(closes), is_cn, fund, start, **kw)
    hold_first = run(dates[:mid], closes[:mid], [0] * mid, is_cn, fund, start, **kw)["hold_return"]
    hold_second = run(dates, closes, [0] * len(closes), is_cn, fund, mid, **kw)["hold_return"]
    best = max(cells, key=lambda c: c["first_half"])
    second = sorted(c["second_half"] for c in cells)
    return {
        "cells": cells, "bars": n, "from": dates[start], "to": dates[-1], "split": dates[mid],
        "hold_return": base["hold_return"], "hold_max_drawdown": base["hold_max_drawdown"],
        "beat_hold": sum(1 for c in cells if c["total_return"] > base["hold_return"]),
        "spread": {"best": max(c["total_return"] for c in cells), "worst": min(c["total_return"] for c in cells)},
        "walk_forward": {"fast": best["fast"], "slow": best["slow"], "first_half": best["first_half"],
                         "second_half": best["second_half"], "hold_first": hold_first, "hold_second": hold_second,
                         "median_second": second[len(second) // 2],
                         "rank_second": 1 + sum(1 for c in cells if c["second_half"] > best["second_half"]), "of": len(cells)},
    }
