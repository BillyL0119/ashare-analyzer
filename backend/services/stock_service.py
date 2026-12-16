import akshare as ak
import ast
import json
import pandas as pd
import py_mini_racer
import requests
from concurrent.futures import ThreadPoolExecutor
from typing import List, Optional
import math
import threading
import time
from akshare.index.cons import zh_sina_index_stock_hist_url
from akshare.stock.cons import (hk_js_decode, zh_sina_a_stock_amount_url, zh_sina_a_stock_hfq_url,
                                zh_sina_a_stock_hist_url, zh_sina_a_stock_qfq_url)
from akshare.utils import demjson
from services.js_runtime import v8_call, v8_call_first

SINA_HEADERS = {"Referer": "https://finance.sina.com.cn", "User-Agent": "Mozilla/5.0"}
_name_cache: dict = {}


def tencent_quotes(codes: list, timeout: float = 4) -> dict:
    """{bare_code: {"name", "price", "prev_close", "pe", "pb", "market_cap_yi", "limit_up", "limit_down"}} for A-share codes via qt.gtimg.cn, in chunks.
    Sina hq.sinajs.cn answers 403 after ~5s from our server, so nothing should call it."""
    out: dict = {}
    codes = [c for c in dict.fromkeys(c.strip() for c in codes) if c]
    for i in range(0, len(codes), 60):
        chunk = codes[i:i + 60]
        try:
            r = requests.get("https://qt.gtimg.cn/q=" + ",".join(_get_sina_symbol(c) for c in chunk), timeout=timeout)
            r.encoding = "gbk"
        except Exception:
            continue
        for line in r.text.splitlines():
            if '="' not in line:
                continue
            vals = line.split('"')[1].split("~")
            if len(vals) < 5 or not vals[2]:
                continue
            try:
                price, prev = float(vals[3] or 0), float(vals[4] or 0)
            except ValueError:
                price, prev = 0.0, 0.0
            def _f(i):
                try:
                    return float(vals[i]) if len(vals) > i and vals[i] not in ("", "-") else None
                except ValueError:
                    return None
            out[vals[2]] = {"name": vals[1].replace(" ", ""), "price": price, "prev_close": prev,
                            # P/E (TTM), P/B and total market cap in 100M CNY, when Tencent has them
                            "pe": _f(39), "pb": _f(46), "market_cap_yi": _f(45),
                            # the exchange's daily price band (涨停价 / 跌停价)
                            "limit_up": _f(47), "limit_down": _f(48)}
    return out


def _fetch_stock_name_from_sina(symbol: str) -> str:
    """Stock name (kept the old name for callers; now served by Tencent quotes)."""
    if symbol in _name_cache:
        return _name_cache[symbol]
    q = tencent_quotes([symbol]).get(symbol.strip()[-6:])
    if q and q["name"]:
        _name_cache[symbol] = q["name"]
        return q["name"]
    return symbol


def _clean_float(val):
    if val is None:
        return None
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return f
    except (TypeError, ValueError):
        return None


def _get_sina_symbol(code: str) -> str:
    """Convert bare code to Sina Finance symbol (e.g. '300394' -> 'sz300394')."""
    code = code.strip()
    if code.startswith(("sh", "sz", "bj")):
        return code
    if code.startswith(("4", "8", "92")):  # Beijing exchange (920xxx is its code range since 2024)
        return f"bj{code}"
    if code.startswith(("6", "9", "5", "11")):  # Shanghai A/B shares, funds/ETFs (5xxxxx), convertibles (11xxxx)
        return f"sh{code}"
    return f"sz{code}"  # Shenzhen A/B shares, funds (1xxxxx except 11), convertibles (12xxxx)


