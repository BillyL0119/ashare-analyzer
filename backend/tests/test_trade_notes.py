"""买入前检查: notes about a planned trade (desk level, earnings soon, concentration, shorting, cash)."""
import pytest

pytest.importorskip("fastapi")
from routers.journal import trade_notes  # noqa: E402

RANK = [{"rank": i + 1, "ticker": f"S{i + 1}", "top": i < 2, "keep": i < 3, "sector": "Energy" if i < 5 else "Technology",
         "metrics": {}} for i in range(10)]
RANK[9]["metrics"] = {"short_pct": 14.0, "return_1y": 75.0}
DEP = [{"id": "d", "type": "deposit", "date": "2026-01-02", "amount": 10000}]


def codes(notes):
    return {n["code"]: n for n in notes}


def test_level_d_short_and_big_move_are_flagged():
    n = codes(trade_notes(DEP, {"type": "buy", "ticker": "S10", "shares": 1, "price": 100}, RANK, {}, {}))
    assert n["level"]["grade"] == "D" and n["level"]["level"] == "warn"
    assert n["short"]["pct"] == 14.0 and "big_move" in n


def test_model_tag_on_a_stock_the_rule_would_not_buy():
    n = codes(trade_notes(DEP, {"type": "buy", "ticker": "S6", "shares": 1, "price": 100, "tag": "model"}, RANK, {}, {}))
    assert n["model_tag_mismatch"]["grade"] == "C"
    n = codes(trade_notes(DEP, {"type": "buy", "ticker": "S1", "shares": 1, "price": 100, "tag": "model"}, RANK, {}, {}))
    assert "model_tag_mismatch" not in n and n["level"]["grade"] == "A"


def test_unrated_ticker_and_earnings_soon():
    n = codes(trade_notes(DEP, {"type": "buy", "ticker": "VOO", "shares": 1, "price": 100}, RANK, {}, {},
                          earnings={"date": "2026-02-10", "timing": "after_close"}, today="2026-02-01"))
    assert "not_rated" in n and n["earnings_soon"]["days"] == 9
    n = codes(trade_notes(DEP, {"type": "buy", "ticker": "S1", "shares": 1, "price": 100}, RANK, {}, {},
                          earnings={"date": "2026-03-30"}, today="2026-02-01"))
    assert "earnings_soon" not in n


def test_concentration_and_cash():
    n = codes(trade_notes(DEP, {"type": "buy", "ticker": "S1", "shares": 30, "price": 100}, RANK, {}, {}))
    assert n["big_position"]["pct"] == 30.0 and "big_sector" not in n                   # 30% of one sector is fine
    n = codes(trade_notes(DEP, {"type": "buy", "ticker": "S1", "shares": 45, "price": 100}, RANK, {}, {}))
    assert n["big_sector"]["sector"] == "Energy" and n["big_sector"]["pct"] == 45.0
    n = codes(trade_notes(DEP, {"type": "buy", "ticker": "S1", "shares": 200, "price": 100}, RANK, {}, {}))
    assert n["cash_short"]["cash"] == 10000


def test_sell_notes():
    entries = DEP + [{"id": "b", "type": "buy", "date": "2026-01-20", "ticker": "S2", "shares": 10, "price": 100, "fee": 0,
                      "reason": "rule", "tag": "model"}]
    n = codes(trade_notes(entries, {"type": "sell", "ticker": "S2", "shares": 10, "price": 80}, RANK, {"S2": 80}, {},
                          today="2026-02-01"))
    assert n["short_hold"]["days"] == 12
    assert n["rule_still_holds"]["grade"] == "A"
    assert n["selling_at_loss"]["pct"] == -20.0
