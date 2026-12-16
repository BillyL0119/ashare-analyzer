"""PDF export (/api/export/pdf): every report came out without prices or chart (A-share bars only, from Eastmoney,
which answers nothing from the server) and Chinese text was black squares (Helvetica alone). Prices now come from
services/price_history for all four markets and CJK text is set in reportlab's CID fonts. No network."""
import importlib
import sys
import types

import pytest

import stubs
stubs.stub()

try:
    importlib.import_module("services.stock_service")      # the real one where its dependencies are installed
except ImportError:                  # CI installs only pytest and numpy (the stand-in of test_etf_routes)
    fake = types.ModuleType("services.stock_service")
    fake.sina_a_daily = fake.sina_index_daily = fake.get_stock_history = lambda *a, **kw: None
    fake._is_fund = lambda code: code.lstrip("shszbj").startswith(("5", "1"))
    fake._get_sina_symbol = lambda code: code
    sys.modules["services.stock_service"] = fake

from routers import export  # noqa: E402
from services import price_history  # noqa: E402


@pytest.mark.parametrize("symbol, market", [("600519", "cn"), ("00700", "hk"), ("0700.HK", "hk"), ("7203", "jp"),
                                            ("285A", "jp"), ("AAPL", "us"), ("brk.b", "us")])
def test_market_from_the_symbol(symbol, market):
    assert export.guess_market(symbol) == market


def test_codes_as_the_pages_write_them():
    assert export.normalize("hk", "700") == "00700"
    assert export.normalize("jp", "7203.T") == "7203"
    assert export.normalize("us", "brk.b") == "BRK.B"
    assert export.normalize("cn", "60051") is None
    assert export.normalize("us", "1234") is None


def test_price_summary():
    s = export.summary([100.0, 110.0, 99.0, 120.0])
    assert (s["last"], s["high"], s["low"]) == (120.0, 120.0, 99.0)
    assert s["change"] == pytest.approx(20.0)
    assert s["drawdown"] == pytest.approx(-10.0)            # 110 down to 99
    assert s["vol"] > 0
    assert export.summary([5.0, 5.0])["vol"] is None


def test_latin_runs_in_cjk_lines_are_set_in_helvetica():
    assert export.markup("贵州茅台 (600519)", "STSong-Light", "Helvetica") == \
        '贵州茅台<font name="Helvetica"> (600519)</font>'
    assert export.markup("生成于 <2026> & UTC", "STSong-Light", "Helvetica") == \
        '生成于<font name="Helvetica"> &lt;2026&gt; &amp; UTC</font>'
    assert export.markup("A & B", "Helvetica", "Helvetica") == "A &amp; B"


def test_company_names_keep_their_own_script():
    pytest.importorskip("reportlab")
    # simplified Chinese characters are missing from the Japanese and Korean fonts
    assert export.name_font("贵州茅台", "HeiseiKakuGo-W5", "cn", "ja") == "STSong-Light"
    assert export.name_font("腾讯控股", "HYGothic-Medium", "hk", "ko") == "STSong-Light"
    assert export.name_font("丰田汽车", "STSong-Light", "jp", "zh") == "STSong-Light"
    assert export.name_font("日本製鉄", "HeiseiKakuGo-W5", "jp", "ja") == "HeiseiKakuGo-W5"
    assert export.name_font("トヨタ自動車", "Helvetica-Bold", "jp", "en") == "HeiseiKakuGo-W5"
    assert export.name_font("Apple Inc.", "Helvetica-Bold", "us", "en") == "Helvetica-Bold"


def test_prices_and_how_they_are_adjusted(monkeypatch):
    def fake(market, code, bars):
        if code == "NONE":
            raise price_history.NoHistory(code)
        out = {"dates": ["2026-12-14", "2026-12-15"], "closes": [10.0, 11.0], "source": "Nasdaq daily closes"}
        if code == "AAPL":
            out["signal_closes"] = [9.5, 10.5]               # quoted closes: the summary uses these
        if code == "510300":
            out["fund"] = True
        return out
    monkeypatch.setattr(price_history, "closes", fake)
    assert export._prices("us", "AAPL")["closes"] == [9.5, 10.5]
    assert export._prices("us", "AAPL")["basis"] == "split"
    assert export._prices("us", "ANT")["basis"] == "split_div"          # Tencent's adjusted fallback
    assert export._prices("cn", "510300")["basis"] == "quoted"
    assert export._prices("hk", "00700")["basis"] == "split_div"
    assert export._prices("us", "NONE") is None


