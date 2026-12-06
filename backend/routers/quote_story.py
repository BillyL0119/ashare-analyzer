"""
A stretch of the K-line chart in words: POST /api/us/chart-story/{symbol}

Body: {"start": "YYYY-MM-DD", "end": "YYYY-MM-DD", "lang": "zh" | "en"}, the first and the last day of the
stretch the reader has on screen. The answer names the stretch as it was understood (its first and last trading
day), the facts the program worked out, and the AI's telling of those facts, which is None when it wrote nothing
that may be shown (services/kline_story.py):

    {"symbol", "start", "end", "days", "lang", "facts": ["...", ...], "text": "..." | None}

POST, because a call can spend AI credits: nginx does not cache it and no crawler follows it. The path has a
prefix of its own so that security.py can limit it, per address and for the whole site.
"""
import re
from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from services import kline_story, nasdaq

router = APIRouter()
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


class StoryBody(BaseModel):
    start: str
    end: str
    lang: Optional[str] = None


def _day(text: str) -> str:
    try:
        if not _DAY.fullmatch(text or ""):
            raise ValueError(text)
        date.fromisoformat(text)
    except ValueError:
        raise HTTPException(400, "start and end: YYYY-MM-DD")
    return text


@router.post("/{symbol}")
def chart_story(symbol: str, body: StoryBody):
    sym = nasdaq.clean_symbol(symbol)
    if not sym:
        raise HTTPException(400, "US ticker required")
    start, end = _day(body.start), _day(body.end)
    if start > end:
        raise HTTPException(400, "start must not be after end")
    try:
        return kline_story.story(sym, start, end, "zh" if body.lang == "zh" else "en")
    except kline_story.NoHistory:
        raise HTTPException(404, "No price history found for this symbol")
    except kline_story.TooShort:
        raise HTTPException(400, f"The stretch needs at least {kline_story.MIN_DAYS} trading days")
    except Exception:
        from security import internal_error
        raise internal_error()
