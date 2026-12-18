"""The screener's market caps and names (routers/screener.py) and the US and Hong Kong heat maps built on them
(routers/heatmap.py). Figures are the ones Nasdaq's screener list and Tencent's quotes gave on 2026-12-15. No network."""
import os
import sys
import time
import types

import pytest

import stubs

stubs.stub()                                     # CI installs only pytest and numpy: requests and fastapi are stand-ins

from routers import screener  # noqa: E402
from routers import us_market  # noqa: E402
from services.company_names import same_company  # noqa: E402

_was = os.environ.get("BFS_STANDBY")
os.environ["BFS_STANDBY"] = "1"                  # importing the heat map must not start its HKEX industry thread
from routers import heatmap  # noqa: E402
if _was is None:
    os.environ.pop("BFS_STANDBY")
else:
    os.environ["BFS_STANDBY"] = _was

# Nasdaq's screener list (marketCap is the whole company at this listing's price)
NASDAQ_ROWS = [
    {"symbol": "AAPL", "name": "Apple Inc. Common Stock", "lastsale": "$327.63", "pctchange": "0.5%", "volume": "39990611",
     "marketCap": "4761178788660.00", "sector": "Technology", "industry": "Computer Manufacturing", "country": "United States", "ipoyear": "1980"},
    {"symbol": "GOOGL", "name": "Alphabet Inc. Class A Common Stock", "lastsale": "$262.40", "pctchange": "-0.6%",
     "volume": "29958528", "marketCap": "3225945600000.00", "sector": "Technology", "industry": "", "country": "United States", "ipoyear": "2004"},
    {"symbol": "GOOG", "name": "Alphabet Inc. Class C Capital Stock", "lastsale": "$258.92", "pctchange": "-0.6%",
     "volume": "20088712", "marketCap": "3183162480000.00", "sector": "Technology", "industry": "", "country": "United States", "ipoyear": "2004"},
    {"symbol": "BRK/A", "name": "Berkshire Hathaway Inc.", "lastsale": "$833035.015", "pctchange": "-0.3%", "volume": "230",
     "marketCap": "1225289544653.00", "sector": "Finance", "industry": "", "country": "United States", "ipoyear": ""},
    {"symbol": "BRK/B", "name": "Berkshire Hathaway Inc.", "lastsale": "$554.33", "pctchange": "-0.2%", "volume": "6485168",
     "marketCap": "1223024582286.00", "sector": "Finance", "industry": "", "country": "United States", "ipoyear": ""},
    {"symbol": "FOXA", "name": "Fox Corporation Class A Common Stock", "lastsale": "$69.31", "pctchange": "0.1%",
     "volume": "4809840", "marketCap": "39250351004.00", "sector": "Telecommunications", "industry": "", "country": "United States", "ipoyear": "2019"},
    {"symbol": "FOX", "name": "Fox Corporation Class B Common Stock", "lastsale": "$61.94", "pctchange": "0.1%",
     "volume": "724849", "marketCap": "35076709583.00", "sector": "Telecommunications", "industry": "", "country": "United States", "ipoyear": "2019"},
    {"symbol": "BNS", "name": "Bank Nova Scotia Halifax Pfd 3 Ordinary Shares", "lastsale": "$77.62", "pctchange": "0.2%",
     "volume": "1000000", "marketCap": "93936655518.00", "sector": "Finance", "industry": "", "country": "Canada", "ipoyear": ""},
    {"symbol": "ABR^D", "name": "Arbor Realty Trust 6.375% Series D Preferred", "lastsale": "$18.00", "pctchange": "0%",
     "volume": "1000", "marketCap": "100000000.00", "sector": "", "industry": "", "country": "", "ipoyear": ""},
]

# Tencent's live quotes for the same listings
LIVE = {"AAPL": 327.68, "GOOGL": 262.57, "GOOG": 258.92, "BRK.A": 829700.0, "BRK.B": 554.25, "FOXA": 69.31, "FOX": 61.94,
        "BNS": 77.62}


class _Answer:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