def sina_daily_closes(code: str, n: int) -> dict:
    """{YYYY-MM-DD: close} for the last n trading days of an A-share index ("sh000300"), fund ("sh510300")
    or stock, unadjusted, from Sina's daily history (the feed the stock charts use): the fallback when
    Tencent's K-line fails."""
    sym = _get_sina_symbol(code)
    if sym.startswith(("sh000", "sz399")):
        df = sina_index_daily(sym)
    elif sym[2:].startswith(("5", "1")):
        df = v8_call(ak.fund_etf_hist_sina, symbol=sym)
    else:
        start = time.strftime("%Y%m%d", time.localtime(time.time() - (n * 1.5 + 30) * 86400))
        df = get_stock_history(sym[2:], "daily", start, time.strftime("%Y%m%d"), "")
    if df is None or df.empty:
        return {}
    df = df.tail(n)
    return {str(d)[:10]: float(c) for d, c in zip(df["date"], df["close"])}


def yahoo_cn_symbol(code: str) -> str:
    """Bare A-share code -> Yahoo Finance ticker (600519.SS, 000001.SZ, 920002.BJ)."""
    ex = _get_sina_symbol(code)[:2]
    return f"{code[-6:]}.{ {'sh': 'SS', 'sz': 'SZ', 'bj': 'BJ'}[ex] }"


def _is_b_share(code: str) -> bool:
    """200xxx = Shenzhen B share, 900xxx = Shanghai B share. Beijing exchange codes (920xxx) are A shares: they
    take Sina's A-share history like any other stock (the B-share feed has nothing for them, so every BSE
    chart was a 404)."""
    c = code.strip().lower()
    if c[:2] in ("sh", "sz", "bj"):
        c = c[2:]
    return c.startswith(("200", "900"))


_stock_list: List[dict] = []
_stock_list_lock = threading.Lock()


def get_stock_list(wait: bool = True) -> List[dict]:
    """Full A-share code+name list (downloads in ~5-12s; preloaded at startup).
    Only a successful download is cached, so a transient failure is retried on the next call.
    wait=False returns [] instead of blocking while another thread is still downloading."""
    global _stock_list
    if _stock_list:
        return _stock_list
    if not _stock_list_lock.acquire(blocking=wait):
        return []
    try:
        if _stock_list:
            return _stock_list
        df = ak.stock_info_a_code_name()
        records = df[["code", "name"]].to_dict(orient="records")
        # Populate name cache so get_stock_name() can serve from memory
        for r in records:
            code, name = r.get("code", ""), r.get("name", "")
            if code and name:
                _name_cache[code] = name
        _stock_list = records
        return records
    except Exception as e:
        print(f"Error fetching stock list: {e}")
        return []
    finally:
        _stock_list_lock.release()


def _is_index(sina_symbol: str) -> bool:
    """Shanghai indices are sh000xxx (上证指数 sh000001, 沪深300 sh000300) and Shenzhen ones sz399xxx. They share
    codes with stocks (sz000001 is 平安银行) and have no stock page, so search leaves them out: a pick of
    上证指数 used to open 平安银行. Shanghai tradables start with 6 (shares), 5 (funds) or 9 (B shares)."""
    ex, code = sina_symbol[:2], sina_symbol[2:]
    return (ex == "sh" and not code.startswith(("6", "5", "9"))) or (ex == "sz" and code.startswith("399"))


def _has_page(sina_symbol: str) -> bool:
    """Codes a stock page can chart: Shanghai 60/68 shares, 900 B shares, 5 funds and 110/111/113/118 convertibles;
    Shenzhen 00/30 shares, 200 B shares, 15/16/18 funds and 123/127/128 convertibles; Beijing 92 shares. Search
    used to offer local-government bonds (江西2413 197203) and NEEQ companies (帮实科技 872038) whose page
    shows nothing but errors."""
    ex, code = sina_symbol[:2], sina_symbol[2:]
    if ex == "sh":
        return code.startswith(("60", "68", "900", "5", "110", "111", "113", "118"))
    if ex == "sz":
        return code.startswith(("00", "30", "200", "15", "16", "18", "123", "127", "128"))
    return ex == "bj" and code.startswith("92")


