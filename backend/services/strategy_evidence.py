"""
Evidence from hundreds of stocks for the two learning tools, so nobody has to judge a trading rule by one chart.

One stock's back-test is an anecdote. This module runs the same rules on every S&P 500 company the factor lab has
ten years of prices for (today's members plus past members that are still listed; total-return prices, dividends
reinvested) and keeps the summary in data/strategy_evidence.json. As on the back-test page, the crossover reads
its averages from the quoted closes (what a chart shows) and the money is counted on the total-return prices:

  moving-average crossover   each of the four window pairs the page offers, over the last five years and over the
      whole history: how many stocks the rule beat buying and holding on, by how much it trailed or led in the
      middle case, what everyone-doing-it would have averaged, and the one thing trend rules are honestly good at:
      how often the worst drop was shallower.
  pairs trading              every stock is paired with the same-sector stock whose daily returns moved most like its
      own in the FIRST half of the history (the choice never sees the second half; two share classes of one company
      are not a pair, and a stock whose closest peer barely moves with it has none). The second half is then traded
      the way services/pairs.analyse does it: a year of learning, half a year of trading, then learning again.
      Reported: how many of the pair x half-year tests pass (about 5% would by luck), how often a pass is repeated
      the year after, what the rule made over cash in half-years that passed and in those that did not, and what a
      portfolio of all the pairs that passed made, half-year by half-year, next to holding the same stocks.

Limits the pages repeat: companies that went bankrupt or were bought out have no free prices, so the set leans
towards survivors (which flatters buy-and-hold); one market, one decade.
Built in the main backend copy when the file is missing or a week old (start()), or by tools/strategy_evidence_build.py.
"""
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone

import numpy as np

from services import backtest_engine as be
from services import pairs, rates

log = logging.getLogger("strategy_evidence")

PATH = os.path.join(os.path.dirname(__file__), "..", "data", "strategy_evidence.json")
SECTORS = os.path.join(os.path.dirname(__file__), "..", "data", "us_gics_sectors.json")
MAX_AGE = 7 * 86400
WARM = max(s for _, s in be.MA_PRESETS) + 5
MAX_GAPS = 5                       # missing days tolerated in a stock's window (filled with the last price)
VERSION = 3                        # the file's layout or method; an older file is rebuilt, and hidden until it is
#                                    3 (2026-12-05): the crossover reads the quoted closes, not the total-return ones
NOT_STOCKS = {"CCZ"}               # in the price cache but not a company's shares (a Comcast exchangeable note)
# Two share classes of one company move as one: that is an identity, not a pair to trade.
SAME_COMPANY = [{"GOOG", "GOOGL"}, {"BRK.A", "BRK.B"}, {"NWS", "NWSA"}, {"FOX", "FOXA"}, {"DISCA", "DISCK"}, {"UA", "UAA"},
                {"LEN", "LEN.B"}, {"BF.A", "BF.B"}, {"HEI", "HEI.A"}, {"Z", "ZG"}, {"LBTYA", "LBTYK"}, {"LBRDA", "LBRDK"}]
SAME_CORR = 0.96                   # a net for classes the list does not know (real peers reach about 0.94 at most)
MIN_CORR = 0.30                    # under this the closest same-sector stock is no peer (a foreign listing, an odd security)
_mem = {"mtime": 0.0, "data": None}
_lock = threading.Lock()


def _filled(col: np.ndarray):
    """The column with short gaps filled forward, or None when it has too many missing days or starts missing."""
    bad = ~np.isfinite(col)
    if bad[0] or bad.sum() > MAX_GAPS:
        return None
    if bad.any():
        col = col.copy()
        for i in np.where(bad)[0]:
            col[i] = col[i - 1]
    return col


def _r(x, d=1):
    return None if x is None or not np.isfinite(x) else round(float(x), d)


