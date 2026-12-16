"""
PDF export — /api/export/pdf/{symbol}?market=cn|us|hk|jp&lang=zh|en|ja|ko|fr

A one-page price report for a stock page's "Export PDF" button: the name, a price summary of the last year (latest
close, highest and lowest close, change, annualised volatility, deepest drop from a high) and a chart of the closes.

Prices come from services/price_history, the loader of the back-test and pairs pages, for all four markets. The
report used to ask Eastmoney for A-share bars only: that answers nothing from the server, so every report came out
without prices or chart. Prices carry the code's own currency: B shares are quoted in US dollars (Shanghai, 900xxx)
or Hong Kong dollars (Shenzhen, 200xxx), not in yuan, and their report says "B share".

Labels are in the reader's language. Chinese, Japanese and Korean text is set in reportlab's built-in CID fonts (no
font file: the PDF reader supplies the glyphs); with Helvetica alone every Chinese character was a black square. The
chart carries only numbers and dates, so matplotlib needs no CJK font.
"""

import io
import json
import logging
import os
import re
from datetime import datetime, timezone
from xml.sax.saxutils import escape

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse

router = APIRouter()
logger = logging.getLogger("export")

_MARKETS = ("cn", "us", "hk", "jp")
_CURRENCY = {"cn": "CNY", "us": "USD", "hk": "HKD", "jp": "JPY"}
# B shares trade in their own currency: Shanghai's 900xxx in US dollars, Shenzhen's 200xxx in Hong Kong dollars
# (Tencent's quote says so: 900901 USD 0.50 while its A share 600602 is CNY 14.38). Sina's bars are in that currency.
_B_SHARE_CURRENCY = {"900": "USD", "200": "HKD"}


def b_share(market: str, code: str) -> bool:
    return market == "cn" and code[:3] in _B_SHARE_CURRENCY


def currency(market: str, code: str) -> str:
    """The currency the code's prices are quoted in."""
    return _B_SHARE_CURRENCY[code[:3]] if b_share(market, code) else _CURRENCY[market]


# How each market's series is adjusted (services/price_history): the latest close is the quoted one in every case
_BASIS = {"cn": "split_div", "us": "split", "hk": "split_div", "jp": "quoted"}

