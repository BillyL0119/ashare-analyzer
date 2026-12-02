"""
Evidence from hundreds of stocks for the two learning tools, so nobody has to judge a trading rule by one chart.

One stock's back-test is an anecdote. This module runs the same rules on every S&P 500 company the factor lab has
ten years of prices for (today's members plus past members that are still listed; total-return prices, dividends
reinvested) and keeps the summary in data/strategy_evidence.json:

  moving-average crossover   each of the four window pairs the page offers, over the last five years and over the
      whole history: how many stocks the rule beat buying and holding on, by how much it trailed or led in the
      middle case, what everyone-doing-it would have averaged, and the one thing trend rules are honestly good at:
      how often the worst drop was shallower.
  pairs trading              every stock is paired with the same-sector stock whose daily returns moved most like its
      own in the FIRST half of the history (the choice never sees the second half). Each pair goes through
      services/pairs.analyse: how many pass the cointegration test in the first half, how many of those still pass
      in the second, and what the classic rule made on the second half for those that passed and those that did not.
      With hundreds of pairs tested at the 5% level, about 5% pass by luck alone: the summary says how many that is.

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


def build_ma(dates: list, symbols: list, closes: np.ndarray, cash_daily: list, skip=("SPY",)) -> dict:
    out = {"presets": [f"{f}/{s}" for f, s in be.MA_PRESETS], "windows": {}, "stocks": {}}
    for name, bars in (("5y", 1260), ("all", None)):
        rows = len(dates) if bars is None else min(len(dates), bars + WARM)
        if rows < WARM + 252:
            continue
        seg, cash = closes[-rows:], cash_daily[-rows:]
        table = {p: [] for p in out["presets"]}
        for j, sym in enumerate(symbols):
            if sym in skip:
                continue
            col = _filled(seg[:, j])
            if col is None:
                continue
            row = []
            for (fast, slow), p in zip(be.MA_PRESETS, out["presets"]):
                m = be.fast_ma(col, fast, slow, WARM, be.FEES["us"], cash)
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


def _group(records: list) -> dict:
    if not records:
        return {"n": 0}
    ret = np.array([r["total_return"] for r in records])
    ann = np.array([r["annual_return"] for r in records if r["annual_return"] is not None])
    return {"n": len(records), "median_return": _r(np.median(ret)), "mean_return": _r(ret.mean()),
            "profitable": _r((ret > 0).mean() * 100), "median_annual": _r(np.median(ann)) if len(ann) else None,
            "avg_trades": _r(np.mean([r["trades"] for r in records])),
            "stopped": _r(np.mean([r["stopped"] > 0 for r in records]) * 100),
            "median_hold_both": _r(np.median([r["hold_both"] for r in records]))}


def build_pairs(dates: list, symbols: list, closes: np.ndarray, sectors: dict, skip=("SPY",)) -> dict:
    n = len(dates)
    cut = n // 2
    cols = {}
    for j, sym in enumerate(symbols):
        if sym in skip or sym not in sectors:
            continue
        col = _filled(closes[:, j])
        if col is not None:
            cols[sym] = col
    by_sector = {}
    for sym in cols:
        by_sector.setdefault(sectors[sym], []).append(sym)
    chosen = {}                                      # (a, b) sorted -> (sector, correlation in the first half)
    for sector, syms in by_sector.items():
        if len(syms) < 2:
            continue
        syms = sorted(syms)
        lr = np.diff(np.log(np.column_stack([cols[s][:cut] for s in syms])), axis=0)   # first half only
        C = np.corrcoef(lr, rowvar=False)
        np.fill_diagonal(C, -np.inf)
        for i, s in enumerate(syms):
            k = int(np.argmax(C[i]))
            chosen.setdefault(tuple(sorted((s, syms[k]))), (sector, float(C[i, k])))
    records = []
    for (a, b), (sector, corr) in sorted(chosen.items()):
        try:
            r = pairs.analyse(dates, cols[a], cols[b], series=False)
        except pairs.PairError:
            continue
        bt = r["backtest"]
        records.append({"a": a, "b": b, "sector": sector, "corr": round(corr, 2), "learn_t": r["learn"]["adf_t"],
                        "learn": r["learn"]["verdict"], "test_t": r["test"]["adf_t"], "test": r["test"]["verdict"],
                        "tradable": bt["tradable"], "total_return": _r(bt["total_return"], 2), "annual_return": _r(bt["annual_return"], 2),
                        "trades": bt["trades"], "stopped": bt["stopped"], "hold_both": _r(bt["hold_both_return"], 2)})
    ok = lambda v: v in ("yes", "strong")                       # noqa: E731
    passed = [r for r in records if ok(r["learn"])]
    failed = [r for r in records if not ok(r["learn"])]
    top = sorted(passed, key=lambda r: r["learn_t"])[:10]
    return {
        "from": dates[0], "split": dates[cut], "to": dates[-1], "stocks": len(cols), "pairs": len(records),
        "learn_pass": len(passed), "expected_by_luck": round(0.05 * len(records)),
        "still_pass": sum(1 for r in passed if ok(r["test"])),
        "fail_then_pass": sum(1 for r in failed if ok(r["test"])),
        "rule": {"passed": _group([r for r in passed if r["tradable"]]), "failed": _group([r for r in failed if r["tradable"]]),
                 "all": _group([r for r in records if r["tradable"]])},
        "strongest": [{k: r[k] for k in ("a", "b", "sector", "corr", "learn_t", "test_t", "test", "total_return", "trades", "stopped", "hold_both")}
                      for r in top],
        "settings": {"entry": pairs.ENTRY, "stop": pairs.STOP, "cost_bp": round(pairs.COST * 1e4), "borrow_pct": round(pairs.BORROW * 100, 2)},
    }


def build(world: dict, sectors: dict) -> dict:
    dates, symbols, closes = world["dates"], world["symbols"], world["closes"]
    cash = rates.daily_returns(dates)
    today = world.get("today") or set()
    return {
        "built": datetime.now(timezone.utc).isoformat(timespec="seconds"), "as_of": dates[-1],
        "universe": {"priced": len(symbols) - 1, "today": sum(1 for s in symbols if s in today),
                     "past_members": sum(1 for s in symbols if s not in today and s != "SPY"), "first_date": dates[0]},
        "cash_rate": rates.average_annual(dates) if any(cash) else None,
        "ma": build_ma(dates, symbols, closes, cash),
        "pairs": build_pairs(dates, symbols, closes, sectors),
    }


def _sectors() -> dict:
    try:
        with open(SECTORS, encoding="utf-8") as f:
            return json.load(f).get("sectors") or {}
    except (OSError, ValueError):
        return {}


def load():
    """The evidence file, or None when it has not been built yet. Re-read only when the file changes."""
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
        return _mem["data"]


def refresh(force: bool = False) -> bool:
    """Rebuild when the file is missing or older than a week. False when the factor lab's prices are not warm yet."""
    try:
        if not force and time.time() - os.path.getmtime(PATH) < MAX_AGE:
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
