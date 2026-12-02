"""Build data/strategy_evidence.json now (the server does it by itself once a week: services/strategy_evidence.py).

    cd backend && /root/ashare-venv/bin/python tools/strategy_evidence_build.py

Reads the ten-year prices the factor lab has cached on disk; it downloads nothing.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services import strategy_evidence as ev  # noqa: E402

if __name__ == "__main__":
    ok = ev.refresh(force=True)
    print("built" if ok else "the factor lab's prices are not cached yet: nothing built")
    sys.exit(0 if ok else 1)
