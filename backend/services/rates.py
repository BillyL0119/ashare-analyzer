"""
What idle cash earns in the public back-tests: the 3-month US Treasury bill rate (FRED series TB3MS, monthly
average, % a year). A timing rule that sits in cash part of the time should be credited with the interest; leaving
it out makes "stay invested" look better than it is.

Cached in data/rates/TB3MS.csv (not in the repo), refetched when older than a week; a month with no figure yet uses
the latest published one. If FRED cannot be reached and there is no file, cash earns nothing (the conservative side)
and `available()` says so, so the page can tell the reader. Other markets' cash is not modelled (0%).
(The admin desk's research keeps its own copy: research/rates.py.)
"""
import csv
import io
import logging
import os
import threading
import time

import requests

log = logging.getLogger("rates")

PATH = os.path.join(os.path.dirname(__file__), "..", "data", "rates", "TB3MS.csv")
URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=TB3MS"
_lock = threading.Lock()
_mem = {"at": 0.0, "rates": {}}


def parse(text: str) -> dict:
    """{'YYYY-MM': percent a year} from FRED's CSV."""
    out = {}
    for row in csv.DictReader(io.StringIO(text)):
        try:
            out[row["observation_date"][:7]] = float(row["TB3MS"])
        except (KeyError, TypeError, ValueError):
            pass
    return out


def tbill_by_month() -> dict:
    with _lock:
        if _mem["rates"] and time.time() - _mem["at"] < 6 * 3600:
            return _mem["rates"]
        try:
            stale = not os.path.exists(PATH) or time.time() - os.path.getmtime(PATH) > 7 * 86400
            if stale:
                r = requests.get(URL, timeout=20)
                r.raise_for_status()
                if len(parse(r.text)) > 100:                       # a real answer, not an error page
                    os.makedirs(os.path.dirname(PATH), exist_ok=True)
                    with open(PATH + ".tmp", "w", encoding="utf-8") as f:
                        f.write(r.text)
                    os.replace(PATH + ".tmp", PATH)
        except Exception as e:
            log.warning("T-bill rates not refreshed: %s", e)
        try:
            with open(PATH, encoding="utf-8") as f:
                rates = parse(f.read())
        except OSError:
            rates = {}
        _mem.update(at=time.time(), rates=rates)
        return rates


def available() -> bool:
    return bool(tbill_by_month())


def daily_returns(dates: list, rates: dict = None) -> list:
    """The return of one trading day in cash for each date ('YYYY-MM-DD'), from that month's annual rate
    (a month not published yet: the latest earlier month; nothing known: 0)."""
    rates = tbill_by_month() if rates is None else rates
    if not rates:
        return [0.0] * len(dates)
    months = sorted(rates)
    out, memo = [], {}
    for d in dates:
        m = d[:7]
        if m not in memo:
            if m in rates:
                pct = rates[m]
            else:
                earlier = [x for x in months if x <= m]
                pct = rates[earlier[-1]] if earlier else rates[months[0]]
            memo[m] = (1 + pct / 100) ** (1 / 252) - 1
        out.append(memo[m])
    return out


def average_annual(dates: list, rates: dict = None) -> float:
    """The average annual rate over the dates, in percent (for the page's note)."""
    d = daily_returns(dates, rates)
    return round(((1 + sum(d) / len(d)) ** 252 - 1) * 100, 2) if d else 0.0
