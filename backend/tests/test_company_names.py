"""services/company_names.py: company names from the names the feeds file. Samples are the names Nasdaq's screener
list and Tencent's quote feed gave on 2026-12-15. No network."""
import pytest

from services.company_names import feed_name, tidy


@pytest.mark.parametrize("raw, name", [
    ("Apple Inc. Common Stock", "Apple Inc."),
    ("Alphabet Inc. Class C Capital Stock", "Alphabet Inc."),
    ("Rivian Automotive, Inc. Class A Common Stock", "Rivian Automotive, Inc."),
    ("Coca-Cola Company (The)", "The Coca-Cola Company"),
    ("Procter & Gamble Company (The) Common Stock", "The Procter & Gamble Company"),
    ("SAP  SE ADS", "SAP SE"),
    ("ASML Holding N.V. New York Registry Shares", "ASML Holding N.V."),
    ("Banco Santander S.A. Sponsored ADR (Spain)", "Banco Santander S.A."),
    ("Mizuho Financial Group Inc. Sponosred ADR (Japan)", "Mizuho Financial Group Inc."),
    ("Nomura Holdings Inc ADR American Depositary Shares", "Nomura Holdings Inc"),
    ("Duke Energy Corporation (Holding Company) Common Stock", "Duke Energy Corporation"),
    ("Iron Mountain Incorporated (Delaware)Common Stock REIT", "Iron Mountain Incorporated"),
    ("American International Group Inc. New Common Stock", "American International Group Inc."),
    ("Arcelor Mittal NY Registry Shares NEW", "Arcelor Mittal"),
    ("Shopify Inc. Class A Subordinate Voting Shares", "Shopify Inc."),
    ("Johnson Controls International plc Ordinary Share", "Johnson Controls International plc"),
    ("Brookfield Renewable Corporation Brookfield Renewable Corporation Class A Subordinate Voting Shares",
     "Brookfield Renewable Corporation"),
    ("Banco Macro S.A. ADR (representing Ten Class B Common Shares)", "Banco Macro S.A."),
    ("Eastman Kodak Company Common New", "Eastman Kodak Company"),
    ("Cadiz Inc. Depositary Shares", "Cadiz Inc."),
    ("iShares Bitcoin Trust ETF Shares", "iShares Bitcoin Trust ETF"),
    # BNS, the Bank of Nova Scotia's common shares, filed under one of its preferred issues
    ("Bank Nova Scotia Halifax Pfd 3 Ordinary Shares", "The Bank of Nova Scotia"),
    # names that carry nothing to drop stay as they are
    ("Liberty Live Holdings Inc. Series C Liberty Live Group", "Liberty Live Holdings Inc. Series C Liberty Live Group"),
    ("Lennar Corporation Class B", "Lennar Corporation Class B"),
    ("First Commonwealth Financial Corporation Common Stock", "First Commonwealth Financial Corporation"),
    ("New Oriental Education & Technology Group Inc. Sponsored ADR representing 10 Ordinary Share (Cayman Islands)",
     "New Oriental Education & Technology Group Inc."),
])
def test_tidy_keeps_the_company(raw, name):
    assert tidy(raw) == name


def test_the_lists_drop_a_closing_period_after_a_word_only():
    assert tidy("Apple Inc. Common Stock", period=False) == "Apple Inc"
    assert tidy("JP Morgan Chase & Co. Common Stock", period=False) == "JP Morgan Chase & Co"
    assert tidy("ASML Holding N.V. New York Registry Shares", period=False) == "ASML Holding N.V."
    assert tidy("Ternium S.A. Ternium S.A. American Depositary Shares (each representing ten shares USD1.00 par value)",
                period=False) == "Ternium S.A."
    assert tidy("Home Depot Inc. (The) Common Stock", period=False) == "The Home Depot Inc"


def test_nothing_left_gives_the_name_back():
    assert tidy("(Delaware)") == "(Delaware)"
    assert tidy("Common Stock") == "Common Stock"
    assert tidy("") == "" and tidy(None) == ""


@pytest.mark.parametrize("raw, name", [
    # the stock pages' titles on 2026-12-16 (Tencent's names)
    ("Jp Morgan Chase & Co.", "JP Morgan Chase & Co."),
    ("At&T Inc.", "AT&T Inc."),
    ("Kkr & Co. Inc.", "KKR & Co. Inc."),
    ("Mccormick & Company, Incorporated", "McCormick & Company, Incorporated"),
    ("The Bank Of New York Mellon Corporation", "The Bank of New York Mellon Corporation"),
    ("Procter & Gamble Company (The)", "The Procter & Gamble Company"),
    ("Berkshire Hathaway Inc. New", "Berkshire Hathaway Inc."),
    ("American International Group, Inc. New", "American International Group, Inc."),
    ("Booking Holdings Inc. Common Stock", "Booking Holdings Inc."),
    ("Bank Nova Scotia Halifax Pfd 3", "The Bank of Nova Scotia"),
    # funds, which the screener's list does not have
    ("State Street Spdr S&P 500 Etf", "State Street SPDR S&P 500 ETF"),
    ("Invesco Qqq Trust Unit Ser 1", "Invesco QQQ Trust Unit Ser 1"),
    # already right
    ("Apple Inc.", "Apple Inc."),
    ("Advanced Micro Devices, Inc.", "Advanced Micro Devices, Inc."),
    ("Dr Horton Inc", "Dr Horton Inc"),
])
def test_feed_name_mends_the_quote_feeds_capitals(raw, name):
    assert feed_name(raw) == name