def test_unknown_symbols_answer_404(monkeypatch):
    monkeypatch.setattr(export, "_prices", lambda m, c: None)
    monkeypatch.setattr(export, "_name", lambda m, c, lang: "")
    for sym, market in (("ZZZZQ", "us"), ("60051", "cn"), ("$$", "")):
        with pytest.raises(Exception) as e:
            export.export_pdf(sym, market=market, lang="zh")
        assert getattr(e.value, "status_code", None) == 404


def test_b_shares_are_priced_in_their_own_currency():
    """Shanghai B shares (900xxx) trade in US dollars and Shenzhen B shares (200xxx) in Hong Kong dollars: the report
    printed "CNY 0.50" for 900901 (USD 0.50, about CNY 3.6) and "CNY 54.35" for 200596 (HKD 54.35)."""
    assert export.currency("cn", "900901") == "USD" and export.currency("cn", "200596") == "HKD"
    assert export.currency("cn", "600602") == "CNY" and export.currency("cn", "000596") == "CNY"
    assert export.currency("cn", "510300") == "CNY" and export.currency("cn", "920392") == "CNY"      # fund, Beijing
    assert export.currency("us", "AAPL") == "USD" and export.currency("hk", "00700") == "HKD"
    assert export.currency("hk", "02000") == "HKD" and export.currency("jp", "9001") == "JPY"         # not B shares
    assert export.b_share("cn", "900901") and not export.b_share("hk", "00900") and not export.b_share("cn", "600602")


def test_every_language_names_b_shares():
    labels = {lang: tx["markets"]["cnb"] for lang, tx in export._TEXT.items()}
    assert labels == {"zh": "B股", "en": "China B-share", "ja": "中国B株", "ko": "중국 B주", "fr": "Action B chinoise"}
    for lang, tx in export._TEXT.items():
        assert set(tx["markets"]) == {"cn", "cnb", "us", "hk", "jp"}, lang


@pytest.mark.parametrize("lang, subtitle", [("zh", "B股价格报告"), ("en", "China B-share · Price report"),
                                            ("ja", "中国B株・株価レポート"), ("ko", "중국 B주 주가 보고서"),
                                            ("fr", "Action B chinoise · Rapport de cours")])
def test_a_b_share_report(monkeypatch, lang, subtitle):
    pytest.importorskip("reportlab")
    pytest.importorskip("matplotlib")
    texts, money = [], []
    markup = export.markup
    monkeypatch.setattr(export, "markup", lambda text, font, latin: (texts.append(text), markup(text, font, latin))[1])
    monkeypatch.setattr(export, "_money", lambda v, cur: (money.append(cur), f"{cur} {v:,.2f}")[1])
    dates = [f"2026-{m:02d}-{d:02d}" for m in range(1, 13) for d in (5, 12, 19, 26)]
    prices = {"dates": dates, "closes": [0.5 + (i % 9) / 100 for i in range(len(dates))],
              "source": "Sina forward-adjusted bars", "basis": "split_div"}
    pdf = export.build_pdf("cn", "900901", "云赛Ｂ股", prices, lang)
    assert pdf.startswith(b"%PDF")
    assert money == ["USD"] * 3                                          # latest, highest and lowest close
    assert subtitle in texts
    assert any(t.endswith("(USD)") or t.endswith("（USD）") for t in texts)         # the chart's title
    money.clear()
    export.build_pdf("cn", "200596", "古井贡Ｂ", prices, lang)
    assert money == ["HKD"] * 3


@pytest.mark.parametrize("lang", ["zh", "en", "ja", "ko", "fr"])
def test_a_real_report_in_each_language(lang):
    pytest.importorskip("reportlab")
    pytest.importorskip("matplotlib")
    dates = [f"2026-{m:02d}-{d:02d}" for m in range(1, 13) for d in (5, 12, 19, 26)]
    closes = [100 + i * 0.5 + (i % 5) for i in range(len(dates))]
    prices = {"dates": dates, "closes": closes, "source": "Sina forward-adjusted bars", "basis": "split_div"}
    pdf = export.build_pdf("cn", "600519", "贵州茅台", prices, lang)
    assert pdf.startswith(b"%PDF") and b"/Subtype /Image" in pdf         # the chart is there
    assert b"STSong-Light" in pdf                                        # the Chinese name in every language
    empty = export.build_pdf("us", "ANT", "Anthropic, Pbc", None, lang)
    assert empty.startswith(b"%PDF") and b"/Subtype /Image" not in empty
