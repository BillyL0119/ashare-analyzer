"""
K-line training: /api/kline-training/round and /api/kline-training/reveal

    GET /round?h=20&n=120&avoid=AAPL,MSFT
        A stretch of a real stock's history, name and dates withheld (services/kline_training.py).
        h: sessions ahead to judge (5, 20 or 60). n: candles shown (60 to 160). avoid: tickers just seen.
        -> { id, horizon, visible, bars: [[open, high, low, close, volume] x n], lead: [close x 199] }
           Prices are an index with the last visible close at 100; volume is relative to the visible median.

    GET /reveal?id=<id of the round>&guess=up|down
        -> { symbol, name, sector, dates, future: [[o, h, l, c, v] x h], price, change_pct, max_pct, min_pct,
             up, guess, correct }
           dates: the days of the visible candles followed by the days of `future`. price: the real close that
           was shown as 100. change/max/min: closes over the horizon, in % of that close.
        410 when the round is older than two days or its token cannot be read.

Nothing is stored: the reader's score lives in their own browser.
"""

from fastapi import APIRouter, HTTPException, Query, Response

from services import kline_training as kt
from services import nasdaq

router = APIRouter()


def _name(sym: str):
    """The company's name from the screener's list if that is already loaded; never starts a download for it."""
    try:
        from routers import screener
        from routers.quote_summary import _tidy_name
        for r in screener._state.get("rows") or []:
            if r.get("symbol") == sym:
                return _tidy_name(r.get("name"))
    except Exception:
        pass
    return None


@router.get("/round")
def deal(response: Response, h: int = Query(20), n: int = Query(kt.VISIBLE_DEFAULT), avoid: str = Query("", max_length=400)):
    if h not in kt.HORIZONS:
        raise HTTPException(400, f"h must be one of {', '.join(map(str, kt.HORIZONS))}")
    n = max(kt.VISIBLE_MIN, min(kt.VISIBLE_MAX, n))
    seen = [s for s in (nasdaq.clean_symbol(x) for x in avoid.split(",")[:60]) if s]
    r = kt.new_round(h, n, avoid=seen)
    if not r:
        raise HTTPException(503, "No chart could be prepared right now")
    response.headers["Cache-Control"] = "no-store"
    return r


@router.get("/reveal")
def reveal(response: Response, id: str = Query(..., min_length=20, max_length=600), guess: str = Query(None)):
    if guess not in (None, "up", "down"):
        raise HTTPException(400, "guess must be up or down")
    r = kt.reveal(id, guess)
    if r is None:
        raise HTTPException(410, "This round has expired")
    response.headers["Cache-Control"] = "no-store"
    return {**r, "name": _name(r["symbol"])}
