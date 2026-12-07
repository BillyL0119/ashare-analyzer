"""Build data/level_evidence.json: the desk's test of support and resistance on many large US stocks
(services/level_evidence.py).

    cd backend && /root/ashare-venv/bin/python3 tools/level_evidence_build.py
    cd backend && /root/ashare-venv/bin/python3 tools/level_evidence_build.py --force

Reads the ten-year daily bars cached on disk; it downloads nothing. The study is run once: when a file of this
version of the method exists it is kept and only printed. --force builds it again, which is for a new version of
the method (levels.VERSION) or a build that went wrong, never for trying to get another answer.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services import level_evidence as ev  # noqa: E402


def _line(name: str, row: dict) -> str:
    decided = row["turned"] + row["went_on"]
    share = "-" if row.get("share") is None else f"{row['share']:.1f}%"
    return f"  {name:<22}{row['tests']:>8} tests {decided:>8} decided {share:>7} turned"


if __name__ == "__main__":
    had = ev.load() is not None
    force = "--force" in sys.argv[1:]
    data = ev.refresh(force=force)
    if not data:
        print("no daily bars are cached on disk: nothing built")
        sys.exit(1)
    print(("kept the existing file" if had and not force else "built") + f": {data['stocks']} stocks "
          f"({data['left_out']} left out: their bars stop early), {data['from']} to {data['as_of']}")
    for key in ("support", "control_support", "resistance", "control_resistance"):
        print(_line(key, data[key]))
    b, q, s = data["both"], data["quarters"], data["by_stock"]
    print(_line("levels, both sides", b["level"]))
    print(_line("control, both sides", b["control"]))
    print(f"  gap {b['gap']} points; quarters {q['n']}, mean gap {q['mean_gap']}, positive {q['positive']}, t {q['t']}; "
          f"stocks ahead {s['ahead']} of {s['n']}, median gap {s['median_gap']}; verdict: {data['verdict']}")
