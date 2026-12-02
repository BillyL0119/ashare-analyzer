"""
A century of the US stock market, day by day: the long memory of the Monte Carlo's market part
(services/portfolio_mc.py: the market's volatility model and its pool of past shocks).

Source: Kenneth R. French's data library, the daily "Mkt-RF" and "RF" columns since July 1926: the value-weighted
return of every US-listed stock, dividends included (from CRSP). Three years of prices cannot imagine 2008, ten
years have never seen it, and even thirty know two crashes; a hundred hold 1929, 1937, 1974, 1987, 2000, 2008 and
2020. The library is free for research and teaching. The file is not kept in the repository (data/market_long/ is
ignored) and its rows are never shown on the site: only what the simulation makes of them.

    cd backend && .venv/bin/python tools/market_history_fetch.py        # once per machine; again whenever you like

Only the part BEFORE a caller's own market series is used (the desk's index starts in 1998, the journal's SPY ten
years back), so the file never needs to be fresh: a copy years old gives the same answer.
Without the file every caller keeps the market history it has, as before 2026-12-02.
"""
import csv
import io
import logging
import os
import threading
import zipfile

import numpy as np

log = logging.getLogger("market_history")

URL = "https://mba.tuck.dartmouth.edu/pages/faculty/ken.french/ftp/F-F_Research_Data_Factors_daily_CSV.zip"
PATH = os.path.join(os.path.dirname(__file__), "..", "data", "market_long", "us_market_daily.csv")
MIN_DAYS = 20000                      # a real copy has more than 26,000 days: fewer means a broken download
_lock = threading.Lock()
_mem = {"mtime": None, "days": None, "returns": None}


def parse(raw: bytes):
    """(days as 'YYYY-MM-DD', daily log returns of the whole market) from the library's zip or its CSV."""
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            raw = z.read(z.namelist()[0])
    days, rets = [], []
    for line in raw.decode("latin-1").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 5 or len(parts[0]) != 8 or not parts[0].isdigit():
            continue
        try:
            total = (float(parts[1]) + float(parts[4])) / 100.0          # market minus bills, plus bills: percent a day
        except ValueError:
            continue
        if -0.5 < total < 0.5:
            days.append(f"{parts[0][:4]}-{parts[0][4:6]}-{parts[0][6:]}")
            rets.append(float(np.log1p(total)))
    return days, np.array(rets)


def fetch(timeout: int = 60) -> int:
    """Download the library's file and keep the two columns the simulation needs. Returns the number of days."""
    import requests
    r = requests.get(URL, timeout=timeout, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    days, rets = parse(r.content)
    if len(days) < MIN_DAYS or days != sorted(days):
        raise ValueError(f"the download does not look like the daily market file ({len(days)} days)")
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    with open(PATH + ".tmp", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "log_return"])
        w.writerows((d, f"{x:.8f}") for d, x in zip(days, rets))
    os.replace(PATH + ".tmp", PATH)
    return len(days)


def load():
    """(days, log returns) of the stored file, or None when it has not been fetched. Read once per file version."""
    try:
        m = os.path.getmtime(PATH)
    except OSError:
        return None
    with _lock:
        if _mem["mtime"] != m:
            try:
                with open(PATH, encoding="utf-8") as f:
                    rows = [(r["date"], float(r["log_return"])) for r in csv.DictReader(f)]
            except (OSError, ValueError, KeyError) as e:
                log.warning("market history unreadable: %s", e)
                return None
            if len(rows) < MIN_DAYS:
                return None
            _mem.update(mtime=m, days=[d for d, _ in rows], returns=np.array([x for _, x in rows]))
        return _mem["days"], _mem["returns"]


def before(first_day: str, since: str = None):
    """The stored returns on days strictly before `first_day` ('YYYY-MM-DD') and, when given, from `since` on;
    oldest first; empty without the file."""
    got = load()
    if not got:
        return np.empty(0)
    days, rets = got
    days = np.array(days)
    return rets[(int(np.searchsorted(days, since)) if since else 0): int(np.searchsorted(days, first_day))]


def extend(first_day: str, returns, since: str = None) -> np.ndarray:
    """A caller's own market returns (the first one is the return ON `first_day`) with the stored years before them
    in front, from `since` on or all of them. The caller's days stay the last ones, so the series still lines up
    with its holdings."""
    returns = np.asarray(returns, dtype=float)
    old = before(first_day, since)
    return np.concatenate([old, returns]) if len(old) else returns
