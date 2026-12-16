"""
Stock scoring API — /api/stock/score/{symbol}

Scores a stock 0-100 across 4 dimensions:
  Technical  (30): trend (MA), RSI, MACD
  Fundamental(40): PE, PB, ROE, revenue growth
  Sentiment  (15): volume trend, news cache
  Risk       (15): annualised volatility, max drawdown

Grade: A+(90-100) A(80-89) B+(70-79) B(60-69) C(50-59) D(<50)
Cache: 1 hour per symbol.

A part with no data behind it (too few trading days, a figure the source does not have) is marked "missing": its
score and max are 0 and it carries the points it would have had in "weight", so it counts neither for nor against the
stock. The total is the share of the assessed points that were earned, scaled to 100. When fewer than half of the
100 points can be assessed there is no grade ("—", "graded": false). Unknown symbols answer 404.

Data sources:
  US stocks  — NASDAQ public API (price history + financials, no API key needed)
  A-shares   — Sina (price history), Tencent quotes (PE/PB), Sina's financial summary (ROE, revenue growth)
"""

from fastapi import APIRouter, HTTPException
import numpy as np
import math
import re
import time
import logging
from concurrent.futures import ThreadPoolExecutor
from services.stock_service import sina_a_daily

router = APIRouter()
logger = logging.getLogger("score")

_cache: dict = {}
_CACHE_TTL = 3600

# Sector median PE references for relative scoring
_SECTOR_PE = {
    'Technology': 35, 'Communication Services': 28, 'Consumer Cyclical': 28,
    'Healthcare': 24, 'Industrials': 22, 'Consumer Defensive': 22,
    'Financial Services': 14, 'Energy': 14, 'Basic Materials': 18,
    'Real Estate': 28, 'Utilities': 18,
}

_NASDAQ_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36',
    'Accept': 'application/json, text/plain, */*',
    'Origin': 'https://www.nasdaq.com',
    'Referer': 'https://www.nasdaq.com/',
}


# ── Generic helpers ────────────────────────────────────────────────────────────

def _safe(val):
    try:
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return None


def _is_cn(symbol: str) -> bool:
    return symbol.isdigit()


class UnknownSymbol(Exception):
    """No market data source knows the symbol."""


_CN_CODE = re.compile(r"^\d{6}$")
_US_SYMBOL = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")


def _missing(dim: str, dim_zh: str, weight: int, zh: str, en: str) -> dict:
    """A part of the score with no data behind it: it counts neither for nor against the stock."""
    return {"dim": dim, "dim_zh": dim_zh, "score": 0, "max": 0, "missing": True, "weight": weight,
            "note_zh": zh, "note_en": en}


def _nasdaq_says_unknown(body) -> bool:
    """Nasdaq's answer for a ticker it does not list: data null, rCode 400, "Symbol not exists." (code 1001)."""
    status = (body or {}).get('status') or {}
    return any((m or {}).get('code') == 1001 for m in (status.get('bCodeMessage') or []))


def _to_sina(symbol: str) -> str:
    from services.stock_service import _get_sina_symbol
    return _get_sina_symbol(symbol)


def _ema(data: list, span: int) -> list:
    k = 2 / (span + 1)
    out = [data[0]]
    for x in data[1:]:
        out.append(x * k + out[-1] * (1 - k))
    return out


def _rsi(closes: list, period: int = 14) -> float:
    if len(closes) <= period:
        return 50.0
    delta = np.diff(np.array(closes, dtype=float))
    gain = np.where(delta > 0, delta, 0.0)
    loss = np.where(delta < 0, -delta, 0.0)
    ag = gain[-period:].mean()
    al = loss[-period:].mean()
    if al == 0:
        return 100.0
    return float(100 - 100 / (1 + ag / al))


def _max_drawdown(closes: list) -> float:
    arr = np.array(closes, dtype=float)
    peak, max_dd = arr[0], 0.0
    for v in arr:
        if v > peak:
            peak = v
        dd = (peak - v) / peak
        if dd > max_dd:
            max_dd = dd
    return max_dd


# ── NASDAQ API helpers ─────────────────────────────────────────────────────────

def _parse_nd(s: str):
    """Parse NASDAQ dollar string like '$416,161,000' or '-$5,571,000' → float."""
    if not s or s.strip() in ('--', 'N/A', '', 'N/A/A'):
        return None
    s = s.strip()
    neg = s.startswith('-')
    s = s.replace('$', '').replace(',', '').replace('-', '').strip()
    try:
        v = float(s)
        return -v if neg else v
    except Exception:
        return None


def _parse_np(s: str):
    """Parse NASDAQ percent string like '151.91%' → float (raw, not /100)."""
    if not s or s.strip() in ('--', 'N/A', ''):
        return None
    try:
        return float(s.strip().replace('%', '').replace(',', ''))
    except Exception:
        return None


