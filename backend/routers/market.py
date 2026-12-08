"""
Market overview — /api/market/overview

Returns A-share market overview: main indices, advance/decline, total volume,
northbound flow, and sector performance. Data cached 5 minutes.
"""

from fastapi import APIRouter, BackgroundTasks, HTTPException
import akshare as ak
import pandas as pd
import asyncio
import json
import os
import time
import math
import logging
import requests
import threading
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor, wait
from services.js_runtime import v8_call

router = APIRouter()
logger = logging.getLogger("market")

_CACHE_TTL = 300
_cache_ts: float = 0
_cache_data: dict | None = None

_SECTORS_TTL = 600  # 10 minutes
_sectors_ts: float = 0
_sectors_data: dict | None = None
_sectors_ok = False

_MAP_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "industry_map.json")
try:
    with open(_MAP_PATH, "r", encoding="utf-8") as _f:
        _INDUSTRY_MAP: dict = json.load(_f)
except Exception:
    _INDUSTRY_MAP = {"industries": {}}


# ── Shared A-share spot snapshot ─────────────────────────────────────────────
# stock_zh_a_spot_em pages through ~5000 rows on eastmoney and often stalls or is
# dropped by the upstream. Fetch it once, share it between /overview and /sectors,
# and serve the last good snapshot while a background refresh runs.
_SPOT_TTL = 120
_SPOT_RETRY_COOLDOWN = 60
_spot_df: pd.DataFrame | None = None
_spot_ts: float = 0
_spot_fail_ts: float = 0
_spot_refreshing = False
_spot_lock = threading.Lock()


_UNIVERSE_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "cn_universe.cache.json")
_UNIVERSE_MAX_AGE = 3 * 86400       # re-list every few days so new listings appear


def _spot_from_sina() -> pd.DataFrame:
    """Full market from Sina (~40-70s: ~70 pages). Only used to (re)build the list of codes."""
    df = ak.stock_zh_a_spot()
    df = df.copy()
    df["代码"] = df["代码"].astype(str).str.replace(r"^(sh|sz|bj)", "", regex=True)
    return df


def _load_universe() -> list | None:
    try:
        with open(_UNIVERSE_PATH, encoding="utf-8") as f:
            u = json.load(f)
        if time.time() - u.get("ts", 0) < _UNIVERSE_MAX_AGE and len(u.get("codes") or []) > 3000:
            return u["codes"]
    except Exception:
        pass
    return None


def _save_universe(codes: list) -> None:
    try:
        tmp = _UNIVERSE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"ts": time.time(), "codes": codes}, f)
        os.replace(tmp, _UNIVERSE_PATH)
    except Exception as e:
        logger.warning("cn universe save failed: %s", e)


def _spot_from_tencent(codes: list) -> pd.DataFrame | None:
    """Whole-market quotes from qt.gtimg.cn, 500 codes per request (~10 requests, ~1s in all)."""
    from services.stock_service import _get_sina_symbol
    rows = []
    for i in range(0, len(codes), 500):
        chunk = [_get_sina_symbol(c) for c in codes[i:i + 500]]
        r = requests.get("https://qt.gtimg.cn/q=" + ",".join(chunk), timeout=10)
        for line in r.content.decode("gbk", errors="ignore").split(";"):
            _, _, val = line.partition("=")
            f = val.strip().strip('"').split("~")
            if len(f) < 38 or not f[2]:
                continue
            price, prev = _safe_float(f[3]), _safe_float(f[4])
            try:
                amount = float(f[35].split("/")[2])
            except (IndexError, ValueError):
                amount = _safe_float(f[37]) * 1e4
            rows.append({"代码": f[2], "名称": f[1].replace(" ", ""), "最新价": price if price > 0 else prev,
                         "涨跌额": _safe_float(f[31]), "涨跌幅": _safe_float(f[32]), "成交额": amount})
    return pd.DataFrame(rows) if len(rows) > 3000 else None


def _refresh_spot() -> None:
    """Tencent quotes for the known list of codes; Sina (slow) only when that list is missing or old.
    Eastmoney's spot list is no longer tried: it redirects our server to a bot check."""
    global _spot_df, _spot_ts, _spot_fail_ts, _spot_refreshing
    try:
        df = None
        codes = _load_universe()
        if codes:
            try:
                df = _spot_from_tencent(codes)
            except Exception as e:
                logger.warning("tencent spot failed: %s", e)
        if df is None:
            try:
                df = _spot_from_sina()
                _save_universe(sorted(df["代码"].astype(str).tolist()))
            except Exception as e2:
                logger.warning("sina spot failed: %s", e2)
        if df is not None and not df.empty:
            _spot_df, _spot_ts = df, time.time()
        else:
            _spot_fail_ts = time.time()
    finally:
        _spot_refreshing = False


def _get_spot_df() -> pd.DataFrame | None:
    """Return the latest spot snapshot. Never blocks: refreshes run in a background thread."""
    global _spot_refreshing
    now = time.time()
    if _spot_df is not None and now - _spot_ts < _SPOT_TTL:
        return _spot_df
    cooling = now - _spot_fail_ts < _SPOT_RETRY_COOLDOWN
    if not cooling and not _spot_refreshing:
        with _spot_lock:
            if not _spot_refreshing:
                _spot_refreshing = True
                threading.Thread(target=_refresh_spot, daemon=True).start()
    return _spot_df  # stale snapshot, or None until the first refresh completes


