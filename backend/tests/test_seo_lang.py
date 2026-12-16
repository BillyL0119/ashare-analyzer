from services.seo_lang import with_language_versions

XML = """<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://bestfriendstock.com/</loc>
    <priority>1.0</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/AAPL</loc>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/paper</loc>
    <priority>0.6</priority>
  </url>
</urlset>"""


def test_bilingual_pages_are_listed_twice_with_alternates():
    out = with_language_versions(XML)
    assert 'xmlns:xhtml="http://www.w3.org/1999/xhtml"' in out
    assert out.count("<loc>https://bestfriendstock.com/paper</loc>") == 1
    assert out.count("<loc>https://bestfriendstock.com/paper?lang=en</loc>") == 1
    assert out.count('hreflang="x-default" href="https://bestfriendstock.com/?lang=en"') == 2
    assert out.count("hreflang") == 4 * 2 * 3          # home, AAPL, paper and factors (added), each in two languages
    assert "<loc>https://bestfriendstock.com/factors?lang=en</loc>" in out
    import xml.dom.minidom
    xml.dom.minidom.parseString(out)                                             # still well-formed


def test_stock_pages_are_bilingual_and_sp500_members_are_added():
    from services.seo_lang import sp500_stock_entries, sp500_tickers, with_language_versions
    tickers = sp500_tickers()
    assert 480 < len(tickers) < 530 and "AAPL" in tickers and "BRK.B" in tickers and "CELG" not in tickers
    extra = sp500_stock_entries(XML, "2026-11-26")
    assert "stock/us/AAPL</loc>" not in extra and "stock/us/MSFT</loc>" in extra          # AAPL is already listed in XML
    out = with_language_versions(XML.replace("</urlset>", extra + "\n</urlset>"))
    assert out.count("<loc>https://bestfriendstock.com/stock/us/AAPL</loc>") == 1
    assert out.count("<loc>https://bestfriendstock.com/stock/us/AAPL?lang=en</loc>") == 1
    assert out.count("<loc>https://bestfriendstock.com/stock/us/MSFT?lang=en</loc>") == 1
    import xml.dom.minidom
    xml.dom.minidom.parseString(out)


def test_trust_pages_are_listed_in_both_languages():
    # /about, /terms, /methodology, /privacy and /contact declare zh / en / x-default alternates on their own pages
    # (frontend/tools/route_pages.mjs), so the sitemap lists both versions too; /contact was missing (2026-12-16)
    xml = XML.replace("</urlset>", "".join(f"  <url>\n    <loc>https://bestfriendstock.com/{p}</loc>\n  </url>\n"
                                           for p in ("about", "terms", "methodology", "privacy", "contact")) + "</urlset>")
    out = with_language_versions(xml)
    for p in ("about", "terms", "methodology", "privacy", "contact"):
        assert out.count(f"<loc>https://bestfriendstock.com/{p}?lang=en</loc>") == 1
        assert out.count(f'hreflang="zh" href="https://bestfriendstock.com/{p}"') == 2


def test_the_sitemap_lists_every_page_with_an_english_version():
    # The hand-written list in main.py: every page tools/route_pages.mjs writes in two languages must be in it
    import os
    import re
    from services.seo_lang import BILINGUAL
    here = os.path.dirname(__file__)
    with open(os.path.join(here, "..", "main.py"), encoding="utf-8") as fh:
        listed = set(re.findall(r"<loc>https://bestfriendstock\.com/([^<?]*)</loc>", fh.read()))
    with open(os.path.join(here, "..", "..", "frontend", "tools", "route_pages.mjs"), encoding="utf-8") as fh:
        pages = fh.read().split("const PAGES = {", 1)[1].split("\n}\n", 1)[0]
    written = set(re.findall(r"^  '?([a-z_-]+)'?: \[", pages, flags=re.M))
    assert {"about", "contact", "privacy", "screener", "time-machine"} <= written
    assert written | {""} == BILINGUAL
    assert BILINGUAL - {"factors"} <= listed           # factors is added by with_language_versions()
