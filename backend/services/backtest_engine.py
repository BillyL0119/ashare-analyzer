"""
The engine behind the strategy back-test page (routers/backtest.py). Pure numpy, so it can be tested without the
data feeds.

Rules of the simulation, the same for every strategy:
  - A signal is read from a day's CLOSE and traded at the NEXT day's close. (Until 2026-12-02 it traded at the same
    close that produced the signal: a price nobody could have traded on yet, which flattered every result.)
  - All the cash goes in on a buy, everything is sold on a sell; fees are charged on both sides.
  - A-shares: T+1 (what is bought cannot be sold the same day).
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


def rsi_at(arr: np.ndarray, idx: int, period: int = 14) -> float:
    if idx < period:
        return 50.0
    delta = np.diff(arr[idx - period: idx + 1])
    ag = np.where(delta > 0, delta, 0.0).mean()
    al = np.where(delta < 0, -delta, 0.0).mean()
    return 100.0 if al == 0 else float(100 - 100 / (1 + ag / al))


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


def sig_rsi(closes) -> list:
    n = len(closes)
    arr = np.array(closes, dtype=float)
    out = [0] * n
    for i in range(16, n):
        r, rp = rsi_at(arr, i), rsi_at(arr, i - 1)
        if r < 30 and rp >= 30:
            out[i] = 1
        elif r > 70 and rp <= 70:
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
    n = len(closes)
    out = [0] * n
    for i in range(period, n):
        win = closes[i - period: i + 1]
        mid, std = np.mean(win), np.std(win)
        if closes[i] <= mid - k * std:
            out[i] = 1
        elif closes[i] >= mid + k * std:
            out[i] = -1
    return out


SIGNALS = {"ma": sig_ma, "rsi": sig_rsi, "macd": sig_macd, "boll": sig_boll}


# ── The simulation ────────────────────────────────────────────────────────────

def fees(is_cn: bool, fund: bool = False):
    """(buy, sell) as a share of the traded value. A-shares pay stamp duty on selling; funds do not."""
    return (0.0003, 0.0003 if fund else 0.0013) if is_cn else (0.001, 0.001)


def _drawdown(values) -> float:
    v = np.asarray(values, dtype=float)
    return float(np.max(1 - v / np.maximum.accumulate(v))) if len(v) else 0.0


def run(dates, closes, signals, is_cn: bool, fund: bool = False, start: int = 0, invested_at_start: bool = False) -> dict:
    """Trade `signals` (aligned with closes) one day late, over closes[start:]. invested_at_start: buy on the first
    day of the window (a moving-average rule already in its "above" state)."""
    n_all = len(closes)
    orders = [0] + list(signals[:-1])                  # the order placed on day i comes from day i-1's close
    dates, closes, orders = list(dates[start:]), [float(c) for c in closes[start:]], orders[start:]
    if invested_at_start and orders and orders[0] == 0:
        orders[0] = 1
    n = len(closes)
    fee_buy, fee_sell = fees(is_cn, fund)
    cash, shares = INIT, 0
    in_pos, buy_price, buy_date, buy_idx = False, 0.0, "", -1
    trades, equity, days_in = [], [0.0] * n, 0

    for i in range(n):
        price, order = closes[i], orders[i]
        if order == 1 and not in_pos and cash > price:
            max_sh = int(cash / (price * (1 + fee_buy)))
            if max_sh > 0:
                cash -= max_sh * price * (1 + fee_buy)
                shares, in_pos = max_sh, True
                buy_price, buy_date, buy_idx = price, dates[i], i
        elif order == -1 and in_pos and not (is_cn and i == buy_idx):          # T+1 for A-shares
            proceeds = shares * price * (1 - fee_sell)
            pnl = proceeds - shares * buy_price * (1 + fee_buy)
            cash += proceeds
            trades.append({"buy_date": buy_date, "buy_price": round(buy_price, 4), "sell_date": dates[i],
                           "sell_price": round(price, 4), "pnl": round(pnl, 2),
                           "pnl_pct": round((price - buy_price) / buy_price * 100, 2), "win": pnl > 0})
            shares, in_pos = 0, False
        equity[i] = cash + shares * price
        days_in += in_pos

    final = equity[-1] if n else INIT
    n_years = n / 252
    eq = np.array(equity, dtype=float)
    daily = np.diff(eq) / eq[:-1] if n > 1 else np.array([0.0])
    std = float(np.std(daily))
    hold = [INIT / (1 + fee_buy) * c / closes[0] for c in closes] if n else []      # bought on day one and held
    wins = [t for t in trades if t["win"]]
    return {
        "equity": [round(v, 2) for v in equity], "trades": trades,
        "total_return": round((final - INIT) / INIT * 100, 2),
        "cagr": round(((final / INIT) ** (1 / n_years) - 1) * 100, 2) if n_years > 0 and final > 0 else 0,
        "max_drawdown": round(_drawdown(eq) * 100, 2),
        "sharpe": round(float(np.mean(daily) / std * np.sqrt(252)), 2) if std > 0 else 0.0,
        "win_rate": round(len(wins) / len(trades) * 100, 2) if trades else 0.0,
        "total_trades": len(trades), "open_position": bool(in_pos),
        "time_in_market": round(days_in / n * 100, 1) if n else 0.0,
        "hold_equity": [round(v, 2) for v in hold],
        "hold_return": round((hold[-1] / INIT - 1) * 100, 2) if hold else None,
        "hold_max_drawdown": round(_drawdown(hold) * 100, 2) if hold else None,
        "warmup_days": start, "bars_loaded": n_all,
    }


def run_ma(dates, closes, fast: int, slow: int, is_cn: bool, fund: bool = False, start: int = 0) -> dict:
    st = ma_state(closes, fast, slow)
    return run(dates, closes, sig_ma(closes, fast, slow), is_cn, fund, start,
               invested_at_start=start > 0 and st[start - 1] == 1)


def ma_grid(dates, closes, is_cn: bool, fund: bool = False, start: int = 0) -> dict:
    """Every (fast, slow) pair of the grid on closes[start:], and the first-half / second-half experiment."""
    n = len(closes) - start
    mid = start + n // 2
    cells = []
    for fast in GRID_FAST:
        for slow in GRID_SLOW:
            if fast >= slow or slow > start + 1:           # the slow average must exist before the window starts
                continue
            whole = run_ma(dates, closes, fast, slow, is_cn, fund, start)
            first = run_ma(dates[:mid], closes[:mid], fast, slow, is_cn, fund, start)
            second = run_ma(dates, closes, fast, slow, is_cn, fund, mid)
            cells.append({"fast": fast, "slow": slow, "total_return": whole["total_return"], "max_drawdown": whole["max_drawdown"],
                          "trades": whole["total_trades"], "time_in_market": whole["time_in_market"],
                          "first_half": first["total_return"], "second_half": second["total_return"]})
    if not cells:
        return {"cells": [], "bars": n}
    base = run(dates, closes, [0] * len(closes), is_cn, fund, start)
    hold_first = run(dates[:mid], closes[:mid], [0] * mid, is_cn, fund, start)["hold_return"]
    hold_second = run(dates, closes, [0] * len(closes), is_cn, fund, mid)["hold_return"]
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
