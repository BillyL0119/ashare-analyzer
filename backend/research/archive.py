"""
Every week's full ranking, kept as it was published: the desk's point-in-time record of its own output.

A research desk can only check its model on the future if it keeps what the model SAID, not what today's code and
today's revised data would say about the past. backend/data/quant/archive/ranking_<as_of>.json.gz holds, per week:
ticker, rank, level (A top 50, B rest of the keep zone, C middle, D bottom 30%: frontend ratingText.levelOf) and
sector of every scored stock. The first file written for a date is never replaced. Derived numbers only; the
folder is copied to the server with the live record (tools/quant_publish.py), and research/signal_monitor.py reads
it to compare the ranking with what the stocks then did.
"""
import gzip
import json
import os

DIR = os.path.join(os.path.dirname(__file__), "..", "data", "quant", "archive")


def level(row, size):
    if row.get("top"):
        return "A"
    if row.get("keep"):
        return "B"
    return "D" if row["rank"] > size * 0.7 else "C"


def compact(data):
    rows = data["ranking"]
    n = len(rows)
    return {"as_of": data["as_of"], "generated_at": data.get("generated_at"), "size": n,
            "invested_share": ((data.get("trend") or {}).get("split") or {}).get("fraction_now"),
            "rows": [[r["ticker"], r["rank"], level(r, n), r.get("sector")] for r in rows]}


def save(data, folder=None):
    """Write this week's ranking unless that date is already kept. Returns the path when written, else None."""
    folder = folder or DIR
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, f"ranking_{data['as_of']}.json.gz")
    if os.path.exists(path):
        return None
    tmp = path + ".tmp"
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        json.dump(compact(data), fh, separators=(",", ":"))
    os.replace(tmp, path)
    return path


def load_all(folder=None):
    """Every kept ranking, oldest first. A file that cannot be read is skipped."""
    folder = folder or DIR
    out = []
    try:
        names = sorted(n for n in os.listdir(folder) if n.startswith("ranking_") and n.endswith(".json.gz"))
    except OSError:
        return out
    for name in names:
        try:
            with gzip.open(os.path.join(folder, name), "rt", encoding="utf-8") as fh:
                out.append(json.load(fh))
        except (OSError, ValueError, EOFError):
            continue
    return sorted(out, key=lambda a: a["as_of"])