def _search_via_sina(q: str) -> List[dict]:
    """Try Sina's suggest API. Works fast from China-based servers."""
    try:
        from urllib.parse import quote
        r = requests.get(
            f"https://suggest3.sinajs.cn/suggest/type=11,12&key={quote(q)}&name=suggestdata",
            headers=SINA_HEADERS,
            timeout=4,
        )
        r.encoding = "gbk"  # Sina returns GBK — must set before reading .text
        text = r.text
        if '"' not in text:
            return []
        raw = text.split('"')[1]
        if not raw:
            return []
        results = []
        for entry in raw.split(";"):
            parts = entry.strip().split(",")
            # the 9th field is 0 for delisted stocks (退市长油, 华新B股...): Sina keeps no history for them
            if (len(parts) >= 5 and parts[1] in ("11", "12") and not _is_index(parts[3].strip())
                    and _has_page(parts[3].strip()) and not (len(parts) > 8 and parts[8].strip() == "0")):
                code = parts[2].strip()
                name = parts[4].strip() or parts[0].strip()
                if code and name:
                    _name_cache[code] = name
                    results.append({"code": code, "name": name})
        return results[:30]
    except Exception as e:
        print(f"[search] Sina API failed: {e}")
        return []


def _search_via_eastmoney(q: str) -> List[dict]:
    """East Money search API — works globally, returns JSON."""
    try:
        url = (
            "https://searchapi.eastmoney.com/api/suggest/get"
            f"?input={requests.utils.quote(q)}&type=14&token=D43BF722C8E33BDC906FB84D85E326E8&count=20"
        )
        r = requests.get(url, timeout=5, headers={"User-Agent": "Mozilla/5.0"})
        data = r.json()
        results = []
        for item in data.get("QuotationCodeTable", {}).get("Data") or []:
            code = item.get("Code", "").strip()
            name = item.get("Name", "").strip()
            market = str(item.get("MktNum", ""))
            # Only China's exchanges: market 1 = Shanghai, 0 = Shenzhen and the Beijing exchange (NEEQ too)
            sym = "sh" + code if market == "1" else ("bj" if code.startswith(("4", "8", "92")) else "sz") + code
            if code and name and market in ("0", "1") and not _is_index(sym) and _has_page(sym):
                _name_cache[code] = name
                results.append({"code": code, "name": name})
        return results[:30]
    except Exception as e:
        print(f"[search] EastMoney API failed: {e}")
        return []


def _search_via_local(q: str) -> List[dict]:
    """Local full-list fallback using cached AkShare stock list (skipped while it is still loading)."""
    stocks = get_stock_list(wait=False)
    if not stocks:
        return []
    q_lower = q.lower()
    results = []
    for s in stocks:
        code = s.get("code", "")
        name = s.get("name", "")
        if (q_lower in code.lower() or q_lower in name.lower()) and _has_page(_get_sina_symbol(code)):
            results.append({"code": code, "name": name})
        if len(results) >= 30:
            break
    return results


def search_stocks(q: str) -> List[dict]:
    """Search A-share stocks.
    Tries Sina first (fast, China), then EastMoney (global), then local list fallback.
    """
    # 1. Sina (fast if reachable)
    results = _search_via_sina(q)
    if results:
        return results

    # 2. EastMoney (more globally accessible)
    results = _search_via_eastmoney(q)
    if results:
        return results

    # 3. Local cached list (always works, may be empty on first cold start)
    return _search_via_local(q)


def get_stock_name(symbol: str) -> str:
    """Get stock name, using cache then Sina API."""
    if symbol in _name_cache:
        return _name_cache[symbol]
    return _fetch_stock_name_from_sina(symbol)