def _nasdaq_prices_us(symbol: str) -> tuple:
    """Fetch 1-year daily price history from NASDAQ. Returns (closes, volumes)."""
    import requests
    from datetime import datetime, timedelta

    end   = datetime.now().strftime('%Y-%m-%d')
    start = (datetime.now() - timedelta(days=400)).strftime('%Y-%m-%d')

    try:
        r = requests.get(
            f'https://api.nasdaq.com/api/quote/{symbol}/historical',
            params={'assetclass': 'stocks', 'fromdate': start, 'todate': end, 'limit': 380},
            headers=_NASDAQ_HEADERS, timeout=15,
        )
        if r.status_code != 200:
            logger.warning("NASDAQ historical %s status %d", symbol, r.status_code)
            return [], []

        body = r.json()
        if not body.get('data') and _nasdaq_says_unknown(body):
            raise UnknownSymbol(symbol)
        rows = list(((body.get('data') or {}).get('tradesTable') or {}).get('rows') or [])
        rows.reverse()  # API returns newest-first, make oldest-first
        closes  = [_parse_nd(row['close'])  for row in rows if _parse_nd(row['close'])]
        volumes = [_parse_nd(row['volume']) for row in rows if _parse_nd(row.get('volume', ''))]
        logger.info("NASDAQ prices %s: %d bars", symbol, len(closes))
        return closes, volumes
    except UnknownSymbol:
        raise
    except Exception as e:
        logger.warning("NASDAQ historical %s: %s", symbol, e)
        return [], []


def _nasdaq_fundamentals_us(symbol: str) -> dict:
    """
    Fetch fundamentals from NASDAQ public API.
    Returns dict with keys: pe, pb, roe, revenue_growth, sector, operating_margin.
    All values are either float or None.
    """
    import requests
    result = {}

    try:
        r = requests.get(
            f'https://api.nasdaq.com/api/company/{symbol}/financials',
            params={'type': 'annual'},
            headers=_NASDAQ_HEADERS, timeout=15,
        )
        if r.status_code != 200:
            logger.warning("NASDAQ financials %s status %d", symbol, r.status_code)
            return result

        data = r.json().get('data', {})

        # ── Financial ratios: ROE, operating margin ────────────────────────
        ratio_rows = {row['value1']: row.get('value2', '')
                      for row in data.get('financialRatiosTable', {}).get('rows', [])}
        roe_pct = _parse_np(ratio_rows.get('After Tax ROE', ''))
        if roe_pct is not None:
            result['roe'] = roe_pct / 100   # decimal

        op_margin_pct = _parse_np(ratio_rows.get('Operating Margin', ''))
        if op_margin_pct is not None:
            result['operating_margin'] = op_margin_pct / 100

        # ── Income statement: net income, revenue growth ───────────────────
        income_rows = {row['value1']: row
                       for row in data.get('incomeStatementTable', {}).get('rows', [])}

        rev_row = income_rows.get('Total Revenue', {})
        rev_curr = _parse_nd(rev_row.get('value2', ''))   # most recent year
        rev_prev = _parse_nd(rev_row.get('value3', ''))   # prior year
        if rev_curr and rev_prev and rev_prev > 0:
            result['revenue_growth'] = (rev_curr - rev_prev) / abs(rev_prev)

        ni_row = income_rows.get('Net Income', {})
        net_income_k = _parse_nd(ni_row.get('value2', ''))   # in thousands
        if net_income_k:
            result['net_income_k'] = net_income_k

        # ── Balance sheet: total equity ───────────────────────────────────
        bs_rows = {row['value1']: row
                   for row in data.get('balanceSheetTable', {}).get('rows', [])}
        equity_row = bs_rows.get('Total Equity', {})
        equity_k = _parse_nd(equity_row.get('value2', ''))   # in thousands
        if equity_k:
            result['equity_k'] = equity_k

    except Exception as e:
        logger.warning("NASDAQ financials %s: %s", symbol, e)

    # ── Market price & cap: compute shares → PE, PB ───────────────────────
    try:
        r2 = requests.get(
            f'https://api.nasdaq.com/api/quote/{symbol}/summary',
            params={'assetclass': 'stocks'},
            headers=_NASDAQ_HEADERS, timeout=10,
        )
        if r2.status_code == 200:
            summary = r2.json().get('data', {}).get('summaryData', {})
            mktcap_str = summary.get('MarketCap', {}).get('value', '')
            price_str  = summary.get('PreviousClose', {}).get('value', '')
            sector_str = summary.get('Sector', {}).get('value', '')

            mktcap = _parse_nd(mktcap_str)   # actual dollars
            price  = _parse_nd(price_str)    # price per share

            if sector_str:
                result['sector'] = sector_str

            if mktcap and price and price > 1 and mktcap > 0:
                shares = mktcap / price

                # PE = Price / EPS
                ni_k = result.get('net_income_k')
                if ni_k and ni_k > 0:
                    net_income = ni_k * 1000        # thousands → actual
                    eps = net_income / shares
                    if eps > 0.01:
                        result['pe'] = price / eps

                # PB = Price / Book Value Per Share
                eq_k = result.get('equity_k')
                if eq_k and eq_k > 0:
                    equity = eq_k * 1000
                    bvps = equity / shares
                    if bvps > 0:
                        result['pb'] = price / bvps

    except Exception as e:
        logger.warning("NASDAQ summary %s: %s", symbol, e)

    logger.info("NASDAQ fundamentals %s: pe=%.1f pb=%.1f roe=%.1f%% rev=%.1f%%",
                symbol,
                result.get('pe') or -1,
                result.get('pb') or -1,
                (result.get('roe') or 0) * 100,
                (result.get('revenue_growth') or 0) * 100)
    return result


