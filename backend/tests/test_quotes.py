"""The quote of the day: the daily rotation, the memorial, and the portraits with their credits.
Plain Python on purpose: no web framework, and the portrait tool is only read for its tables and page writers."""
import importlib.util
import json
import pathlib
import re
from datetime import date, datetime, timedelta, timezone

from services.daily_quote import MEMORIAL, beijing_today, quote_for

ROOT = pathlib.Path(__file__).resolve().parents[2]
QUOTES = json.loads((ROOT / "backend" / "data" / "quotes.json").read_text(encoding="utf-8"))
IMG = ROOT / "frontend" / "public" / "img"


def _tool():
    spec = importlib.util.spec_from_file_location("build_portraits", ROOT / "backend" / "tools" / "build_portraits.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _days(first, last):
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def test_quotes_file():
    ids = [q["id"] for q in QUOTES]
    assert len(ids) == len(set(ids))
    for q in QUOTES:
        assert q["quote_en"] and q["quote_cn"] and q["author"] and q["author_cn"], q["id"]


def test_the_day_changes_at_midnight_in_beijing():
    assert beijing_today(datetime(2026, 12, 2, 15, 59, tzinfo=timezone.utc)) == date(2026, 12, 2)
    assert beijing_today(datetime(2026, 12, 2, 16, 0, tzinfo=timezone.utc)) == date(2026, 12, 3)


def test_quotes_take_turns_by_the_day():
    day = date(2027, 3, 1)
    assert quote_for(day, QUOTES, memorial=None) == QUOTES[day.toordinal() % len(QUOTES)]
    seen = {quote_for(d, QUOTES, memorial=None)["id"] for d in _days(day, day + timedelta(days=len(QUOTES) - 1))}
    assert len(seen) == len(QUOTES)                       # every quote comes up once in a full round
    assert quote_for(day, [], memorial=None) is None


def test_a_memorial_shows_only_that_persons_words():
    m = {"author": "Charlie Munger", "born": 1924, "died": 2023, "photo": "munger",
         "from": date(2030, 1, 10), "until": date(2030, 1, 20), "first": None}
    mine = [q for q in QUOTES if q["author"] == "Charlie Munger"]
    assert len(mine) >= 2
    first = quote_for(m["from"], QUOTES, memorial={**m, "first": mine[1]["id"]})
    assert first["id"] == mine[1]["id"]                   # the chosen quote opens the memorial
    shown = [quote_for(d, QUOTES, memorial=m) for d in _days(m["from"], m["until"])]
    assert {q["author"] for q in shown} == {"Charlie Munger"}
    assert [q["id"] for q in shown[:len(mine)]] == sorted(q["id"] for q in mine)   # each once before any repeats
    assert all(q["memorial"] == {"born": 1924, "died": 2023, "photo": "munger", "until": "2030-01-20"} for q in shown)
    for outside in (m["from"] - timedelta(days=1), m["until"] + timedelta(days=1)):
        q = quote_for(outside, QUOTES, memorial=m)
        assert "memorial" not in q and q == QUOTES[outside.toordinal() % len(QUOTES)]
    # a memorial for somebody who is not quoted falls back to the usual quote
    assert "memorial" not in quote_for(m["from"], QUOTES, memorial={**m, "author": "Nobody"})


def test_the_memorial_in_force_is_sound():
    m = MEMORIAL
    assert m["from"] <= m["until"]
    mine = [q for q in QUOTES if q["author"] == m["author"]]
    assert mine, "nobody by that name is quoted"
    assert m["first"] in {q["id"] for q in mine}
    assert quote_for(m["from"], QUOTES)["id"] == m["first"]
    days = _days(m["from"], m["until"])
    shown = [quote_for(d, QUOTES) for d in days]
    assert all(q["author"] == m["author"] and q["memorial"]["photo"] == m["photo"] for q in shown)
    assert len({q["id"] for q in shown}) == min(len(days), len(mine))            # no repeat while there are fresh ones
    assert "memorial" not in quote_for(m["until"] + timedelta(days=1), QUOTES)
    for size in ("lg", "sm"):
        assert (IMG / "memorial" / f"{m['photo']}-{size}.webp").is_file()
    # the copy the home page carries inside a script (QuoteBanner.jsx); without it the photograph is fetched anew on
    # every visit and appears late
    assert (ROOT / "frontend" / "src" / "assets" / "memorial" / f"{m['photo']}.webp").is_file()
    tool = _tool()
    assert m["photo"] in tool.MEMORIAL and tool.MEMORIAL[m["photo"]]["licence"] in tool.LICENCES
    assert f'id="memorial-{m["photo"]}"' in (IMG / "portraits" / "credits.html").read_text(encoding="utf-8")


def test_every_portrait_has_its_file_and_its_credit():
    tool = _tool()
    credits = (IMG / "portraits" / "credits.html").read_text(encoding="utf-8")
    by_author = {}
    for q in QUOTES:
        by_author.setdefault(q["author"], set()).add(q.get("portrait"))
    for author, slugs in by_author.items():
        assert len(slugs) == 1, f"{author}: some quotes have the portrait and some do not"
        slug = slugs.pop()
        in_people = [s for s, rec in tool.PEOPLE.items() if rec["author"] == author]
        if slug is None:
            assert author in tool.NO_PORTRAIT and not in_people, f"{author}: add to PEOPLE or to NO_PORTRAIT"
            continue
        assert re.fullmatch(r"[a-z0-9-]+", slug), slug    # the page builds a file name from it
        assert in_people == [slug] and author not in tool.NO_PORTRAIT
        assert (IMG / "portraits" / f"{slug}.webp").is_file(), slug
        assert f'id="{slug}"' in credits, slug
    for slug, rec in tool.PEOPLE.items():
        assert rec["licence"] in tool.LICENCES, f"{slug}: {rec['licence']} is not an allowed licence"
        assert rec["author"] in by_author, f"{slug}: nobody quoted by that name"
        assert rec["by"] and rec["file"] and rec["year"]


def test_the_data_and_the_credits_page_match_the_table():
    tool = _tool()
    assert tool.apply_to_quotes(QUOTES) == QUOTES, "run backend/tools/build_portraits.py pages"
    on_disk = (IMG / "portraits" / "credits.html").read_text(encoding="utf-8")
    assert tool.credits_html() == on_disk, "run backend/tools/build_portraits.py pages"
    assert "/logos/credits.html" in on_disk
    assert "/img/portraits/credits.html" in (ROOT / "frontend" / "public" / "logos" / "credits.html").read_text(encoding="utf-8")