def _resample_to_period(df: pd.DataFrame, period: str) -> pd.DataFrame:
    """Resample daily OHLCV to weekly or monthly. Each bar carries the date of its last trading day, as the
    HK and Japan charts do: the period-end label put this week's unfinished bar on a Friday still to come
    and a month's bar on its 31st, even when that is a Saturday."""
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"])
    df = df.set_index("date").sort_index()
    df["last_day"] = df.index

    freq = "W-FRI" if period == "weekly" else "ME"
    agg = {
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
        "amount": "sum",
        "turnover": "sum",
        "last_day": "max",
    }
    resampled = df.resample(freq).agg(agg).dropna(subset=["close"])
    resampled = resampled[resampled["close"] > 0]
    resampled["pct_change"] = resampled["close"].pct_change() * 100
    resampled["date"] = resampled.pop("last_day").dt.strftime("%Y-%m-%d")
    return resampled.reset_index(drop=True)


def _is_fund(code: str) -> bool:
    """Exchange-traded funds: 5xxxxx in Shanghai, 1xxxxx in Shenzhen (510300, 159915)."""
    return code.lstrip("shszbj").startswith(("5", "1"))


def _fetch_fund_daily(sina_symbol: str, start_date: str, end_date: str) -> Optional[pd.DataFrame]:
    """ETF/LOF daily bars from Sina's fund history (the stock feed has none for funds), unadjusted."""
    df = v8_call_first(ak.fund_etf_hist_sina, symbol=sina_symbol)
    if df is None or df.empty:
        return None
    df["date"] = df["date"].astype(str)
    lo, hi = f"{start_date[:4]}-{start_date[4:6]}-{start_date[6:]}", f"{end_date[:4]}-{end_date[4:6]}-{end_date[6:]}"
    df = df[(df["date"] >= lo) & (df["date"] <= hi)]
    df["turnover"] = 0.0
    return df


def _fetch_b_share_daily(sina_symbol: str, start_date: str, end_date: str, adjust: str) -> Optional[pd.DataFrame]:
    """Fetch B-share OHLCV via akshare. Avoids py_mini_racer (crashes on Apple Silicon)."""
    try:
        df = v8_call(ak.stock_zh_b_daily, symbol=sina_symbol, start_date=start_date, end_date=end_date, adjust=adjust or "")
        df["date"] = df["date"].astype(str)
        if "amount" not in df.columns:
            df["amount"] = 0.0
        if "turnover" not in df.columns:
            df["turnover"] = 0.0
        return df
    except Exception as e:
        print(f"B-share fetch failed for {sina_symbol}: {e}")
        return None


_hist_cache: dict = {}            # (symbol, period, start, end, adjust) -> (ts, DataFrame)
_hist_lock = threading.Lock()


def _hist_ttl() -> int:
    """2 minutes while A-shares trade (the latest bar can still change), 30 minutes otherwise."""
    try:
        from services.paper_engine import in_trading_day
        return 120 if in_trading_day("cn") else 1800
    except Exception:
        return 120


# ── Sina daily history, shared ─────────────────────────────────────────────────
# akshare's stock_zh_a_daily downloads a stock's whole history, its share count and its adjustment
# factors one after another and decodes the history in V8, all inside the V8 lock; the history,
# indicator, score, radar, backtest, factor and pair panels each called it, so a stock page that
# opens them together queued for 10s+. Here the pieces download in parallel outside the lock (only
# the decode holds it, ahead of background jobs) and are cached per symbol, so one download serves every endpoint and window.
# sina_a_daily / sina_index_daily build exactly the frames akshare builds from them.

_sina_raw: dict = {}              # (sina_symbol, part) -> (ts, payload); a stock's whole history is ~1MB
_sina_raw_locks: dict = {}        # (sina_symbol, part) -> Lock: concurrent callers share one download
_sina_pool = ThreadPoolExecutor(max_workers=12, thread_name_prefix="sina")


def _sina_decode(text: str) -> list:
    """Sina's klc_kl.js bars, decoded with akshare's JS decoder (runs in V8: call under the lock)."""
    js = py_mini_racer.MiniRacer()
    js.eval(hk_js_decode)
    return js.call("d", text.split("=")[1].split(";")[0].replace('"', ""))


