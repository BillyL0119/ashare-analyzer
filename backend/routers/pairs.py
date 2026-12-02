"""
Pairs trading lab: /api/pairs/lab and /api/pairs/ideas   (the method and its caveats are in services/pairs.py)

  GET /api/pairs/lab?market=us&a=KO&b=PEP    two stocks of one market: cointegration test on the first half of about
                                             five years of daily closes, the classic z-score rule on the second half
  GET /api/pairs/ideas?market=us             textbook pairs to try (same business, same market)

Prices: the adjusted daily closes the charts use (Tencent for US, Sina for A-shares, the HK / Japan history feed).
Answers are cached for an hour.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, HTTPException, Query

from services import pairs
from services.alerts import MARKETS, clean_code

router = APIRouter()
log = logging.getLogger("pairs")

BARS = 1300                      # about five years of trading days
_cache: dict = {}
_TTL = 3600

# Same line of business, listed on the same market: where the idea is usually taught. Not a recommendation.
IDEAS = {
    "us": [("KO", "PEP"), ("V", "MA"), ("XOM", "CVX"), ("HD", "LOW"), ("JPM", "BAC"), ("UPS", "FDX"), ("GM", "F"),
           ("DAL", "UAL"), ("PG", "CL"), ("MCD", "YUM")],
    "cn": [("600519", "000858"), ("601398", "601939"), ("600028", "601857"), ("600036", "000001"), ("000333", "000651"),
           ("601318", "601628")],
    "hk": [("00939", "01398"), ("00005", "02888"), ("00883", "00857")],
    "jp": [("7203", "7267"), ("8306", "8316"), ("9432", "9433")],
}


# Names for the codes that are numbers (US tickers speak for themselves): (Chinese, English)
NAMES = {
    "600519": ("贵州茅台", "Kweichow Moutai"), "000858": ("五粮液", "Wuliangye"), "601398": ("工商银行", "ICBC"), "601939": ("建设银行", "CCB"),
    "600028": ("中国石化", "Sinopec"), "601857": ("中国石油", "PetroChina"), "600036": ("招商银行", "China Merchants Bank"),
    "000001": ("平安银行", "Ping An Bank"), "000333": ("美的集团", "Midea"), "000651": ("格力电器", "Gree"),
    "601318": ("中国平安", "Ping An Insurance"), "601628": ("中国人寿", "China Life"),
    "00939": ("建设银行", "CCB"), "01398": ("工商银行", "ICBC"), "00005": ("汇丰控股", "HSBC"), "02888": ("渣打集团", "Standard Chartered"),
    "00883": ("中国海洋石油", "CNOOC"), "00857": ("中国石油股份", "PetroChina"),
    "7203": ("丰田汽车", "Toyota"), "7267": ("本田", "Honda"), "8306": ("三菱日联", "MUFG"), "8316": ("三井住友", "SMFG"),
    "9432": ("NTT", "NTT"), "9433": ("KDDI", "KDDI"),
}


def _rows(market: str, code: str) -> list:
    """[{"date", "close"}] oldest first, up to BARS days."""
    if market == "us":
        from routers.us_stocks import _tencent_history
        return [{"date": c["date"], "close": c["close"]} for c in _tencent_history(code, BARS * 365 // 252 + 10) if c.get("close")][-BARS:]
    if market == "cn":
        from services.stock_service import _get_sina_symbol, sina_a_daily
        df = sina_a_daily(_get_sina_symbol(code), adjust="qfq").sort_index().dropna(subset=["close"]).tail(BARS)
        return [{"date": str(d)[:10], "close": float(c)} for d, c in zip(df["date"].tolist(), df["close"].tolist())]
    from routers.global_stocks import history
    return [{"date": c["date"], "close": c["close"]} for c in history(market, code, days=BARS * 365 // 252 + 10) if c.get("close")][-BARS:]


@router.get("/ideas")
def ideas(market: str = Query("us")):
    if market not in MARKETS:
        raise HTTPException(400, "unknown market")
    codes = {x for pair in IDEAS[market] for x in pair}
    return {"market": market, "pairs": [{"a": a, "b": b} for a, b in IDEAS[market]],
            "names": {k: {"zh": v[0], "en": v[1]} for k, v in NAMES.items() if k in codes}}


@router.get("/lab")
def lab(market: str = Query("us"), a: str = Query(...), b: str = Query(...)):
    if market not in MARKETS:
        raise HTTPException(400, "unknown market")
    ca, cb = clean_code(market, a), clean_code(market, b)
    if not ca or not cb:
        raise HTTPException(400, "unknown symbol")
    if ca == cb:
        raise HTTPException(400, "same_stock")
    key = (market, ca, cb)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < _TTL:
        return hit[1]
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            ra, rb = pool.map(lambda c: _rows(market, c), (ca, cb))
    except HTTPException:
        raise
    except Exception as e:
        log.warning("pairs history failed for %s %s/%s: %s", market, ca, cb, e)
        raise HTTPException(502, "no_history")
    for code, rows in ((ca, ra), (cb, rb)):
        if len(rows) < pairs.MIN_DAYS:
            raise HTTPException(404, f"no_history:{code}")
    dates, pa, pb = pairs.align(ra, rb)
    try:
        out = pairs.analyse(dates, pa, pb)
    except pairs.PairError as e:
        raise HTTPException(400, e.code)
    out.update({"market": market, "a": ca, "b": cb})
    if len(_cache) > 300:
        _cache.clear()
    _cache[key] = (time.time(), out)
    return out
