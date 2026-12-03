"""
The check a data desk runs before anything is published: does this week's file look like last week's world?

    .venv/bin/python -m research.quality_gate            (from backend/; tools/quant_publish.py runs it before uploading)

A half-downloaded table, a unit that changed, a vendor outage that leaves last week's prices in place: none of these
raise an error in the build, they just produce a confident wrong ranking. So the new signals.json is compared with
the one before it (signals.prev.json, kept by quant_publish). A failed BLOCKING check stops the upload and puts the
previous file and the previous live record back; the Mac shows "更新失败" and the log names the check. A warning is
published with the file, and the desk shows the tally either way.

Blocking
  shape      every block the desk reads is there (a block the last file had may not vanish)
  universe   900 to 1000 scored stocks, within 5% of last week; ranks 1..n, tickers unique, exactly 50 marked top
  date       the data date never goes backwards; after a fresh download it is at most 7 days old
  top 50     at least 30 of last week's 50 are still there when the two files are at most 14 days apart
             (a normal week replaces a few; twenty at once has always been a data fault)
  ranking    rank correlation with last week's ranking at least 0.90 over the stocks in both (same 14-day window)
  blanks     at most 3% of stocks without any of P/E, cash-flow yield and return on equity; every top-50 stock
             has its risk figures
  size       total market value within 15% of last week's (same window)
  record     the live record still starts on the same day and its past reviews are unchanged
Warnings
  record     a past weekly value of the live record moved by more than 0.5 points (a vendor price revision)
  sectors    a sector with fewer than 5 stocks, or a different number of sectors than last week
"""
import json
import os
import sys
from datetime import date

from research.signal_monitor import spearman

DATA = os.path.join(os.path.dirname(__file__), "..", "data", "quant")
BLOCKS = ("ranking", "trend", "validation", "rating", "portfolio_risk", "live", "exposure", "evidence", "size_test", "costs",
          "research_log")
WINDOW_DAYS = 14