_TEXT = {
    "zh": {
        "subtitle": "{m}价格报告", "made": "生成于 {t} UTC", "period": "价格摘要：{a} 至 {b}，{n} 个交易日",
        "item": "指标", "value": "数值",
        "rows": ["最新收盘价", "期间最高收盘价", "期间最低收盘价", "期间涨跌幅", "年化波动率", "期间最大回撤"],
        "chart": "收盘价走势（{cur}）",
        "split_div": "价格已按分红和拆股调整，最新收盘价与行情一致。",
        "split": "价格只按拆股调整，不含分红。",
        "quoted": "价格为原始收盘价，没有按分红调整。",
        "source": "价格来源：{s}",
        "nodata": "暂时取不到这只股票的价格数据，所以这份报告没有价格摘要和走势图。请稍后再试。",
        "disclaimer": "本报告由 Best Friend Stock 自动生成，仅供学习参考，不构成投资建议。股市有风险，投资需谨慎。",
        "markets": {"cn": "A股", "cnb": "B股", "us": "美股", "hk": "港股", "jp": "日股"},
        "brands": {"Sina": "新浪财经", "Tencent": "腾讯财经"},
    },
    "en": {
        "subtitle": "{m} · Price report", "made": "Made {t} UTC", "period": "Price summary: {a} to {b}, {n} trading days",
        "item": "Measure", "value": "Value",
        "rows": ["Latest close", "Highest close", "Lowest close", "Change over the period", "Annualised volatility",
                 "Deepest drop from a high"],
        "chart": "Closing prices ({cur})",
        "split_div": "Prices are adjusted for dividends and splits; the latest close is the quoted one.",
        "split": "Prices are adjusted for splits only, not for dividends.",
        "quoted": "Prices are the closes as quoted, not adjusted for dividends.",
        "source": "Prices: {s}",
        "nodata": "The prices of this stock could not be loaded just now, so this report has no price summary or "
                  "chart. Please try again later.",
        "disclaimer": "Made automatically by Best Friend Stock for learning. It is not investment advice.",
        "markets": {"cn": "China A-share", "cnb": "China B-share", "us": "US stock", "hk": "Hong Kong stock",
                    "jp": "Japan stock"},
        "brands": {"Sina": "Sina Finance", "Tencent": "Tencent"},
    },
    "ja": {
        "subtitle": "{m}・株価レポート", "made": "作成 {t} UTC", "period": "株価の概要：{a}〜{b}（{n} 営業日）",
        "item": "項目", "value": "数値",
        "rows": ["直近の終値", "期間中の最高終値", "期間中の最安終値", "期間中の騰落率", "年率ボラティリティ",
                 "期間中の最大下落率"],
        "chart": "終値の推移（{cur}）",
        "split_div": "株価は配当と株式分割で調整済みです。直近の終値は実際の値です。",
        "split": "株価は株式分割のみ調整しており、配当は含みません。",
        "quoted": "株価は実際の終値で、配当による調整はしていません。",
        "source": "株価の出所：{s}",
        "nodata": "この銘柄の株価を今は取得できないため、このレポートには株価の概要とチャートがありません。"
                  "しばらくしてからもう一度お試しください。",
        "disclaimer": "Best Friend Stock が学習用に自動作成したもので、投資助言ではありません。",
        "markets": {"cn": "中国A株", "cnb": "中国B株", "us": "米国株", "hk": "香港株", "jp": "日本株"},
        "brands": {"Sina": "新浪財経", "Tencent": "テンセント"},
    },
    "ko": {
        "subtitle": "{m} 주가 보고서", "made": "작성 {t} UTC", "period": "주가 요약: {a} ~ {b}, 거래일 {n}일",
        "item": "항목", "value": "값",
        "rows": ["최근 종가", "기간 최고 종가", "기간 최저 종가", "기간 등락률", "연환산 변동성", "기간 최대 낙폭"],
        "chart": "종가 추이 ({cur})",
        "split_div": "주가는 배당과 주식 분할을 반영해 조정했으며, 최근 종가는 실제 값입니다.",
        "split": "주가는 주식 분할만 반영했고 배당은 포함하지 않습니다.",
        "quoted": "주가는 실제 종가이며 배당을 반영해 조정하지 않았습니다.",
        "source": "주가 출처: {s}",
        "nodata": "지금은 이 종목의 주가를 불러올 수 없어 이 보고서에는 주가 요약과 차트가 없습니다. 잠시 후 다시 시도해 주세요.",
        "disclaimer": "Best Friend Stock이 학습용으로 자동 작성한 보고서이며 투자 조언이 아닙니다.",
        "markets": {"cn": "중국 A주", "cnb": "중국 B주", "us": "미국 주식", "hk": "홍콩 주식", "jp": "일본 주식"},
        "brands": {"Sina": "시나 파이낸스", "Tencent": "텐센트"},
    },
    "fr": {
        "subtitle": "{m} · Rapport de cours", "made": "Créé le {t} UTC", "period": "Résumé des cours : du {a} au {b}, {n} séances",
        "item": "Mesure", "value": "Valeur",
        "rows": ["Dernier cours de clôture", "Plus haut cours de clôture", "Plus bas cours de clôture",
                 "Variation sur la période", "Volatilité annualisée", "Plus forte baisse depuis un sommet"],
        "chart": "Cours de clôture ({cur})",
        "split_div": "Cours ajustés des dividendes et des divisions d'actions ; le dernier cours est le cours coté.",
        "split": "Cours ajustés des divisions d'actions seulement, pas des dividendes.",
        "quoted": "Cours de clôture tels que cotés, non ajustés des dividendes.",
        "source": "Cours : {s}",
        "nodata": "Les cours de cette action sont indisponibles pour le moment : ce rapport n'a donc ni résumé ni "
                  "graphique. Réessayez plus tard.",
        "disclaimer": "Créé automatiquement par Best Friend Stock pour apprendre. Ce n'est pas un conseil en "
                      "investissement.",
        "markets": {"cn": "Action A chinoise", "cnb": "Action B chinoise", "us": "Action américaine",
                    "hk": "Action de Hong Kong", "jp": "Action japonaise"},
        "brands": {"Sina": "Sina Finance", "Tencent": "Tencent"},
    },
}

