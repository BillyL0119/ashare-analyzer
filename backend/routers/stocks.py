from fastapi import APIRouter, HTTPException, Query
from datetime import datetime, timedelta
import time
import requests as _req
from concurrent.futures import ThreadPoolExecutor
import akshare as ak

from models.schemas import (
    StockHistoryResponse,
    Candle,
    MAIndicator,
    MACDData,
    RSIData,
    RealtimeQuote,
)
from services.stock_service import (
    search_stocks,
    get_stock_history,
    get_stock_name,
    get_realtime_quote,
)
from services.indicator_service import calc_all_indicators
from services.analysis_service import analyze_pair
from services.risk_service import analyze_risk
from services.regime_service import detect_regimes
from services.factor_service import analyze_factors

router = APIRouter()

# ── Hot stocks cache ──────────────────────────────────────────────────────────
_HOT_TTL = 1800  # 30 min
_hot_cn_ts: float = 0
_hot_cn_data: list | None = None
_hot_us_ts: float = 0
_hot_us_data: list | None = None

_SINA_HDRS = {"Referer": "https://finance.sina.com.cn", "User-Agent": "Mozilla/5.0"}

_US_HOT = [
    ("AAPL", "Apple"), ("NVDA", "NVIDIA"), ("TSLA", "Tesla"),
    ("MSFT", "Microsoft"), ("GOOGL", "Alphabet"), ("META", "Meta"),
    ("AMZN", "Amazon"), ("AMD", "AMD"), ("TSM", "TSMC"), ("NFLX", "Netflix"),
]


def _us_pct_tencent(symbols: list) -> dict:
    """US day change % from qt.gtimg.cn (one fast request)."""
    r = _req.get("https://qt.gtimg.cn/q=" + ",".join("us" + s for s in symbols), timeout=6)
    out: dict = {}
    for chunk in r.content.decode("gbk", errors="ignore").split(";"):
        _, _, val = chunk.partition("=")
        f = val.strip().strip('"').split("~")
        if len(f) < 33:
            continue
        try:
            out[f[2].split(".")[0]] = round(float(f[32]), 2)
        except ValueError:
            pass
    return out


def _cn_hot_from_spot() -> list:
    """Fallback when eastmoney's hot-rank is down: most active A-shares by turnover."""
    import pandas as pd
    from routers.market import _get_spot_df
    df = _get_spot_df()
    if df is None:
        return []
    df = df.copy()
    df["成交额"] = pd.to_numeric(df["成交额"], errors="coerce")
    df["涨跌幅"] = pd.to_numeric(df["涨跌幅"], errors="coerce")
    df = df.dropna(subset=["成交额"]).sort_values("成交额", ascending=False).head(20)
    out = []
    for i, (_, row) in enumerate(df.iterrows()):
        pct = row["涨跌幅"]
        out.append({
            "code": _cn_code(str(row["代码"])),
            "name": str(row["名称"]),
            "change_pct": None if pd.isna(pct) else round(float(pct), 2),
            "rank": i + 1,
            "market": "cn",
        })
    return out


def _cn_code(raw: str) -> str:
    """Strip exchange prefix: SZ000725 -> 000725."""
    if len(raw) > 6 and raw[:2].upper() in ("SH", "SZ", "BJ"):
        return raw[2:]
    return raw


def _sina_sym(code: str) -> str:
    c = code.strip().lower()
    if c.startswith(("sh", "sz", "bj")):
        return c
    if c[:1] in ("6", "9"):
        return f"sh{c}"
    if c[:1] in ("4", "8"):
        return f"bj{c}"
    return f"sz{c}"


def _fetch_pct_batch(codes: list) -> dict:
    """change_pct for A-share codes in one Tencent request (was Sina, which 403s from the server
    after ~5s, so every search waited 4s and still showed no change)."""
    from services.stock_service import tencent_quotes
    return {
        c: round((q["price"] - q["prev_close"]) / q["prev_close"] * 100, 2)
        for c, q in tencent_quotes(codes, timeout=3).items()
        if q["price"] > 0 and q["prev_close"] > 0
    }


