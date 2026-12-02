"""
Strategy backtesting API — /api/stock/backtest/{symbol} and /api/stock/backtest/{symbol}/ma-grid

Query params:
  strategy : ma | rsi | macd | boll
  period   : 1y | 2y | 3y | 5y
  fast, slow : the moving-average windows for strategy=ma, one of services.backtest_engine.MA_PRESETS (default 5/20)

Returns the equity curve, the trades, key figures, the same money in the benchmark index, and the same money simply
buying the stock on day one and holding it. The simulation's rules (next-day trading, fees, T+1, warm-up) are in
services/backtest_engine.py. /ma-grid runs the crossover for a grid of window pairs and the first-half / second-half
experiment.
A-share: T+1 rule applied; fees buy 0.03% sell 0.13% (0.03% for an exchange-traded fund: no stamp duty).
US stock: no T+1; fees 0.1% each side.
Cache: 1 hour per request.
"""

from fastapi import APIRouter, HTTPException, Query
import time
import logging
from concurrent.futures import ThreadPoolExecutor
from services import backtest_engine as be
from services.stock_service import sina_a_daily, sina_index_daily, get_stock_history, _is_fund

router = APIRouter()
logger = logging.getLogger("backtest")

_cache: dict = {}
_CACHE_TTL = 3600


# ── Helpers ───────────────────────────────────────────────────────────────────

def _is_cn(symbol: str) -> bool:
    return symbol.isdigit()


def _to_sina(symbol: str) -> str:
    from services.stock_service import _get_sina_symbol
    return _get_sina_symbol(symbol)


# Kept under their old names: tests and older callers use them
_sig_ma, _sig_rsi, _sig_macd, _sig_boll, _run = be.sig_ma, be.sig_rsi, be.sig_macd, be.sig_boll, be.run

PERIODS = {"1y": 252, "2y": 504, "3y": 756, "5y": 1260}