def build_ma(dates: list, symbols: list, closes: np.ndarray, cash_daily: list, skip=("SPY", *NOT_STOCKS),
             prices: np.ndarray = None) -> dict:
    """`prices`: the quoted closes of the same days and stocks (no dividends), which the averages are read from;
    without them the rule reads `closes`."""
    out = {"presets": [f"{f}/{s}" for f, s in be.MA_PRESETS], "windows": {}, "stocks": {}}
    for name, bars in (("5y", 1260), ("all", None)):
        rows = len(dates) if bars is None else min(len(dates), bars + WARM)
        if rows < WARM + 252:
            continue
        seg, cash = closes[-rows:], cash_daily[-rows:]
        quoted = prices[-rows:] if prices is not None else None
        table = {p: [] for p in out["presets"]}
        for j, sym in enumerate(symbols):
            if sym in skip:
                continue
            col = _filled(seg[:, j])
            if col is None:
                continue
            seen = _filled(quoted[:, j]) if quoted is not None else None
            if quoted is not None and seen is None:
                continue
            row = []
            for (fast, slow), p in zip(be.MA_PRESETS, out["presets"]):
                m = be.fast_ma(col, fast, slow, WARM, be.FEES["us"], cash, signal_closes=seen)
                table[p].append((m["total_return"], m["hold_return"], m["max_drawdown"], m["hold_max_drawdown"], m["time_in_market"]))
                row.append([_r(m["total_return"]), _r(m["hold_return"]), _r(m["max_drawdown"]), _r(m["hold_max_drawdown"])])
            out["stocks"].setdefault(sym, {})[name] = row
        summary = {}
        for p, vals in table.items():
            if not vals:
                continue
            a = np.array(vals)
            diff = a[:, 0] - a[:, 1]
            summary[p] = {"n": len(a), "beat": _r((diff > 0).mean() * 100), "median_diff": _r(np.median(diff)),
                          "avg_rule": _r(a[:, 0].mean()), "avg_hold": _r(a[:, 1].mean()),
                          "median_rule": _r(np.median(a[:, 0])), "median_hold": _r(np.median(a[:, 1])),
                          "dd_shallower": _r((a[:, 2] < a[:, 3]).mean() * 100),
                          "median_dd_rule": _r(np.median(a[:, 2])), "median_dd_hold": _r(np.median(a[:, 3])),
                          "median_time_in_market": _r(np.median(a[:, 4]), 0)}
        out["windows"][name] = {"from": dates[-rows + WARM], "to": dates[-1], "bars": rows - WARM, "summary": summary}
    return out


def _same_company(a: str, b: str) -> bool:
    return any(a in g and b in g for g in SAME_COMPANY)


def _totals(values: list) -> dict:
    if not values:
        return {"n": 0}
    v = np.array(values, dtype=float)
    return {"n": len(v), "median": _r(np.median(v)), "mean": _r(v.mean()), "profitable": _r((v > 0).mean() * 100)}


def _cells(rows: list) -> dict:
    """rows: (the rule's return over cash in one pair's half-year, trades opened, of them given up)."""
    if not rows:
        return {"n": 0}
    x = np.array([r[0] for r in rows], dtype=float)
    traded = np.array([r[1] > 0 for r in rows])
    out = {"n": len(rows), "traded": _r(traded.mean() * 100), "mean": _r(x.mean(), 2)}
    if traded.any():
        out.update({"mean_traded": _r(x[traded].mean(), 2), "median_traded": _r(np.median(x[traded]), 2),
                    "positive": _r((x[traded] > 0).mean() * 100),
                    "stopped": _r(np.mean([r[2] > 0 for r in rows if r[1] > 0]) * 100)})
    return out


def choose_pairs(cols: dict, sectors: dict, cut: int):
    """Each stock with its closest same-sector stock on days [0, cut): {(a, b): (sector, correlation)}, plus how many
    stocks were left without a partner and how many same-company matches were passed over."""
    by_sector = {}
    for sym in cols:
        by_sector.setdefault(sectors[sym], []).append(sym)
    chosen, lonely, same = {}, 0, 0
    for sector, syms in by_sector.items():
        if len(syms) < 2:
            lonely += len(syms)
            continue
        syms = sorted(syms)
        lr = np.diff(np.log(np.column_stack([cols[x][:cut] for x in syms])), axis=0)   # first half only
        C = np.corrcoef(lr, rowvar=False)
        np.fill_diagonal(C, -np.inf)
        for i, a in enumerate(syms):
            row = C[i].copy()
            twins = [k for k, b in enumerate(syms) if k != i and (row[k] > SAME_CORR or _same_company(a, b))]
            row[twins] = -np.inf
            same += bool(twins)
            k = int(np.argmax(row))
            if not np.isfinite(row[k]) or row[k] < MIN_CORR:
                lonely += 1
                continue
            chosen.setdefault(tuple(sorted((a, syms[k]))), (sector, float(row[k])))
    return chosen, lonely, same