@pytest.fixture
def loaded(monkeypatch):
    """The screener's state as after a fetch and an enrichment pass."""
    monkeypatch.setattr(sys.modules["requests"], "get", lambda *a, **kw: _Answer({"data": {"rows": NASDAQ_ROWS}}), raising=False)
    monkeypatch.setattr(screener, "_full_names", {})                # the fetch replaces it; put back after the test
    rows = screener._fetch_universe()
    enrich = {s: {"price": p, "change_pct": -0.5, "volume": 1000.0, "pe": 20.0, "high52": p * 1.2, "low52": p * 0.8}
              for s, p in LIVE.items()}
    enrich["GOOGL"]["volume"], enrich["GOOG"]["volume"] = 29958528.0, 20088712.0
    enrich["FOXA"]["volume"], enrich["FOX"]["volume"] = 4809840.0, 724849.0
    now = time.time()                                # fresh: no download, no enrichment thread
    monkeypatch.setattr(screener, "_state", {"rows": rows, "ts": now, "enrich": enrich, "enrich_ts": now})
    monkeypatch.setattr(screener, "_enrich_ttl", lambda: 1e18)
    return rows


def test_company_cap_moves_nasdaqs_figure_to_the_live_price():
    assert screener.company_cap(3183162480000.0, 258.92, 258.92) == pytest.approx(3.18316e12, rel=1e-5)
    assert screener.company_cap(100.0, 10.0, 11.0) == pytest.approx(110.0)
    # a 10:1 split the day-old figure does not know about: Nasdaq's own figure, not a tenth of the company
    assert screener.company_cap(100.0, 1000.0, 100.0) == 100.0
    assert screener.company_cap(100.0, 10.0, None) == 100.0 and screener.company_cap(None, 10.0, 11.0) is None


def test_every_class_carries_the_whole_company_as_on_the_quote_pages(loaded):
    rows = {r["symbol"]: r for r in screener._universe()}
    assert "ABR^D" not in rows                                       # preferreds stay out
    # the quote pages said GOOG $3.18T, GOOGL $3.23T, BRK.B $1.223T, BRK.A $1.225T; Tencent's float said 2.84, 1.55, 0.69
    assert rows["GOOG"]["market_cap"] == pytest.approx(3.183e12, rel=1e-3)
    assert rows["GOOGL"]["market_cap"] == pytest.approx(3.228e12, rel=1e-3)
    assert rows["BRK.B"]["market_cap"] == pytest.approx(1.2229e12, rel=1e-3)
    assert rows["BRK.A"]["market_cap"] == pytest.approx(1.2204e12, rel=1e-3)
    assert rows["AAPL"]["market_cap"] == pytest.approx(4.7618e12, rel=1e-3)
    assert rows["AAPL"]["price"] == 327.68                          # the live price, as before
    ranked = screener.screen(q=None, sector=None, industry=None, cap=None, pe_min=None, pe_max=None, price_min=None,
                             price_max=None, change_min=None, change_max=None, volume_min=None, near_high=None,
                             ipo_since=None, us_only=False, sort="market_cap", order="desc", limit=50, offset=0)
    assert [r["symbol"] for r in ranked["rows"][:3]] == ["AAPL", "GOOGL", "GOOG"]


def test_list_cap_checks_nasdaqs_figure_against_tencents():
    """Nasdaq's figure (moved to the live price) against Tencent's whole-company one, as both gave them on 2026-12-16
    at about 13:17 New York time: Nasdaq's cap, the price it was worked out at, the live price, Tencent's cap."""
    lc = screener.list_cap
    # Nasdaq counts shares the listing does not have: Tencent's figure, the listed shares at the price
    assert lc(173_058_771_260, 68.14, 67.86, 84_832_492_000) == 84_832_492_000       # WMB: 2,540M shares for 1,250M
    assert lc(41_653_941_128, 220.86, 221.12, 16_017_622_000) == 16_017_622_000      # TKO: the units beside Class A
    assert lc(39_572_758_671, 14.765, 14.49, 31_913_206_000) == 31_913_206_000       # PG&E: 21.7% above
    assert lc(12_469_114_101, 51.5199, 51.07, 1_509_081_000) == 1_509_081_000        # a fund: 8.2 times
    # Tencent's agrees (META), Nasdaq's is under CAP_GAP above it (Toyota 11.1%, Accenture 13.6%) or the smaller
    # (Rio Tinto plc, Brookfield), or Tencent gives none: Nasdaq's, at the live price
    for cap, at, live, tcap in ((1_681_546_621_048, 657.82, 666.28, 1_703_159_641_000),
                                (272_448_279_969, 209.03, 203.69, 238_987_379_000),
                                (152_795_583_992, 227.75, 217.90, 128_718_742_000),
                                (94_152_652_257, 74.96, 74.20, 120_686_128_000),
                                (70_912_708_729, 40.30, 40.16, 99_734_028_000),
                                (94_152_652_257, 74.96, 74.20, None)):
        assert lc(cap, at, live, tcap) == pytest.approx(cap * live / at), cap
    assert lc(None, 74.96, 74.20, 120_686_128_000) is None
    # a company with another listed class keeps the whole company's figure on each, whatever Tencent's says (here
    # as if it counted GOOGL's 5,868M Class A shares alone)
    one_class = 5_868_000_000 * 263.47
    assert lc(3_225_945_600_000, 262.40, 263.47, one_class, other_class=True) == \
        pytest.approx(3_225_945_600_000 * 263.47 / 262.40)
    assert lc(3_225_945_600_000, 262.40, 263.47, one_class) == one_class