@router.get("/search")
def search(q: str = Query(..., min_length=1)):
    """Search A-share stocks; returns code/name/change_pct."""
    results = search_stocks(q)[:20]
    codes = [s["code"] for s in results[:8]]
    pct_map = _fetch_pct_batch(codes)
    return [
        {"code": s["code"], "name": s["name"],
         "change_pct": pct_map.get(s["code"]), "market": "cn"}
        for s in results
    ]


@router.get("/hot")
def hot_stocks(market: str = Query("cn", pattern="^(cn|us)$")):
    """Return hot/trending stocks. Cached 30 min."""
    global _hot_cn_ts, _hot_cn_data, _hot_us_ts, _hot_us_data
    now = time.time()

    if market == "cn":
        if _hot_cn_data is not None and now - _hot_cn_ts < _HOT_TTL:
            return _hot_cn_data
        try:
            df = ak.stock_hot_rank_em()
            result = []
            for _, row in df.head(20).iterrows():
                code = _cn_code(str(row.get("代码", "")))
                try:
                    pct = round(float(row.get("涨跌幅", 0)), 2)
                except Exception:
                    pct = None
                result.append({
                    "code": code,
                    "name": str(row.get("股票名称", "")),
                    "change_pct": pct,
                    "rank": int(row.get("当前排名", 0)),
                    "market": "cn",
                })
            _hot_cn_data = result
            _hot_cn_ts = now
            return result
        except Exception:
            if _hot_cn_data:
                return _hot_cn_data
            fallback = _cn_hot_from_spot()
            # cache briefly so a dead upstream isn't hammered on every request
            _hot_cn_data = fallback
            _hot_cn_ts = now - (_HOT_TTL - (120 if fallback else 20))
            return fallback

    else:  # us
        try:
            from routers.us_market import _cached, _ttl, _build_overview
            data = _cached("overview", _ttl(), _build_overview)
            active = data.get("active_20") or data.get("active") or []
            if active:
                return [{"code": q["symbol"], "name": q["name"], "change_pct": q["pct"], "rank": i + 1, "market": "us"}
                        for i, q in enumerate(active[:20])]
        except Exception:
            pass
        if _hot_us_data is not None and now - _hot_us_ts < _HOT_TTL:
            return _hot_us_data
        pct_map: dict = {}
        try:
            pct_map = _us_pct_tencent([s for s, _ in _US_HOT])
        except Exception:
            pass
        if len(pct_map) < len(_US_HOT):
            try:
                import yfinance as yf
                syms = " ".join(s for s, _ in _US_HOT)
                data = yf.download(syms, period="2d", group_by="ticker",
                                   progress=False, threads=False, auto_adjust=True)
                for sym, _ in _US_HOT:
                    try:
                        hist = (data[sym] if len(_US_HOT) > 1 else data).dropna(subset=["Close"])
                        if len(hist) >= 2 and sym not in pct_map:
                            last, prev = float(hist["Close"].iloc[-1]), float(hist["Close"].iloc[-2])
                            pct_map[sym] = round((last - prev) / prev * 100, 2) if prev else None
                    except Exception:
                        pass
            except Exception:
                pass
        result = [
            {"code": sym, "name": name,
             "change_pct": pct_map.get(sym), "rank": i + 1, "market": "us"}
            for i, (sym, name) in enumerate(_US_HOT)
        ]
        _hot_us_data = result
        # incomplete (no pct at all) data expires quickly
        _hot_us_ts = now if pct_map else now - (_HOT_TTL - 60)
        return result