def build_pairs(dates: list, symbols: list, closes: np.ndarray, sectors: dict, cash_daily: list = None,
                skip=("SPY", *NOT_STOCKS)) -> dict:
    n = len(dates)
    cut = n // 2
    cols = {}
    for j, sym in enumerate(symbols):
        if sym in skip or sym not in sectors:
            continue
        col = _filled(closes[:, j])
        if col is not None:
            cols[sym] = col
    chosen, lonely, same = choose_pairs(cols, sectors, cut)
    records = []
    for (a, b), (sector, corr) in sorted(chosen.items()):
        try:
            r = pairs.analyse(dates, cols[a], cols[b], start=cut, cash_daily=cash_daily, series=False)
        except pairs.PairError:
            continue
        bt = r["backtest"]
        records.append({"a": a, "b": b, "sector": sector, "corr": round(corr, 2), "periods": r["periods"],
                        "passed": r["periods_passed"], "every": bt["every"]["total_return"], "strict": bt["strict"]["total_return"],
                        "hold_both": bt["hold_both_return"]})
    K = min((len(r["periods"]) for r in records), default=0)
    over = lambda p: ((1 + p["return_every"] / 100) / (1 + p["cash"] / 100) - 1) * 100       # noqa: E731
    passed_cells, failed_cells, by_period = [], [], []
    again_n = again = 0
    for r in records:
        flags = [p["passed"] for p in r["periods"]]
        for k, p in enumerate(r["periods"]):
            (passed_cells if p["passed"] else failed_cells).append((over(p), p["trades"], p["stopped"]))
            if p["passed"] and k + 2 < len(flags):                # two half-years on: a learning year that shares no day
                again_n += 1
                again += flags[k + 2]
    growth = {"strict": 1.0, "every": 1.0, "hold": 1.0, "cash": 1.0}
    for k in range(K):
        cells = [r["periods"][k] for r in records]
        ok = [p for p in cells if p["passed"]]
        cash = float(np.mean([p["cash"] for p in cells]))
        row = {"from": cells[0]["from"], "to": cells[0]["to"], "passed": len(ok),
               "strict": _r(np.mean([p["return_every"] for p in ok]), 2) if ok else _r(cash, 2),      # nothing passed: cash
               "every": _r(np.mean([p["return_every"] for p in cells]), 2),
               "hold": _r(np.mean([p["return_hold"] for p in cells]), 2), "cash": _r(cash, 2)}
        for key in growth:
            growth[key] *= 1 + row[key] / 100
        by_period.append(row)
    tests = len(passed_cells) + len(failed_cells)
    top = sorted(records, key=lambda r: (-r["passed"], -r["corr"]))[:10]
    return {
        "from": dates[0], "split": dates[cut], "to": dates[-1], "stocks": len(cols), "pairs": len(records),
        "skipped": {"same_company": same, "no_partner": lonely},
        "periods": K, "tests": tests, "tests_passed": len(passed_cells),
        "pass_rate": _r(100 * len(passed_cells) / tests) if tests else None, "expected_by_luck": round(0.05 * tests),
        "pass_again": {"n": again_n, "share": _r(100 * again / again_n) if again_n else None},
        "cells": {"passed": _cells(passed_cells), "failed": _cells(failed_cells)},
        "by_period": by_period,
        "portfolio": {k: _r((v - 1) * 100) for k, v in growth.items()},
        "pair": {"every": _totals([r["every"] for r in records]),
                 "strict": _totals([r["strict"] for r in records if r["passed"]]),
                 "never_passed": sum(1 for r in records if not r["passed"]),
                 "hold": _totals([r["hold_both"] for r in records])},
        "top": [{"a": r["a"], "b": r["b"], "sector": r["sector"], "corr": r["corr"], "passed": r["passed"],
                 "periods": len(r["periods"]), "strict": _r(r["strict"]), "every": _r(r["every"]), "hold_both": _r(r["hold_both"])}
                for r in top],
        "settings": {"entry": pairs.ENTRY, "stop": pairs.STOP, "cost_bp": round(pairs.COST * 1e4), "borrow_pct": round(pairs.BORROW * 100, 2),
                     "learn_days": pairs.FORMATION, "trade_days": pairs.TRADING, "min_corr": MIN_CORR},
    }