_TENCENT_INDEX_KEYS = {"000001": "shanghai_index", "399001": "shenzhen_index", "399006": "chinext_index"}


def _fetch_indices_tencent() -> dict:
    """Main indices from qt.gtimg.cn — one fast request, far more reliable than eastmoney."""
    import requests
    r = requests.get("https://qt.gtimg.cn/q=sh000001,sz399001,sz399006", timeout=6)
    text = r.content.decode("gbk", errors="ignore")
    out: dict = {}
    for chunk in text.split(";"):
        _, _, val = chunk.partition("=")
        f = val.strip().strip('"').split("~")
        if len(f) < 33 or f[2] not in _TENCENT_INDEX_KEYS:
            continue
        out[_TENCENT_INDEX_KEYS[f[2]]] = {
            "value":      _safe_float(f[3]),
            "change":     _safe_float(f[31]),
            "change_pct": round(_safe_float(f[32]) / 100, 6),
        }
    return out


def _fetch_index(sym_param: str):
    return sym_param, ak.stock_zh_index_spot_em(symbol=sym_param)




def _safe_float(val, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _build_sector_performance(spot_df: pd.DataFrame) -> list:
    try:
        codes = spot_df["代码"].astype(str)
        pcts = pd.to_numeric(spot_df["涨跌幅"], errors="coerce")
        price_map = dict(zip(codes, pcts))
        sectors = []
        for name, code_list in _INDUSTRY_MAP.get("industries", {}).items():
            vals = [price_map[c] for c in code_list
                    if c in price_map and not pd.isna(price_map[c])]
            if vals:
                sectors.append({"name": name, "change_pct": round(sum(vals) / len(vals), 2)})
        sectors.sort(key=lambda x: x["change_pct"], reverse=True)
        return sectors
    except Exception as e:
        logger.warning("Sector performance failed: %s", e)
        return []


_cache_ok = False
_cache_complete = False


@router.get("/overview")
def market_overview():
    global _cache_ts, _cache_data, _cache_ok, _cache_complete

    now = time.time()
    ttl = _CACHE_TTL if _cache_complete else 20
    if _cache_data is not None and now - _cache_ts < ttl:
        return _cache_data

    result: dict = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "time": datetime.now().strftime("%H:%M"),
        "advance_count": 0,
        "decline_count": 0,
        "flat_count": 0,
        "total_volume": "N/A",
        "shanghai_index": None,
        "shenzhen_index": None,
        "chinext_index": None,
        "northbound_flow": "N/A",
        "sector_performance": [],
    }
    got_data = False
    spot_ok = False

    spot_df = _get_spot_df()
    if spot_df is not None:
        try:
            pct = pd.to_numeric(spot_df["涨跌幅"], errors="coerce")
            result["advance_count"] = int((pct > 0).sum())
            result["decline_count"] = int((pct < 0).sum())
            result["flat_count"]    = int((pct == 0).sum())
            vol = pd.to_numeric(spot_df["成交额"], errors="coerce").sum()
            result["total_volume"]  = f"{vol / 1e8:.0f}亿"
            result["sector_performance"] = _build_sector_performance(spot_df)
            got_data = True
            spot_ok = True
        except Exception as e:
            logger.warning("overview: spot parsing failed: %s", e)

    # Index data: tencent first, eastmoney only as a fallback
    try:
        for key, entry in _fetch_indices_tencent().items():
            result[key] = entry
            got_data = True
    except Exception as e:
        logger.warning("tencent indices failed: %s", e)

    missing = not (result["shanghai_index"] and result["shenzhen_index"] and result["chinext_index"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(_fetch_index, sym) for sym in ("上证系列指数", "深证系列指数")] if missing else []
        for fut in futures:
            try:
                _, df = fut.result(timeout=12)
            except Exception as e:
                logger.warning("Index fetch failed: %s", e)
                continue
            for _, row in df.iterrows():
                name = str(row.get("名称", ""))
                entry = {
                    "value":      _safe_float(row.get("最新价", 0)),
                    "change":     _safe_float(row.get("涨跌额", 0)),
                    "change_pct": round(_safe_float(row.get("涨跌幅", 0)) / 100, 4),
                }
                if ("上证指数" in name or "上综指" in name) and not result["shanghai_index"]:
                    result["shanghai_index"] = entry
                elif ("深证成指" in name or "深成指" in name) and not result["shenzhen_index"]:
                    result["shenzhen_index"] = entry
                elif "创业板指" in name and not result["chinext_index"]:
                    result["chinext_index"] = entry
                got_data = True

    # Northbound flow (only if the installed akshare still ships this API)
    nb_fn = getattr(ak, "stock_hsgt_north_net_flow_in_em", None)
    if nb_fn is not None:
        try:
            nf = nb_fn(symbol="沪股通")
            if nf is not None and not nf.empty:
                val = _safe_float(nf.iloc[-1].get("净流入", 0))
                sign = "+" if val >= 0 else ""
                result["northbound_flow"] = f"{sign}{val / 1e8:.1f}亿"
        except Exception as e:
            logger.warning("Northbound flow failed: %s", e)

    if _cache_data is not None and _cache_data.get("date") == result["date"]:
        for key in ("shanghai_index", "shenzhen_index", "chinext_index", "northbound_flow"):
            if not result[key] or result[key] == "N/A":
                result[key] = _cache_data.get(key, result[key])

    if not got_data and _cache_data is not None and _cache_ok:
        # upstream is down: keep serving the last good overview, retry soon
        _cache_ts = now
        return _cache_data

    indices_ok = bool(result["shanghai_index"] and result["shenzhen_index"] and result["chinext_index"])
    _cache_ts, _cache_data, _cache_ok = now, result, got_data
    _cache_complete = spot_ok and indices_ok
    return result


@router.get("/sectors")
def market_sectors():
    """Return per-industry average change_pct with leader stock, cached 10 min."""
    global _sectors_ts, _sectors_data, _sectors_ok

    now = time.time()
    ttl = _SECTORS_TTL if _sectors_ok else 30
    if _sectors_data is not None and now - _sectors_ts < ttl:
        return _sectors_data

    spot_df = _get_spot_df()

    sectors = []
    for industry_name, code_list in _INDUSTRY_MAP.get("industries", {}).items():
        sample = code_list[:5]  # top 5 stocks per industry
        changes = []
        leader_code = ""
        leader_name = ""
        leader_pct = None

        if spot_df is not None:
            try:
                codes_str = spot_df["代码"].astype(str)
                for code in sample:
                    row = spot_df[codes_str == code]
                    if row.empty:
                        continue
                    pct = pd.to_numeric(row.iloc[0].get("涨跌幅", None), errors="coerce")
                    if pd.isna(pct):
                        continue
                    name = str(row.iloc[0].get("名称", code))
                    changes.append(pct)
                    if leader_pct is None or pct > leader_pct:
                        leader_pct = pct
                        leader_code = code
                        leader_name = name
            except Exception as e:
                logger.warning("sectors: parsing row for %s: %s", industry_name, e)

        avg_pct = round(sum(changes) / len(changes), 2) if changes else 0.0
        sectors.append({
            "name": industry_name,
            "change_pct": avg_pct,
            "leader": leader_name,
            "leader_code": leader_code,
        })

    sectors.sort(key=lambda x: x["change_pct"], reverse=True)
    result = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "sectors": sectors,
    }
    if spot_df is None and _sectors_data is not None and _sectors_ok:
        _sectors_ts = now
        return _sectors_data
    _sectors_ts, _sectors_data, _sectors_ok = now, result, spot_df is not None
    return result


