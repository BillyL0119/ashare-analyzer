"""Does the strategy board cry wolf? A check of its yardstick of luck on markets where there is nothing to find.

    cd backend && python tools/strategy_board_size.py                      # 160 plain markets, then 160 wild ones
    cd backend && python tools/strategy_board_size.py wild 400 60 200      # kind, markets, instruments, luck boards

Each made-up market has a shared factor (so instruments move together and rules trade together), instruments with
different drifts, and daily moves that say nothing about the next day's direction:

    plain   bell-shaped moves of a steady size
    wild    fat-tailed moves whose size comes in clusters (calm months, then stormy ones), as real markets have

The board of each market is built by the module's own run() (services/strategy_board.py), and the tool counts how
often each of its seven comparisons falls outside the luck boards' 5%-95% range. With nothing to find it should be
about one market in ten for every one of them, 5% above and 5% below: on plain markets that holds by construction
(the real order of the days is then one more shuffle), and the wild ones show what clustering alone does to it.

It takes a few minutes (every market runs the nine rules on the real order and on every luck board) and uses all
the processors. Nothing is read from the price store or written anywhere.

Printed on 2026-12-07 for VERSION 1 (the seven comparisons together; one alone lay between 7% and 16%):
    plain 160 40 100    outside 10.1% of the time
    wild  160 40 100    outside 10.0%
    wild  120 150 100   outside 11.3%
The page quotes these figures (frontend/src/components/quant/boardText.js): run the tool again when the method
changes.
"""
import os
import sys
import time
from datetime import date, timedelta

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services import strategy_board as board  # noqa: E402

DAYS = 2308                        # about the US board's window
NAMES = ("top of the board", "entries that beat 95%", "best of the nine rules", "worst of the nine rules",
         "halves: returns", "halves: timing", "halves: best tenth")


def market(rng, instruments: int, days: int, kind: str) -> np.ndarray:
    if kind == "wild":
        level, step = np.zeros(days), rng.normal(0, 0.12, days)
        for t in range(1, days):
            level[t] = 0.97 * level[t - 1] + step[t]
        shared = rng.standard_t(5, days) / np.sqrt(5 / 3) * 0.01 * np.exp(level - level.mean())
        own = rng.standard_t(4, (days, instruments)) / np.sqrt(2) * 0.018 * rng.uniform(0.7, 1.4, instruments)
    else:
        shared = rng.normal(0, 0.01, days)
        own = rng.normal(0, 0.018, (days, instruments)) * rng.uniform(0.7, 1.4, instruments)
    drift = rng.normal(0.0003, 0.0005, instruments)
    return 100 * np.exp(np.cumsum(drift + shared[:, None] * rng.uniform(0.5, 1.5, instruments) + own, axis=0))


def one(seed: int, kind: str, instruments: int, boards: int) -> list:
    start = board._start()
    C = market(np.random.default_rng(seed), instruments, start + DAYS, kind)
    d0 = date(2017, 1, 1)
    days = [(d0 + timedelta(days=i)).isoformat() for i in range(len(C))]
    out = board.run(days, C, C, [f"S{j}" for j in range(instruments)], None, board.FEES["us"], start, boards=boards)
    mem, nine = out["memory"], out["of_nine"]
    return [out["top"]["where"], out["beat"]["where"], nine["best"]["where"], nine["worst"]["where"],
            mem["ret"]["where"], mem["timing"]["where"], mem["stay"]["where"]]


def study(kind: str, markets: int, instruments: int, boards: int) -> None:
    from multiprocessing import Pool
    t0 = time.time()
    with Pool() as pool:
        got = pool.starmap(one, [(7000 + i, kind, instruments, boards) for i in range(markets)])
    print(f"{kind}: {markets} markets with nothing to find, {instruments} instruments x {len(board.ev.CLASSIC)} rules, "
          f"{DAYS} days, {boards} luck boards each ({time.time() - t0:.0f}s)")
    outside = 0
    for k, name in enumerate(NAMES):
        v = [g[k] for g in got]
        above, below = 100 * v.count("above") / markets, 100 * v.count("below") / markets
        outside += above + below
        print(f"  {name:<24} above {above:5.1f}%   below {below:5.1f}%")
    print(f"  all seven together: outside {outside / len(NAMES):.1f}% of the time (10% by design; "
          f"one figure's share is known to about +-{100 * np.sqrt(0.1 * 0.9 / markets):.0f} points)")


if __name__ == "__main__":
    args = sys.argv[1:]
    kinds = [args[0]] if args else ["plain", "wild"]
    markets, instruments, boards = (int(args[i]) if len(args) > i else d for i, d in ((1, 160), (2, 40), (3, 100)))
    for kind in kinds:
        study(kind, markets, instruments, boards)