# ── Dimension scorers ─────────────────────────────────────────────────────────

def _tech(closes: list) -> tuple:
    details = []
    total = 0

    if len(closes) < 20:
        return 0, [_missing("technical", "技术面", 30, f"只有 {len(closes)} 个交易日的价格（不足 20 个），技术面暂不评分",
                            f"Only {len(closes)} trading days of prices (fewer than 20): technicals not scored")]

    arr  = np.array(closes, dtype=float)
    last = arr[-1]
    ma20 = float(arr[-20:].mean())
    ma60 = float(arr[-min(60, len(arr)):].mean())

    # Trend (10)
    if len(arr) >= 60:
        if last > ma20 and last > ma60:
            s = 10; zh = f"价格在MA20({ma20:.2f})和MA60({ma60:.2f})上方，趋势强劲"; en = "Price above MA20 & MA60, strong uptrend"
        elif last > ma20 or last > ma60:
            s = 6;  zh = "价格在均线附近，趋势中性"; en = "Price near MAs, neutral trend"
        else:
            s = 2;  zh = f"价格在MA20({ma20:.2f})和MA60({ma60:.2f})下方，趋势偏弱"; en = "Price below MA20 & MA60, weak trend"
    else:
        s = 7 if last > ma20 else 3
        zh = f"价格{'上方' if last > ma20 else '下方'}MA20({ma20:.2f})"
        en = f"Price {'above' if last > ma20 else 'below'} MA20"
    total += s
    details.append({"dim": "trend", "dim_zh": "趋势", "score": s, "max": 10, "note_zh": zh, "note_en": en})

    # RSI (10)
    rsi = _rsi(closes)
    if rsi < 30:
        s = 10; zh = f"RSI={rsi:.1f}，超卖区域，存在反弹机会"; en = f"RSI={rsi:.1f}, oversold, potential bounce"
    elif rsi <= 40:
        s = 8;  zh = f"RSI={rsi:.1f}，偏低，有上行空间"; en = f"RSI={rsi:.1f}, slightly low, room to rise"
    elif rsi <= 60:
        s = 5;  zh = f"RSI={rsi:.1f}，中性区间"; en = f"RSI={rsi:.1f}, neutral zone"
    elif rsi <= 70:
        s = 8;  zh = f"RSI={rsi:.1f}，偏强，注意高位回调风险"; en = f"RSI={rsi:.1f}, strong but watch for pullback"
    else:
        s = 3;  zh = f"RSI={rsi:.1f}，超买，短期风险较高"; en = f"RSI={rsi:.1f}, overbought, elevated short-term risk"
    total += s
    details.append({"dim": "rsi", "dim_zh": "RSI", "score": s, "max": 10, "note_zh": zh, "note_en": en})

    # MACD (10)
    if len(closes) >= 35:
        ema12 = _ema(closes, 12)
        ema26 = _ema(closes, 26)
        macd  = [a - b for a, b in zip(ema12, ema26)]
        sig   = _ema(macd, 9)
        hval  = macd[-1] - sig[-1]
        cross = macd[-1] > sig[-1]
        cprev = (macd[-2] > sig[-2]) if len(macd) > 1 else cross
        if (cross and not cprev) or (cross and hval > 0):
            s = 10; zh = "MACD金叉，买入信号"; en = "MACD golden cross, buy signal"
        elif cross and hval <= 0:
            s = 7;  zh = "MACD金叉但动能减弱"; en = "Golden cross but momentum fading"
        elif not cross and hval < 0:
            s = 2;  zh = "MACD死叉，下行压力明显"; en = "MACD death cross, bearish"
        else:
            s = 4;  zh = "MACD中性区间"; en = "MACD neutral"
        total += s
        details.append({"dim": "macd", "dim_zh": "MACD", "score": s, "max": 10, "note_zh": zh, "note_en": en})
    else:
        details.append(_missing("macd", "MACD", 10, f"只有 {len(closes)} 个交易日的价格（不足 35 个），MACD 暂不评分",
                                f"Only {len(closes)} trading days of prices (fewer than 35): MACD not scored"))

    return total, details