# reportlab's built-in CID fonts: no file to ship. Text outside Latin-1 in an English or French report (a Chinese
# company name) gets the font of its script.
_CJK_FONT = {"zh": "STSong-Light", "ja": "HeiseiKakuGo-W5", "ko": "HYGothic-Medium"}
_KANA = re.compile(r"[\u3040-\u30ff]")
_HANGUL = re.compile(r"[\uac00-\ud7af\u1100-\u11ff]")

# The site's light-theme navy (frontend/src/index.css)
_NAVY, _TEXT_C, _MUTED, _LINE, _HEAD_BG = "#143a80", "#0a1f44", "#566b92", "#d3dbe8", "#eef2f8"


def guess_market(symbol: str) -> str:
    s = symbol.strip().upper()
    if re.fullmatch(r"\d{6}", s):
        return "cn"
    if re.fullmatch(r"\d{5}", s) or s.endswith(".HK"):
        return "hk"
    if re.fullmatch(r"\d{4}|\d{3}[A-Z]", s) or s.endswith(".T"):
        return "jp"
    return "us"


def normalize(market: str, symbol: str) -> str | None:
    """The code as that market's pages write it, or None when the symbol cannot be one."""
    s = symbol.strip().upper()
    if market == "cn":
        return s if re.fullmatch(r"\d{6}", s) else None
    if market == "hk":
        s = re.sub(r"\.HK$", "", s)
        return s.zfill(5) if re.fullmatch(r"\d{1,5}", s) else None
    if market == "jp":
        s = re.sub(r"\.(T|JP)$", "", s)
        return s if re.fullmatch(r"\d{4}|\d{3}[A-Z]", s) else None
    return s if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,9}", s) else None


def _cn_name(code: str) -> str:
    try:
        path = os.path.join(os.path.dirname(__file__), "../data/stock_names.json")
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f).get(code, "")
    except Exception:
        return ""


def _name(market: str, code: str, lang: str) -> str:
    """The company name the stock page shows, from the site's own lists and quotes ("" when none is found)."""
    try:
        if market == "cn":                  # funds are not in the name list: the quote has their name
            from services.stock_service import tencent_quotes
            return _cn_name(code) or (tencent_quotes([code]).get(code) or {}).get("name") or ""
        if market == "us":
            from routers.us_market import us_quotes
            return (us_quotes([code]).get(code) or {}).get("name") or ""
        from routers import global_stocks as gs
        row = gs._find(market, code)
        q = gs.tencent_quotes(market, [code]).get(code) or {}
        if lang == "zh" or (lang == "ja" and market == "jp"):
            local = (gs.JP_ZH.get(code) if market == "jp" and lang == "zh" else None)
            return local or gs._display_name(market, row, q) or gs._name_en(market, code, row, q)
        return gs._name_en(market, code, row, q) or gs._display_name(market, row, q)
    except Exception as e:
        logger.warning("name for %s %s: %s", market, code, e)
        return ""


def _prices(market: str, code: str):
    """{"dates", "closes", "source"} for about the last year, or None. US closes are the quoted ones (adjusted
    for splits), not the dividend-reinvested series the back-test counts money on."""
    from services import price_history
    try:
        data = price_history.closes(market, code, 252)
    except price_history.NoHistory:
        return None
    except Exception as e:
        logger.warning("history %s %s: %s", market, code, e)
        return None
    closes = data.get("signal_closes") or data.get("closes") or []
    if not closes:
        return None
    basis = _BASIS[market]
    if market == "us" and not data.get("signal_closes"):
        basis = "split_div"                   # Tencent's forward-adjusted fallback
    if market == "cn" and data.get("fund"):
        basis = "quoted"                      # funds come unadjusted
    return {"dates": list(data["dates"]), "closes": [float(c) for c in closes], "source": data.get("source", ""),
            "basis": basis}


def summary(closes: list) -> dict:
    """The figures of the price summary from closes, oldest first (percentages)."""
    import numpy as np
    arr = np.array(closes, dtype=float)
    out = {"last": float(arr[-1]), "high": float(arr.max()), "low": float(arr.min()),
           "change": float((arr[-1] / arr[0] - 1) * 100), "vol": None,
           "drawdown": float(((arr - np.maximum.accumulate(arr)) / np.maximum.accumulate(arr)).min() * 100)}
    if len(arr) >= 3:
        rets = np.diff(arr) / arr[:-1]
        out["vol"] = float(rets.std(ddof=1) * np.sqrt(252) * 100)
    return out


