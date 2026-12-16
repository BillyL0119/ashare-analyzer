from fastapi import APIRouter, HTTPException
import pandas as pd
import math
import requests
import time
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from bs4 import BeautifulSoup

router = APIRouter()


def _safe(val):
    try:
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else round(f, 4)
    except Exception:
        return None


def _fmt_large(val):
    """Format large numbers into 亿 units."""
    v = _safe(val)
    if v is None:
        return None
    return round(v / 1e8, 2)  # convert to 亿


def _symbol_to_yf_ticker(symbol: str) -> str:
    """Convert 6-digit A-share code to Yahoo Finance ticker."""
    from services.stock_service import yahoo_cn_symbol
    return yahoo_cn_symbol(symbol)


def _get_yf_valuation(symbol: str) -> dict:
    """PE/PB from Tencent quotes, cached per-symbol for 1 hour."""
    cache = _get_yf_valuation._yf_cache
    now = time.time()
    if symbol in cache:
        cached_val, cached_ts = cache[symbol]
        if now - cached_ts < 3600:
            return cached_val

    # Tencent's quote feed carries P/E (TTM) and P/B; yfinance is rate limited from the server
    # and made this endpoint wait ~9s before giving up.
    try:
        from services.stock_service import tencent_quotes
        q = tencent_quotes([symbol]).get(symbol) or {}
        result = {"pe_ttm": _safe(q.get("pe")), "pb": _safe(q.get("pb"))}
    except Exception:
        result = {"pe_ttm": None, "pb": None}

    cache[symbol] = (result, now)
    return result


_get_yf_valuation._yf_cache = {}


_FIN_PAGE = "https://money.finance.sina.com.cn/corp/go.php/vFD_FinancialGuideLine/stockid/{}/ctrl/{}/displaytype/4.phtml"
_FIN_SECTIONS = ["每股指标", "盈利能力", "成长能力", "营运能力", "偿债及资本结构", "现金流量", "其他指标"]


def _financial_indicator(symbol: str, start_year: str) -> pd.DataFrame:
    """ak.stock_financial_analysis_indicator(symbol, start_year) (same frame), with Sina's yearly pages
    fetched in parallel: akshare reads them one after another, ~1s each."""
    def page(year: str, must_have: str = "每股指标") -> str:
        # From the server a request now and then stalls for 10s+ (akshare, with no timeout, just
        # waited): give each try a few seconds, and keep only a page that has its table.
        for attempt in range(4):
            try:
                text = requests.get(_FIN_PAGE.format(symbol, year), headers={"User-Agent": "Mozilla/5.0"},
                                    timeout=(3, 5)).text
                if must_have in text:
                    return text
            except requests.RequestException:
                pass
            time.sleep(0.5 * attempt)
        raise RuntimeError(f"Sina financial page {symbol}/{year} unavailable")

    first = page("2020", "con02-1")            # akshare reads the year list from this page
    soup = BeautifulSoup(first, features="lxml")
    year_list = [a.text for a in soup.find(attrs={"id": "con02-1"}).find("table").find_all("a")]
    if start_year not in year_list:
        return pd.DataFrame()
    year_list = year_list[: year_list.index(start_year) + 1]
    with ThreadPoolExecutor(max_workers=8) as pool:
        pages = list(pool.map(lambda y: first if y == "2020" else page(y), year_list))

    out_df = pd.DataFrame()
    for text in pages:
        temp_df = pd.read_html(StringIO(text))[12].iloc[:, :-1]
        temp_df.columns = temp_df.iloc[0, :]
        temp_df = temp_df.iloc[1:, :]
        heads = [temp_df.loc[temp_df.iloc[:, 0].str.find(name) == 0, :].index[0] for name in _FIN_SECTIONS]
        big_df = pd.DataFrame()
        for i, head in enumerate(heads):
            inner_df = (temp_df[head:] if i == len(heads) - 1 else temp_df[head: heads[i + 1] - 1]).T
            big_df = pd.concat(objs=[big_df, inner_df.reset_index(drop=True)], axis=1)
        big_df.columns = big_df.iloc[0, :].tolist()
        big_df = big_df.iloc[1:, :]
        big_df.index = temp_df.columns.tolist()[1:]
        out_df = pd.concat(objs=[out_df, big_df])

    out_df.dropna(inplace=True)
    out_df.reset_index(inplace=True)
    out_df.rename(columns={"index": "日期"}, inplace=True)
    out_df.sort_values(by=["日期"], ignore_index=True, inplace=True)
    out_df["日期"] = pd.to_datetime(out_df["日期"], errors="coerce").dt.date
    for item in out_df.columns[1:]:
        out_df[item] = pd.to_numeric(out_df[item], errors="coerce")
    return out_df


