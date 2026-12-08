"""Home panel for CN/HK/JP: the movers are the two biggest gainers and losers, largest move first."""
import stubs
stubs.stub()
from routers.home_lesson import lesson_day, lesson_ttl, pick_movers, quote_day  # noqa: E402


def test_pick_movers():
    rows = [{"symbol": s, "pct": p} for s, p in (("A", 1.0), ("B", 5.0), ("C", -7.0), ("D", -0.5), ("E", 3.0), ("F", None), ("G", 0))]
    assert [r["symbol"] for r in pick_movers(rows)] == ["C", "B", "E", "D"]
    assert pick_movers([]) == []


def test_the_day_is_the_quotes_own_day_when_the_source_says_it():
    """US: the history holds completed sessions only, so the answer was dated the day before the live price."""
    assert quote_day("2026-12-08 11:36:20") == "2026-12-08" and quote_day("2026-12-08") == "2026-12-08"
    assert quote_day(None) is None and quote_day("") is None and quote_day("11:36") is None and quote_day(20261208) is None
    history = [{"date": "2026-12-04", "close": 1.0}, {"date": "2026-12-07", "close": 2.0}]
    assert lesson_day({"as_of": "2026-12-08", "history": history}) == "2026-12-08"
    assert lesson_day({"as_of": None, "history": history}) == "2026-12-07"          # no stamp: the history's last day
    assert lesson_day({"history": history}) == "2026-12-07"                          # A-shares, Hong Kong, Japan
    assert lesson_day({"history": []}) is None and lesson_day({}) is None


def test_the_us_answer_is_not_kept_so_it_shows_the_same_quote_as_the_us_card():
    assert lesson_ttl("us", {"breadth": None}) == 0
    assert lesson_ttl("cn", {"breadth": None}) == 60 and lesson_ttl("cn", {"breadth": {"advancing": 1}}) == 300
    assert lesson_ttl("hk", {}) == 300 and lesson_ttl("jp", {}) == 300
