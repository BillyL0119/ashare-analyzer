"""Build data/strategy_board.json: the desk's strategy board (services/strategy_board.py).

    cd backend && nice -n 10 /root/ashare-venv/bin/python3 tools/strategy_board_build.py
    cd backend && /root/ashare-venv/bin/python3 tools/strategy_board_build.py --only crypto
    cd backend && /root/ashare-venv/bin/python3 tools/strategy_board_build.py --fewer-ok

The US board reads the ten-year prices the factor lab has cached on disk (it downloads nothing); the coin board
asks Binance for daily candles through services/desk_markets.py. A market that cannot be built keeps the block the
file already has. When the US price cache is behind, the board would lose stocks (mostly companies that left the
index): then nothing is written and the two counts are printed; --fewer-ok writes it anyway.

The US board runs the nine rules on about 600 stocks 401 times (the real order of the days and 400 shuffled
ones): about ten minutes on the server and about 700 MB of memory, with a line of progress now and then.
Nothing starts it on a schedule: it is run by hand.

The board can be built again whenever the prices are newer. The method and its numbers are fixed in the module
(VERSION): building again never changes what is measured, and nothing is chosen from the result.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services import strategy_board as board  # noqa: E402


def _say(name: str, m: dict) -> None:
    top, beat, nine, mem = m["top"], m["beat"], m["of_nine"], m["memory"]
    print(f"{name}: {m['instruments']} instruments x {len(m['rules'])} rules = {m['entries']} entries, {m['from']} to {m['to']} "
          f"({m['years']} years), {m['boards']} luck boards" + (f", left out: {', '.join(m['left_out'])}" if m["left_out"] else ""))
    print(f"  top {top['n']}: {top['real']}% a year; luck boards {top['luck']['median']}% ({top['luck']['lo']} to {top['luck']['hi']}): {top['where']}")
    print(f"  beat {board.LEVEL:.0f}% of their luck boards: {beat['real']} of {beat['defined']} (5% is {beat['expected']:.0f}); "
          f"luck boards {beat['luck']['median']:.0f} ({beat['luck']['lo']:.0f} to {beat['luck']['hi']:.0f}): {beat['where']}")
    for r in m["by_rule"]:
        print(f"    {r['id']:<10} middle timing {r['median_pct']}, luck {r['luck']['lo']} to {r['luck']['hi']}; beat {r['share_beat']}%; "
              f"in the top 100: {r['top100']}; middle return {r['median_cagr']}% a year, invested {r['median_time']:.0f}% of the days")
    if nine:
        for side in ("best", "worst"):
            b = nine[side]
            print(f"  {side} of the rules: {b['id']} {b['real']}; on luck boards {b['luck']['median']} ({b['luck']['lo']} to {b['luck']['hi']}): {b['where']}")
    for key in ("ret", "timing", "stay"):
        b = mem[key]
        print(f"  first half against second, {key}: {b['real']}; luck boards {b['luck']['median']} ({b['luck']['lo']} to {b['luck']['hi']}): {b['where']}")


if __name__ == "__main__":
    args = sys.argv[1:]
    only = args[args.index("--only") + 1] if "--only" in args and args.index("--only") + 1 < len(args) else None
    try:
        data = board.refresh(fewer_ok="--fewer-ok" in args, us=only in (None, "us"), crypto=only in (None, "crypto"),
                             progress=lambda name, done, of: print(f"  {name}: {done} of {of} luck boards", flush=True))
    except board.FewerStocks as exc:
        print(f"nothing built: {exc}. Bring the prices up to date (python -m tools.build_sp500_history --prices), "
              "or pass --fewer-ok if the smaller count is right.")
        sys.exit(2)
    if not data["markets"]:
        print("no prices at hand for either market: nothing built")
        sys.exit(1)
    for name in ("us", "crypto"):
        if name in data["markets"]:
            _say(name, data["markets"][name])
        else:
            print(f"{name}: not built (no prices at hand)")