def build(world: dict, sectors: dict) -> dict:
    dates, symbols, closes = world["dates"], world["symbols"], world["closes"]
    cash = rates.daily_returns(dates)
    today = world.get("today") or set()
    return {
        "version": VERSION, "built": datetime.now(timezone.utc).isoformat(timespec="seconds"), "as_of": dates[-1],
        "universe": {"priced": len(symbols) - 1, "today": sum(1 for s in symbols if s in today),
                     "past_members": sum(1 for s in symbols if s not in today and s != "SPY"), "first_date": dates[0]},
        "cash_rate": rates.average_annual(dates) if any(cash) else None,
        "ma": build_ma(dates, symbols, closes, cash, prices=world.get("prices")),
        "signal_prices": "quoted" if world.get("prices") is not None else "same",
        "pairs": build_pairs(dates, symbols, closes, sectors, cash if any(cash) else None),
    }


def _sectors() -> dict:
    try:
        with open(SECTORS, encoding="utf-8") as f:
            return json.load(f).get("sectors") or {}
    except (OSError, ValueError):
        return {}


def load():
    """The evidence file, or None when it has not been built yet or has an older layout. Re-read only when the file
    changes."""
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


def refresh(force: bool = False) -> bool:
    """Rebuild when the file is missing or older than a week. False when the factor lab's prices are not warm yet."""
    try:
        if not force and time.time() - os.path.getmtime(PATH) < MAX_AGE and load() is not None:
            return True
    except OSError:
        pass
    from routers.factors import _world
    world = _world()
    if not world:
        return False
    t0 = time.time()
    data = build(world, _sectors())
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
    os.replace(PATH + ".tmp", PATH)
    print(f"strategy evidence built: {len(data['ma']['stocks'])} stocks, {data['pairs']['pairs']} pairs ({time.time() - t0:.0f}s)", flush=True)
    return True


def stock_view(symbol: str, data: dict = None) -> dict:
    """The summary plus where one stock sits: its own figures and the share of stocks the rule did worse on."""
    data = data or load()
    if not data:
        return {"ready": False}
    ma = data["ma"]
    out = {"ready": True, "built": data["built"], "as_of": data["as_of"], "universe": data["universe"], "cash_rate": data.get("cash_rate"),
           "presets": ma["presets"], "windows": ma["windows"], "stock": None}
    mine = ma["stocks"].get(symbol.upper())
    if mine:
        view = {}
        for w, rows in mine.items():
            cells = []
            for k, (rule, hold, dd_rule, dd_hold) in enumerate(rows):
                diffs = [v[w][k][0] - v[w][k][1] for v in ma["stocks"].values() if w in v]
                cells.append({"rule": rule, "hold": hold, "dd_rule": dd_rule, "dd_hold": dd_hold,
                              "percentile": round(100 * sum(1 for d in diffs if d < rule - hold) / max(1, len(diffs)))})
            view[w] = cells
        out["stock"] = view
    return out


def _loop():
    time.sleep(20 * 60)                               # the factor lab's price warm-up comes first
    while True:
        try:
            ok = refresh()
        except Exception:
            log.exception("strategy evidence build failed")
            ok = False
        time.sleep(12 * 3600 if ok else 30 * 60)


_started = False


def start() -> None:
    global _started
    from services.runtime import standby
    if _started or standby():
        return
    _started = True
    threading.Thread(target=_loop, daemon=True, name="strategy-evidence").start()
