from fastapi import APIRouter
import json
import pathlib

from services.daily_quote import beijing_today, quote_for

router = APIRouter()

_DATA_PATH = pathlib.Path(__file__).parent.parent / "data" / "quotes.json"

def _load_quotes():
    with open(_DATA_PATH, encoding="utf-8") as f:
        return json.load(f)

@router.get("/today")
def get_today_quote():
    """Today's quote by the Beijing date (changes at midnight there); during a memorial, one of that person's quotes
    with a `memorial` block (services/daily_quote.py)."""
    return quote_for(beijing_today(), _load_quotes())

@router.get("/all")
def get_all_quotes():
    return _load_quotes()