def _sina_download(sym: str, part: str):
    if part == "bars":
        r = requests.get(zh_sina_a_stock_hist_url.format(sym), timeout=10)
        return pd.DataFrame(v8_call_first(_sina_decode, r.text))
    if part == "index_bars":
        r = requests.get(zh_sina_index_stock_hist_url.format(sym), params={"d": "2020_2_4"}, timeout=10)
        return pd.DataFrame(v8_call_first(_sina_decode, r.text))
    if part == "amount":                            # share count history
        r = requests.get(zh_sina_a_stock_amount_url.format(sym, sym), timeout=10)
        return demjson.decode(r.text[r.text.find("["): r.text.rfind("]") + 1])
    url = zh_sina_a_stock_qfq_url if part == "qfq" else zh_sina_a_stock_hfq_url
    r = requests.get(url.format(sym), timeout=10)  # adjustment factors, a JS object literal
    obj = r.text.split("=")[1].split("\n")[0]
    try:
        return json.loads(obj)["data"]
    except ValueError:
        return ast.literal_eval(obj)["data"]


def _sina_part(sym: str, part: str):
    """One raw piece of a Sina history ("bars", "index_bars", "amount", "qfq", "hfq"), cached for _hist_ttl()."""
    key = (sym, part)
    hit = _sina_raw.get(key)
    if hit and time.time() - hit[0] < _hist_ttl():
        return hit[1]
    with _hist_lock:
        lock = _sina_raw_locks.setdefault(key, threading.Lock())
    with lock:
        hit = _sina_raw.get(key)
        if hit and time.time() - hit[0] < _hist_ttl():
            return hit[1]
        payload = _sina_download(sym, part)
        with _hist_lock:
            _sina_raw[key] = (time.time(), payload)
            if len(_sina_raw) > 150:              # ~50 stocks: drop the oldest
                for old in sorted(_sina_raw, key=lambda k: _sina_raw[k][0])[:len(_sina_raw) - 120]:
                    del _sina_raw[old]
        return payload


def sina_a_daily(sym: str, start_date: str = "19900101", end_date: str = "21000118", adjust: str = "") -> pd.DataFrame:
    """ak.stock_zh_a_daily(sym, start_date, end_date, adjust) for "", "qfq" and "hfq", from the shared cache."""
    parts = ["amount"] + ([adjust] if adjust in ("qfq", "hfq") else [])
    pending = [_sina_pool.submit(_sina_part, sym, p) for p in parts]
    bars = _sina_part(sym, "bars")
    amount, *factor = [f.result() for f in pending]

    data_df = bars.copy()
    data_df.index = pd.to_datetime(data_df["date"]).dt.date
    del data_df["date"]
    data_df = data_df.drop(columns=["prevclose", "postVol", "postAmt"], errors="ignore")
    data_df = data_df.astype("float")
    amount_data_df = pd.DataFrame(amount)
    amount_data_df.columns = ["date", "outstanding_share"]
    amount_data_df.index = pd.to_datetime(amount_data_df.date)
    del amount_data_df["date"]
    temp_df = pd.merge(data_df, amount_data_df, left_index=True, right_index=True, how="outer")
    temp_df.ffill(inplace=True)
    temp_df = temp_df.astype(float)
    temp_df["outstanding_share"] = temp_df["outstanding_share"] * 10000
    temp_df["turnover"] = temp_df["volume"] / temp_df["outstanding_share"]
    temp_df.columns = ["open", "high", "low", "close", "volume", "amount", "outstanding_share", "turnover"]
    if adjust == "":
        temp_df = temp_df[start_date:end_date]
        temp_df.drop_duplicates(subset=["open", "high", "low", "close", "volume", "amount"], inplace=True)
        for col in ("open", "high", "low", "close"):
            temp_df[col] = round(temp_df[col], 2)
        temp_df.dropna(inplace=True)
        temp_df.drop_duplicates(inplace=True)
        temp_df.reset_index(inplace=True)
        temp_df["date"] = pd.to_datetime(temp_df["date"], errors="coerce").dt.date
        return temp_df
    if adjust not in ("qfq", "hfq"):
        return None                                 # as akshare: no frame for other values

    factor_df = pd.DataFrame(factor[0])
    factor_df.columns = ["date", f"{adjust}_factor"]
    factor_df.index = pd.to_datetime(factor_df.date)
    del factor_df["date"]
    temp_df = pd.merge(temp_df, factor_df, left_index=True, right_index=True, how="outer")
    temp_df.ffill(inplace=True)
    temp_df = temp_df.astype(float)
    temp_df.dropna(inplace=True)
    temp_df.drop_duplicates(subset=["open", "high", "low", "close", "volume", "amount"], inplace=True)
    f = temp_df[f"{adjust}_factor"]
    for col in ("open", "high", "close", "low"):
        temp_df[col] = temp_df[col] * f if adjust == "hfq" else temp_df[col] / f
    temp_df = temp_df.iloc[:, :-1]
    temp_df = temp_df[start_date:end_date]
    for col in ("open", "high", "low", "close"):
        temp_df[col] = round(temp_df[col], 2)
    temp_df.dropna(inplace=True)
    temp_df.reset_index(inplace=True)
    temp_df["date"] = pd.to_datetime(temp_df["date"], errors="coerce").dt.date
    return temp_df