# Nasdaq's list rows of two companies with one listed class on 2026-12-16
WMB_ROW = {"symbol": "WMB", "name": "Williams Companies Inc. (The) Common Stock", "lastsale": "$68.14", "pctchange": "-0.4%",
           "volume": "5839210", "marketCap": "173058771260.00", "sector": "Utilities", "industry": "Natural Gas Distribution",
           "country": "United States", "ipoyear": ""}
RIO_ROW = {"symbol": "RIO", "name": "Rio Tinto Plc Common Stock", "lastsale": "$74.96", "pctchange": "-1.0%",
           "volume": "2830154", "marketCap": "94152652257.00", "sector": "Basic Materials", "industry": "Metal Mining",
           "country": "United Kingdom", "ipoyear": ""}


def test_the_lists_take_tencents_figure_where_nasdaq_counts_shares_the_listing_does_not_have(monkeypatch):
    """WMB was 84th in the screener and a large tile on the heat map at Nasdaq's $172B, twice its 1,250M shares at
    the price; Tencent's $84.8B puts it 187th. Alphabet keeps the whole company on both rows, as GOOG is listed."""
    monkeypatch.setattr(sys.modules["requests"], "get", lambda *a, **kw: _Answer({"data": {"rows": NASDAQ_ROWS + [WMB_ROW, RIO_ROW]}}),
                        raising=False)
    monkeypatch.setattr(screener, "_full_names", {})
    rows = screener._fetch_universe()
    live = {**LIVE, "WMB": 67.86, "RIO": 74.20}
    tcap = {"WMB": 84_832_492_000, "RIO": 120_686_128_000, "AAPL": 14_532_182_000 * 327.68,
            "GOOGL": 5_868_000_000 * 262.57}                     # as if Tencent counted Class A alone
    enrich = {s: {"price": p, "change_pct": -0.5, "volume": 1000.0, "pe": 20.0, "high52": p * 1.2, "low52": p * 0.8,
                  "tcap": tcap.get(s)} for s, p in live.items()}
    now = time.time()
    monkeypatch.setattr(screener, "_state", {"rows": rows, "ts": now, "enrich": enrich, "enrich_ts": now})
    monkeypatch.setattr(screener, "_enrich_ttl", lambda: 1e18)
    got = {r["symbol"]: r for r in screener._universe()}
    assert got["WMB"]["market_cap"] == 84_832_492_000
    assert got["RIO"]["market_cap"] == pytest.approx(94_152_652_257 * 74.20 / 74.96)    # Nasdaq's, the smaller one
    assert got["GOOGL"]["market_cap"] == pytest.approx(3.228e12, rel=1e-3)
    assert got["AAPL"]["market_cap"] == pytest.approx(4.7618e12, rel=1e-3)
    tiles = {t["symbol"]: t for g in heatmap._us(20)["sectors"] for t in g["stocks"]}
    assert tiles["WMB"]["market_cap"] == 84_832_492_000 and "GOOGL" in tiles
    # the Statistics tab asks the same list which companies have another listed class
    assert screener.other_classes("GOOGL") == ["GOOG"] and screener.other_classes("BRK.B") == ["BRK.A"]
    assert screener.other_classes("WMB") == [] and screener.other_classes("ZZZZ") == []


def test_other_classes_never_downloads(monkeypatch):
    monkeypatch.setattr(screener, "_state", {"rows": [], "ts": 0.0, "enrich": {}, "enrich_ts": 0.0})
    monkeypatch.setattr(sys.modules["requests"], "get", lambda *a, **kw: pytest.fail("downloaded"), raising=False)
    assert screener.other_classes("GOOGL") is None                      # not known yet, rather than "none"


def test_the_statistics_tab_confirms_counts_with_the_lists_gap():
    from routers import quote_stats
    assert quote_stats.CONFIRM_GAP == screener.CAP_GAP