def _volume_detail(closes: list, volumes: list) -> dict:
    if len(volumes) < 5 or len(closes) < 5:
        return _missing("volume", "成交量", 8, "成交量数据不足 5 个交易日，暂不评分",
                        "Fewer than 5 trading days of volume: not scored")
    recent_vol = float(np.mean(volumes[-5:]))
    avg_vol    = float(np.mean(volumes[-20:]) if len(volumes) >= 20 else np.mean(volumes))
    price_up   = closes[-1] > closes[-5]
    if price_up and recent_vol > avg_vol * 1.1:
        s, zh, en = 8, "量价齐升，多头信号强烈", "Price and volume both rising, strong bull signal"
    elif price_up:
        s, zh, en = 5, "价格上涨，成交量平稳", "Price rising with steady volume"
    elif recent_vol > avg_vol * 1.1:
        s, zh, en = 2, "放量但价格未涨，需留意方向", "Volume spike without price gain, watch direction"
    else:
        s, zh, en = 4, "量价均处于中性", "Price and volume both neutral"
    return {"dim": "volume", "dim_zh": "成交量", "score": s, "max": 8, "note_zh": zh, "note_en": en}


def _fundamental_us(symbol: str) -> tuple:
    """US stock fundamentals via NASDAQ public API."""
    fund = _nasdaq_fundamentals_us(symbol)

    details = []
    total   = 0

    pe          = _safe(fund.get('pe'))
    pb          = _safe(fund.get('pb'))
    roe         = _safe(fund.get('roe'))         # decimal
    rev_growth  = _safe(fund.get('revenue_growth'))  # decimal
    sector      = fund.get('sector', '')

    # PE — sector-adjusted (15)
    if pe and pe > 1:
        sector_pe = _SECTOR_PE.get(sector, 22)
        ratio = pe / sector_pe
        if ratio < 0.6:
            s = 15; zh = f"PE={pe:.1f}（行业均值{sector_pe:.0f}），估值明显便宜"; en = f"PE={pe:.1f} (sector avg {sector_pe:.0f}), cheap vs peers"
        elif ratio < 0.85:
            s = 12; zh = f"PE={pe:.1f}，低于行业均值，估值合理"; en = f"PE={pe:.1f}, below sector avg, reasonably valued"
        elif ratio < 1.15:
            s = 8;  zh = f"PE={pe:.1f}，与行业均值接近，估值合理"; en = f"PE={pe:.1f}, in line with sector avg, fair"
        elif ratio < 1.6:
            s = 5;  zh = f"PE={pe:.1f}，略高于行业均值（{sector_pe:.0f}）"; en = f"PE={pe:.1f}, slightly above sector avg ({sector_pe:.0f})"
        else:
            s = 2;  zh = f"PE={pe:.1f}，显著高于行业均值（{sector_pe:.0f}），估值偏贵"; en = f"PE={pe:.1f}, well above sector avg ({sector_pe:.0f}), expensive"
    elif (pe and pe < 0) or (fund.get('net_income_k') or 0) < 0:
        # the P/E is only worked out from a profit: a net loss in the latest year scores as a negative P/E
        s = 2; zh = "PE负值（公司暂时亏损）"; en = "Negative PE, company currently loss-making"
    else:
        s = None
        details.append(_missing("pe", "PE估值", 15, "暂无 PE 数据，不计分", "No P/E data: not scored"))
    if s is not None:
        total += s
        details.append({"dim": "pe", "dim_zh": "PE估值", "score": s, "max": 15, "note_zh": zh, "note_en": en})

    # PB — high ROE justifies high PB (10)
    if pb and pb > 0:
        roe_val   = (roe or 0) * 100
        pb_adj    = pb / max(1, roe_val / 15) if roe_val > 30 else pb
        if pb_adj < 1 or pb < 1:
            s = 10; zh = f"PB={pb:.2f}，低于净资产"; en = f"PB={pb:.2f}, below book value"
        elif pb_adj < 2:
            s = 8;  zh = f"PB={pb:.2f}，估值合理"; en = f"PB={pb:.2f}, reasonable"
        elif pb_adj < 4:
            s = 5;  zh = f"PB={pb:.2f}，偏高，需盈利支撑"; en = f"PB={pb:.2f}, elevated, needs earnings support"
        elif pb_adj < 8:
            s = 3;  zh = f"PB={pb:.2f}，较高（高ROE有一定支撑）"; en = f"PB={pb:.2f}, high (partly justified by high ROE)"
        else:
            s = 1;  zh = f"PB={pb:.2f}，很高（注：高ROE企业常见）"; en = f"PB={pb:.2f}, very high (common for high-ROE cos)"
        total += s
        details.append({"dim": "pb", "dim_zh": "PB估值", "score": s, "max": 10, "note_zh": zh, "note_en": en})
    elif pb and pb < 0:
        details.append(_missing("pb", "PB估值", 10, "账面净值为负（大量回购所致），PB不具参考意义，不计分",
                                "Negative book equity (heavy buybacks): P/B not meaningful, not scored"))
    else:
        details.append(_missing("pb", "PB估值", 10, "暂无 PB 数据，不计分", "No P/B data: not scored"))

    # ROE (10)
    if roe is not None:
        r = roe * 100
        if r >= 30:   s = 10; zh = f"ROE={r:.1f}%，盈利能力极强"; en = f"ROE={r:.1f}%, exceptional"
        elif r >= 20: s = 9;  zh = f"ROE={r:.1f}%，盈利能力强劲"; en = f"ROE={r:.1f}%, strong"
        elif r >= 15: s = 7;  zh = f"ROE={r:.1f}%，盈利能力良好"; en = f"ROE={r:.1f}%, good"
        elif r >= 10: s = 4;  zh = f"ROE={r:.1f}%，盈利能力一般"; en = f"ROE={r:.1f}%, average"
        elif r >= 0:  s = 2;  zh = f"ROE={r:.1f}%，盈利能力较弱"; en = f"ROE={r:.1f}%, weak"
        else:         s = 0;  zh = f"ROE={r:.1f}%（负值），净亏损"; en = f"ROE={r:.1f}%, net loss"
        total += s
        details.append({"dim": "roe", "dim_zh": "ROE", "score": s, "max": 10, "note_zh": zh, "note_en": en})
    else:
        details.append(_missing("roe", "ROE", 10, "暂无 ROE 数据，不计分", "No ROE data: not scored"))

    # Revenue growth (5)
    if rev_growth is not None:
        r = rev_growth * 100
        if r >= 20:   s = 5; zh = f"营收增速={r:.1f}%，高速成长"; en = f"Revenue growth={r:.1f}%, high growth"
        elif r >= 10: s = 4; zh = f"营收增速={r:.1f}%，稳健增长"; en = f"Revenue growth={r:.1f}%, steady"
        elif r >= 3:  s = 3; zh = f"营收增速={r:.1f}%，温和增长"; en = f"Revenue growth={r:.1f}%, modest"
        elif r >= 0:  s = 2; zh = f"营收增速={r:.1f}%，增长停滞"; en = f"Revenue growth={r:.1f}%, stagnant"
        else:         s = 0; zh = f"营收增速={r:.1f}%，营收下滑"; en = f"Revenue growth={r:.1f}%, declining"
        total += s
        details.append({"dim": "revenue", "dim_zh": "营收增速", "score": s, "max": 5, "note_zh": zh, "note_en": en})
    else:
        details.append(_missing("revenue", "营收增速", 5, "暂无营收增速数据，不计分", "No revenue growth data: not scored"))

    return total, details


