"""A-share Financial tab (/api/financial): the ratios come from the row names Sina's guideline page really has.
The code looked for Eastmoney-style names ("营业总收入同比增长(%)", "经营活动产生的现金流量净额(元)") and read the
gross margin from a row that is "--" for every stock, so three of the cards were always blank.
Rows captured from money.finance.sina.com.cn vFD_FinancialGuideLine pages (2026-12-16). No network."""
import importlib.util
import math
from datetime import date

import pytest

import stubs
stubs.stub()
if importlib.util.find_spec("bs4") is None:          # CI installs only pytest and numpy
    stubs._anything("bs4")

from routers import financial  # noqa: E402

NA = float("nan")                   # "--" on the page, after pd.to_numeric(errors="coerce")


def _row(day, cost, net, roe, growth, cf, gross=NA):
    return {"日期": day, "销售毛利率(%)": gross, "主营业务成本率(%)": cost, "销售净利率(%)": net,
            "净资产收益率(%)": roe, "主营业务收入增长率(%)": growth, "每股经营性现金流(元)": cf}


# 600519 Kweichow Moutai, the 2023 and 2024 pages
MOUTAI = [
    _row(date(2023, 3, 31), 7.4044, 55.5393, 9.53, 20.0028, 4.1751),
    _row(date(2023, 6, 30), 8.2019, 53.6564, 17.91, 20.7563, 24.1898),
    _row(date(2023, 9, 30), 8.2925, 53.0919, 24.28, 18.481, 39.8042),
    _row(date(2023, 12, 31), 8.0351, 52.488, 34.65, 19.0119, 53.0118),
    _row(date(2024, 3, 31), 7.3867, 54.3573, 10.04, 18.1127, 7.3137),
    _row(date(2024, 6, 30), 8.2397, 52.6991, 19.08, 17.7575, 29.1529),
    _row(date(2024, 9, 30), 8.4686, 52.1887, 25.59, 16.9537, 35.3618),
    _row(date(2024, 12, 31), 8.0688, 52.2734, 36.99, 15.712, 73.606),
]
# 000001 Ping An Bank, the 2026 page: a bank has no cost ratio, margin or revenue growth there
BANK = [
    _row(date(2026, 3, 31), NA, NA, 2.67, NA, 1.948),
    _row(date(2026, 6, 30), NA, NA, 4.69, NA, 11.0797),
    _row(date(2026, 9, 30), NA, NA, 7.04, NA, 14.5946),
]


def test_gross_margin_from_the_cost_ratio_and_changes_against_the_same_report_a_year_earlier():
    r = financial._ratios(list(reversed(MOUTAI)))          # any order: sorted by date
    assert r["date"] == "2024-12-31"
    assert r["gross_basis"] == "cost_ratio"
    latest = r["latest"]
    # Moutai's 2024 annual report: gross margin 91.93%, revenue +15.71%
    assert latest["gross_margin"] == {"value": 91.9312, "yoy": -0.03, "date": "2024-12-31"}
    assert latest["net_margin"] == {"value": 52.2734, "yoy": -0.21, "date": "2024-12-31"}
    assert latest["roe"] == {"value": 36.99, "yoy": 2.34, "date": "2024-12-31"}
    assert latest["revenue_growth"]["value"] == 15.712
    assert latest["operating_cf_per_share"] == {"value": 73.606, "yoy": 20.59, "date": "2024-12-31"}
    assert r["unavailable"] == ["operating_cf"]             # the page has no total operating cash flow
    assert [p["date"] for p in r["history"]["roe"]][:2] == ["2023-03-31", "2023-06-30"]


def test_no_figure_from_a_year_earlier_means_no_change():
    r = financial._ratios(MOUTAI[4:])                       # 2024 only
    assert r["latest"]["roe"] == {"value": 36.99, "yoy": None, "date": "2024-12-31"}


def test_a_bank_lists_what_the_source_does_not_have():
    r = financial._ratios(BANK)
    assert r["gross_basis"] is None
    assert r["unavailable"] == ["gross_margin", "net_margin", "revenue_growth", "operating_cf"]
    assert r["latest"]["roe"]["value"] == 7.04
    assert r["latest"]["gross_margin"] == {"value": None, "yoy": None, "date": "2026-09-30"}
    assert r["history"]["gross_margin"] == []


def test_a_reported_gross_margin_is_used_as_it_is():
    rows = [_row(date(2026, 9, 30), 70.0, 10.0, 5.0, 3.0, 1.0, gross=31.5)]
    r = financial._ratios(rows)
    assert r["gross_basis"] == "reported"
    assert r["latest"]["gross_margin"]["value"] == 31.5


def test_the_answer_keeps_its_fields_and_says_what_is_left_out(monkeypatch):
    pd = pytest.importorskip("pandas", minversion="1.0")
    monkeypatch.setattr(financial, "_get_yf_valuation", lambda s: {"pe_ttm": 4.6, "pb": 0.51})
    monkeypatch.setattr(financial, "_financial_indicator", lambda s, y: pd.DataFrame(BANK))
    out = financial._build_financial("000001")
    assert out["ratios_ok"] is True
    assert out["unavailable"] == ["gross_margin", "net_margin", "revenue_growth", "operating_cf"]
    assert out["profitability"]["roe"]["value"] == 7.04
    assert out["cashflow"]["operating_cf"] == {"value": None, "yoy": None, "date": "2026-09-30"}
    assert out["cashflow"]["operating_cf_per_share"]["value"] == 14.5946
    assert out["growth"]["revenue_growth"]["yoy"] is None
    assert set(out["history"]) >= {"pe", "pb", "gross_margin", "net_margin", "roe", "revenue_growth"}

    monkeypatch.setattr(financial, "_financial_indicator", lambda s, y: pd.DataFrame(MOUTAI))
    moutai = financial._build_financial("600519")
    assert moutai["profitability"]["gross_margin"]["basis"] == "cost_ratio"
    assert math.isclose(moutai["profitability"]["gross_margin"]["value"], 91.9312)


def test_when_sina_cannot_be_read_only_the_quote_figures_are_known(monkeypatch):
    def down(symbol, year):
        raise RuntimeError("Sina financial page unavailable")
    monkeypatch.setattr(financial, "_get_yf_valuation", lambda s: {"pe_ttm": 21.3, "pb": 7.2})
    monkeypatch.setattr(financial, "_financial_indicator", down)
    out = financial._build_financial("600519")
    assert out["ratios_ok"] is False
    assert out["unavailable"] == [] and out["profitability"] == {}
    assert out["valuation"] == {"pe_ttm": 21.3, "pb": 7.2}