def _with_live_bar(symbol: str, df, end_date: str):
    """Sina's daily history gains a day's bar only some time after the close, so through the trading
    day the chart (and its MA/MACD/RSI) stopped at yesterday while the quote showed today. Add today's
    bar from the live quote until Sina has it. Unadjusted prices equal forward-adjusted (qfq) ones
    for the latest day."""
    import pandas as pd
    q = get_realtime_quote(symbol)
    t = (q or {}).get("time") or ""
    if len(t) < 8 or not (q.get("volume", 0) > 0 and q.get("open", 0) > 0):   # no live quote, or not traded yet
        return df
    day = f"{t[:4]}-{t[4:6]}-{t[6:8]}"
    last = df.iloc[-1]
    if day <= str(last["date"]) or t[:8] > end_date:
        return df
    prev = float(last["close"])
    bar = {"date": day, "open": q["open"], "close": q["price"], "high": q["high"], "low": q["low"],
           "volume": q["volume"], "amount": q["amount"],
           "pct_change": (q["price"] / prev - 1) * 100 if prev else 0.0, "turnover": q.get("turnover", 0.0)}
    return pd.concat([df, pd.DataFrame([bar])], ignore_index=True)


def _iso_day(d: str) -> str:
    """'20261213' (or '2026-12-13') -> '2026-12-13', the form candle dates take."""
    d = d.replace("-", "")
    return f"{d[:4]}-{d[4:6]}-{d[6:8]}"


_STOPPED_DAYS = 30      # no trade for this long: delisted or suspended, not a weekend or a holiday week


def _empty_range(symbol: str, period: str, lo: str, hi: str, adjust: str):
    """The requested dates hold no bars: look at the stock's whole history (cached) to tell why.
    -> (frame, notice, first_date, last_date). The route used to answer with the whole history since 1990,
    meant for a delisted stock opened with the default one-year range; a weekend, a holiday or a range
    before the listing then drew 25 years of candles (2.4 MB) under date boxes showing one day.
      - no history at all: 404, as before
      - the stock stopped trading before the range (delisted, long suspension): its last stretch of
        trading, as long as the range asked for (a year at least), with notice "last_trade"
      - otherwise the range simply has no trading days: notice "no_trading_days" and the bars up to the
        range's end (the route adds today's live bar, if any, then cuts them to the range)."""
    full = get_stock_history(symbol, period, "19900101", "20991231", adjust)
    if full is None or full.empty:
        raise HTTPException(status_code=404, detail=f"{symbol} 暂无数据（可能已退市、转板或数据源不支持该时段）")
    days = full["date"].astype(str).str[:10]
    first_date, last_date = days.iloc[0], days.iloc[-1]
    last = datetime.strptime(last_date, "%Y-%m-%d")
    if last_date < lo and (datetime.now() - last).days > _STOPPED_DAYS:
        span = max((datetime.strptime(hi, "%Y-%m-%d") - datetime.strptime(lo, "%Y-%m-%d")).days, 365)
        since = (last - timedelta(days=span)).strftime("%Y-%m-%d")
        return full[days >= since].reset_index(drop=True), "last_trade", first_date, last_date
    return full[days <= hi].reset_index(drop=True), "no_trading_days", first_date, last_date


@router.get("/{symbol}/history", response_model=StockHistoryResponse)
def stock_history(
    symbol: str,
    period: str = Query("daily", pattern="^(daily|weekly|monthly)$"),
    start_date: str = Query(None),
    end_date: str = Query(None),
    adjust: str = Query("qfq", pattern="^(qfq|hfq|)$"),
):
    """Return historical OHLCV + all technical indicators."""
    # Default date range: last 1 year
    if not end_date:
        end_date = datetime.now().strftime("%Y%m%d")
    if not start_date:
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")
    lo, hi = _iso_day(start_date), _iso_day(end_date)
    if lo > hi:
        raise HTTPException(status_code=400, detail="start_date is after end_date")

    df = get_stock_history(symbol, period, start_date, end_date, adjust)
    notice, first_date, last_date = None, None, None
    if df is None or df.empty:
        df, notice, first_date, last_date = _empty_range(symbol, period, lo, hi, adjust)

    if period == "daily" and adjust != "hfq" and not df.empty and notice != "last_trade":
        df = _with_live_bar(symbol, df, end_date)
    if notice == "no_trading_days":
        df = df[df["date"].astype(str) >= lo].reset_index(drop=True)   # today's live bar may fill the range
        if not df.empty:
            notice = first_date = last_date = None

    name = get_stock_name(symbol)
    indicators = calc_all_indicators(df)

    candles = []
    for _, row in df.iterrows():
        candles.append(
            Candle(
                date=str(row["date"]),
                open=float(row["open"]),
                close=float(row["close"]),
                high=float(row["high"]),
                low=float(row["low"]),
                volume=float(row["volume"]),
                amount=float(row["amount"]),
                pct_change=float(row["pct_change"]),
                turnover=float(row["turnover"]),
            )
        )

    ma_list = [MAIndicator(**m) for m in indicators["ma"]]
    macd_list = [MACDData(**m) for m in indicators["macd"]]
    rsi_list = [RSIData(**r) for r in indicators["rsi"]]

    return StockHistoryResponse(
        symbol=symbol,
        name=name,
        candles=candles,
        ma=ma_list,
        macd=macd_list,
        rsi=rsi_list,
        notice=notice,
        first_date=first_date,
        last_date=last_date,
    )