# ── Global Market Sentiment ──────────────────────────────────────────────────

# _sentiment_data is either a real result (both sides have at least one component) or None: never
# placeholder numbers. A daemon loop refreshes it, so nobody waits on a visit to bring it up to date.
_SENTIMENT_TTL = 1800       # a request seeing data older than this also kicks a refresh (the loop's safety net)
_REFRESH_EVERY = 900        # the loop's pace, 15 minutes
_RETRY_SOON = 90            # ... when nothing was published, or the A-share breadth was still loading
_FETCH_WATCHDOG = 120       # a fetch running longer than this no longer blocks a new one
_SOURCES_WAIT = 30          # the index sources get this long, then whatever finished is used
_sentiment_ts: float = 0
_sentiment_data: dict | None = None
_sentiment_fetching: bool = False
_sentiment_fetch_started: float = 0
_sentiment_retry_soon: bool = True
_sentiment_lock = threading.Lock()

_GLOBAL_INDEX_META: dict = {
    "^GSPC":  {"name": "S&P 500",    "name_zh": "标普500",  "region": "us"},
    "^IXIC":  {"name": "NASDAQ",     "name_zh": "纳斯达克", "region": "us"},
    "^DJI":   {"name": "Dow Jones",  "name_zh": "道琼斯",   "region": "us"},
    "^N225":  {"name": "Nikkei 225", "name_zh": "日经225",  "region": "jp"},
    "^HSI":   {"name": "Hang Seng",  "name_zh": "恒生指数", "region": "hk"},
    "^FTSE":  {"name": "FTSE 100",   "name_zh": "富时100",  "region": "uk"},
    "^GDAXI": {"name": "DAX",        "name_zh": "DAX",      "region": "de"},
    "^FCHI":  {"name": "CAC 40",     "name_zh": "CAC 40",   "region": "fr"},
    "^KS11":  {"name": "KOSPI",      "name_zh": "韩国综合", "region": "kr"},
    "^AXJO":  {"name": "ASX 200",    "name_zh": "澳大利亚", "region": "au"},
    "^BSESN":  {"name": "SENSEX",     "name_zh": "印度感指", "region": "in"},
    "^GSPTSE": {"name": "TSX",        "name_zh": "加拿大TSX","region": "ca"},
}

# CN index symbol codes (for sentiment index list)
_CN_INDEX_SYMBOLS = {
    "上证指数": "sh000001",
    "深证成指": "sz399001",
    "创业板指": "sz399006",
}

# AkShare Sina symbol mapping — US indices only (index_us_stock_sina)
_AK_SINA_MAP = {
    "^GSPC": ".INX",
    "^IXIC": ".IXIC",
    "^DJI":  ".DJI",
}

# AkShare global index mapping — Chinese name keys for index_global_hist_sina
_AK_GLOBAL_SINA_MAP = {
    "^FTSE":   "英国富时100指数",
    "^GDAXI":  "德国DAX 30种股价指数",
    "^FCHI":   "法CAC40指数",
    "^N225":   "日经225指数",
    "^KS11":   "首尔综合指数",
    "^BSESN":  "印度孟买SENSEX指数",
    "^AXJO":   "澳大利亚标准普尔200指数",
    "^GSPTSE": "加拿大S&P/TSX综合指数",
}