def _days(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def check(new, old=None, today=None, refreshed=False):
    """Returns {"checks": [{name, ok, blocking, detail}], "problems": [...], "warnings": [...]}."""
    today = today or date.today().isoformat()
    checks = []

    def add(name, ok, detail, blocking=True):
        checks.append({"name": name, "ok": bool(ok), "blocking": blocking, "detail": detail})

    rows = new.get("ranking") or []
    n = len(rows)
    # the three the desk cannot draw without, and any other block the last file had
    gone = [k for k in BLOCKS if not new.get(k) and (k in ("ranking", "trend", "live") or (old is not None and old.get(k)))]
    add("shape", not gone, "all blocks present" if not gone else f"missing: {', '.join(gone)}")

    ranks = [r.get("rank") for r in rows]
    tickers = [r.get("ticker") for r in rows]
    tops = sum(1 for r in rows if r.get("top"))
    ok = 900 <= n <= 1000 and ranks == list(range(1, n + 1)) and len(set(tickers)) == n and tops == min(50, n)
    detail = f"{n} stocks, {tops} marked top"
    if old and old.get("ranking"):
        m = len(old["ranking"])
        ok = ok and abs(n - m) <= 0.05 * m
        detail += f" (last week {m})"
    add("universe", ok, detail)

    as_of = new.get("as_of") or ""
    age = _days(as_of, today) if as_of else None
    ok = bool(as_of) and (old is None or not old.get("as_of") or as_of >= old["as_of"])
    if refreshed:
        ok = ok and age is not None and age <= 7
    add("date", ok, f"data as of {as_of or '?'}, {age} days old" + (f" (last file {old['as_of']})" if old and old.get("as_of") else ""))

    near = bool(old and old.get("as_of") and as_of and 0 <= _days(old["as_of"], as_of) <= WINDOW_DAYS and old.get("ranking"))
    if near:
        before = {r["ticker"] for r in old["ranking"] if r.get("top")}
        now = {r["ticker"] for r in rows if r.get("top")}
        stayed = len(before & now)
        add("top 50", stayed >= 30, f"{len(before) - stayed} of {len(before)} replaced since {old['as_of']}")
        prev = {r["ticker"]: r["rank"] for r in old["ranking"]}
        both = [(prev[r["ticker"]], r["rank"]) for r in rows if r["ticker"] in prev]
        rc = spearman([a for a, _ in both], [b for _, b in both]) if len(both) >= 30 else None
        add("ranking", rc is not None and rc >= 0.90,
            f"rank correlation with {old['as_of']}: {rc:.3f} over {len(both)} stocks" if rc is not None else "too few stocks in both files")
        cap_now = sum(r.get("mcap_bn") or 0 for r in rows)
        cap_before = sum(r.get("mcap_bn") or 0 for r in old["ranking"])
        move = cap_now / cap_before - 1 if cap_before > 0 else None
        add("size", move is not None and abs(move) <= 0.15,
            f"total market value {move * 100:+.1f}% against {old['as_of']}" if move is not None else "no market values last week")

    blank = sum(1 for r in rows if all((r.get("metrics") or {}).get(k) is None for k in ("pe", "fcf_yield", "roe")))
    no_risk = sum(1 for r in rows if r.get("top") and not r.get("risk")) if new.get("portfolio_risk") else 0
    add("blanks", n > 0 and blank <= 0.03 * n and no_risk == 0,
        f"{blank} stocks without P/E, cash-flow yield and return on equity; {no_risk} of the top 50 without risk figures")

    live, was = new.get("live") or {}, (old or {}).get("live") or {}
    if was:
        same_start = live.get("started") == was.get("started")
        past = was.get("reviews") or []
        same_reviews = (live.get("reviews") or [])[: len(past)] == past
        add("record", same_start and same_reviews,
            "live record: same start, past reviews unchanged" if same_start and same_reviews
            else f"live record changed: start {was.get('started')} -> {live.get('started')}, reviews kept: {same_reviews}")
        before = {s["date"]: s for s in was.get("series") or []}
        moved = [s["date"] for s in live.get("series") or [] if s["date"] in before and s["date"] != was.get("as_of")
                 and any(abs((s.get(k) or 0) - (before[s["date"]].get(k) or 0)) > 0.5 for k in ("model", "index"))]
        add("record values", not moved, "past weekly values unchanged" if not moved
            else f"past values moved on {', '.join(moved[:3])} (a price revision?)", blocking=False)

    per = {}
    for r in rows:
        per[r.get("sector")] = per.get(r.get("sector"), 0) + 1
    thin = [s for s, c in per.items() if c < 5]
    same_count = not (old and old.get("ranking")) or len(per) == len({r.get("sector") for r in old["ranking"]})
    add("sectors", not thin and same_count,
        f"{len(per)} sectors" + (f"; fewer than 5 stocks in {', '.join(map(str, thin))}" if thin else "")
        + ("" if same_count else "; a different number than last week"), blocking=False)

    return {"checked_at": today, "compared_with": (old or {}).get("as_of"), "checks": checks,
            "problems": [c for c in checks if not c["ok"] and c["blocking"]],
            "warnings": [c for c in checks if not c["ok"] and not c["blocking"]]}


def summary(result):
    """What the desk shows: the tally and the two week-on-week readings."""
    by = {c["name"]: c for c in result["checks"]}
    return {"checked_at": result["checked_at"], "compared_with": result["compared_with"],
            "passed": sum(1 for c in result["checks"] if c["ok"]), "total": len(result["checks"]),
            "warnings": [c["detail"] for c in result["warnings"]],
            "top_50": (by.get("top 50") or {}).get("detail"), "ranking": (by.get("ranking") or {}).get("detail")}


def _load(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    path, prev = os.path.join(DATA, "signals.json"), os.path.join(DATA, "signals.prev.json")
    new = _load(path)
    if new is None:
        print("quality gate: no signals.json to check")
        return 1
    result = check(new, _load(prev), refreshed="--refreshed" in argv)
    for c in result["checks"]:
        print(f"  {'ok  ' if c['ok'] else ('FAIL' if c['blocking'] else 'warn')}  {c['name']:<14} {c['detail']}")
    new["quality"] = summary(result)
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(new, fh, separators=(",", ":"))
    os.replace(tmp, path)
    if result["problems"]:
        print(f"quality gate: {len(result['problems'])} blocking problem(s); nothing will be uploaded")
        return 1
    print(f"quality gate: passed {new['quality']['passed']} of {new['quality']['total']}"
          + (f", {len(result['warnings'])} warning(s)" if result["warnings"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
