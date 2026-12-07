"""
The test of support and resistance (services/levels.py) on many stocks at once: data/level_evidence.json.

One stock's history holds a few hundred tests: too few to tell a small effect from chance. This runs the same
replay on every large US stock the site keeps ten years of daily bars for (today's S&P 500 members, past members
that are still listed, and the large foreign listings of the site's own list: the stocks of the report card,
services/strategy_evidence.py) and adds the tests up. The bars are the ones the desk's chart draws (Nasdaq's,
adjusted for splits, cleaned by desk_markets.clean_rows).

Whether the levels turn the price more often than the control lines is judged across calendar quarters, not
across single tests: on a day the whole market falls, hundreds of stocks reach a support together and then turn or
fall on together, so the tests of one quarter are far from independent. Each quarter gives one gap (the share of
level tests that turned minus the share of control tests that turned); the verdict is the t-statistic of those
gaps against the desk's usual bar of 2.

Built once by tools/level_evidence_build.py from the bars cached on disk (it downloads nothing). The method and its
numbers were fixed before the first build (levels.py); the file is shown whatever it says and is not rebuilt to get
another answer. A new build is for a new VERSION of the method only.
Limits the desk repeats: stocks that went bankrupt or were bought out have no free prices, so the set leans towards
survivors; one market, one decade; a turn of one ATR is not a profit (no costs, no way in or out is tested).
"""
import json
import math
import os
import statistics
from datetime import date, datetime, timedelta, timezone

from services import desk_markets, levels

PATH = os.path.join(os.path.dirname(__file__), "..", "data", "level_evidence.json")
MIN_BARS = levels.START + 250        # a stock needs a year of tested bars beyond the warm-up
STALE_DAYS = 10                      # a history that stops this long before the newest one is a stock that left
MIN_QUARTER = 200                    # decided tests of each kind a quarter needs to give a gap
MIN_QUARTERS = 8                     # quarters with a gap the verdict needs
MIN_STOCK = levels.MIN_DECIDED       # decided tests of each kind a stock needs to be counted "ahead" or not
T_BAR = 2.0
_mem = {"mtime": None, "data": None}


def _cell():
    return {"tests": 0, "turned": 0, "went_on": 0, "undecided": 0}


_NAME = {"turn": "turned", "on": "went_on", "none": "undecided"}


def _share(cell):
    return levels.share(cell)


def _r(x, d=1):
    return None if x is None else round(x, d) + 0.0