def _ak_us_index(sina_sym: str, days: int = 252) -> dict:
    """Fetch US index history from AkShare/Sina (works reliably from CN servers)."""
    try:
        df = v8_call(ak.index_us_stock_sina, symbol=sina_sym)
        df = df.dropna(subset=["close"]).tail(days)
        df = df.rename(columns={"close": "Close"})
        if len(df) < 2:
            return {}
        last = float(df["Close"].iloc[-1])
        prev = float(df["Close"].iloc[-2])
        return {
            "close": round(last, 2),
            "change_pct": round((last - prev) / prev * 100, 2),
            "hist": df,
        }
    except Exception as e:
        logger.debug("ak_us_index %s: %s", sina_sym, e)
        return {}


def _ak_global_index(zh_name: str, days: int = 10) -> dict:
    """Fetch non-US global index from AkShare Sina global history (index_global_hist_sina).
    Takes Chinese name as key, e.g. '日经225指数'. Only needs last 2 rows for change_pct."""
    try:
        df = ak.index_global_hist_sina(symbol=zh_name)
        # Sina appends today's unfinished session with close == 0.0 (not NaN): drop it,
        # otherwise the change % comes out as -100%.
        df = df.dropna(subset=["close"])
        df = df[df["close"] > 0].tail(days)
        df = df.rename(columns={"close": "Close"})
        if len(df) < 2:
            return {}
        last = float(df["Close"].iloc[-1])
        prev = float(df["Close"].iloc[-2])
        return {
            "close": round(last, 2),
            "change_pct": round((last - prev) / prev * 100, 2),
            "hist": df,
        }
    except Exception as e:
        logger.debug("ak_global_index %s: %s", zh_name, e)
        return {}


def _tencent_hsi() -> dict:
    """Hang Seng from qt.gtimg.cn (the Sina global-history feed has no HSI)."""
    try:
        r = requests.get("https://qt.gtimg.cn/q=hkHSI", timeout=6)
        f = r.content.decode("gbk", errors="ignore").split('"')[1].split("~")
        last, prev = float(f[3]), float(f[4])
        if last <= 0 or prev <= 0:
            return {}
        return {"close": round(last, 2), "change_pct": round((last - prev) / prev * 100, 2)}
    except Exception as e:
        logger.debug("tencent hsi: %s", e)
        return {}


def _yf_history(symbol: str, period: str = "1y") -> dict:
    try:
        import yfinance as yf
        hist = yf.Ticker(symbol).history(period=period)
        if len(hist) < 2:
            return {}
        last = float(hist["Close"].iloc[-1])
        prev = float(hist["Close"].iloc[-2])
        return {
            "close": round(last, 2),
            "change_pct": round((last - prev) / prev * 100, 2),
            "hist": hist,
        }
    except Exception as e:
        logger.debug("yf %s: %s", symbol, e)
        return {}


def _yf_batch(symbols: list, period: str = "1y") -> dict:
    """Batch-download multiple tickers in a single yf.download() request.
    Returns {symbol: {"close": float, "change_pct": float, "hist": df}} or {symbol: {}}.
    One HTTP request is far less likely to trigger Yahoo Finance rate limiting than
    N parallel Ticker().history() calls.
    """
    try:
        import yfinance as yf
        data = yf.download(
            tickers=" ".join(symbols),
            period=period,
            group_by="ticker",
            progress=False,
            threads=False,
            auto_adjust=True,
        )
        result: dict = {}
        multi = len(symbols) > 1
        for sym in symbols:
            try:
                hist = data[sym] if multi else data
                # Drop rows where Close is NaN
                hist = hist.dropna(subset=["Close"])
                if len(hist) < 2:
                    result[sym] = {}
                    continue
                last = float(hist["Close"].iloc[-1])
                prev = float(hist["Close"].iloc[-2])
                result[sym] = {
                    "close": round(last, 2),
                    "change_pct": round((last - prev) / prev * 100, 2),
                    "hist": hist,
                }
            except Exception as e:
                logger.debug("yf_batch %s: %s", sym, e)
                result[sym] = {}
        return result
    except Exception as e:
        logger.warning("yf_batch download failed: %s", e)
        # Fallback: individual calls
        return {sym: _yf_history(sym, period) for sym in symbols}


def _calc_rsi(hist: pd.DataFrame, period: int = 14) -> float:
    try:
        delta = hist["Close"].diff()
        gain = delta.clip(lower=0).rolling(period).mean()
        loss = (-delta.clip(upper=0)).rolling(period).mean()
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        v = float(rsi.iloc[-1])
        return v if v == v else 50.0
    except Exception:
        return 50.0


def _cboe_vix() -> dict:
    """VIX from CBOE's own delayed-quote feed (yfinance is rate limited from the server and
    Tencent's .VIX quote stopped updating)."""
    import requests
    r = requests.get("https://cdn.cboe.com/api/global/delayed_quotes/quotes/_VIX.json",
                     headers={"User-Agent": "Mozilla/5.0"}, timeout=8)
    d = (r.json() or {}).get("data") or {}
    price = d.get("current_price") or d.get("close")
    return {"close": round(float(price), 2), "change_pct": d.get("price_change_percent")} if price else {}