def cn_annual_roe(points: list, this_year: int) -> tuple:
    """(ROE in %, its year) from the Financial tab's ROE history [{"date", "value"}]: the latest full year. Sina's
    figure is year to date (the nine months at 09-30), and the levels below are for a whole year. A last full year
    more than two years back counts as no data."""
    annual = [p for p in points if str(p.get("date", "")).endswith("-12-31") and p.get("value") is not None]
    if not annual:
        return None, None
    last = max(annual, key=lambda p: p["date"])
    year = int(last["date"][:4])
    return (last["value"], year) if year >= this_year - 2 else (None, None)


def _fundamental_cn(symbol: str) -> tuple:
    """A-share fundamentals: P/E and P/B from Tencent's quote, ROE and revenue growth from Sina's financial summary
    (the figures of the Financial tab; yfinance, used before, answers nothing from the server)."""
    details = []
    total   = 0
    pe, pb, roe, roe_year, rev_growth, rev_date = None, None, None, None, None, None

    # PE (TTM) / PB from Tencent's quote feed (AkShare dropped its PE/PB indicator table)
    try:
        from services.stock_service import tencent_quotes
        q = tencent_quotes([symbol]).get(symbol) or {}
        pe = _safe(q.get('pe'))
        pb = _safe(q.get('pb'))
    except Exception as e:
        logger.warning("Tencent PE/PB %s: %s", symbol, e)

    try:
        from datetime import date
        from routers.financial import financial_analysis
        fin = financial_analysis(symbol)            # cached 12 h, shared with the Financial tab
        roe, roe_year = cn_annual_roe((fin.get("history") or {}).get("roe") or [], date.today().year)
        growth = (fin.get("growth") or {}).get("revenue_growth") or {}
        if growth.get("value") is not None:
            rev_growth, rev_date = growth["value"], growth.get("date")
    except Exception as e:
        logger.warning("Sina financial summary %s: %s", symbol, e)

    # PE (15)
    s = None
    if pe and pe > 1:
        if pe < 10:   s = 15; zh = f"PE={pe:.1f}，估值极低"; en = f"PE={pe:.1f}, very cheap"
        elif pe < 18: s = 12; zh = f"PE={pe:.1f}，估值偏低"; en = f"PE={pe:.1f}, below market avg"
        elif pe < 28: s = 8;  zh = f"PE={pe:.1f}，估值合理"; en = f"PE={pe:.1f}, reasonable"
        elif pe < 45: s = 5;  zh = f"PE={pe:.1f}，估值偏高"; en = f"PE={pe:.1f}, elevated"
        else:         s = 2;  zh = f"PE={pe:.1f}，估值较贵"; en = f"PE={pe:.1f}, expensive"
    elif pe and pe < 0:
        s = 2; zh = "PE负值（暂时亏损）"; en = "Negative PE, loss-making"
    if s is None:
        details.append(_missing("pe", "PE估值", 15, "暂无 PE 数据，不计分", "No P/E data: not scored"))
    else:
        total += s
        details.append({"dim": "pe", "dim_zh": "PE估值", "score": s, "max": 15, "note_zh": zh, "note_en": en})

    # PB (10)
    if pb and pb > 0:
        if pb < 1:   s = 10; zh = f"PB={pb:.2f}，低于净资产，价值低估"; en = f"PB={pb:.2f}, below book"
        elif pb < 2: s = 8;  zh = f"PB={pb:.2f}，估值合理"; en = f"PB={pb:.2f}, reasonable"
        elif pb < 4: s = 5;  zh = f"PB={pb:.2f}，偏高"; en = f"PB={pb:.2f}, elevated"
        else:        s = 2;  zh = f"PB={pb:.2f}，估值较贵"; en = f"PB={pb:.2f}, expensive"
        total += s
        details.append({"dim": "pb", "dim_zh": "PB估值", "score": s, "max": 10, "note_zh": zh, "note_en": en})
    else:
        details.append(_missing("pb", "PB估值", 10, "暂无 PB 数据，不计分", "No P/B data: not scored"))

    # ROE (10): the latest full year
    if roe is not None:
        r = roe
        y_zh, y_en = f"（{roe_year}年报）", f" ({roe_year} full year)"
        if r >= 20:   s = 10; zh = f"ROE={r:.1f}%{y_zh}，盈利能力强"; en = f"ROE={r:.1f}%{y_en}, strong"
        elif r >= 15: s = 8;  zh = f"ROE={r:.1f}%{y_zh}，盈利能力良好"; en = f"ROE={r:.1f}%{y_en}, good"
        elif r >= 10: s = 5;  zh = f"ROE={r:.1f}%{y_zh}，盈利能力一般"; en = f"ROE={r:.1f}%{y_en}, average"
        elif r >= 0:  s = 2;  zh = f"ROE={r:.1f}%{y_zh}，盈利能力较弱"; en = f"ROE={r:.1f}%{y_en}, weak"
        else:         s = 0;  zh = f"ROE={r:.1f}%{y_zh}（负值）"; en = f"ROE={r:.1f}%{y_en}, loss-making"
        total += s
        details.append({"dim": "roe", "dim_zh": "ROE", "score": s, "max": 10, "note_zh": zh, "note_en": en})
    else:
        details.append(_missing("roe", "ROE", 10, "暂无 ROE 数据，不计分", "No ROE data: not scored"))

    # Revenue growth (5): the latest report, year to date against the same months a year earlier
    if rev_growth is not None:
        r = rev_growth
        p_zh, p_en = (f"（截至{rev_date}累计同比）", f" (year to {rev_date})") if rev_date else ("", "")
        if r >= 20:   s = 5; zh = f"营收增速={r:.1f}%{p_zh}，高速成长"; en = f"Revenue growth={r:.1f}%{p_en}, high growth"
        elif r >= 10: s = 4; zh = f"营收增速={r:.1f}%{p_zh}，稳健增长"; en = f"Revenue growth={r:.1f}%{p_en}, steady"
        elif r >= 3:  s = 3; zh = f"营收增速={r:.1f}%{p_zh}，温和增长"; en = f"Revenue growth={r:.1f}%{p_en}, modest"
        elif r >= 0:  s = 1; zh = f"营收增速={r:.1f}%{p_zh}，增长停滞"; en = f"Revenue growth={r:.1f}%{p_en}, stagnant"
        else:         s = 0; zh = f"营收增速={r:.1f}%{p_zh}，营收下滑"; en = f"Revenue growth={r:.1f}%{p_en}, declining"
        total += s
        details.append({"dim": "revenue", "dim_zh": "营收增速", "score": s, "max": 5, "note_zh": zh, "note_en": en})
    else:
        details.append(_missing("revenue", "营收增速", 5, "暂无营收增速数据，不计分", "No revenue growth data: not scored"))

    return total, details


