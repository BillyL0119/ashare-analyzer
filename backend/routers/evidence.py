"""
/api/evidence: the same trading rules on hundreds of stocks (services/strategy_evidence.py), shown under the
back-test page and the pairs lab so one chart is never the whole argument.

  GET /api/evidence/ma?symbol=AAPL        the crossover on every S&P 500 stock with prices, and where this stock sits
  GET /api/evidence/classic?symbol=AAPL   the report card: the classic rules side by side on the same stocks, each
                                          against holding and against the same share held without timing, year by
                                          year, and this stock's own lines
  GET /api/evidence/pairs                 same-sector pairs, a year of learning then half a year of trading: how many
                                          tests pass, how often a pass is repeated, what the rule made
All answer {"ready": false} until the weekly build has run once.
"""
from fastapi import APIRouter, Query

from services import strategy_evidence as ev

router = APIRouter()


@router.get("/ma")
def ma(symbol: str = Query("", max_length=12)):
    return ev.stock_view(symbol)


@router.get("/classic")
def classic(symbol: str = Query("", max_length=12)):
    return ev.classic_view(symbol)


@router.get("/pairs")
def pairs_evidence():
    data = ev.load()
    if not data:
        return {"ready": False}
    return {"ready": True, "built": data["built"], "as_of": data["as_of"], "universe": data["universe"],
            "cash_rate": data.get("cash_rate"), **data["pairs"]}
