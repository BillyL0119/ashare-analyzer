from services import seo_stock

SHELL = """<!doctype html>
<html lang="zh-CN">
  <head>
    <title>BestFriendStock home</title>
    <meta name="description" content="home" />
    <meta property="og:title" content="home" />
    <meta property="og:description" content="home" />
    <meta property="og:url" content="https://bestfriendstock.com/" />
    <meta property="og:locale" content="zh_CN" />
    <meta name="twitter:title" content="home" />
    <meta name="twitter:description" content="home" />
    <link rel="canonical" href="https://bestfriendstock.com/" />
  </head>
  <body>
    <div id="root"></div>
  </body>
</html>"""


def test_chinese_page_keeps_its_url_and_names_the_english_alternate():
    out = seo_stock.render(SHELL, "AAPL", "Apple Inc.", 355.58, 0.43, "zh")
    assert '<html lang="zh-CN" data-static="1">' in out
    assert "<title>Apple Inc. (AAPL) 美股行情" in out
    assert '<link rel="canonical" href="https://bestfriendstock.com/stock/us/AAPL" />' in out
    assert 'hreflang="en" href="https://bestfriendstock.com/stock/us/AAPL?lang=en"' in out
    assert 'hreflang="x-default" href="https://bestfriendstock.com/stock/us/AAPL?lang=en"' in out
    assert "$355.58，涨跌幅 +0.43%" in out


def test_english_page_has_its_own_tags():
    out = seo_stock.render(SHELL, "BRK.B", 'Berkshire "B" & Co', 480.1, -1.25, "en")
    assert '<html lang="en" data-static="1">' in out
    assert "<title>Berkshire &quot;B&quot; &amp; Co (BRK.B) Stock Price, Chart and AI Analysis | Best Friend Stock</title>" in out
    assert '<link rel="canonical" href="https://bestfriendstock.com/stock/us/BRK.B?lang=en" />' in out
    assert 'content="en_US"' in out and "-1.25% today" in out and "For learning only" in out
    assert '<noscript><h1>Berkshire &quot;B&quot; &amp; Co (BRK.B)</h1>' in out
    assert out.count("<title>") == 1 and "美股" not in out


def test_unknown_language_means_chinese():
    assert 'lang="zh-CN"' in seo_stock.render(SHELL, "MSFT", "Microsoft", 1.0, 0.0, "fr")


def test_names_are_escaped_exactly_once():
    # search results showed "At&amp;T Inc." and "Johnson &amp; Johnson": the description was escaped twice (2026-12-16)
    for lang in ("zh", "en"):
        out = seo_stock.render(SHELL, "T", "AT&T Inc.", 22.3, -1.11, lang)
        assert "&amp;amp;" not in out
        assert '<meta name="description" content="AT&amp;T Inc.' in out
        assert '<meta property="og:description" content="AT&amp;T Inc.' in out
        assert '<meta name="twitter:description" content="AT&amp;T Inc.' in out
        assert "<title>AT&amp;T Inc. (T) " in out and '<meta property="og:title" content="AT&amp;T Inc. (T) ' in out
        assert "<noscript><h1>AT&amp;T Inc. (T)</h1><p>AT&amp;T Inc." in out
    title, desc = seo_stock.texts("Johnson & Johnson", "JNJ", 150.0, 0.5, "zh")
    assert title.startswith("Johnson & Johnson (JNJ)") and desc.startswith("Johnson & Johnson（JNJ）")   # plain text


NOSCRIPT_SHELL = SHELL.replace("<body>", "<body>\n    <noscript><p>Best Friend Stock 是一个给学生用的免费股票与经济学学习网站。</p></noscript>\n")


def test_english_page_drops_the_chinese_text_for_readers_without_scripts():
    en = seo_stock.render(NOSCRIPT_SHELL, "AAPL", "Apple Inc.", 355.58, 0.43, "en")
    assert "学习网站" not in en and en.count("<noscript>") == 1
    assert '<noscript><h1>Apple Inc. (AAPL)</h1><p>Apple Inc. (AAPL) US stock' in en
    assert 'href="https://bestfriendstock.com/?lang=en"' in en
    assert '<div id="root"></div>' in en
    zh = seo_stock.render(NOSCRIPT_SHELL, "AAPL", "Apple Inc.", 355.58, 0.43, "zh")
    assert "学习网站" in zh and zh.count("<noscript>") == 2               # the Chinese page keeps the site's own text