_NEWS_FRESH = 6 * 3600     # news sentiment older than this is not used


def _news_detail(symbol: str, market: str) -> dict:
    """The news tab's sentiment for the stock, when it has read the stock's news lately (its cache is keyed
    "<symbol>_<market>"). Without it the part has no data: it used to be scored "neutral" without any news read."""
    try:
        from routers.news import _result_cache as news_cache
        for key in (f"{symbol}_{market}", f"{symbol.upper()}_{market}"):
            if key in news_cache:
                ts, cached_news = news_cache[key]
                label = ((cached_news or {}).get("overall") or {}).get("label")
                if time.time() - ts > _NEWS_FRESH or label not in ("positive", "negative", "neutral"):
                    break
                s, zh, en = {"positive": (7, "新闻舆情正面", "Positive news sentiment"),
                             "negative": (1, "新闻舆情负面", "Negative news sentiment"),
                             "neutral": (4, "新闻舆情中性", "Neutral news sentiment")}[label]
                return {"dim": "news", "dim_zh": "新闻情绪", "score": s, "max": 7, "note_zh": zh, "note_en": en}
    except Exception as e:
        logger.debug("News cache lookup: %s", e)
    return _missing("news", "新闻情绪", 7, "最近没有读过这只股票的新闻，新闻情绪暂不评分",
                    "No recent news read for this stock: news sentiment not scored")


