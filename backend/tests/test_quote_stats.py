"""routers/quote_stats.py: the Statistics figures computed from saved Nasdaq answers (tests/fixtures/nasdaq,
an AAPL snapshot of 2026-11-17). No network."""
import json
import pathlib
from datetime import date

import pytest

from routers import quote_stats as qs
from services import nasdaq as nq

FIX = pathlib.Path(__file__).parent / "fixtures" / "nasdaq"


def fixture(name):
    return json.loads((FIX / f"{name}.json").read_text())["data"]


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr(nq, "_mem", {})
    monkeypatch.setattr(nq, "_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(nq, "asset_class", lambda sym: "stocks")

    def no_network(*a, **kw):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(nq.requests, "get", no_network)


def fake_get(path, params=None, timeout=8):
    table = [("financials", None), ("earnings-forecast", "forecast"), ("peg-ratio", "peg"),
             ("short-interest", "short"), ("institutional-holdings", "institutions"),
             ("company/AAPL/revenue", "revenue")]
    if "financials" in path:
        return fixture("financials_q" if (params or {}).get("frequency") == 2 else "financials_a")
    for part, name in table[1:]:
        if part in path:
            return fixture(name)
    return None


@pytest.fixture
def ctx(monkeypatch):
    monkeypatch.setattr(nq, "get", fake_get)
    monkeypatch.setattr(nq, "daily_history", lambda sym: HIST[sym])
    monkeypatch.setattr(nq, "dividends", lambda sym: DIVS)
    monkeypatch.setattr(nq, "beta_5y_monthly", lambda sym: 1.07)
    return qs._gather("AAPL", "stocks")


def bars(start_price, n, end="2026-11-17"):
    """n daily bars ending on `end`, closes rising one cent a day; weekdays do not matter here."""
    last = date.fromisoformat(end)
    out = []
    for i in range(n):
        d = date.fromordinal(last.toordinal() - (n - 1 - i))
        out.append({"date": d.isoformat(), "open": 0, "high": 0, "low": 0,
                    "close": round(start_price + i * 0.01, 2), "volume": 1000.0})
    return out


HIST = {"AAPL": bars(100, 400), "SPY": bars(50, 400)}
DIVS = [{"ex_date": "2026-02-09", "amount": 0.27, "pay_date": "2026-02-12", "type": "Cash"},
        {"ex_date": "2026-05-11", "amount": 0.27, "pay_date": "2026-05-14", "type": "Cash"},
        {"ex_date": "2026-08-10", "amount": 0.27, "pay_date": "2026-08-13", "type": "Cash"},
        {"ex_date": "2026-11-12", "amount": 0.27, "pay_date": "2026-11-16", "type": "Cash"},
        {"ex_date": "2025-11-10", "amount": 0.26, "pay_date": "2025-11-13", "type": "Cash"}]
TODAY = date(2026, 11, 18)


def rows(ctx, price=351.91):
    payload = qs.build_payload("AAPL", ctx, price, fixture("summary")["summaryData"], today=TODAY)
    return payload, {r["key"]: r for g in payload["groups"] for r in g["rows"]}


def test_statements_are_converted_to_dollars(ctx):
    q = ctx["quarterly"]
    assert q["periods"][0] == "2026-09-26"
    assert q["inc"]["Total Revenue"][0] == 114_477_000_000        # Nasdaq prints thousands
    assert q["ratios"]["Quick Ratio"][0] == pytest.approx(93.76218)   # ratios are not scaled


def test_payload_shape_and_order(ctx):
    payload, by = rows(ctx)
    assert [g["key"] for g in payload["groups"]] == [k for k, _ in qs.GROUPS]
    assert [r["key"] for g in payload["groups"] for r in g["rows"]] == [k for _, ks in qs.GROUPS for k in ks]
    assert payload["fiscal"] == {"fy_end_month": 9, "mrq": "2026-09-26"}
    assert payload["source"] == "Nasdaq" and payload["currency"] == "USD"
    assert all(r["fmt"] and "period" in r for r in by.values())


def test_ttm_sums_four_quarters(ctx):
    _, by = rows(ctx)
    q = ctx["quarterly"]["inc"]
    assert by["revenue_ttm"]["value"] == sum(q["Total Revenue"])
    assert by["net_income_ttm"]["value"] == sum(q["Net Income"])
    ebitda = sum(q["Earnings Before Interest and Tax"]) + sum(ctx["quarterly"]["cf"]["Depreciation"])
    assert by["ebitda_ttm"]["value"] == ebitda
    cf = ctx["quarterly"]["cf"]
    assert by["free_cash_flow_ttm"]["value"] == sum(cf["Net Cash Flow-Operating"]) + sum(cf["Capital Expenditures"])
    assert by["capex_ttm"]["value"] < 0


def test_balance_sheet_figures_match_nasdaqs_own_ratios(ctx):
    _, by = rows(ctx)
    q = ctx["quarterly"]
    # Nasdaq's financialRatiosTable prints the current ratio as 102.31998 %
    assert by["current_ratio_mrq"]["value"] == pytest.approx(q["ratios"]["Current Ratio"][0] / 100, abs=0.005)
    assert by["quick_ratio_mrq"]["value"] == pytest.approx(0.94, abs=0.005)
    assert by["total_cash_mrq"]["value"] == 36_305_000_000 + 20_417_000_000
    assert by["total_debt_mrq"]["value"] == 11_903_000_000 + 68_208_000_000
    assert by["debt_equity_mrq"]["value"] == pytest.approx(80_111 / 112_093 * 100, abs=0.01)
    assert by["debt_equity_mrq"]["fmt"] == "pct"


def test_valuation(ctx):
    _, by = rows(ctx)
    mc = 5_112_857_593_060
    assert by["market_cap"]["value"] == mc
    assert by["pe_ttm"]["value"] == nq.pe_ttm(351.91, ctx["eps_ttm"])
    assert by["pe_forward"]["value"] == round(351.91 / 9.45, 2)     # first fiscal year after FY ending 2026-09-26
    assert by["peg_forward"]["value"] == 3.39
    rev = by["revenue_ttm"]["value"]
    assert by["price_sales_ttm"]["value"] == pytest.approx(mc / rev, abs=0.01)
    assert by["price_book_mrq"]["value"] == pytest.approx(mc / 112_093_000_000, abs=0.01)
    ev = mc + 80_111_000_000 - 56_722_000_000
    assert by["enterprise_value"]["value"] == ev
    assert by["ev_revenue_ttm"]["value"] == pytest.approx(ev / rev, abs=0.01)
    assert by["ev_ebitda_ttm"]["value"] == pytest.approx(ev / by["ebitda_ttm"]["value"], abs=0.01)


def test_margins_and_returns_are_percent_numbers(ctx):
    _, by = rows(ctx)
    rev = by["revenue_ttm"]["value"]
    assert by["gross_margin_ttm"]["value"] == pytest.approx(by["gross_profit_ttm"]["value"] / rev * 100, abs=0.01)
    assert 20 < by["profit_margin_ttm"]["value"] < 35
    assert by["roe_ttm"]["value"] == pytest.approx(by["net_income_ttm"]["value"] / 112_093_000_000 * 100, abs=0.01)
    assert by["roa_ttm"]["value"] == pytest.approx(by["net_income_ttm"]["value"] / 404_548_000_000 * 100, abs=0.01)


def test_share_statistics_and_short_interest(ctx):
    _, by = rows(ctx)
    assert by["shares_outstanding"]["value"] == 14_532_000_000
    assert by["institutional_pct"]["value"] == 76.83
    assert by["shares_short"]["value"] == 144_791_472 and by["shares_short"]["as_of"] == "2026-10-30"
    assert by["shares_short_prior"]["value"] == 131_591_865 and by["shares_short_prior"]["as_of"] == "2026-10-15"
    assert by["short_ratio"]["value"] == 3.36
    assert by["short_pct_shares_out"]["value"] == round(144_791_472 / 14_532_000_000 * 100, 2)
    assert by["avg_volume_3m"]["value"] == 1000 and by["avg_volume_10d"]["value"] == 1000


def test_dividends(ctx):
    _, by = rows(ctx)
    assert by["forward_dividend_rate"]["value"] == 1.08 and by["forward_dividend_yield"]["value"] == 0.31
    assert by["trailing_dividend_rate"]["value"] == 1.08           # four 0.27 payments in the last 365 days; 2025-11-10 is older
    assert by["trailing_dividend_yield"]["value"] == round(1.08 / 351.91 * 100, 2)
    assert by["payout_ratio"]["value"] == round(1.08 / ctx["eps_ttm"] * 100, 2)
    assert by["dividend_date"]["value"] == "2026-11-16" and by["ex_dividend_date"]["value"] == "2026-11-12"


def test_price_history(ctx):
    _, by = rows(ctx)
    assert by["week52_high"]["value"] == 360.83 and by["week52_low"]["value"] == 243.42
    h = HIST["AAPL"]
    assert by["ma_50"]["value"] == round(sum(r["close"] for r in h[-50:]) / 50, 2)
    assert by["ma_200"]["value"] == round(sum(r["close"] for r in h[-200:]) / 200, 2)
    year_ago = [r for r in h if r["date"] <= "2025-11-17"][-1]["close"]
    assert by["change_52w"]["value"] == nq.pct_change(h[-1]["close"], year_ago)
    assert by["beta_5y_monthly"]["value"] == 1.07


def test_eps_pe_beta_are_the_shared_figures(ctx):
    payload, by = rows(ctx)
    assert payload["summary"] == {"beta_5y_monthly": 1.07, "eps_ttm": ctx["eps_ttm"], "pe_ttm": by["pe_ttm"]["value"]}
    assert by["eps_ttm"]["value"] == ctx["eps_ttm"]
    assert by["pe_ttm"]["value"] == nq.pe_ttm(351.91, ctx["eps_ttm"])


def test_pe_moves_with_the_live_price(ctx):
    _, a = rows(ctx, 351.91)
    _, b = rows(ctx, 400.0)
    assert b["pe_ttm"]["value"] > a["pe_ttm"]["value"]
    assert b["market_cap"]["value"] == a["market_cap"]["value"]     # market cap is Nasdaq's own figure


def test_year_over_year_growth_needs_a_quarter_a_year_back(ctx):
    items = [{"period_end": "2025-09-27", "revenue": 100.0, "eps": 1.0},
             {"period_end": "2026-06-27", "revenue": 150.0, "eps": 2.0},
             {"period_end": "2026-09-26", "revenue": 110.0, "eps": 1.1}]
    assert qs._yoy(items, "revenue") == (110.0, 100.0)
    assert qs._yoy(items[1:], "revenue") == (None, None)            # no quarter 350-380 days earlier


def test_loss_maker_and_negative_equity_give_no_ratios(ctx):
    ctx = dict(ctx)
    ctx["eps_ttm"] = -1.5
    q = json.loads(json.dumps(ctx["quarterly"]))
    q["bal"]["Total Equity"][0] = -5_000_000_000.0
    ctx["quarterly"] = q
    _, by = rows(ctx)
    assert by["pe_ttm"]["value"] is None and by["payout_ratio"]["value"] is None
    assert by["price_book_mrq"]["value"] is None and by["roe_ttm"]["value"] is None
    assert by["debt_equity_mrq"]["value"] is None


def test_a_missing_quarter_blanks_the_ttm_rows(ctx):
    ctx = dict(ctx)
    q = json.loads(json.dumps(ctx["quarterly"]))
    q["periods"][1] = "2026-03-01"          # not a quarter gap any more
    q["periods"][3] = "2025-03-01"
    ctx["quarterly"] = q
    _, by = rows(ctx)
    assert by["revenue_ttm"]["value"] is None and by["ebitda_ttm"]["value"] is None
    assert by["current_ratio_mrq"]["value"] is not None            # balance-sheet rows only need the latest quarter


def test_per_share_figures_count_every_share_class(ctx):
    """GOOGL and BRK.B on 2026-12-15: Nasdaq's share count is one class's, the market cap and the statements are
    the whole company's, so book value per share came out twice too high. The market cap's count is taken when it
    is confirmed: Tencent counts as many shares of every class (`whole`), or another class is listed."""
    assert qs.company_shares(5_868_000_000, 3_225_900_000_000, [262.40], whole=12_294_000_000) == \
        pytest.approx(12_294_000_000, rel=1e-3)
    assert qs.company_shares(5_868_000_000, 3_225_900_000_000, [262.40], other_class=True) == \
        pytest.approx(12_294_000_000, rel=1e-3)
    # BRK.B: Tencent's count (2,124.5M B shares) is 3.7% under Nasdaq's 2,206M, and BRK.A is listed
    assert qs.company_shares(1_404_000_000, 1_223_000_000_000, [554.33], whole=2_124_519_233) == \
        pytest.approx(2_206_000_000, rel=1e-3)
    assert qs.company_shares(1_404_000_000, 1_223_000_000_000, [554.33], other_class=True) == \
        pytest.approx(2_206_000_000, rel=1e-3)
    assert qs.company_shares(14_532_000_000, 4_761_178_788_660, [327.63], whole=14_532_182_000) == 14_532_000_000
    assert qs.company_shares(None, 3_225_900_000_000, [None, 262.40]) == pytest.approx(12_294_000_000, rel=1e-3)
    assert qs.company_shares(5_868_000_000, None, [262.40]) == 5_868_000_000
    assert qs.company_shares(None, None, [262.40]) is None and qs.company_shares(None, 1e12, [None]) is None
    # NET on 12-16: a second class of a tenth of the shares (9.9% apart) is counted; V's 4% is not
    assert qs.company_shares(323_000_000, 359_000_000 * 350.17, [350.17], whole=358_400_000) == pytest.approx(359_000_000)
    assert qs.company_shares(1_723_000_000, 1_796_000_000 * 417.06, [417.06], whole=1_864_300_000) == 1_723_000_000
    # one class's count against the whole company's market cap: the per-share rows follow the market cap
    mc, price = 5_112_857_593_060, 351.91
    payload = qs.build_payload("AAPL", {**ctx, "shares_outstanding": 7_266_000_000}, price,
                               fixture("summary")["summaryData"], today=TODAY, whole=mc / price)
    by = {r["key"]: r for g in payload["groups"] for r in g["rows"]}
    assert by["book_value_per_share_mrq"]["value"] == pytest.approx(112_093_000_000 / (mc / price), abs=0.01)
    assert price / by["book_value_per_share_mrq"]["value"] == pytest.approx(by["price_book_mrq"]["value"], rel=2e-3)
    assert by["revenue_per_share_ttm"]["value"] == pytest.approx(by["revenue_ttm"]["value"] / (mc / price), abs=0.01)
    assert price / by["revenue_per_share_ttm"]["value"] == pytest.approx(by["price_sales_ttm"]["value"], rel=2e-3)
    assert by["cash_per_share_mrq"]["value"] == pytest.approx(56_722_000_000 / (mc / price), abs=0.01)
    assert by["shares_outstanding"]["value"] == 7_266_000_000            # the listed class's own count, as before
    # a company with one class keeps Nasdaq's count for every row
    _, one = rows(ctx)
    assert one["book_value_per_share_mrq"]["value"] == round(112_093_000_000 / 14_532_000_000, 2)
    # Nasdaq's market cap is worked out at its latest trade overnight and at its "Closed at" price after hours,
    # neither of which need be the close shown. A one-class company 15% up after hours keeps its own count when the
    # market cap is at its latest trade (`mc_prices` first), or at the "Closed at" price (second)
    jumped = {**fixture("summary")["summaryData"], "MarketCap": {"label": "Market Cap", "value": f"{mc * 1.15:,.0f}"}}
    for mc_prices in ((price * 1.15, price), (price * 0.99, price * 1.15)):
        late = qs.build_payload("AAPL", ctx, price, jumped, today=TODAY, mc_prices=mc_prices, whole=14_532_182_000)
        late = {r["key"]: r for g in late["groups"] for r in g["rows"]}
        assert late["book_value_per_share_mrq"]["value"] == one["book_value_per_share_mrq"]["value"], mc_prices
    # measured at the close alone the market cap is 15% off the listed count, but nothing confirms a second class:
    # Tencent's count is the listed one
    assert qs.company_shares(14_532_000_000, mc * 1.15, [price], whole=14_532_182_000) == 14_532_000_000
    assert qs.company_shares(14_532_000_000, mc * 1.15, [price]) == 14_532_000_000
    # GOOGL at 03:30 on 2026-12-16: overnight trade 263.38, close 262.57, market cap 3,243.6B; Class A alone 5.868B.
    # The company's count is worked out at the first price, the trade the market cap follows
    assert qs.company_shares(5_868_000_000, 3_243_600_000_000, [263.38, 262.40, 262.57], whole=12_294_000_000) == \
        pytest.approx(3_243_600_000_000 / 263.38)


def test_a_market_cap_that_is_not_the_companys_keeps_the_listed_count(ctx):
    """WMB on 2026-12-16 (one class of shares): Nasdaq's market cap of $173.4B at 68.34 is 2,538M shares, twice the
    1,250M its own holdings report and Tencent count (Tencent's whole-company cap $85.5B). Taking the market cap's
    count halved book value per share (12.59 -> 6.19), revenue per share (10.0 -> 4.92) and cash per share. The same
    happened to Ferrari (special voting shares), PG&E, Accenture and Diageo. Figures as Nasdaq and Tencent gave them."""
    cases = {           # listed (Nasdaq), Nasdaq's market cap, its price, Tencent's count of every class
        "WMB": (1_250_000_000, 173_439_734_214, 68.34, 1_250_202_516),
        "RACE": (175_000_000, 90_974_010_937, 389.05, 175_055_207),
        "PCG": (2_202_000_000, 38_795_508_416, 14.475, 2_202_400_000),
        "ACN": (590_000_000, 145_700_000_000, 217.20, 590_700_000),
        "DEO": (557_000_000, 60_500_000_000, 99.50, 556_159_486),
        "TM": (1_460_000_000, 265_000_000_000, 203.32, 1_173_289_700),       # all three apart: the listed count
    }
    for sym, (listed, mc, price, whole) in cases.items():
        assert qs.company_shares(listed, mc, [price], whole=whole) == listed, sym
        assert qs.company_shares(listed, mc, [price]) == listed, sym                    # Tencent unavailable
    # all three apart again (On Holding: Class B shares carry a tenth of a Class A share's economic rights; XP), and
    # the lists show Tencent's figure: the listed count, as before 2026-12
    assert qs.company_shares(302_000_000, 17_065_030_660, [28.28], whole=334_524_658) == 302_000_000
    assert qs.company_shares(403_000_000, 8_777_373_769, [14.635], whole=495_778_622) == 403_000_000
    # Tradeweb's market cap counts its unlisted Class B, C and D shares, and Tencent counts them too, a tenth fewer:
    # confirmed within CONFIRM_GAP, as the lists keep Nasdaq's figure (11.0% above Tencent's, under screener.CAP_GAP)
    assert qs.company_shares(112_000_000, 28_821_783_017, [124.16], whole=209_077_338) == \
        pytest.approx(28_821_783_017 / 124.16)
    # Tencent's count far below the market cap's (ratio 1.18 > 1.15): not confirmed
    assert qs.company_shares(112_000_000, 28_821_783_017, [124.16], whole=196_000_000) == 112_000_000
    # WMB's Statistics rows: per-share figures on the listed count, which the shares row shows too
    summ = {**fixture("summary")["summaryData"], "MarketCap": {"label": "Market Cap", "value": "173,439,734,214"}}
    wmb = {**ctx, "shares_outstanding": 1_250_000_000}
    by = {r["key"]: r for g in qs.build_payload("WMB", wmb, 68.34, summ, today=TODAY, whole=1_250_202_516)["groups"]
          for r in g["rows"]}
    assert by["book_value_per_share_mrq"]["value"] == round(112_093_000_000 / 1_250_000_000, 2)
    assert by["shares_outstanding"]["value"] == 1_250_000_000
    # a listed second class is enough on its own (Tencent's quote failed)
    goog = {r["key"]: r for g in qs.build_payload("GOOGL", {**ctx, "shares_outstanding": 7_266_000_000}, 351.91,
                                                  fixture("summary")["summaryData"], today=TODAY,
                                                  other_class=True)["groups"] for r in g["rows"]}
    assert goog["book_value_per_share_mrq"]["value"] == pytest.approx(112_093_000_000 / (5_112_857_593_060 / 351.91),
                                                                     abs=0.01)


def test_live_figures_carry_tencents_count_of_every_class(monkeypatch):
    from datetime import datetime
    from routers import quote_summary as qsum
    rec = json.loads((FIX / "after_hours_2026-12-15.json").read_text())["BRK.B"]
    monkeypatch.setattr(nq, "info", lambda s: rec["info"])
    monkeypatch.setattr(qsum, "_now_et", lambda: datetime(2026, 12, 15, 17, 29, tzinfo=nq.ET))
    # Tencent's whole-company figure for BRK.B on 12-16: $1,184.1B at 557.35, i.e. 2,124.5M B shares
    monkeypatch.setattr(qsum, "_tencent_quote", lambda s: {**rec["tencent"], "market_cap": 11840.90172e8, "price": 557.35})
    assert qs._live_figures("BRK.B")[3] == pytest.approx(2_124_500_174, rel=1e-6)
    monkeypatch.setattr(qsum, "_tencent_quote", lambda s: None)                  # Tencent unavailable
    assert qs._live_figures("BRK.B")[3] is None


def test_week52_range_takes_in_the_latest_session(ctx):
    """NVDA on 2026-12-15 closed at 119.22 after a low of 119.11; Nasdaq's 52-week range still began at 123.54 the
    next morning. The session's own bar widens it; a bar that stays inside the range changes nothing."""
    summ = {**fixture("summary")["summaryData"], "FiftTwoWeekHighLow": {"label": "52 Week High/Low", "value": "$243.37/$123.54"}}
    bar = {"date": "2026-12-15", "open": 123.2, "high": 123.565, "low": 119.11, "volume": 300_000_000}
    by = {r["key"]: r for g in qs.build_payload("NVDA", ctx, 119.22, summ, today=TODAY, session=bar)["groups"] for r in g["rows"]}
    assert (by["week52_high"]["value"], by["week52_low"]["value"]) == (243.37, 119.11)
    _, inside = rows(ctx)
    assert (inside["week52_high"]["value"], inside["week52_low"]["value"]) == (360.83, 243.42)


def test_market_cap_prices_follow_the_session(monkeypatch):
    """Nasdaq's market cap stays at its "Closed at" price after hours (BRK.B at 17:29 on 12-15: 1,223,024,582,286 =
    2,206,311,371 shares x 554.33, against a close of 554.25) and follows the latest trade overnight, so the
    company's count is worked out at the "Closed at" price after hours and at the latest trade overnight. The price
    shown is the official close either way, and the session bar the day's."""
    from datetime import datetime
    from routers import quote_summary as qsum
    cases = (("after_hours_2026-12-15", "BRK.B", datetime(2026, 12, 15, 17, 29), 554.25, (554.33, 554.25)),
             ("after_hours_2026-12-15", "AAPL", datetime(2026, 12, 15, 18, 45), 327.68, (327.63, 327.1285)),
             ("overnight_2026-12-16", "AAPL", datetime(2026, 12, 16, 0, 5), 327.68, (329.18, 327.63)))
    for name, sym, at, close, want in cases:
        rec = json.loads((FIX / f"{name}.json").read_text())[sym]
        monkeypatch.setattr(nq, "info", lambda s, r=rec: r["info"])
        monkeypatch.setattr(qsum, "_tencent_quote", lambda s, r=rec: r["tencent"])
        monkeypatch.setattr(qsum, "_now_et", lambda a=at.replace(tzinfo=nq.ET): a)
        price, prices, bar, whole = qs._live_figures(sym)
        assert (price, prices, bar["date"]) == (close, want, "2026-12-15"), (name, sym)
        assert whole is None                                        # these Tencent quotes were saved without a cap
    brk = json.loads((FIX / "after_hours_2026-12-15.json").read_text())["BRK.B"]
    mc = nq.num(brk["summary"]["MarketCap"]["value"])
    assert qs.company_shares(1_404_000_000, mc, [554.33, 554.25, 554.25], other_class=True) == \
        pytest.approx(2_206_311_371)


def test_etf_without_statements_is_all_dashes_but_valid(monkeypatch):
    monkeypatch.setattr(nq, "get", lambda *a, **kw: None)
    monkeypatch.setattr(nq, "daily_history", lambda sym: HIST["AAPL"])
    monkeypatch.setattr(nq, "dividends", lambda sym: [])
    monkeypatch.setattr(nq, "quarterly_results", lambda sym: [])
    ctx = qs._gather("SPY", "etf")
    payload = qs.build_payload("SPY", ctx, 600.0, {}, today=TODAY)
    by = {r["key"]: r for g in payload["groups"] for r in g["rows"]}
    assert by["revenue_ttm"]["value"] is None and by["pe_forward"]["value"] is None
    assert payload["fiscal"] == {"fy_end_month": None, "mrq": None}
    assert by["ma_50"]["value"] is not None


def test_symbol_validation(monkeypatch):
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        qs.stats("not a symbol!")
    assert e.value.status_code == 400
    monkeypatch.setattr(nq, "asset_class", lambda sym: None)
    with pytest.raises(HTTPException) as e:
        qs.stats("ZZZZZ")
    assert e.value.status_code == 404


def test_forward_eps_skips_a_year_that_is_almost_over():
    rows = [{"fiscalEnd": "Dec 2026", "consensusEPSForecast": 0.7}, {"fiscalEnd": "Dec 2027", "consensusEPSForecast": 2.4}]
    nov = date(2026, 11, 18)
    assert qs._first_forecast_year_eps(rows, "2025-12-31", nov) == 2.4        # TSLA in November: use 2027
    assert qs._first_forecast_year_eps(rows, "2025-12-31", date(2026, 3, 2)) == 0.7
    aapl = [{"fiscalEnd": "Sep 2027", "consensusEPSForecast": 9.45}, {"fiscalEnd": "Sep 2028", "consensusEPSForecast": 10.39}]
    assert qs._first_forecast_year_eps(aapl, "2026-09-26", nov) == 9.45
    assert qs._first_forecast_year_eps(rows[:1], "2025-12-31", nov) is None   # nothing far enough ahead