def _is_us_symbol(symbol: str) -> bool:
    return not symbol.isdigit()


def _us_history_df(symbol: str, period: str, start_date: str, end_date: str):
    """US daily candles from Tencent shaped like get_stock_history's DataFrame."""
    import pandas as pd
    from routers.us_stocks import _tencent_history
    from services.stock_service import _resample_to_period
    days = max((datetime.now() - datetime.strptime(start_date, "%Y%m%d")).days + 10, 60)
    rows = _tencent_history(symbol.upper(), days)
    if not rows:
        return None
    df = pd.DataFrame(rows)
    df["date"] = df["date"].astype(str)
    lo, hi = f"{start_date[:4]}-{start_date[4:6]}-{start_date[6:]}", f"{end_date[:4]}-{end_date[4:6]}-{end_date[6:]}"
    df = df[(df["date"] >= lo) & (df["date"] <= hi)]
    if df.empty:
        return None
    df["pct_change"] = (df["close"].pct_change() * 100).fillna(0.0)
    df["amount"] = 0.0
    df["turnover"] = 0.0
    if period in ("weekly", "monthly"):
        df = _resample_to_period(df, period)
    return df.reset_index(drop=True)


def _us_name(symbol: str) -> str:
    try:
        from routers.us_market import us_quotes
        q = us_quotes([symbol.upper()]).get(symbol.upper()) or {}
        return q.get("name") or symbol.upper()
    except Exception:
        return symbol.upper()


@router.get("/pair-analysis")
def pair_analysis(
    symbol1: str = Query(...),
    symbol2: str = Query(...),
    period: str = Query("daily", pattern="^(daily|weekly|monthly)$"),
    start_date: str = Query(None),
    end_date: str = Query(None),
    adjust: str = Query("qfq", pattern="^(qfq|hfq|)$"),
    lang: str = Query("zh"),
):
    """Analyze chart patterns and price similarity between two stocks."""
    if not end_date:
        end_date = datetime.now().strftime("%Y%m%d")
    if not start_date:
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")

    def load(sym):
        if _is_us_symbol(sym):
            return _us_history_df(sym, period, start_date, end_date)
        df = get_stock_history(sym, period, start_date, end_date, adjust)
        if df is None or df.empty:
            df = get_stock_history(sym, period, "19900101", end_date, adjust)
        return df

    with ThreadPoolExecutor(max_workers=2) as pool:      # both histories download at once
        df1, df2 = pool.map(load, (symbol1, symbol2))
    for sym, df in ((symbol1, df1), (symbol2, df2)):
        if df is None or df.empty:
            raise HTTPException(status_code=404, detail=f"{sym} 暂无数据" if lang == "zh" else f"No data for {sym}")

    name1 = _us_name(symbol1) if _is_us_symbol(symbol1) else get_stock_name(symbol1)
    name2 = _us_name(symbol2) if _is_us_symbol(symbol2) else get_stock_name(symbol2)

    result = analyze_pair(df1, name1, df2, name2, lang=lang)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.get("/{symbol}/regime")