def test_names_are_the_companies(loaded):
    rows = {r["symbol"]: r for r in screener._universe()}
    assert rows["GOOG"]["name"] == rows["GOOGL"]["name"] == "Alphabet Inc"          # the lists drop the closing period
    assert rows["BNS"]["name"] == "The Bank of Nova Scotia"                         # the factor lab's ranking reads these
    # the stock pages' titles keep it, as the quote page's heading does
    assert screener.company_name("AAPL") == "Apple Inc." and screener.company_name("GOOG") == "Alphabet Inc."
    assert screener.company_name("BNS") == "The Bank of Nova Scotia"
    assert screener.company_name("SPY") is None                      # a fund: not in the list
    assert screener.company_name("ABR^D") is None                    # a preferred: left out of the list
    assert screener.tidy_company_name("Coca-Cola Company (The)") == "The Coca-Cola Company"


def test_company_name_never_downloads(monkeypatch):
    monkeypatch.setattr(screener, "_state", {"rows": [], "ts": 0.0, "enrich": {}, "enrich_ts": 0.0})
    monkeypatch.setattr(screener, "_full_names", {})
    monkeypatch.setattr(sys.modules["requests"], "get", lambda *a, **kw: pytest.fail("downloaded"), raising=False)
    assert screener.company_name("AAPL") is None


def test_a_failed_download_keeps_the_names(monkeypatch):
    monkeypatch.setattr(screener, "_full_names", {"AAPL": "Apple Inc."})
    monkeypatch.setattr(sys.modules["requests"], "get", lambda *a, **kw: _Answer({"data": {"rows": []}}), raising=False)
    assert screener._fetch_universe() == [] and screener.company_name("AAPL") == "Apple Inc."


def test_us_heatmap_draws_each_company_once(loaded):
    data = heatmap._us(20)
    tiles = {t["symbol"]: t for g in data["sectors"] for t in g["stocks"]}
    assert "GOOGL" in tiles and "GOOG" not in tiles                  # Alphabet once, at its own figure
    assert tiles["GOOGL"]["market_cap"] == pytest.approx(3.228e12, rel=1e-3)
    assert "BRK.B" in tiles and "BRK.A" not in tiles
    assert tiles["BRK.B"]["market_cap"] == pytest.approx(1.2229e12, rel=1e-3)
    assert "FOXA" in tiles and "FOX" not in tiles                    # the class with more dollars traded stays
    assert data["count"] == len(tiles) == 5                          # AAPL, GOOGL, BRK.B, FOXA, BNS


def test_one_tile_per_company_keeps_different_companies_apart():
    rows = [{"symbol": "FWONK", "name": "Liberty Media Corporation", "market_cap": 27.4e9, "price": 109.2, "volume": 1850840},
            {"symbol": "FWONA", "name": "Liberty Media Corporation", "market_cap": 26.6e9, "price": 106.04, "volume": 204172},
            {"symbol": "LBRDK", "name": "Liberty Broadband Corporation", "market_cap": 9.0e9, "price": 60.0, "volume": 1e6},
            {"symbol": "NWS", "name": "News Corporation", "market_cap": 15.6e9, "price": 29.05, "volume": 1670119},
            {"symbol": "NWSA", "name": "News Corporation", "market_cap": 13.76e9, "price": 25.61, "volume": 3930245}]
    rows[0]["market_cap"] = rows[0]["price"] * 250.8e6
    rows[1]["market_cap"] = rows[1]["price"] * 250.8e6
    rows[3]["market_cap"] = rows[3]["price"] * 537175134
    rows[4]["market_cap"] = rows[4]["price"] * 537175134
    assert [r["symbol"] for r in heatmap.one_tile_per_company(rows)] == ["FWONK", "LBRDK", "NWSA"]
    assert heatmap.one_tile_per_company([]) == []
    # the same count of shares by chance: names that share only "The" or a first word are different companies
    same = [{"symbol": "KO", "name": "The Coca-Cola Company", "market_cap": 2e9 * 70, "price": 70.0, "volume": 1e7},
            {"symbol": "HD", "name": "The Home Depot Inc", "market_cap": 2e9 * 350, "price": 350.0, "volume": 1e6},
            {"symbol": "AXP", "name": "American Express Company", "market_cap": 2e9 * 300, "price": 300.0, "volume": 1e6},
            {"symbol": "AEP", "name": "American Electric Power Company Inc", "market_cap": 2e9 * 90, "price": 90.0,
             "volume": 1e6}]
    assert {r["symbol"] for r in heatmap.one_tile_per_company(same)} == {"KO", "HD", "AXP", "AEP"}
    # funds of one family with the very same count in Nasdaq's list on 2026-12-16: three funds, three tiles
    funds = [{"symbol": s, "name": n, "market_cap": 95.6e6 * p, "price": p, "volume": 1e5} for s, n, p in (
        ("MHD", "Blackrock MuniHoldings Fund Inc", 15.6), ("MUC", "Blackrock MuniHoldings California Quality Fund Inc", 14.9),
        ("MUJ", "Blackrock MuniHoldings New Jersey Quality Fund Inc", 15.1))]
    assert [r["symbol"] for r in heatmap.one_tile_per_company(funds)] == ["MHD", "MUC", "MUJ"]


