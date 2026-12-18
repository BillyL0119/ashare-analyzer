# The backend imports its modules as top-level packages (`from services import ...`), the way
# uvicorn runs it from backend/. Put backend/ on the path so `pytest backend/tests` works from the
# repo root too.
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _no_stored_market_history(tmp_path, monkeypatch):
    """Tests never read the century of market returns a developer's machine may have fetched
    (data/market_long/): results must not depend on a file that is not in the repository."""
    from services import market_history
    monkeypatch.setattr(market_history, "PATH", str(tmp_path / "no-market-history.csv"))
    monkeypatch.setattr(market_history, "_mem", {"mtime": None, "days": None, "returns": None})


@pytest.fixture(autouse=True)
def _nasdaq_breaker_closed():
    """Every test starts with Nasdaq's breaker closed (services/nasdaq.py): a test that makes requests fail must not
    hold back the requests of the tests after it."""
    try:
        from services import nasdaq
    except Exception:           # a test environment without the module's dependencies
        yield
        return
    nasdaq.reset_breaker()
    yield
    nasdaq.reset_breaker()


@pytest.fixture(autouse=True)
def _no_saved_us_list(tmp_path, monkeypatch):
    """The screener's copy of Nasdaq's company list (routers/screener.py) is read and written in a temporary folder:
    tests never see a developer's copy nor write into backend/data."""
    try:
        from routers import screener
    except Exception:           # a test environment without the module's dependencies
        return
    monkeypatch.setattr(screener, "_UNIVERSE_CACHE", str(tmp_path / "us_universe.cache.json"))
