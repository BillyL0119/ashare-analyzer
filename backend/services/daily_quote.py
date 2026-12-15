"""
Which quote the home page shows on a given day (data/quotes.json; the route is routers/quotes.py).

Normally the quotes take turns by the Beijing date. During a memorial every day's quote is one of that person's own,
and the answer carries a `memorial` block; the home page then shows a memorial in place of the quote band
(frontend/src/components/QuoteBanner.jsx; the picture is frontend/src/assets/memorial/<photo>.webp, with
frontend/public/img/memorial/<photo>-lg.webp and -sm.webp beside it).

A quote may name a `portrait`: the drawing in frontend/public/img/portraits/<portrait>.webp, written into the data by
backend/tools/build_portraits.py. Pure Python on purpose: the tests run without the web framework.
"""
from datetime import date, datetime, timedelta, timezone

# One memorial at a time. Dates are Beijing dates and both are included; after `until` the usual rotation is back
# with no further change. `first` is the id of the quote shown on the first day.
MEMORIAL = {
    "author": "Warren Buffett", "born": 1930, "died": 2026, "photo": "buffett",
    "from": date(2026, 12, 3), "until": date(2026, 12, 16),
    "first": 90,
}


def beijing_today(now=None):
    return ((now or datetime.now(timezone.utc)) + timedelta(hours=8)).date()


def quote_for(day, quotes, memorial="default"):
    """The quote of `day`. `memorial` is for tests: None switches the memorial off, a dict replaces it."""
    if not quotes:
        return None
    m = MEMORIAL if memorial == "default" else memorial
    if m and m["from"] <= day <= m["until"]:
        mine = sorted((q for q in quotes if q.get("author") == m["author"]),
                      key=lambda q: (q.get("id") != m.get("first"), q.get("id") or 0))
        if mine:
            q = mine[(day - m["from"]).days % len(mine)]
            return {**q, "memorial": {"born": m["born"], "died": m["died"], "photo": m["photo"],
                                      "until": m["until"].isoformat()}}
    return quotes[day.toordinal() % len(quotes)]