def stock_regime(
    symbol: str,
    period: str = Query("daily", pattern="^(daily|weekly|monthly)$"),
    start_date: str = Query(None),
    end_date: str = Query(None),
    adjust: str = Query("qfq", pattern="^(qfq|hfq|)$"),
    window: int = Query(20),
):
    """Detect market regimes for a stock."""
    if not end_date:
        end_date = datetime.now().strftime("%Y%m%d")
    if not start_date:
        start_date = (datetime.now() - timedelta(days=365 * 2)).strftime("%Y%m%d")

    df = get_stock_history(symbol, period, start_date, end_date, adjust)
    if df is None or df.empty:
        df = get_stock_history(symbol, period, "19900101", end_date, adjust)
    if df is None or df.empty:
        raise HTTPException(status_code=404, detail=f"{symbol} 暂无数据")

    result = detect_regimes(df, window=window)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.get("/{symbol}/risk")
def stock_risk(
    symbol: str,
    period: str = Query("daily", pattern="^(daily|weekly|monthly)$"),
    start_date: str = Query(None),
    end_date: str = Query(None),
    adjust: str = Query("qfq", pattern="^(qfq|hfq|)$"),
):
    """Return risk analytics for a stock."""
    if not end_date:
        end_date = datetime.now().strftime("%Y%m%d")
    if not start_date:
        start_date = (datetime.now() - timedelta(days=365)).strftime("%Y%m%d")

    df = get_stock_history(symbol, period, start_date, end_date, adjust)
    if df is None or df.empty:
        df = get_stock_history(symbol, period, "19900101", end_date, adjust)
    if df is None or df.empty:
        raise HTTPException(status_code=404, detail=f"{symbol} 暂无数据")

    result = analyze_risk(df)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


def _factor_too_short(symbol: str, period: str, end_date: str, adjust: str, df, result: dict, whole: bool):
    """The answer when the factor analysis has too few closes. "detail" stays the service's text; "code" and the counts
    are for the page to word in the reader's language. "short_history": that is all the stock has (listed after the
    chosen start). "short_window": the stock has older prices and the chosen dates hold too few of them (the page
    suggests an earlier start). When the whole history cannot be read, "short_window" is the sentence that stays
    true either way."""
    from fastapi.responses import JSONResponse
    code = "short_history" if whole else "short_window"
    if not whole:
        try:
            full = get_stock_history(symbol, period, "19900101", end_date, adjust)
            if full is not None and not full.empty and len(full) <= len(df):
                code = "short_history"
        except Exception:
            pass
    return JSONResponse(status_code=400, content={"detail": result["error"], "code": code, "days": result["days"],
                                                  "need": result["need"], "period": period})


@router.get("/{symbol}/factor")
def stock_factor(
    symbol: str,
    period: str = Query("daily", pattern="^(daily|weekly|monthly)$"),
    start_date: str = Query(None),
    end_date: str = Query(None),
    adjust: str = Query("qfq", pattern="^(qfq|hfq|)$"),
):
    """Return CAPM factor analysis for a stock."""
    if not end_date:
        end_date = datetime.now().strftime("%Y%m%d")
    if not start_date:
        start_date = (datetime.now() - timedelta(days=365 * 2)).strftime("%Y%m%d")

    df = get_stock_history(symbol, period, start_date, end_date, adjust)
    whole = df is None or df.empty
    if whole:
        df = get_stock_history(symbol, period, "19900101", end_date, adjust)
    if df is None or df.empty:
        raise HTTPException(status_code=404, detail=f"{symbol} 暂无数据")

    result = analyze_factors(df)
    if result.get("code") == "short_history":
        return _factor_too_short(symbol, period, end_date, adjust, df, result, whole)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.get("/{symbol}/realtime", response_model=RealtimeQuote)
def realtime_quote(symbol: str):
    """Return real-time quote for a stock."""
    quote = get_realtime_quote(symbol)
    if not quote:
        raise HTTPException(status_code=404, detail=f"No realtime data for {symbol}")
    return RealtimeQuote(**quote)