# Row names on Sina's guideline page, the source of every ratio below. Checked on the 2020-2026 pages of 600519,
# 000858, 300750, 002594, 688981, 000001 and 601318 (2026-12-16). The Eastmoney-style names the code used to look for
# ("营业总收入同比增长(%)", "经营活动产生的现金流量净额(元)") are not on it, so three cards were always empty.
_ROWS = {
    "net_margin": "销售净利率(%)",
    "roe": "净资产收益率(%)",                    # year to date: the 9-month figure at 09-30, the full year at 12-31
    "revenue_growth": "主营业务收入增长率(%)",      # year-to-date revenue against the same months a year earlier
    "operating_cf_per_share": "每股经营性现金流(元)",  # year to date, CNY per share
}
# Sina's own gross-margin row is "--" in every period of every stock checked, but its cost ratio is filled in: gross
# margin is 100 minus it (600519, 2024 annual: 100 - 8.0688 = 91.93%, the margin in Moutai's annual report).
_GROSS_ROW, _COST_RATIO_ROW = "销售毛利率(%)", "主营业务成本率(%)"
# The page has no total operating cash flow (only the per-share figure and ratios): "operating_cf" stays empty and
# is listed under "unavailable", with the per-share figure in "operating_cf_per_share".
_RATIO_KEYS = ("gross_margin", "net_margin", "roe", "revenue_growth", "operating_cf_per_share")


def _series(rows: list, name: str, transform=None) -> list:
    """[{"date", "value"}] oldest first for one row of the guideline table; periods Sina shows as "--" are left out."""
    out = []
    for r in rows:
        v = _safe(r.get(name))
        if v is not None:
            out.append({"date": str(r.get("日期", ""))[:10], "value": transform(v) if transform else v})
    return out


def _latest(points: list, fallback_date: str) -> dict:
    """{"value", "yoy", "date"}: the newest figure with its own report date, and its change against the same report
    date a year earlier (year-to-date figures are only comparable with the same months)."""
    if not points:
        return {"value": None, "yoy": None, "date": fallback_date}
    last = points[-1]
    year_ago = f"{int(last['date'][:4]) - 1}{last['date'][4:]}" if last["date"][:4].isdigit() else ""
    prev = next((p["value"] for p in points if p["date"] == year_ago), None)
    return {"value": last["value"], "yoy": round(last["value"] - prev, 2) if prev is not None else None,
            "date": last["date"]}


def _ratios(rows: list) -> dict:
    """The ratio part of the answer from the guideline rows (oldest first, as _financial_indicator gives them):
    {"latest": {key: {"value", "yoy", "date"}}, "history": {key: [...]}, "gross_basis", "unavailable", "date"}."""
    rows = sorted(rows, key=lambda r: str(r.get("日期", "")))
    report_date = str(rows[-1].get("日期", ""))[:10] if rows else ""
    history = {key: _series(rows, name) for key, name in _ROWS.items()}
    history["gross_margin"] = _series(rows, _GROSS_ROW)
    gross_basis = "reported" if history["gross_margin"] else None
    if not history["gross_margin"]:
        history["gross_margin"] = _series(rows, _COST_RATIO_ROW, lambda c: round(100 - c, 4))
        gross_basis = "cost_ratio" if history["gross_margin"] else None
    latest = {key: _latest(history[key], report_date) for key in _RATIO_KEYS}
    unavailable = [key for key in _RATIO_KEYS if latest[key]["value"] is None] + ["operating_cf"]
    return {"latest": latest, "history": history, "gross_basis": gross_basis, "unavailable": unavailable,
            "date": report_date}