def test_same_company_reads_past_the_class_in_the_name():
    def row(name, price, shares=263.0e6):
        return {"name": name, "price": price, "market_cap": price * shares}
    assert same_company(row("Lennar Corporation", 117.0), row("Lennar Corporation Class B", 112.0))
    assert same_company(row("Rush Enterprises Inc", 55.0), row("Rush Enterprises Inc. Class B", 54.0))
    assert same_company(row("Liberty Live Holdings Inc. Series A Liberty Live Group", 99.0),
                        row("Liberty Live Holdings Inc. Series C Liberty Live Group", 101.0))
    assert same_company(row("CADIZ Inc", 5.0), row("Cadiz Inc", 21.0))
    # Nasdaq counts Berkshire's shares in each class's terms: the share counts differ, the market caps agree
    assert same_company({"name": "Berkshire Hathaway Inc", "price": 829700.0, "market_cap": 1220.4e9},
                        {"name": "Berkshire Hathaway Inc", "price": 554.25, "market_cap": 1222.8e9})
    # a spin-off handed out share for share: the same count, another company
    assert not same_company(row("Honeywell International Inc", 217.27, 317e6), row("Honeywell Aerospace Inc", 163.14, 317e6))
    assert not same_company(row("Lennar Corporation", 117.0), row("Lennar Corporation", 117.0, shares=300e6))
    assert not same_company(row("BlackRock Science and Technology Trust", 20.0),
                            row("BlackRock Science and Technology Term Trust", 21.0))
    assert not same_company(row("", 10.0), row("", 11.0)) and not same_company({"name": "A"}, {"name": "A"})


def test_hk_heatmap_leaves_out_the_parallel_trading_counter(monkeypatch):
    universe = [
        {"code": "00700", "name_en": "Tencent", "name_zh": "腾讯控股", "name_local": "騰訊控股", "cap": 5.9e12, "etf": False},
        {"code": "01440", "name_en": "STAR SHINE-NEW", "name_zh": "应星控股(新)", "name_local": "應星控股", "cap": 2.0786e10, "etf": False},
        {"code": "02963", "name_en": "STAR SHINE-OLD", "name_zh": "应星控股(旧)", "name_local": "應星控股", "cap": 2.0786e10, "etf": False},
        {"code": "02800", "name_en": "Tracker Fund of Hong Kong", "name_zh": "盈富基金", "cap": 1e11, "etf": True},
    ]
    quotes = {"00700": {"price": 640.0, "change_pct": 1.0, "market_cap": 5.9e12, "name_en": "TENCENT"},
              "01440": {"price": 4.03, "change_pct": -2.3, "market_cap": 2.0307e10, "name_en": "STAR SHINE HLDG"},
              "02963": {"price": 4.125, "change_pct": 0.0, "market_cap": 2.0786e10, "name_en": "STAR SHINE HLDG"}}
    fake = types.SimpleNamespace(_universe={"hk": universe}, tencent_quotes=lambda market, codes: {c: quotes[c] for c in codes})
    monkeypatch.setitem(sys.modules, "routers.global_stocks", fake)
    monkeypatch.setattr(sys.modules["routers"], "global_stocks", fake, raising=False)
    monkeypatch.setattr(heatmap, "_intl_cache", {})
    monkeypatch.setattr(heatmap, "_load_hsics", lambda: {})
    data = heatmap._intl("hk", 300)
    codes = [t["symbol"] for g in data["sectors"] for t in g["stocks"]]
    assert sorted(codes) == ["00700", "01440"]
    assert heatmap.temporary_counter({"name_en": "STAR SHINE-OLD"}) and heatmap.temporary_counter({"name_zh": "应星控股(旧)"})
    assert heatmap.temporary_counter({"name_zh": "海纳星空科技-旧"})     # Tencent writes it both ways (08561 on 2026-12-16)
    assert not heatmap.temporary_counter({"name_en": "STAR SHINE-NEW", "name_zh": "应星控股(新)"})
    assert not heatmap.temporary_counter({"name_en": "OLD DOMINION", "name_zh": "旧金山"})
    assert not heatmap.temporary_counter({})