def sina_index_daily(sym: str) -> pd.DataFrame:
    """ak.stock_zh_index_daily(sym) (an A-share index's whole daily history), from the shared cache."""
    temp_df = _sina_part(sym, "index_bars").copy()
    temp_df["date"] = pd.to_datetime(temp_df["date"], errors="coerce").dt.date
    for col in ("open", "close", "high", "low", "volume"):
        temp_df[col] = pd.to_numeric(temp_df[col], errors="coerce")
    return temp_df


def get_stock_history(
    symbol: str,
    period: str = "daily",
    start_date: str = "20230101",
    end_date: str = "20991231",
    adjust: str = "qfq",
) -> Optional[pd.DataFrame]:
    """Historical OHLCV from Sina Finance, cached briefly: the fetch runs under the shared V8 lock,
    so uncached it serialises every stock page, indicator and risk call behind each other."""
    key = (symbol, period, start_date, end_date, adjust)
    hit = _hist_cache.get(key)
    if hit and time.time() - hit[0] < _hist_ttl():
        return hit[1].copy()
    df = _fetch_stock_history(symbol, period, start_date, end_date, adjust)
    if df is not None:
        with _hist_lock:
            if len(_hist_cache) > 400:
                _hist_cache.clear()
            _hist_cache[key] = (time.time(), df)
        return df.copy()
    return None


def _fetch_stock_history(symbol: str, period: str, start_date: str, end_date: str, adjust: str) -> Optional[pd.DataFrame]:
    try:
        sina_symbol = _get_sina_symbol(symbol)
        adjust_map = {"qfq": "qfq", "hfq": "hfq", "": ""}
        ak_adjust = adjust_map.get(adjust, "qfq")

        if _is_b_share(symbol):
            df = _fetch_b_share_daily(sina_symbol, start_date, end_date, ak_adjust)
        elif _is_fund(symbol):
            df = _fetch_fund_daily(sina_symbol, start_date, end_date)
        else:
            df = sina_a_daily(sina_symbol, start_date, end_date, ak_adjust)

        if df is None or df.empty:
            return None

        # Sina Finance columns: date, open, high, low, close, volume, amount, outstanding_share, turnover
        df = df.rename(columns={"high": "high", "low": "low"})
        df["date"] = df["date"].astype(str)

        # Compute daily pct_change
        df["pct_change"] = df["close"].pct_change() * 100
        df["pct_change"] = df["pct_change"].fillna(0.0)

        # Ensure turnover is numeric (Sina returns ratio, multiply by 100 for %)
        for col in ["open", "close", "high", "low", "volume", "amount", "turnover"]:
            if col in df.columns:
                df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0.0)

        if "turnover" in df.columns:
            # Sina returns turnover as decimal (0.001), convert to percent
            df["turnover"] = df["turnover"] * 100

        # Resample if needed
        if period in ("weekly", "monthly"):
            df = _resample_to_period(df, period)

        cols = ["date", "open", "close", "high", "low", "volume", "amount", "pct_change", "turnover"]
        existing = [c for c in cols if c in df.columns]
        df = df[existing].copy()
        for col in cols:
            if col not in df.columns:
                df[col] = 0.0

        # Always reset index to 0,1,2,... so indicator_service can use .loc safely
        df = df.reset_index(drop=True)
        return df

    except Exception as e:
        print(f"Error fetching history for {symbol} ({_get_sina_symbol(symbol)}): {e}")
        return None