def _load(symbol: str, bars: int):
    """(dates, closes, is_cn, fund) with up to `bars` of the latest daily closes, oldest first."""
    is_cn = _is_cn(symbol)
    fund = is_cn and _is_fund(symbol)
    if fund:
        # Sina's stock feed has no ETFs (its share-count download fails: this was a 500). The fund feed
        # the stock page uses gives unadjusted bars; T+1 is kept for every fund (cross-border ones are T+0).
        start = time.strftime("%Y%m%d", time.localtime(time.time() - (bars * 1.6 + 30) * 86400))
        df = get_stock_history(symbol, "daily", start, "20991231", "")
        if df is None or df.empty:
            raise HTTPException(status_code=404, detail="No price history found for this fund")
        df = df.dropna(subset=["close"]).tail(bars)
        return [str(d)[:10] for d in df["date"].tolist()], df["close"].tolist(), is_cn, fund
    if is_cn:
        df = sina_a_daily(_to_sina(symbol), adjust="qfq").sort_index().dropna(subset=["close"]).tail(bars)
        return [str(d)[:10] for d in df["date"].tolist()], df["close"].tolist(), is_cn, fund
    from routers.us_stocks import _tencent_history   # yfinance is rate limited from the server
    candles = [c for c in _tencent_history(symbol.upper(), bars * 365 // 252 + 10) if c.get("close")][-bars:]
    return [c["date"] for c in candles], [c["close"] for c in candles], is_cn, fund


def _window(n_loaded: int, limit: int, warm: int = 0) -> int:
    """Index of the first day of the back-test window: the bars before it are warm-up. When the feed has fewer bars
    than the period plus the warm-up (US prices stop at 1340 bars), the window is shortened so the slow average still
    exists on its first day, as long as a year of trading days is left to test on."""
    return max(0, n_loaded - limit, min(warm, n_loaded - 252))


def _benchmark_closes(is_cn: bool, limit: int) -> list:
    """Last `limit` closes of the CSI 300 (A-shares) or SPY (US)."""
    try:
        if is_cn:
            bm_df = sina_index_daily("sh000300").sort_index().tail(limit)
            return bm_df["close"].dropna().tolist()
        from routers.us_stocks import _tencent_history
        return [c["close"] for c in _tencent_history("SPY", limit * 365 // 252 + 10) if c.get("close")][-limit:]
    except Exception as e:
        logger.warning("Benchmark data failed: %s", e)
        return []


# ── Route ─────────────────────────────────────────────────────────────────────

@router.get("/{symbol}/ma-grid")
def ma_grid(symbol: str, period: str = Query("5y")):
    """The moving-average crossover for every window pair of the grid, and whether the pair that did best on the
    first half of the period kept doing well on the second half."""
    if period not in PERIODS:
        raise HTTPException(status_code=400, detail="period must be one of: 1y 2y 3y 5y")
    key = f"{symbol}_grid_{period}"
    now = time.time()
    if key in _cache and now - _cache[key][0] < _CACHE_TTL:
        return _cache[key][1]
    limit = PERIODS[period]
    try:
        dates, closes, is_cn, fund = _load(symbol, limit + max(be.GRID_SLOW) + 5)
        if len(closes) < 120:
            raise HTTPException(status_code=400, detail="Insufficient price data for backtest")
        result = be.ma_grid(dates, closes, is_cn, fund, _window(len(closes), limit, max(be.GRID_SLOW) + 1))
        result.update({"symbol": symbol, "period": period, "is_cn": is_cn, "fast_windows": list(be.GRID_FAST),
                       "slow_windows": list(be.GRID_SLOW)})
        _cache[key] = (now, result)
        return result
    except HTTPException:
        raise
    except Exception:
        logger.exception("MA grid error %s", symbol)
        from security import internal_error
        raise internal_error()


@router.get("/{symbol}")
def backtest(
    symbol: str,
    strategy: str = Query("ma"),
    period:   str = Query("1y"),
    fast: int = Query(5),
    slow: int = Query(20),
):
    if strategy not in be.SIGNALS:
        raise HTTPException(status_code=400, detail="strategy must be one of: ma rsi macd boll")
    if period not in PERIODS:
        raise HTTPException(status_code=400, detail="period must be one of: 1y 2y 3y 5y")
    # called directly (tests) the defaults are Query objects
    fast, slow = (fast if isinstance(fast, int) else 5), (slow if isinstance(slow, int) else 20)
    if strategy == "ma" and (fast, slow) not in be.MA_PRESETS:
        raise HTTPException(status_code=400, detail="fast/slow must be one of: 5/20 10/50 20/60 50/200")

    key = f"{symbol}_{strategy}_{period}_{fast}_{slow}"
    now = time.time()
    if key in _cache:
        ts, data = _cache[key]
        if now - ts < _CACHE_TTL:
            return data

    limit = PERIODS[period]
    warm = (slow + 5) if strategy == "ma" else 60

    try:
        pool = ThreadPoolExecutor(max_workers=1)      # the benchmark downloads alongside the prices
        bm_job = pool.submit(_benchmark_closes, _is_cn(symbol), limit)
        pool.shutdown(wait=False)
        dates, closes, is_cn, fund = _load(symbol, limit + warm)
        if len(closes) < 30:
            raise HTTPException(status_code=400, detail="Insufficient price data for backtest")
        start = _window(len(closes), limit, warm)

        if strategy == "ma":
            result = be.run_ma(dates, closes, fast, slow, is_cn, fund, start)
        else:
            result = be.run(dates, closes, be.SIGNALS[strategy](closes), is_cn, fund, start)
        dates, closes = dates[start:], closes[start:]

        # ── Benchmark ────────────────────────────────────────────────────────
        bm_name_zh, bm_name_en = ("沪深300", "CSI 300") if is_cn else ("标普500", "S&P 500")
        bm_closes = bm_job.result()

        if len(bm_closes) >= len(closes) * 0.8:
            bm = bm_closes[-len(closes):]
            bm_eq = [1_000_000.0 * v / bm[0] for v in bm]
            result["benchmark_equity"] = [round(v, 2) for v in bm_eq]
            result["benchmark_return"] = round((bm[-1] - bm[0]) / bm[0] * 100, 2)
        else:
            result["benchmark_equity"] = []
            result["benchmark_return"] = None

        result.update({
            "dates": dates,
            "symbol": symbol,
            "strategy": strategy,
            "period": period,
            "fast": fast if strategy == "ma" else None,
            "slow": slow if strategy == "ma" else None,
            "is_cn": is_cn,
            "benchmark_name": bm_name_zh,
            "benchmark_name_en": bm_name_en,
        })

        _cache[key] = (now, result)
        logger.info("Backtest %s strategy=%s period=%s → %.1f%% %d trades",
                    symbol, strategy, period, result["total_return"], result["total_trades"])
        return result

    except HTTPException:
        raise
    except Exception:
        logger.exception("Backtest error %s", symbol)
        from security import internal_error
        raise internal_error()