_result_cache: dict = {}     # symbol -> (expires, result); quarterly figures, so 12h is plenty


@router.get("/{symbol}")
def financial_analysis(symbol: str):
    """
    Return key financial ratios for a stock.
    PE/PB from Tencent quotes; financial ratios from Sina's financial guideline pages.
    """
    hit = _result_cache.get(symbol)
    if hit and time.time() < hit[0]:
        return hit[1]
    result = _build_financial(symbol)
    if result.get("profitability"):
        _result_cache[symbol] = (time.time() + 12 * 3600, result)
    elif result.get("valuation", {}).get("pe_ttm"):         # ratios failed: try them again soon
        _result_cache[symbol] = (time.time() + 600, result)
    return result


def _build_financial(symbol: str) -> dict:
    result = {
        "symbol": symbol,
        "valuation": {},      # PE, PB
        "profitability": {},  # Gross Margin, Net Margin, ROE
        "growth": {},         # Revenue YoY
        "cashflow": {},       # Operating cash flow (per share: Sina has no total)
        "history": {          # Sina's page has no P/E or P/B: those two stay empty
            "pe": [],
            "pb": [],
            "gross_margin": [],
            "net_margin": [],
            "roe": [],
            "revenue_growth": [],
            "operating_cf": [],
            "operating_cf_per_share": [],
        },
        # figures the source has none of for this company (banks and insurers report no margins or revenue
        # growth there); the page leaves those cards out and says so
        "unavailable": [],
        "ratios_ok": False,   # False: Sina's pages could not be read just now (nothing is known to be missing)
    }

    # ── Valuation: PE / PB from Tencent quotes ────────────────────────────────
    try:
        val = _get_yf_valuation(symbol)
        result["valuation"]["pe_ttm"] = val.get("pe_ttm")
        result["valuation"]["pb"] = val.get("pb")
    except Exception as e:
        print(f"[financial] valuation error for {symbol}: {e}")

    # ── Financial ratios from Sina's guideline pages ──────────────────────────
    try:
        df_fin = _financial_indicator(symbol, "2020")
        if df_fin is not None and not df_fin.empty:
            df_fin.columns = [str(c).strip() for c in df_fin.columns]
            ratios = _ratios(df_fin.to_dict("records"))
            latest, date = ratios["latest"], ratios["date"]
            for key in ("gross_margin", "net_margin", "roe"):
                result["profitability"][key] = latest[key]
            if ratios["gross_basis"] == "cost_ratio":
                result["profitability"]["gross_margin"]["basis"] = "cost_ratio"   # 100 - 主营业务成本率
            # the growth rate's own change in points was never shown: yoy stays empty
            result["growth"]["revenue_growth"] = {**latest["revenue_growth"], "yoy": None}
            result["cashflow"]["operating_cf"] = {"value": None, "yoy": None, "date": date}
            result["cashflow"]["operating_cf_per_share"] = latest["operating_cf_per_share"]
            result["history"].update(ratios["history"])
            result["unavailable"] = ratios["unavailable"]
            result["ratios_ok"] = True
    except Exception as e:
        print(f"[financial] ratios error for {symbol}: {e}")

    # Check if we got anything useful
    has_data = (
        result["valuation"]
        or result["profitability"]
        or result["growth"]
        or result["cashflow"]
    )
    if not has_data:
        raise HTTPException(status_code=404, detail=f"{symbol} 暂无财务数据")

    return result
