"""
Strategy backtesting API — /api/stock/backtest/{symbol} and /api/stock/backtest/{symbol}/ma-grid

Query params:
  strategy : ma | rsi | macd | boll
  period   : 1y | 2y | 3y | 5y | 10y
  market   : us | cn | hk | jp   (left out: a code of digits is an A-share, anything else a US ticker, as before)
  fast, slow : the moving-average windows for strategy=ma, one of services.backtest_engine.MA_PRESETS (default 5/20)
  short    : 1 = on a "death cross" also sell short (strategy=ma, US only)

Returns the equity curve, the trades, key figures, the same money in the benchmark index, and the same money simply
buying the stock on day one and holding it. The simulation's rules (next-day trading, fees, T+1, warm-up, interest
on idle cash, the short side) are in services/backtest_engine.py; prices come from services/price_history.py
(US: ten years with dividends reinvested). For US stocks the rule reads the quoted closes (what the K-line chart
draws) and the money is counted on the prices with dividends: "signal_prices" in the answer says which ("quoted",
or "same" where there is one series), and each trade then also carries the quoted closes of its two days
("buy_quote", "sell_quote"). /ma-grid runs the crossover for a grid of window pairs and the first-half /
second-half experiment.
Fees: A-shares buy 0.03% sell 0.13% (funds 0.03%: no stamp duty), US and Japan 0.1% each side, Hong Kong 0.2%.
US cash earns the 3-month Treasury bill rate (services/rates.py); elsewhere idle cash earns nothing.
Cache: 1 hour per request.
"""

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import JSONResponse
import time
import logging
from concurrent.futures import ThreadPoolExecutor

from services import backtest_engine as be
from services import price_history, rates

router = APIRouter()
logger = logging.getLogger("backtest")

_cache: dict = {}
_CACHE_TTL = 3600

# Kept under their old names: tests and older callers use them
_sig_ma, _sig_rsi, _sig_macd, _sig_boll, _run = be.sig_ma, be.sig_rsi, be.sig_macd, be.sig_boll, be.run

PERIODS = {"1y": 252, "2y": 504, "3y": 756, "5y": 1260, "10y": 2520}
BENCHMARK = {"us": ("标普500", "S&P 500"), "cn": ("沪深300", "CSI 300")}


# ── Helpers ───────────────────────────────────────────────────────────────────

MIN_CLOSES = 30          # fewer daily closes than this and there is nothing to test


def short_history(days: int, need: int) -> JSONResponse:
    """The answer when a stock has too few daily closes for the test (a stock listed a few weeks ago). "detail" stays
    the text it always was; "code" and the two counts are added so the page can say it in the reader's language
    ("only 18 trading days so far; the test needs 30") and not suggest that trying again will help."""
    return JSONResponse(status_code=400, content={"detail": "Insufficient price data for backtest",
                                                  "code": "short_history", "days": int(days), "need": int(need)})


def _is_cn(symbol: str) -> bool:
    return symbol.isdigit()


def _market(symbol: str, market) -> str:
    if isinstance(market, str) and market in ("us", "cn", "hk", "jp"):
        return market
    return "cn" if _is_cn(symbol) else "us"


def _load(symbol: str, market: str, bars: int):
    """(dates, closes, fund, source) with up to `bars` of the latest adjusted daily closes, oldest first."""
    try:
        d = price_history.closes(market, symbol.upper() if market == "us" else symbol, bars)
    except price_history.NoHistory:
        raise HTTPException(status_code=404, detail="No price history found for this symbol")
    return d["dates"], d["closes"], bool(d.get("fund")), d


def _seen(src: dict, closes: list):
    """The closes a rule is read from: the quoted ones when the feed has them for the same days, else None (the
    engine then reads the series the money is counted on)."""
    quoted = src.get("signal_closes")
    return quoted if quoted and len(quoted) == len(closes) else None


def _add_quotes(result: dict, quoted: dict) -> None:
    """Each trade's prices as the stock was quoted on its two days ("buy_quote", "sell_quote"). The engine's own
    "buy_price" and "sell_price" are on the series with dividends reinvested, which starts at the quoted price and
    drifts above it year by year, so they are not prices anyone saw. The money (pnl, pnl_pct) stays the engine's:
    a trade's return includes the dividends paid while it was open."""
    for t in result["trades"] + ([result["open_trade"]] if result.get("open_trade") else []):
        t["buy_quote"] = round(quoted[t["buy_date"]], 4)
        if t.get("sell_date"):
            t["sell_quote"] = round(quoted[t["sell_date"]], 4)


def _window(n_loaded: int, limit: int, warm: int = 0) -> int:
    """Index of the first day of the back-test window: the bars before it are warm-up. When the feed has fewer bars
    than the period plus the warm-up, the window is shortened so the slow average still exists on its first day, as
    long as a year of trading days is left to test on."""
    return max(0, n_loaded - limit, min(warm, n_loaded - 252))