def _tencent_live_quote(symbol: str) -> Optional[dict]:
    """Live A-share quote from qt.gtimg.cn (the daily candle feeds only gain today's bar after the close)."""
    try:
        r = requests.get("https://qt.gtimg.cn/q=" + _get_sina_symbol(symbol), timeout=4)
        r.encoding = "gbk"
        f = r.text.split('"')[1].split("~")
        price, prev = float(f[3] or 0), float(f[4] or 0)
        if price <= 0 or prev <= 0:          # suspended or not yet traded: let the candle feed answer
            return None
        try:
            amount = float(f[35].split("/")[2])          # exact turnover in CNY
        except (IndexError, ValueError):
            amount = float(f[37] or 0) * 1e4             # turnover in 10k CNY
        change = round(price - prev, 4)

        def num(i, scale=1.0):
            try:
                v = float(f[i])
            except (IndexError, ValueError):
                return None
            return v * scale if v > 0 else None      # 0 or negative means "not available" (a loss-making PE too)

        return {
            "code": symbol, "name": f[1].replace(" ", "") or get_stock_name(symbol),
            "price": price, "change": change, "pct_change": round(change / prev * 100, 4),
            "volume": float(f[6] or 0) * 100,              # lots of 100 shares -> shares
            "amount": amount, "high": float(f[33] or price), "low": float(f[34] or price),
            "open": float(f[5] or price), "prev_close": prev,
            "pe_ttm": num(39), "pb": num(46), "market_cap": num(45, 1e8),   # cap in 100M CNY -> CNY
            "week52_high": num(67), "week52_low": num(68),
            "turnover": num(38) or 0.0,                     # % of free float traded today
            "time": f[30],                                  # quote time, Beijing: "20261027152252"
        }
    except Exception:
        return None


def get_realtime_quote(symbol: str) -> Optional[dict]:
    """Latest quote: Tencent's live feed, else the most recent daily candle."""
    live = _tencent_live_quote(symbol)
    if live:
        return live
    try:
        from datetime import datetime, timedelta
        today = datetime.now().strftime("%Y%m%d")
        month_ago = (datetime.now() - timedelta(days=10)).strftime("%Y%m%d")

        df = get_stock_history(symbol, "daily", month_ago, today, "qfq")
        if df is None or df.empty:
            return None

        name = get_stock_name(symbol)
        last = df.iloc[-1]
        prev_close = float(df.iloc[-2]["close"]) if len(df) >= 2 else float(last["close"])
        price = float(last["close"])
        change = round(price - prev_close, 4)
        pct = round((change / prev_close * 100) if prev_close else 0, 4)

        return {
            "code": symbol,
            "name": name,
            "price": price,
            "change": change,
            "pct_change": pct,
            "volume": float(last["volume"]),
            "amount": float(last["amount"]),
            "high": float(last["high"]),
            "low": float(last["low"]),
            "open": float(last["open"]),
            "prev_close": prev_close,
        }
    except Exception as e:
        print(f"Error fetching realtime for {symbol}: {e}")
        return None