def _chart_png(dates: list, closes: list) -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.dates as mdates
    import matplotlib.pyplot as plt

    x = [datetime.strptime(d[:10], "%Y-%m-%d") for d in dates]
    fig, ax = plt.subplots(figsize=(10, 3.6), facecolor="white")
    ax.plot(x, closes, color=_NAVY, linewidth=1.4)
    ax.fill_between(x, closes, min(closes) * 0.995, alpha=0.10, color=_NAVY)
    ax.set_xlim(x[0], x[-1])
    span = (x[-1] - x[0]).days               # numbers only: month names would be English in every report
    if span > 120:
        ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=range(1, 13, 2 if span > 240 else 1)))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    else:                                    # a new listing: a few weeks
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=4, maxticks=8))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%m-%d"))
    ax.tick_params(colors=_MUTED, labelsize=8)
    for spine in ax.spines.values():
        spine.set_edgecolor(_LINE)
    ax.grid(True, color=_LINE, linewidth=0.6)
    buf = io.BytesIO()
    plt.tight_layout()
    plt.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    return buf.getvalue()


def _fonts(lang: str) -> tuple:
    """(body font, bold font) for the report's language, registering the CID font on first use."""
    if lang in _CJK_FONT:
        return _cid(_CJK_FONT[lang]), _cid(_CJK_FONT[lang])        # CID fonts have no bold face
    return "Helvetica", "Helvetica-Bold"


def _cid(name: str) -> str:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    if name not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(UnicodeCIDFont(name))
    return name


def _font_for(text: str, font: str) -> str:
    """`font`, or a CID font when the text has characters Helvetica cannot draw."""
    if font in _CJK_FONT.values() or all(ord(ch) < 256 for ch in text):
        return font
    if _KANA.search(text):
        return _cid("HeiseiKakuGo-W5")
    if _HANGUL.search(text):
        return _cid("HYGothic-Medium")
    return _cid("STSong-Light")


_LATIN_RUN = re.compile(r"[\u0020-\u00ff]+")


def name_font(name: str, font: str, market: str, lang: str) -> str:
    """The font of the company name: its own script's, whatever the report's language. Chinese characters such as
    贵 or 腾 are missing from the Japanese and Korean fonts (the reader shows nothing for them), so a name in Chinese
    characters only is set in the Chinese font, unless it is a Japanese company's name in a report not in Chinese."""
    if all(ord(ch) < 256 for ch in name):
        return font
    if _KANA.search(name):
        return _cid("HeiseiKakuGo-W5")
    if _HANGUL.search(name):
        return _cid("HYGothic-Medium")
    return _cid("HeiseiKakuGo-W5" if market == "jp" and lang != "zh" else "STSong-Light")


def markup(text: str, font: str, latin: str) -> str:
    """Paragraph markup for `text` set in `font`. In a CID font, runs of Latin letters and digits are set in
    `latin` (Helvetica): the PDF reader stands in its own font for the CID one, and its Latin glyphs do not fit the
    widths the PDF gives them (dates and codes came out squeezed together)."""
    if font not in _CJK_FONT.values():
        return escape(text)
    out, pos = [], 0
    for m in _LATIN_RUN.finditer(text):
        out.append(escape(text[pos:m.start()]))
        out.append(f'<font name="{latin}">{escape(m.group())}</font>')
        pos = m.end()
    out.append(escape(text[pos:]))
    return "".join(out)


def _money(v: float, cur: str) -> str:
    return f"{cur} {v:,.2f}"