def build(histories, members=None) -> dict:
    """The evidence from (symbol, rows) pairs, rows as services/nasdaq.daily_history gives them. Pure."""
    kept = []
    for sym, rows in histories:
        bars, _ = desk_markets.clean_rows(rows)
        if len(bars) >= MIN_BARS:
            kept.append((sym, bars))
    newest = max((b[-1][0] for _, b in kept), default=None)
    floor = (date.fromisoformat(newest) - timedelta(days=STALE_DAYS)).isoformat() if newest else ""
    total = {k: {s: _cell() for s in ("S", "R")} for k in ("level", "control")}
    years, quarters, per_stock = {}, {}, []
    used, first = [], None
    for sym, bars in kept:
        if bars[-1][0] < floor:
            continue
        used.append(sym)
        cols = list(zip(*bars))
        own = {"level": _cell(), "control": _cell()}
        for kind, side, j, outcome in levels.walk(cols[2], cols[3], cols[4]):
            day = bars[j][0]
            first = day if first is None or day < first else first
            total[kind][side]["tests"] += 1
            total[kind][side][_NAME[outcome]] += 1
            own[kind]["tests"] += 1
            own[kind][_NAME[outcome]] += 1
            q = f"{day[:4]}Q{(int(day[5:7]) - 1) // 3 + 1}"
            for box, key in ((years, day[:4]), (quarters, q)):
                cell = box.setdefault(key, {"level": _cell(), "control": _cell()})[kind]
                cell["tests"] += 1
                cell[_NAME[outcome]] += 1
        if all(own[k]["turned"] + own[k]["went_on"] >= MIN_STOCK for k in own):
            per_stock.append(_share(own["level"]) - _share(own["control"]))
    rows = {}
    for key, kind, side in (("support", "level", "S"), ("resistance", "level", "R"),
                            ("control_support", "control", "S"), ("control_resistance", "control", "R")):
        rows[key] = {**total[kind][side], "share": _r(_share(total[kind][side]))}
    lv, ct = levels.both(total["level"]), levels.both(total["control"])
    gaps = []
    for q in sorted(quarters):
        a, b = quarters[q]["level"], quarters[q]["control"]
        if min(a["turned"] + a["went_on"], b["turned"] + b["went_on"]) >= MIN_QUARTER:
            gaps.append(_share(a) - _share(b))
    t = None
    if len(gaps) >= MIN_QUARTERS:
        sd = statistics.stdev(gaps)
        t = statistics.fmean(gaps) / (sd / math.sqrt(len(gaps))) if sd > 0 else None
    sl, sc = _share(lv), _share(ct)
    return {
        "version": levels.VERSION, "built": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "as_of": newest, "from": first, "stocks": len(used), "left_out": len(kept) - len(used),
        "sample": _made_of(used, members),
        **rows,
        "both": {"level": {**lv, "share": _r(sl)}, "control": {**ct, "share": _r(sc)},
                 "gap": levels.gap_of(sl, sc)},
        "quarters": {"n": len(gaps), "mean_gap": _r(statistics.fmean(gaps)) if gaps else None,
                     "positive": sum(1 for g in gaps if g > 0), "t": _r(t)},
        "years": [{"year": y, "level": _r(_share(years[y]["level"])), "control": _r(_share(years[y]["control"])),
                   "level_n": years[y]["level"]["turned"] + years[y]["level"]["went_on"],
                   "control_n": years[y]["control"]["turned"] + years[y]["control"]["went_on"]} for y in sorted(years)],
        "by_stock": {"n": len(per_stock), "ahead": sum(1 for g in per_stock if g > 0),
                     "median_gap": _r(statistics.median(per_stock)) if per_stock else None},
        "verdict": "few" if t is None else "more" if t >= T_BAR else "less" if t <= -T_BAR else "same",
        "method": levels.METHOD,
        "bars": {"min_quarter": MIN_QUARTER, "min_quarters": MIN_QUARTERS, "t": T_BAR, "min_stock": MIN_STOCK},
    }


def _made_of(sample, members):
    try:
        from services.strategy_evidence import made_of
        return made_of(sample, members)
    except Exception:
        return None


def load():
    """The file, or None when it has not been built or was built with another version of the method."""
    try:
        m = os.path.getmtime(PATH)
    except OSError:
        return None
    if _mem["mtime"] != m:
        try:
            with open(PATH, encoding="utf-8") as f:
                _mem.update(mtime=m, data=json.load(f))
        except (OSError, ValueError):
            return None
    data = _mem["data"]
    return data if isinstance(data, dict) and data.get("version") == levels.VERSION else None


def refresh(force: bool = False):
    """Build the file from the bars cached on disk. Returns the evidence, or None when there are no cached bars.
    An existing file of this VERSION is kept unless `force`: the study is run once, not until it pleases."""
    have = load()
    if have and not force:
        return have
    from routers.factors import _membership
    from routers.quote_summary import _sp500
    from services import nasdaq as nq
    from services.strategy_evidence import NOT_STOCKS
    members = (_membership() or {}).get("members") or {}

    def histories():
        for sym in dict.fromkeys([*_sp500(), *members]):
            if sym in NOT_STOCKS or sym == "SPY":
                continue
            rows = nq.cached_history(sym)
            if rows:
                yield sym, rows
    data = build(histories(), members)
    if not data["stocks"]:
        return None
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
    os.replace(PATH + ".tmp", PATH)
    return data
