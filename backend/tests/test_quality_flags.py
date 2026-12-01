"""Desk flags for profits far above a company's own normal (research/quality_flags.py)."""
import pytest

pd = pytest.importorskip("pandas", minversion="1.0")
from research.quality_flags import flags_for  # noqa: E402


def quarters(rev, op, ni, fcf):
    n = len(rev)
    return pd.DataFrame({"reportperiod": [f"20{20 + i // 4}-{3 * (i % 4) + 3:02d}-28" for i in range(n)],
                         "revenue": rev, "opinc": op, "netinc": ni, "fcf": fcf})


def codes(q):
    return {f["code"]: f for f in flags_for(q)}


STEADY = dict(rev=[100.0] * 16, op=[10.0] * 16, ni=[7.0] * 16, fcf=[6.0] * 16)


def test_steady_company_has_no_flags():
    assert flags_for(quarters(**STEADY)) == []


def test_margin_jump_and_cash_spike():
    q = quarters(rev=[100.0] * 16, op=[10.0] * 12 + [20.0] * 4, ni=[7.0] * 12 + [9.0] * 4, fcf=[6.0] * 12 + [13.0] * 4)
    c = codes(q)
    assert c["margin_jump"]["now"] == 20.0 and c["margin_jump"]["normal"] == 10.0
    assert "cash_spike" in c                                           # 52 a year vs 24
    assert "profit_jump" not in c                                      # +29% only


def test_profit_jump_needs_flat_revenue_and_ignores_one_bad_year():
    # one write-off year right before: compared with the middle of three years, recovery is not a "jump"
    q = quarters(rev=[100.0] * 16, op=[10.0] * 16, ni=[7.0] * 8 + [1.0] * 4 + [7.5] * 4, fcf=[6.0] * 16)
    assert "profit_jump" not in codes(q)
    q = quarters(rev=[100.0] * 16, op=[10.0] * 16, ni=[7.0] * 12 + [12.0] * 4, fcf=[6.0] * 16)
    assert codes(q)["profit_jump"]["profit_growth"] == 71
    q = quarters(rev=[100.0] * 12 + [130.0] * 4, op=[10.0] * 16, ni=[7.0] * 12 + [12.0] * 4, fcf=[6.0] * 16)
    assert "profit_jump" not in codes(q)                               # revenue grew 30%: real growth


def test_net_income_above_operating_income():
    q = quarters(rev=[100.0] * 16, op=[10.0] * 16, ni=[7.0] * 15 + [40.0], fcf=[6.0] * 16)
    assert "below_line" in codes(q)


def test_short_history_gives_no_flags():
    assert flags_for(quarters(rev=[100.0] * 6, op=[10.0] * 6, ni=[30.0] * 6, fcf=[6.0] * 6)) == []
