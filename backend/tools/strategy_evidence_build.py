"""Build data/strategy_evidence.json now (the server does it by itself once a week: services/strategy_evidence.py).

    cd backend && /root/ashare-venv/bin/python tools/strategy_evidence_build.py
    cd backend && /root/ashare-venv/bin/python tools/strategy_evidence_build.py --fewer-ok

Reads the ten-year prices the factor lab has cached on disk; it downloads nothing. A stock whose cached prices stop
before the last day is left out, so when the cache is behind the build would count fewer stocks than the file on
disk: then nothing is written and the two counts are printed. Bring the prices up to date first
(python -m tools.build_sp500_history --prices). --fewer-ok writes the file anyway, for when the smaller count is right.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services import strategy_evidence as ev  # noqa: E402

if __name__ == "__main__":
    try:
        ok = ev.refresh(force=True, fewer_ok="--fewer-ok" in sys.argv[1:])
    except ev.FewerStocks as exc:
        print(f"nothing built: {exc}. Bring the prices up to date (python -m tools.build_sp500_history --prices), "
              "or pass --fewer-ok if the smaller count is right.")
        sys.exit(2)
    print("built" if ok else "the factor lab's prices are not cached yet: nothing built")
    sys.exit(0 if ok else 1)
