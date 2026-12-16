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