def _benchmark_closes(market: str, dates: list) -> list:
    """The benchmark's closes on the back-test's dates (S&P 500 fund with dividends for US, CSI 300 for A-shares);
    [] when the market has none here or the feed fails."""
    try:
        if market == "us":
            d = price_history.closes("us", "SPY", len(dates) + 30)
            by = dict(zip(d["dates"], d["closes"]))
        elif market == "cn":
            from services.stock_service import sina_index_daily
            df = sina_index_daily("sh000300").sort_index().tail(len(dates) + 30)
            by = dict(zip([str(x)[:10] for x in df["date"].tolist()], df["close"].tolist())) if "date" in df else {}
            if not by:
                return df["close"].dropna().tolist()[-len(dates):]
        else:
            return []
        out, last = [], None
        for day in dates:
            last = by.get(day, last)
            out.append(last)
        return out if out and out[0] is not None else []
    except Exception as e:
        logger.warning("Benchmark data failed: %s", e)
        return []


def _settings(market: str, fund: bool, dates: list, short: bool) -> dict:
    """Engine settings for a market: fees, T+1, what idle cash earns, the short side."""
    cash = rates.daily_returns(dates) if market == "us" else None
    if cash is not None and not any(cash):
        cash = None
    return {"fee": be.FEES["cn_fund" if (market == "cn" and fund) else market], "t_plus_one": market == "cn",
            "cash_daily": cash, "allow_short": bool(short) and market == "us"}


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("/{symbol}/ma-grid")
def ma_grid(symbol: str, period: str = Query("5y"), market: str = Query(None)):
    """The moving-average crossover for every window pair of the grid, and whether the pair that did best on the
    first half of the period kept doing well on the second half."""
    if period not in PERIODS:
        raise HTTPException(status_code=400, detail="period must be one of: 1y 2y 3y 5y 10y")
    mk = _market(symbol, market)
    key = f"{mk}_{symbol}_grid_{period}"
    now = time.time()
    if key in _cache and now - _cache[key][0] < _CACHE_TTL:
        return _cache[key][1]
    limit = PERIODS[period]
    try:
        dates, closes, fund, src = _load(symbol, mk, limit + max(be.GRID_SLOW) + 5)
        if len(closes) < 120:
            return short_history(len(closes), 120)
        st = _settings(mk, fund, dates, False)
        st.pop("allow_short")
        result = be.ma_grid(dates, closes, mk == "cn", fund, _window(len(closes), limit, max(be.GRID_SLOW) + 1),
                            signal_closes=_seen(src, closes), **st)
        result.update({"symbol": symbol, "market": mk, "period": period, "is_cn": mk == "cn", "fast_windows": list(be.GRID_FAST),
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
    market: str = Query(None),
    short: int = Query(0),
):
    if strategy not in be.SIGNALS:
        raise HTTPException(status_code=400, detail="strategy must be one of: ma rsi macd boll")
    if period not in PERIODS:
        raise HTTPException(status_code=400, detail="period must be one of: 1y 2y 3y 5y 10y")
    # called directly (tests) the defaults are Query objects
    fast, slow = (fast if isinstance(fast, int) else 5), (slow if isinstance(slow, int) else 20)
    short = bool(short) if isinstance(short, int) else False
    mk = _market(symbol, market)
    if strategy == "ma" and (fast, slow) not in be.MA_PRESETS:
        raise HTTPException(status_code=400, detail="fast/slow must be one of: 5/20 10/50 20/60 50/200")
    short = short and strategy == "ma" and mk == "us"

    key = f"{mk}_{symbol}_{strategy}_{period}_{fast}_{slow}_{int(short)}"
    now = time.time()
    if key in _cache:
        ts, data = _cache[key]
        if now - ts < _CACHE_TTL:
            return data

    limit = PERIODS[period]
    warm = (slow + 5) if strategy == "ma" else 60

    try:
        dates, closes, fund, src = _load(symbol, mk, limit + warm)
        if len(closes) < MIN_CLOSES:
            return short_history(len(closes), MIN_CLOSES)
        start = _window(len(closes), limit, warm)
        pool = ThreadPoolExecutor(max_workers=1)      # the benchmark downloads while the simulation runs
        bm_job = pool.submit(_benchmark_closes, mk, dates[start:])
        pool.shutdown(wait=False)
        st = _settings(mk, fund, dates, short)

        seen = _seen(src, closes)
        if strategy == "ma":
            result = be.run_ma(dates, closes, fast, slow, mk == "cn", fund, start, signal_closes=seen, **st)
        else:
            result = be.run(dates, closes, be.SIGNALS[strategy](seen or closes), mk == "cn", fund, start, **st)
        if seen:
            _add_quotes(result, dict(zip(dates, seen)))
        dates, closes = dates[start:], closes[start:]

        # ── Benchmark ────────────────────────────────────────────────────────
        bm_name_zh, bm_name_en = BENCHMARK.get(mk, (None, None))
        bm_closes = bm_job.result()

        if bm_closes and len(bm_closes) >= len(closes) * 0.8:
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
            "market": mk,
            "strategy": strategy,
            "period": period,
            "fast": fast if strategy == "ma" else None,
            "slow": slow if strategy == "ma" else None,
            "short": short,
            "is_cn": mk == "cn",
            "benchmark_name": bm_name_zh,
            "benchmark_name_en": bm_name_en,
            "fee_pct": [round(x * 100, 3) for x in st["fee"]],
            "cash_rate": rates.average_annual(dates) if st["cash_daily"] is not None else None,
            "borrow_pct": be.BORROW_ANNUAL * 100 if short else None,
            "total_return_prices": bool(src.get("total_return")),
            "signal_prices": "quoted" if seen else "same",
            "source": src.get("source"),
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