def _sentiment(vol_detail: dict, symbol: str, market: str) -> tuple:
    details = [vol_detail, _news_detail(symbol, market)]
    return sum(d["score"] for d in details), details


def _risk(closes: list) -> tuple:
    if len(closes) < 10:
        return 0, [_missing("risk", "风险", 15, f"只有 {len(closes)} 个交易日的价格（不足 10 个），风险暂不评分",
                            f"Only {len(closes)} trading days of prices (fewer than 10): risk not scored")]
    details = []
    total   = 0
    arr  = np.array(closes, dtype=float)
    rets = np.diff(arr) / arr[:-1]

    ann_vol = float(np.std(rets) * np.sqrt(252) * 100)
    if ann_vol < 20:    s = 8; zh = f"年化波动率={ann_vol:.1f}%，低波动稳定"; en = f"Ann.vol={ann_vol:.1f}%, low & stable"
    elif ann_vol < 35:  s = 5; zh = f"年化波动率={ann_vol:.1f}%，波动中等"; en = f"Ann.vol={ann_vol:.1f}%, moderate"
    else:               s = 2; zh = f"年化波动率={ann_vol:.1f}%，高波动"; en = f"Ann.vol={ann_vol:.1f}%, high volatility"
    total += s
    details.append({"dim": "volatility", "dim_zh": "波动率", "score": s, "max": 8, "note_zh": zh, "note_en": en})

    max_dd = _max_drawdown(closes) * 100
    if max_dd < 10:    s = 7; zh = f"最大回撤={max_dd:.1f}%，控制良好"; en = f"Max drawdown={max_dd:.1f}%, well controlled"
    elif max_dd < 20:  s = 4; zh = f"最大回撤={max_dd:.1f}%，中等"; en = f"Max drawdown={max_dd:.1f}%, moderate"
    else:              s = 1; zh = f"最大回撤={max_dd:.1f}%，较大，注意风险"; en = f"Max drawdown={max_dd:.1f}%, large, manage risk"
    total += s
    details.append({"dim": "drawdown", "dim_zh": "最大回撤", "score": s, "max": 7, "note_zh": zh, "note_en": en})

    return total, details


def _grade(total: int) -> str:
    if total >= 90: return "A+"
    if total >= 80: return "A"
    if total >= 70: return "B+"
    if total >= 60: return "B"
    if total >= 50: return "C"
    return "D"


_FULL = {"technical": 30, "fundamental": 40, "sentiment": 15, "risk": 15}
_MIN_ASSESSED = 50       # points out of 100 that must have data for a grade


def _summary(total, grade, dims: dict, assessed: int) -> tuple:
    """dims: {name: {"score", "max"}} over the assessed parts. A dimension speaks for a strength or a warning only
    when at least half of its points have data, and then by its share (the old fixed points, scaled)."""
    if grade == "—":
        zh = f"数据不足，暂不评级：100 分里只有 {assessed} 分的指标有数据。"
        en = f"Not enough data for a rating: only {assessed} of the 100 points have data behind them."
        return zh, en
    gz = {"A+": "优秀", "A": "良好", "B+": "较好", "B": "中等", "C": "一般", "D": "较弱"}.get(grade, "")
    ge = {"A+": "Excellent", "A": "Good", "B+": "Above Average", "B": "Average", "C": "Below Average", "D": "Weak"}.get(grade, "")
    zh = f"综合评级 {grade}（{gz}），总分 {total}/100。"
    en = f"Overall rating {grade} ({ge}), score {total}/100."

    def at_least(name, pts):        # score >= pts out of the dimension's full points, as a share
        d = dims[name]
        return d["max"] * 2 >= _FULL[name] and d["score"] * _FULL[name] >= pts * d["max"]

    def below(name, pts):
        d = dims[name]
        return d["max"] * 2 >= _FULL[name] and d["score"] * _FULL[name] < pts * d["max"]

    pts_zh, pts_en = [], []
    if at_least("technical", 22):   pts_zh.append("技术面强势");       pts_en.append("strong technicals")
    if at_least("fundamental", 30): pts_zh.append("基本面扎实");       pts_en.append("solid fundamentals")
    if at_least("sentiment", 12):   pts_zh.append("市场情绪积极");     pts_en.append("positive sentiment")
    if at_least("risk", 12):        pts_zh.append("风险控制较好");     pts_en.append("good risk control")
    if below("technical", 15):      pts_zh.append("技术面偏弱");       pts_en.append("weak technicals")
    if below("fundamental", 20):    pts_zh.append("基本面有待关注");   pts_en.append("fundamentals need attention")
    if below("risk", 8):            pts_zh.append("波动风险较高");     pts_en.append("higher volatility risk")
    if pts_zh:
        zh += "主要特点：" + "、".join(pts_zh) + "。建议结合市场行情综合决策。"
        en += " Key points: " + ", ".join(pts_en) + ". Combine with market conditions."
    else:
        # No factor stands out: stay neutral (this branch also runs for C/D grades)
        zh += "各维度表现较均衡，没有明显的强项或短板。请结合市场行情综合判断，注意风险。"
        en += " Scores are balanced across dimensions, with no clear strength or weakness. Weigh market conditions and manage risk."
    if assessed < 100:
        zh += f"有 {100 - assessed} 分的指标暂无数据，不计入总分。"
        en += f" Parts worth {100 - assessed} of the 100 points have no data and are left out of the total."
    return zh, en