def build_pdf(market: str, code: str, name: str, prices, lang: str, now: datetime | None = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.platypus import (HRFlowable, Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)

    tx = _TEXT.get(lang) or _TEXT["en"]
    body, bold = _fonts(lang)
    navy, text_c, muted, line, head_bg = (colors.HexColor(c) for c in (_NAVY, _TEXT_C, _MUTED, _LINE, _HEAD_BG))
    cur = currency(market, code)
    now = now or datetime.now(timezone.utc)

    def para(text, size, color, font=body, space_after=4, leading=None, before=0):
        face = _font_for(text, font)        # CID fonts have no bold face: Latin runs in them stay regular too
        style = ParagraphStyle("p", fontName=face, fontSize=size, textColor=color,
                               leading=leading or size * 1.35, spaceAfter=space_after, spaceBefore=before)
        return Paragraph(markup(text, face, "Helvetica"), style)

    title = f"{name} ({code})" if name and name != code else code
    els = [
        para(title, 20, navy, name_font(name, bold, market, lang) if name else bold, space_after=6),
        para(tx["subtitle"].format(m=tx["markets"]["cnb" if b_share(market, code) else market]), 11, muted),
        para(tx["made"].format(t=now.strftime("%Y-%m-%d %H:%M")), 9, muted, space_after=8),
        HRFlowable(width="100%", thickness=1, color=navy, spaceAfter=12),
    ]

    if prices and len(prices["closes"]) >= 2:
        s = summary(prices["closes"])
        dates = prices["dates"]
        els.append(para(tx["period"].format(a=dates[0][:10], b=dates[-1][:10], n=len(dates)), 12, navy, bold,
                        space_after=8))
        values = [_money(s["last"], cur), _money(s["high"], cur), _money(s["low"], cur), f"{s['change']:+.2f}%",
                  f"{s['vol']:.2f}%" if s["vol"] is not None else "—", f"{s['drawdown']:.2f}%"]
        rows = [[tx["item"], tx["value"]]] + [[label, v] for label, v in zip(tx["rows"], values)]
        tbl = Table(rows, colWidths=[9 * cm, 6 * cm])
        tbl.setStyle(TableStyle([
            ("FONTNAME", (0, 0), (-1, -1), body),
            ("FONTNAME", (1, 1), (1, -1), "Helvetica"),
            ("FONTSIZE", (0, 0), (-1, -1), 10),
            ("TEXTCOLOR", (0, 0), (-1, 0), muted),
            ("TEXTCOLOR", (0, 1), (-1, -1), text_c),
            ("BACKGROUND", (0, 0), (-1, 0), head_bg),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, line),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ]))
        els += [tbl, Spacer(1, 0.5 * cm)]
        try:
            png = _chart_png(dates, prices["closes"])
        except Exception as e:
            logger.warning("chart for %s %s: %s", market, code, e)
            png = b""
        if png:
            els += [para(tx["chart"].format(cur=cur), 12, navy, bold, space_after=6),
                    RLImage(io.BytesIO(png), width=16.5 * cm, height=16.5 * cm * 3.6 / 10), Spacer(1, 0.3 * cm)]
        brand = prices["source"].split(" ")[0] if prices.get("source") else ""
        if brand == "Financial":
            brand = "Financial Times"
        notes = tx[prices["basis"]]
        if brand:
            notes += " " + tx["source"].format(s=tx["brands"].get(brand, brand))
        els.append(para(notes, 8.5, muted, space_after=10))
    else:
        els.append(para(tx["nodata"], 11, text_c, space_after=12))

    els += [HRFlowable(width="100%", thickness=0.5, color=line, spaceAfter=6), para(tx["disclaimer"], 8, muted)]

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=1.5 * cm, bottomMargin=1.5 * cm, leftMargin=2 * cm,
                            rightMargin=2 * cm, title=title, author="Best Friend Stock")
    doc.build(els)
    return buf.getvalue()


@router.get("/pdf/{symbol}")
def export_pdf(symbol: str, market: str = Query(""), lang: str = Query("zh")):
    market = market if market in _MARKETS else guess_market(symbol)
    code = normalize(market, symbol)
    if code is None:
        raise HTTPException(status_code=404, detail="Unknown symbol")
    lang = lang if lang in _TEXT else "en"
    prices = _prices(market, code)
    name = _name(market, code, lang)
    if prices is None and not name:         # no prices and no quote: no source knows the symbol
        raise HTTPException(status_code=404, detail="Unknown symbol")
    try:
        pdf_bytes = build_pdf(market, code, name, prices, lang)
    except Exception:
        logger.exception("PDF build failed for %s %s", market, code)
        from security import internal_error
        raise internal_error()
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={code}_report.pdf"},
    )
