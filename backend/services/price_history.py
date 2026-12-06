"""
Adjusted daily closes for the back-test page and the pairs lab: one loader for the four markets, so both tools test
on the same prices.

  us   Nasdaq's ten years of daily bars with every dividend reinvested on its ex-date (services/nasdaq.py +
       services/factors.reinvest): a total-return price, about 2,515 days. Tencent's forward-adjusted feed is the
       fallback (it stops at 1,340 bars, about 5.3 years).
  cn   Sina's forward-adjusted (qfq) daily bars; exchange-traded funds come from the fund feed, unadjusted.
  hk   ratio-adjusted total-return bars (services/total_return.py), up to 2,000 days.
  jp   the Financial Times series the Japan pages use (prices as quoted; dividends are not added back).

closes(market, code, bars) -> {"dates": [...], "closes": [...], "source": str, "total_return": bool}, oldest first,
at most `bars` days. Raises NoHistory when a stock has nothing. The longest answer per stock is kept for an hour.
US answers from Nasdaq also carry "signal_closes": the quoted closes of the same days (adjusted for splits only),
which is what a chart shows and what a trading rule is read from (services/backtest_engine.py); the money is
counted on "closes". The other markets have one series for both.
Imports of the heavy A-share module happen inside the function, so the US side also runs on a dev machine.
"""
import logging
import threading
import time

log = logging.getLogger("price_history")

MAX_BARS = 2600
_TTL = 3600
_cache: dict = {}
_lock = threading.Lock()


class NoHistory(Exception):
    pass


def _us(code: str, bars: int) -> dict:
    from services import nasdaq as nq
    from services.factors import reinvest
    import numpy as np
    rows = [r for r in (nq.daily_history(code) or []) if r.get("close")]
    if len(rows) >= 60:
        dates = [r["date"] for r in rows]
        col = np.array([float(r["close"]) for r in rows])
        try:
            divs = nq.dividends(code) or []
        except Exception as e:                                # a dividend table that fails must not lose the prices
            log.warning("dividends for %s failed: %s", code, e)
            divs = []
        return {"dates": dates, "closes": [float(x) for x in reinvest(dates, col, divs)],
                "signal_closes": [float(x) for x in col],
                "source": "Nasdaq daily bars, dividends reinvested", "total_return": True}
    from routers.us_stocks import _tencent_history
    candles = [c for c in _tencent_history(code, 1340 * 365 // 252) if c.get("close")]
    return {"dates": [c["date"] for c in candles], "closes": [float(c["close"]) for c in candles],
            "source": "Tencent forward-adjusted bars", "total_return": True}


def _cn(code: str, bars: int) -> dict:
    from services.stock_service import _get_sina_symbol, _is_fund, get_stock_history, sina_a_daily
    if _is_fund(code):
        # Sina's stock feed has no ETFs (its share-count download fails). The fund feed gives unadjusted bars.
        start = time.strftime("%Y%m%d", time.localtime(time.time() - (bars * 1.6 + 30) * 86400))
        df = get_stock_history(code, "daily", start, "20991231", "")
        if df is None or df.empty:
            raise NoHistory(code)
        df = df.dropna(subset=["close"])
        return {"dates": [str(d)[:10] for d in df["date"].tolist()], "closes": [float(c) for c in df["close"].tolist()],
                "source": "Sina fund bars (unadjusted)", "total_return": False, "fund": True}
    df = sina_a_daily(_get_sina_symbol(code), adjust="qfq").sort_index().dropna(subset=["close"])
    return {"dates": [str(d)[:10] for d in df["date"].tolist()], "closes": [float(c) for c in df["close"].tolist()],
            "source": "Sina forward-adjusted bars", "total_return": True, "fund": False}


def _hk(code: str, bars: int) -> dict:
    from services import total_return
    candles = [c for c in total_return.hk_history(code, min(bars, 2000)) if c.get("close")]
    return {"dates": [c["date"] for c in candles], "closes": [float(c["close"]) for c in candles],
            "source": "Tencent bars, ratio-adjusted for dividends", "total_return": True}


def _jp(code: str, bars: int) -> dict:
    from routers.global_stocks import _jp_history
    candles = [c for c in _jp_history(code, bars * 365 // 252 + 30) if c.get("close")]
    return {"dates": [c["date"] for c in candles], "closes": [float(c["close"]) for c in candles],
            "source": "Financial Times daily prices (no dividends)", "total_return": False}


_LOADERS = {"us": _us, "cn": _cn, "hk": _hk, "jp": _jp}


def closes(market: str, code: str, bars: int) -> dict:
    if market not in _LOADERS:
        raise NoHistory(f"{market}:{code}")
    bars = max(60, min(int(bars), MAX_BARS))
    key = (market, code)
    with _lock:
        hit = _cache.get(key)
        # enough days in hand, or the feed already gave fewer than it was asked for (it has no more)
        if hit and time.time() - hit[0] < _TTL and (len(hit[1]["dates"]) >= bars or len(hit[1]["dates"]) < hit[2]):
            return _cut(hit[1], bars)
    try:
        data = _LOADERS[market](code, bars)
    except NoHistory:
        raise
    except Exception as e:
        log.warning("history %s %s failed: %s", market, code, e)
        raise NoHistory(f"{market}:{code}")
    if not data["dates"]:
        raise NoHistory(f"{market}:{code}")
    with _lock:
        if len(_cache) > 400:
            _cache.clear()
        _cache[key] = (time.time(), data, bars)               # `bars` asked for: a shorter answer is all there is
    return _cut(data, bars)


def _cut(data: dict, bars: int) -> dict:
    out = {**data, "dates": data["dates"][-bars:], "closes": data["closes"][-bars:]}
    if data.get("signal_closes"):
        out["signal_closes"] = data["signal_closes"][-bars:]
    return out
