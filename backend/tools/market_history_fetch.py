"""Fetch the century of daily US market returns the Monte Carlo's market part remembers (services/market_history.py).

    cd backend && .venv/bin/python tools/market_history_fetch.py           (the server: /root/ashare-venv/bin/python)

Once per machine is enough: only the years before a caller's own market series are used, and those do not change.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services import market_history as mh  # noqa: E402

if __name__ == "__main__":
    n = mh.fetch()
    days, rets = mh.load()
    print(f"market history: {n} days, {days[0]} to {days[-1]}  ->  {os.path.normpath(mh.PATH)}")