def _assemble(symbol: str, parts: dict) -> dict:
    """parts: {dimension: details}. Each dimension's score and max are the sums over its parts with data; the total
    is the share of those points earned, scaled to 100."""
    dims = {name: {"score": sum(d["score"] for d in details), "max": sum(d["max"] for d in details),
                   "details": details} for name, details in parts.items()}
    assessed = sum(d["max"] for d in dims.values())
    earned = sum(d["score"] for d in dims.values())
    total = min(100, max(0, round(earned * 100 / assessed))) if assessed else 0
    graded = assessed >= _MIN_ASSESSED
    grade = _grade(total) if graded else "—"
    summary_zh, summary_en = _summary(total, grade, dims, assessed)
    return {
        "symbol": symbol,
        "total": total,
        "grade": grade,
        "summary_zh": summary_zh,
        "summary_en": summary_en,
        "dimensions": dims,
        # added for the web page: the iOS app reads only the fields above
        "graded": graded,
        "assessed": assessed,
        "missing": [d["dim"] for details in parts.values() for d in details if d.get("missing")],
    }


def _compute(symbol: str) -> dict:
    is_cn = _is_cn(symbol)
    # Fundamentals (quote feed, financial summary) download alongside the price history
    pool = ThreadPoolExecutor(max_workers=1)
    fund_job = pool.submit(_fundamental_cn if is_cn else _fundamental_us, symbol)
    pool.shutdown(wait=False)

    if is_cn:
        # A-share: Sina daily history (akshare's stock_zh_a_daily frame, shared cache)
        closes, volumes = [], []
        try:
            df = sina_a_daily(_to_sina(symbol), adjust="qfq")
            df = df.sort_index().tail(252)
            closes  = df["close"].dropna().tolist()
            volumes = df["volume"].dropna().tolist() if "volume" in df.columns else []
        except Exception as e:
            logger.warning("AkShare price %s: %s", symbol, e)
    else:
        # US stock: NASDAQ public API for price data
        closes, volumes = _nasdaq_prices_us(symbol)
        if not closes:
            # Fallback: yfinance (may be rate-limited)
            try:
                import yfinance as yf
                hist   = yf.Ticker(symbol).history(period="1y")
                closes  = hist["Close"].dropna().tolist()
                volumes = hist["Volume"].dropna().tolist() if "Volume" in hist.columns else []
                logger.info("yfinance fallback price %s: %d bars", symbol, len(closes))
            except Exception as e:
                logger.warning("yfinance price %s: %s", symbol, e)

    logger.info("Score compute %s: %d price bars", symbol, len(closes))

    _, tech_details = _tech(closes)
    try:
        _, fund_details = fund_job.result()
    except Exception as e:
        logger.warning("fundamental %s: %s", symbol, e)
        fund_details = [_missing("fundamental", "基本面", 40, "基本面数据获取失败，暂不评分",
                                 "Fundamental data could not be loaded: not scored")]
    if not closes and all(d.get("missing") for d in fund_details):
        raise UnknownSymbol(symbol)         # no prices and no company figures anywhere
    _, sent_details = _sentiment(_volume_detail(closes, volumes), symbol, "cn" if is_cn else "us")
    _, risk_details = _risk(closes)
    return _assemble(symbol, {"technical": tech_details, "fundamental": fund_details,
                              "sentiment": sent_details, "risk": risk_details})


# ── Route ─────────────────────────────────────────────────────────────────────

def normalize_symbol(symbol: str) -> str | None:
    """A six-digit A-share code, or a US ticker in capitals; None for anything else."""
    s = (symbol or "").strip()
    if _CN_CODE.match(s):
        return s
    s = s.upper()
    return s if _US_SYMBOL.match(s) else None


@router.get("/{symbol}")
def get_score(symbol: str):
    symbol = normalize_symbol(symbol)
    if symbol is None:
        raise HTTPException(status_code=404, detail="Unknown symbol")
    now = time.time()
    if symbol in _cache:
        ts, data = _cache[symbol]
        if now - ts < _CACHE_TTL:
            return data
    try:
        result = _compute(symbol)
        _cache[symbol] = (now, result)
        logger.info("Score %s: %d (%s)", symbol, result["total"], result["grade"])
        return result
    except UnknownSymbol:
        raise HTTPException(status_code=404, detail="Unknown symbol")
    except Exception:
        logger.exception("Score error %s", symbol)
        from security import internal_error
        raise internal_error()