def _tencent_fields(**at):
    f = [""] * 73
    for i, v in at.items():
        f[int(i[1:])] = v
    return f


def test_quote_market_cap_is_all_the_shares_not_the_float():
    # usGOOG on 2026-12-15: field 44 the free float's value, field 45 all the shares' (what Nasdaq shows)
    q = us_market.parse_quote(_tencent_fields(f1="谷歌-C", f2="GOOG.OQ", f3="258.92", f4="262.10", f44="28355.61137",
                                              f45="31831.62480", f46="Alphabet Inc."))
    assert q["symbol"] == "GOOG" and q["market_cap"] == pytest.approx(3.183162480e12)
    assert us_market.parse_quote(_tencent_fields(f2="SPY.AM", f3="600.0", f4="599.0", f46="Spdr"))["market_cap"] is None


# ── Nasdaq cannot be reached (2026-12-18: a restart during Nasdaq's outage left the list empty) ──────────────────

TENCENT_GICS = {
    "usAAPL": {"name": "Apple Inc.", "price": 328.73, "pct": 0.66, "volume": 62634391.0, "market_cap": 4777164189000.0},
    "usKO": {"name": "Coca-Cola Company", "price": 70.1, "pct": -0.2, "volume": 10000000.0, "market_cap": 302000000000.0},
}


@pytest.fixture
def no_list(monkeypatch):
    monkeypatch.setattr(screener, "_state", {"rows": [], "ts": 0.0, "enrich": {}, "enrich_ts": 0.0})
    monkeypatch.setattr(screener, "_enrich_ttl", lambda: 1e18)          # no enrichment thread in tests
    monkeypatch.setattr(screener, "_GICS", {"AAPL": "Information Technology", "KO": "Consumer Staples", "ZZZQ": "Energy"})


def test_without_nasdaq_and_without_a_copy_the_gics_companies_stand_in(no_list, monkeypatch):
    monkeypatch.setattr(screener, "_fetch_universe", lambda: [])                       # Nasdaq not reached
    monkeypatch.setattr(us_market, "tencent_quotes", lambda codes: {c: TENCENT_GICS[c] for c in codes if c in TENCENT_GICS})
    rows = screener._universe()
    assert [r["symbol"] for r in rows] == ["AAPL", "KO"]                                # ZZZQ has no quote
    assert rows[0]["sector"] == "Technology" and rows[1]["sector"] == "Consumer Staples"
    assert rows[0]["market_cap"] == 4777164189000.0 and rows[0]["industry"] is None and rows[0]["name"] == "Apple Inc"
    # Nasdaq's list is tried again in two minutes, not after the full quarter of an hour
    assert time.time() - screener._state["ts"] > screener._UNIVERSE_TTL - screener._RETRY_OTHER_LIST - 5
    assert not os.path.exists(screener._UNIVERSE_CACHE)                                  # the stand-in is not saved


def test_nasdaqs_list_is_saved_and_read_back_after_a_restart_without_nasdaq(no_list, monkeypatch):
    monkeypatch.setattr(sys.modules["requests"], "get", lambda *a, **kw: _Answer({"data": {"rows": NASDAQ_ROWS}}), raising=False)
    monkeypatch.setattr(screener, "_full_names", {})
    saved = [r["symbol"] for r in screener._universe()]
    assert saved and os.path.exists(screener._UNIVERSE_CACHE)
    # a restart: nothing in memory, Nasdaq out; the saved copy, never the stand-in
    monkeypatch.setattr(screener, "_state", {"rows": [], "ts": 0.0, "enrich": {}, "enrich_ts": 0.0})
    monkeypatch.setattr(screener, "_fetch_universe", lambda: [])
    monkeypatch.setattr(us_market, "tencent_quotes", lambda codes: pytest.fail("stand-in built"))
    assert [r["symbol"] for r in screener._universe()] == saved
    # Nasdaq back: its list replaces the copy at the next try
    monkeypatch.setattr(screener, "_fetch_universe", lambda: [{**screener._state["rows"][0], "symbol": "NEW"}])
    screener._state["ts"] = 0.0
    assert [r["symbol"] for r in screener._universe()] == ["NEW"]