def _vix_score(vix_val: float) -> float:
    """VIX around 20 is its long-run middle: 10 or lower → 100 (greed), 20 → 50, 30 or higher → 0 (fear)."""
    return round(max(0.0, min(100.0, 50.0 + (20.0 - float(vix_val)) * 5.0)), 1)


def _dist_score(hist: pd.DataFrame) -> float:
    """Proximity to 52-week high → 0-100 (at high = 100)."""
    try:
        high = float(hist["Close"].max())
        cur  = float(hist["Close"].iloc[-1])
        pct_below = (high - cur) / high * 100
        return max(0.0, min(100.0, 100.0 - pct_below * 5))
    except Exception:
        return 50.0


def _breadth_score(advance: int, decline: int) -> float:
    total = advance + decline
    return round(advance / total * 100, 1) if total > 0 else 50.0


def _score_label(score: float) -> tuple:
    if score < 30: return ("极度恐慌", "Extreme Fear")
    if score < 45: return ("恐慌",     "Fear")
    if score < 55: return ("中性",     "Neutral")
    if score < 70: return ("贪婪",     "Greed")
    return ("极度贪婪", "Extreme Greed")


def _finite(obj):
    """Copy of obj with NaN / inf floats replaced by None (JSON-safe)."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: _finite(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_finite(v) for v in obj]
    return obj


def _run_bounded(tasks: dict, timeout: float) -> dict:
    """Run the callables in tasks ({key: fn}) at once and return {key: result} for those that finished
    OK within timeout seconds. A slow or stuck one is dropped (its thread is left to the request
    timeouts), never waited for: the pool is not joined."""
    pool = ThreadPoolExecutor(max_workers=max(1, len(tasks)))
    futures = {pool.submit(fn): key for key, fn in tasks.items()}
    try:
        done, pending = wait(futures, timeout=timeout)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if pending:
        logger.warning("sentiment: gave up on %s after %ss", sorted(str(futures[f]) for f in pending), timeout)
    out: dict = {}
    for fut in done:
        try:
            out[futures[fut]] = fut.result()
        except Exception as e:
            logger.debug("fetch %s failed: %s", futures[fut], e)
    return out


def _build_sentiment() -> dict:
    """Fetch every source and score it. A side with no data comes back with score None and no
    components; _complete decides what to do with that."""
    # ── Fetch all indices concurrently ───────────────────────────────────────
    tasks: dict = {}
    # US indices via index_us_stock_sina (252 days — needed for RSI)
    for yf_sym, sina_sym in _AK_SINA_MAP.items():
        tasks[yf_sym] = lambda s=sina_sym: _ak_us_index(s)
    # Global indices via index_global_hist_sina (10 days — change_pct only)
    for yf_sym, zh_name in _AK_GLOBAL_SINA_MAP.items():
        tasks[yf_sym] = lambda z=zh_name: _ak_global_index(z)
    tasks["^HSI"] = _tencent_hsi
    tasks["_vix"] = _cboe_vix
    raw = _run_bounded(tasks, _SOURCES_WAIT)
    vix_d = raw.pop("_vix", None) or {}
    for yf_sym, d in raw.items():
        if d:
            logger.info("fetched %s ok close=%.2f", yf_sym, d["close"])

    # ── US score: S&P 500 RSI + distance from its 52-week range + VIX ───────
    us_hist = None
    for sym in ("^GSPC", "^DJI", "^IXIC"):
        h = (raw.get(sym) or {}).get("hist")
        if h is not None and len(h) >= 16:
            us_hist = h
            logger.info("us sentiment using %s hist", sym)
            break

    us_parts = []          # each part scores 0 (fear) .. 100 (greed)
    if us_hist is not None:
        us_parts.append({"key": "rsi", "score": _calc_rsi(us_hist)})
        us_parts.append({"key": "range52w", "score": _dist_score(us_hist)})
    if vix_d.get("close"):
        us_parts.append({"key": "vix", "value": vix_d["close"], "score": _vix_score(vix_d["close"])})
    us_score = None
    if us_parts:
        us_score = round(sum(p["score"] for p in us_parts) / len(us_parts), 1)
        logger.info("us score: %s → %.1f", us_parts, us_score)
    else:
        logger.warning("us score: no data available")

    # ── CN score: breadth + Shanghai RSI, each optional ─────────────────────
    cn_components = []
    cn_parts = []

    # Breadth from the cached A-share spot snapshot the market overview uses (Eastmoney's
    # spot API is unreachable from the server, so calling it here always failed).
    try:
        spot_df = _get_spot_df()
        if spot_df is None:
            raise RuntimeError("spot snapshot not ready")
        pct_col = pd.to_numeric(spot_df["涨跌幅"], errors="coerce")
        adv = int((pct_col > 0).sum())
        dec = int((pct_col < 0).sum())
        b = _breadth_score(adv, dec)
        cn_components.append(b)
        cn_parts.append({"key": "breadth", "score": b, "advance": adv, "decline": dec})
        logger.info("cn breadth: adv=%d dec=%d → %.1f", adv, dec, b)
    except Exception as e:
        logger.warning("cn breadth failed: %s", e)

    # Shanghai RSI: from batch (000001.SS already fetched) → akshare daily fallback
    sh_hist = (raw.get("000001.SS") or {}).get("hist")
    if sh_hist is not None and len(sh_hist) >= 16:
        logger.info("cn rsi using 000001.SS from batch")
    else:
        sh_hist = None
    if sh_hist is None:
        try:
            got = _run_bounded({"sh": lambda: v8_call(ak.stock_zh_index_daily, "sh000001")}, 10)
            if "sh" not in got:
                raise TimeoutError("no answer in 10s")
            sh_df = got["sh"].rename(columns={"close": "Close"}).tail(60)
            if len(sh_df) >= 16:
                sh_hist = sh_df
                logger.info("cn rsi using akshare daily sh000001")
        except Exception as e:
            logger.warning("cn shanghai daily akshare: %s", e)

    if sh_hist is not None:
        sh_rsi = _calc_rsi(sh_hist)
        cn_components.append(sh_rsi)
        cn_parts.append({"key": "rsi", "score": sh_rsi})
        logger.info("cn rsi=%.1f", sh_rsi)

    cn_score = round(sum(cn_components) / len(cn_components), 1) if cn_components else None
    logger.info("cn score: components=%s → %s", cn_components, cn_score)

    # ── Global indices list ──────────────────────────────────────────────────
    indices = []
    for sym, meta in _GLOBAL_INDEX_META.items():
        d = raw.get(sym) or {}
        indices.append({
            "symbol":     sym,
            "name":       meta["name"],
            "name_zh":    meta["name_zh"],
            "region":     meta["region"],
            "close":      d.get("close"),
            "change_pct": d.get("change_pct"),
        })

    # CN indices: Tencent quotes (Eastmoney redirects our server), Sina below as the fallback.
    # `name` is English for every reader but zh (they use name_zh): the clients (web, phone, iOS) show `name` outside Chinese.
    cn_en = {"上证指数": "SSE Composite", "深证成指": "SZSE Component", "创业板指": "ChiNext"}
    cn_added = False
    try:
        names = {"shanghai_index": "上证指数", "shenzhen_index": "深证成指", "chinext_index": "创业板指"}
        for key, q in _fetch_indices_tencent().items():
            nm = names[key]
            indices.append({
                "symbol":     _CN_INDEX_SYMBOLS.get(nm, "—"),
                "name":       cn_en.get(nm, nm),
                "name_zh":    nm,
                "region":     "cn",
                "close":      round(q["value"], 2),
                "change_pct": round(q["change_pct"] * 100, 2),
            })
            cn_added = True
    except Exception as e:
        logger.warning("cn indices tencent: %s", e)

    if not cn_added:
        try:
            df = ak.stock_zh_index_spot_sina()
            # Match by exact symbol code — avoids substring false-positives
            sina_targets = {
                "sh000001": "上证指数",
                "sz399001": "深证成指",
                "sz399006": "创业板指",
            }
            for _, row in df.iterrows():
                code = str(row.get("代码", "")).lower().strip()
                display = sina_targets.get(code)
                if display:
                    # Sina uses different column names — try both variants
                    close_val = row.get("最新价") or row.get("price") or 0
                    pct_val   = row.get("涨跌幅") or row.get("percent") or 0
                    indices.append({
                        "symbol":     code,
                        "name":       cn_en.get(display, display),
                        "name_zh":    display,
                        "region":     "cn",
                        "close":      round(_safe_float(close_val), 2),
                        "change_pct": round(_safe_float(pct_val), 2),
                    })
            sina_cn = sum(1 for i in indices if i["region"] == "cn")
            logger.info("cn indices via sina fallback: added %d", sina_cn)
        except Exception as e:
            logger.warning("cn indices sina: %s", e)

    now_iso = datetime.now().isoformat()
    us_lbl = _score_label(us_score) if us_score is not None else (None, None)
    cn_lbl = _score_label(cn_score) if cn_score is not None else (None, None)
    return {
        "us_sentiment": {
            "score":    us_score,
            "label_zh": us_lbl[0],
            "label_en": us_lbl[1],
            "vix":      vix_d.get("close"),
            "components": us_parts,
            "updated_at": now_iso,
        },
        "cn_sentiment": {
            "score":    cn_score,
            "label_zh": cn_lbl[0],
            "label_en": cn_lbl[1],
            "components": cn_parts,
            "updated_at": now_iso,
        },
        "indices":    indices,
        "updated_at": now_iso,
    }


def _complete(new: dict, prev: dict | None) -> dict | None:
    """new if both sides scored something. A side with no components is taken over from prev (the last
    real result, its own updated_at kept); with no prev either, nothing real exists: None."""
    out = dict(new)
    for side in ("us_sentiment", "cn_sentiment"):
        if new[side].get("components"):
            continue
        if prev and prev[side].get("components"):
            logger.warning("sentiment: %s has no data this time, keeping the one from %s",
                           side, prev[side].get("updated_at"))
            out[side] = prev[side]
        else:
            logger.warning("sentiment: %s has no data and no earlier result: publishing nothing", side)
            return None
    return out


def _begin_fetch() -> bool:
    """Claim the one fetch slot. A fetch older than the watchdog is presumed stuck and does not hold it."""
    global _sentiment_fetching, _sentiment_fetch_started
    with _sentiment_lock:
        now = time.time()
        if _sentiment_fetching and now - _sentiment_fetch_started < _FETCH_WATCHDOG:
            return False
        _sentiment_fetching, _sentiment_fetch_started = True, now
        return True


def _do_fetch_sentiment() -> dict | None:
    """Blocking fetch of all sentiment data. Publishes to the globals when the result is real."""
    global _sentiment_ts, _sentiment_data, _sentiment_fetching, _sentiment_retry_soon
    if not _begin_fetch():
        return _sentiment_data
    started = _sentiment_fetch_started
    try:
        result = _complete(_build_sentiment(), _sentiment_data)
        with _sentiment_lock:
            if result is None:
                _sentiment_retry_soon = True
                return _sentiment_data
            if started < _sentiment_ts:
                # a fetch the watchdog gave up on, ending after a newer one published: that one is fresher
                return _sentiment_data
            # A NaN anywhere (a feed returning an empty close) made every cached response a 500:
            # JSON cannot encode NaN. Replace non-finite numbers before publishing.
            _sentiment_data = result = _finite(result)
            _sentiment_ts = time.time()
            # Right after a restart the A-share spot snapshot (breadth) is still loading: try again soon
            _sentiment_retry_soon = not any(p["key"] == "breadth" for p in result["cn_sentiment"]["components"])
        return result
    except Exception as e:
        logger.error("sentiment fetch failed: %s", e)
        _sentiment_retry_soon = True
        return _sentiment_data
    finally:
        with _sentiment_lock:
            if _sentiment_fetch_started == started:     # not a newer fetch's claim
                _sentiment_fetching = False


def warmup_sentiment():
    """Called at startup to pre-warm the sentiment cache in background."""
    logger.info("Warming up sentiment cache...")
    _do_fetch_sentiment()
    logger.info("Sentiment cache warmed up.")


def _sentiment_loop():
    """Refresh every _REFRESH_EVERY whether or not anyone asks, so the first visitor after a quiet
    night does not get hours-old numbers. Each fetch runs in its own thread: a hung one cannot stop the loop."""
    while True:
        t0 = time.time()
        try:
            worker = threading.Thread(target=_do_fetch_sentiment, daemon=True, name="sentiment-fetch")
            worker.start()
            worker.join(_FETCH_WATCHDOG)
        except Exception as e:
            logger.error("sentiment loop: %s", e)
        gap = _RETRY_SOON if _sentiment_retry_soon else _REFRESH_EVERY
        time.sleep(max(1.0, gap - (time.time() - t0)))


_US_LIVE_ROWS = {"^GSPC": ".INX", "^IXIC": ".IXIC", "^DJI": ".DJI"}      # index row here -> the US overview's index


def _us_overview_indices() -> list:
    """The index quotes of the US market overview (the "indices" of /api/us/market/overview, cached there for
    under a minute while the market trades); [] when that feed does not answer."""
    try:
        from routers import us_market
        return us_market._cached("overview", us_market._ttl(), us_market._build_overview).get("indices") or []
    except Exception as e:
        logger.warning("sentiment: live US index quotes unavailable: %s", e)
        return []


def live_us_rows(indices: list, live: list) -> list:
    """`indices` with the three US rows carrying the quotes of the US overview (`live`).

    The build above reads Sina's daily bars, so through the US session its US rows were still the previous
    day's close and change: the home screens showed the S&P 500 at one level in the US card and at another in
    the world list beside it. Both now read the same cached quote. A row without a live quote stays as built."""
    by = {q.get("symbol"): q for q in live or [] if isinstance(q, dict)}
    out = []
    for row in indices or []:
        q = by.get(_US_LIVE_ROWS.get(row.get("symbol")))
        if q and all(isinstance(q.get(k), (int, float)) and math.isfinite(q[k]) for k in ("price", "pct")):
            row = {**row, "close": round(q["price"], 2), "change_pct": round(q["pct"], 2)}
        out.append(row)
    return out


@router.get("/sentiment")
async def market_sentiment(background_tasks: BackgroundTasks):
    data = _sentiment_data
    now = time.time()
    if data is None or now - _sentiment_ts > _SENTIMENT_TTL:
        background_tasks.add_task(_do_fetch_sentiment)    # the loop normally keeps it fresh; this is its safety net
    if data is None:
        # the iOS app keeps its last good copy on an error; placeholder numbers would replace it
        raise HTTPException(status_code=503, detail="warming up")
    live = await asyncio.to_thread(_us_overview_indices)     # a network call when its cache has run out
    return {**data, "indices": live_us_rows(data.get("indices"), live), "age_seconds": int(now - _sentiment_ts)}


# ── Daily Market Report ───────────────────────────────────────────────────────

_REPORT_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "daily_report.json")
_BEIJING_TZ  = timezone(timedelta(hours=8))


def _generate_daily_report(today: str) -> dict:
    """Generate a bilingual daily market report using AkShare data."""
    cn_data, us_data = {}, {}

    # CN indices from Tencent's quote feed (Eastmoney's spot list redirects our server to a bot check)
    try:
        names = {"sh000001": ("sh", "上证指数"), "sz399001": ("sz", "深证成指"), "sz399006": ("cyb", "创业板指")}
        import requests as _rq
        r = _rq.get("https://qt.gtimg.cn/q=" + ",".join(names), timeout=6)
        r.encoding = "gbk"
        for line in r.text.splitlines():
            if '="' not in line:
                continue
            key = line.split("=")[0].replace("v_", "").strip()
            vals = line.split('"')[1].split("~")
            if key in names and len(vals) > 32 and vals[3]:
                k, nm = names[key]
                cn_data[k] = {"name": nm, "close": round(float(vals[3]), 2), "change_pct": round(float(vals[32] or 0), 2)}
    except Exception as e:
        logger.warning("daily_report cn indices: %s", e)

    # US indices from AkShare/Sina
    us_map = {".INX": ("sp500", "S&P 500", "标普500"),
              ".IXIC": ("nasdaq", "NASDAQ", "纳斯达克"),
              ".DJI": ("dji", "Dow Jones", "道琼斯")}
    for sina_sym, (key, name_en, name_zh) in us_map.items():
        d = _ak_us_index(sina_sym, days=5)
        if d:
            us_data[key] = {"name_en": name_en, "name_zh": name_zh,
                            "close": d["close"], "change_pct": d["change_pct"]}

    # Sentiment from the cache; None until a real result exists, then the mood sentence and block are left out
    sentiment = _sentiment_data
    us = (sentiment or {}).get("us_sentiment") or {}
    cn = (sentiment or {}).get("cn_sentiment") or {}
    mood_zh = mood_en = ""
    if us.get("score") is not None:
        mood_zh = f"美股情绪：{us['label_zh']}（{us['score']:.0f}分）"
        mood_en = f"Market mood today: {us['label_en']} ({us['score']:.0f})"

    # Build one-line summary (US score drives the mood headline)
    sh = cn_data.get("sh")
    sp = us_data.get("sp500")
    def fmt_pct(v):
        if v is None: return "N/A"
        sign = "+" if v >= 0 else ""
        return f"{sign}{v:.2f}%"

    if sh and sp:
        summary_zh = (f"今日A股{'上涨' if sh['change_pct']>=0 else '下跌'}，"
                      f"上证{fmt_pct(sh['change_pct'])}；"
                      f"昨夜美股标普{'收涨' if sp['change_pct']>=0 else '收跌'}{fmt_pct(sp['change_pct'])}。")
        summary_en = (f"A-shares {'up' if sh['change_pct']>=0 else 'down'} today, "
                      f"SSE {fmt_pct(sh['change_pct'])}; "
                      f"US S&P 500 {'gained' if sp['change_pct']>=0 else 'fell'} {fmt_pct(sp['change_pct'])} overnight.")
    elif sh:
        summary_zh = f"今日A股上证{fmt_pct(sh['change_pct'])}。"
        summary_en = f"A-shares SSE {fmt_pct(sh['change_pct'])} today."
    else:
        summary_zh = summary_en = ""
    summary_zh = (summary_zh + mood_zh).strip()
    summary_en = (summary_en + (" " if summary_en and mood_en else "") + mood_en).strip()

    report = {
        "date": today,
        "summary_zh": summary_zh,
        "summary_en": summary_en,
        "cn_indices": cn_data,
        "us_indices": us_data,
        "generated_at": datetime.now(_BEIJING_TZ).isoformat(),
    }
    if sentiment is not None:
        report["sentiment"] = {
            "us_score": us["score"],
            "us_label_zh": us["label_zh"],
            "us_label_en": us["label_en"],
            "cn_score": cn["score"],
            "cn_label_zh": cn["label_zh"],
            "cn_label_en": cn["label_en"],
        }
    return report


_partial_report: tuple | None = None


_report_lock = threading.Lock()


def _build_report(today: str) -> dict:
    """Build today's report and keep it: on disk when complete, in memory for 10 minutes when a source
    was down. One build at a time (US indices wait on the shared V8 lock, sometimes a minute)."""
    global _partial_report
    with _report_lock:
        report = _generate_daily_report(today)
        if not report["cn_indices"] or not report["us_indices"] or "sentiment" not in report:
            _partial_report = (time.time(), report)   # a source was down: serve it, retry in 10 minutes
            return report
        try:
            os.makedirs(os.path.dirname(_REPORT_PATH), exist_ok=True)
            with open(_REPORT_PATH, "w", encoding="utf-8") as f:
                json.dump(report, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.warning("daily_report cache write failed: %s", e)
        return report


@router.get("/daily-report")
def daily_report():
    """Return today's market daily report (cached by date, Beijing time). On a new day the last saved
    report is served while today's is built in the background, so no request waits on the build."""
    today = datetime.now(_BEIJING_TZ).strftime("%Y-%m-%d")

    cached = None
    if os.path.exists(_REPORT_PATH):
        try:
            with open(_REPORT_PATH, encoding="utf-8") as f:
                cached = json.load(f)
            if cached.get("date") == today and cached.get("cn_indices") and cached.get("us_indices"):
                return cached
        except Exception:
            cached = None

    if _partial_report and _partial_report[1].get("date") == today and time.time() - _partial_report[0] < 600:
        return _partial_report[1]
    if cached:
        if not _report_lock.locked():
            threading.Thread(target=_build_report, args=(today,), daemon=True, name="daily-report").start()
        return cached
    return _build_report(today)   # first run on this server: nothing saved yet


# Warm up on startup, once every helper above is defined (BFS_NO_WARMUP: tests import this module without network)
from services.runtime import standby  # noqa: E402

if not os.environ.get("BFS_NO_WARMUP") and not standby():
    threading.Thread(target=_get_spot_df, daemon=True).start()
    threading.Thread(target=_sentiment_loop, daemon=True, name="sentiment-loop").start()
