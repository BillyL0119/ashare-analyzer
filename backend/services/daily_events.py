"""
今日大事 (home page): four of the day's biggest market events, each with a picture.

Built once a day after the US close (16:20 New York) by the main backend's background loop, and right away when no
file exists yet; `python -m tools.daily_events_build` builds by hand. Served from data/daily_events/latest.json.

Facts given to the model (the text may only use these):
  F..  the market: S&P 500, Nasdaq and Dow moves, best and worst sector, how many large companies rose
  M..  the biggest large-cap gainers and losers (ticker, name, % move)
  E..  today's US economic releases with their numbers
  N..  headlines (with their leads) from the news feeds of the last 24 hours
DeepSeek picks four events, cites the fact ids each one rests on, and writes a title and two sentences in five
languages. Checks before anything is kept: every number must appear in the facts, no advice or promise words, the
right script for each language, known fact ids, tickers only from the facts. When the model is missing or fails, a
plain version is built from the market facts.

Pictures (no news-agency photos: their copyright): for an event about one listed company, that company's own photo
on Wikimedia Commons (Wikidata P18 of its ticker, free licence, credited); otherwise a topic photo from
frontend/public/img/topics/manifest.json (built by tools/build_topic_photos.py); the market photo as a last resort.
"""
import fcntl
import hashlib
import io
import json
import logging
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

BASE = os.path.join(os.path.dirname(__file__), "..")
DIR = os.path.join(BASE, "data", "daily_events")
IMG = os.path.join(DIR, "img")
LATEST = os.path.join(DIR, "latest.json")
PHOTOS = os.path.join(DIR, "company_photos.json")
TOPIC_MANIFEST = os.path.join(BASE, "..", "frontend", "public", "img", "topics", "manifest.json")
ET = ZoneInfo("America/New_York")
LANGS = ("zh", "en", "ja", "ko", "fr")
BUILD_AFTER = (16, 20)                         # New York time: after the close
UA = {"User-Agent": "daily-events-build/1.0 (educational project; one photo per event)"}
FREE = re.compile(r"^(public domain|pd|cc0|cc by(-sa)? [0-9.]+)", re.I)
_NUM = re.compile(r"\d+(?:[.,]\d+)*")
_CJK = re.compile(r"[一-鿿]")
_KANA = re.compile(r"[぀-ヿ]")
_HANGUL = re.compile(r"[가-힯]")
BANNED = ("保证", "稳赚", "必涨", "一定会涨", "建议买入", "建议卖出", "抄底", "买入机会", "guarantee", "risk-free", "buy now",
          "should buy", "should sell", "必ず上が", "買い時", "반드시 오", "매수 추천", "garanti", "achetez")
_building = threading.Lock()


# ── facts ────────────────────────────────────────────────────────────────────

def _pct(v):
    return f"{v:+.2f}%"


def gather_facts():
    """[(id, text, meta)] from the market, the calendar and the news feeds; meta carries tickers for M facts."""
    from routers.us_market import _build_overview, market_session
    facts = []
    ov = _build_overview()
    idx = {i["name"]: i for i in ov.get("indices", [])}
    k = 1
    for name in ("S&P 500", "Nasdaq", "Dow Jones"):
        i = next((v for n, v in idx.items() if n.lower().startswith(name.lower())), None)
        if i and i.get("pct") is not None:
            facts.append((f"F{k}", f"{i['name']} {_pct(i['pct'])} to {i['price']:.2f}", {}))
            k += 1
    secs = ov.get("sectors") or []
    if len(secs) >= 2:
        facts.append((f"F{k}", f"Best sector {secs[0]['name']} {_pct(secs[0]['pct'])}; worst sector {secs[-1]['name']} "
                               f"{_pct(secs[-1]['pct'])}", {}))
        k += 1
    b = ov.get("breadth") or {}
    if b.get("sample"):
        facts.append((f"F{k}", f"{b['advancing']} of {b['sample']} large US companies rose, {b['declining']} fell", {}))
    movers = (ov.get("gainers") or [])[:3] + (ov.get("losers") or [])[:3]
    for j, q in enumerate(movers, 1):
        if q.get("pct") is not None:
            facts.append((f"M{j}", f"{q['symbol']} ({q.get('name') or q['symbol']}) {_pct(q['pct'])} at {q['price']:.2f}",
                          {"ticker": q["symbol"]}))
    # economic releases today (New York date) that already have a number
    try:
        from routers.events_calendar import _economic
        day = datetime.now(ET).date()
        events, _ = _economic(day, "en")
        n = 1
        for e in events:
            if e.get("country") in ("US", "United States") and e.get("actual") and e.get("importance", 0) >= 2:
                facts.append((f"E{n}", f"{e['name']}: actual {e['actual']}, forecast {e.get('consensus') or 'n/a'}, "
                                       f"previous {e.get('previous') or 'n/a'}", {}))
                n += 1
                if n > 6:
                    break
    except Exception as ex:
        logger.info("daily events: calendar unavailable (%s)", type(ex).__name__)
    # headlines of the last 24 hours (the leads stay on the server, as on the news page)
    try:
        from routers import news as N
        N.get_global_news(lang="all", category="all")
        items = N._global_cache["global"][1]["items"]
        cutoff = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
        n = 1
        for it in items:
            if (it.get("published_at") or "") < cutoff[:19] and it.get("published_at"):
                continue
            lead = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", it.get("summary") or "")).strip()[:220]
            facts.append((f"N{n}", f"[{it.get('source')}] {it.get('title')}" + (f" — {lead}" if lead else ""), {}))
            n += 1
            if n > 30:
                break
    except Exception as ex:
        logger.info("daily events: news unavailable (%s)", type(ex).__name__)
    return facts, ov, market_session()


# ── model ────────────────────────────────────────────────────────────────────

def topics():
    try:
        with open(TOPIC_MANIFEST) as fh:
            return json.load(fh).get("topics", {})
    except (OSError, ValueError):
        return {}


SYSTEM = """You write the "today's big events" panel of a free website where high-school students learn about markets and
economics. From the numbered facts, pick the FOUR most important events of the day for such a student: what moved
markets or matters for the economy. Use at most two events about single companies; prefer variety (market, company,
economy, world). Use ONLY the facts: no other knowledge, no predictions, no advice, no opinions about what to buy or
sell. Copy every number exactly as written in the facts and add no other numbers or dates. Neutral, plain wording.

For each event write, in five languages (zh simplified Chinese, en English, ja Japanese, ko Korean, fr French):
  title: a short headline (zh at most 28 characters, en at most 80 characters)
  text: two short sentences: what happened, and why it matters for the economy or for investors in general
Also give: "facts": the ids the event rests on; "kind": market | company | economy | world; "ticker": for an event
about one company listed in the US, its US ticker (from an M fact, or the ticker you know for the company named in the
cited facts, e.g. Ford -> F), else null; "topic": the best picture topic from the list (or null).

Answer as JSON only:
{"events": [{"facts": ["F1", "N4"], "kind": "...", "ticker": null, "topic": "...",
             "zh": {"title": "...", "text": "..."}, "en": {...}, "ja": {...}, "ko": {...}, "fr": {...}}, ... 4 events]}"""


def fact_text(facts, session, topic_list):
    day = datetime.now(ET)
    state = session.get("state") if isinstance(session, dict) else None
    lines = [f"Date in New York: {day.strftime('%A %d %B %Y')}. US market now: {state or 'unknown'}."]
    lines += [f"{fid} {txt}" for fid, txt, _ in facts]
    lines.append("Picture topics: " + "; ".join(f"{k} = {v.get('desc', '')}" for k, v in topic_list.items()))
    return "\n".join(lines)


def _script_ok(lang, s):
    if lang == "zh":
        return bool(_CJK.search(s)) and not _HANGUL.search(s)
    if lang == "ja":
        return bool(_KANA.search(s) or _CJK.search(s)) and not _HANGUL.search(s)
    if lang == "ko":
        return bool(_HANGUL.search(s))
    return not (_CJK.search(s) or _KANA.search(s) or _HANGUL.search(s))


def _nums(text):
    """Numbers in a text, thousands commas dropped; a French decimal comma ("0,73") read as a point."""
    out = set()
    for n in _NUM.findall(text):
        out.add(n.replace(",", ".") if re.fullmatch(r"\d+,\d{1,2}", n) else n.replace(",", ""))
    return out


def _scaled(n, allowed_vals):
    """True when n is an allowed number times a power of ten: Chinese, Japanese and Korean count in 万 / 亿, so
    "7.74 million" becomes 774万 and "2.14 billion" 21.4亿."""
    try:
        v = float(n)
    except ValueError:
        return False
    if v == 0:
        return True
    for a in allowed_vals:
        if a == 0:
            continue
        for k in range(-6, 7):
            if abs(v - a * 10 ** k) <= 1e-9 * max(abs(v), 1):
                return True
    return False


def _us_name(ticker):
    """The company name we show for a US ticker (Tencent quote), or None."""
    try:
        from routers.us_market import us_quotes
        return (us_quotes([ticker]).get(ticker) or {}).get("name")
    except Exception:
        return None


_NAME_STOP = {"inc", "corp", "corporation", "co", "company", "the", "holdings", "group", "plc", "ltd", "class", "motor",
              "technologies", "international", "com", "and", "of"}


def _ticker_ok(ticker, cited_text, known, name_of):
    """A ticker from an M fact or written in the cited facts; else one whose company name (a distinctive word of
    it) appears in the cited facts: the model may know Ford is F, but the facts must be about Ford."""
    if ticker in known or re.search(rf"\b{re.escape(ticker)}\b", cited_text):
        return True
    if not re.fullmatch(r"[A-Z][A-Z.]{0,5}", ticker):
        return False
    name = name_of(ticker)
    words = [w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if len(w) >= 3 and w not in _NAME_STOP]
    low = cited_text.lower()
    return bool(words) and re.search(rf"\b{re.escape(words[0])}", low) is not None


def validate(raw, facts, topic_list, name_of=None, problems=None):
    """The model's JSON -> a list of 4 clean events, or None when any check fails (the reason is appended to
    `problems`, so the model can be asked once to fix it)."""
    problems = problems if problems is not None else []
    ids = {fid for fid, _, _ in facts}
    tickers = {m["ticker"] for _, _, m in facts if m.get("ticker")}
    alltext = " ".join(t for _, t, _ in facts)
    allowed = _nums(alltext) | {str(i) for i in range(0, 11)}
    allowed |= {n.lstrip("+-") for n in allowed} | {n.rstrip("0").rstrip(".") for n in allowed if "." in n}
    allowed_vals = []
    for n in allowed:
        try:
            allowed_vals.append(float(n))
        except ValueError:
            pass
    evs = raw.get("events") if isinstance(raw, dict) else None
    if not isinstance(evs, list) or len(evs) < 4:
        return None
    out = []
    for e in evs[:4]:
        if not isinstance(e, dict):
            return None
        cited = [str(x) for x in (e.get("facts") or [])]
        if not cited or not set(cited) <= ids:
            return None
        kind = e.get("kind") if e.get("kind") in ("market", "company", "economy", "world") else "world"
        ticker = str(e.get("ticker") or "").upper().strip() or None
        cited_text = " ".join(t for fid, t, _ in facts if fid in cited)
        if ticker and not _ticker_ok(ticker, cited_text, tickers, name_of or _us_name):
            ticker = None
        topic = e.get("topic") if e.get("topic") in topic_list else None
        clean = {"facts": cited, "kind": kind, "ticker": ticker, "topic": topic}
        for lang in LANGS:
            part = e.get(lang) or {}
            title, text = str(part.get("title") or "").strip(), str(part.get("text") or "").strip()
            if not title or not text or len(title) > 120 or len(text) > 400:
                return None
            both = f"{title} {text}"
            if any(w.lower() in both.lower() for w in BANNED) or not _script_ok(lang, both):
                return None
            missing = {n for n in _nums(both) - allowed if not _scaled(n, allowed_vals)}
            if missing:
                logger.info("daily events: number(s) not in the facts: %s", sorted(missing)[:5])
                problems.append(f"In the {lang} text of the event about {cited}, these numbers are not in the facts: "
                                f"{', '.join(sorted(missing)[:5])}. Use only numbers written in the facts.")
                return None
            clean[lang] = {"title": title, "text": text}
        out.append(clean)
    return out


def ask_model(facts, session, topic_list, client=None):
    key = os.environ.get("DEEPSEEK_API_KEY", "")
    if client is None and not key:
        return None
    text = fact_text(facts, session, topic_list)
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": text}]
    try:
        if client is None:
            from openai import OpenAI
            client = OpenAI(api_key=key, base_url="https://api.deepseek.com", timeout=120, max_retries=0)
        for attempt in range(2):                  # one more try when a check names what to fix
            resp = client.chat.completions.create(
                model="deepseek-chat", max_tokens=3500, temperature=0.2, response_format={"type": "json_object"},
                messages=messages)
            answer = resp.choices[0].message.content or "{}"
            problems = []
            out = validate(json.loads(answer), facts, topic_list, problems=problems)
            if out or not problems:
                return out
            messages += [{"role": "assistant", "content": answer},
                         {"role": "user", "content": problems[0] + " Write the whole JSON again with that fixed."}]
    except Exception as ex:
        logger.warning("daily events: model call failed: %s", type(ex).__name__)
    return None


# ── plain version (no model) ─────────────────────────────────────────────────

PLAIN = {
    "zh": {"up": "上涨", "down": "下跌", "market": lambda p, best, worst: (f"标普 500 {p}", f"{best}板块涨得最多，{worst}板块跌得最多。"),
           "mover": lambda name, sym, p, up: (f"{name}（{sym}）{p}", f"今天美国大公司里{'涨' if up else '跌'}得最多的之一。点进去看看它的涨跌原因。")},
    "en": {"market": lambda p, best, worst: (f"S&P 500 {p}", f"{best} rose the most and {worst} fell the most."),
           "mover": lambda name, sym, p, up: (f"{name} ({sym}) {p}", f"One of today's biggest {'gainers' if up else 'fallers'} among large US companies. Open it to see why it moved.")},
    "ja": {"market": lambda p, best, worst: (f"S&P500 {p}", f"{best}が最も上昇し、{worst}が最も下落しました。"),
           "mover": lambda name, sym, p, up: (f"{name}（{sym}）{p}", f"今日の米国大型株で{'上昇' if up else '下落'}が大きかった銘柄の一つです。値動きの理由を見てみましょう。")},
    "ko": {"market": lambda p, best, worst: (f"S&P 500 {p}", f"{best} 업종이 가장 많이 올랐고 {worst} 업종이 가장 많이 내렸습니다."),
           "mover": lambda name, sym, p, up: (f"{name}({sym}) {p}", f"오늘 미국 대형주 가운데 가장 크게 {'오른' if up else '내린'} 종목 중 하나입니다. 움직인 이유를 확인해 보세요.")},
    "fr": {"market": lambda p, best, worst: (f"S&P 500 {p}", f"Le secteur {best} a le plus progressé, {worst} le plus reculé."),
           "mover": lambda name, sym, p, up: (f"{name} ({sym}) {p}", f"L’une des plus fortes {'hausses' if up else 'baisses'} des grandes entreprises américaines aujourd’hui. Voyez pourquoi.")},
}
SECTOR_ZH = {"Technology": "科技", "Energy": "能源", "Industrials": "工业", "Communication": "通信服务", "Consumer Discretionary": "可选消费",
             "Consumer Staples": "必需消费", "Utilities": "公用事业", "Health Care": "医疗保健", "Financials": "金融",
             "Materials": "原材料", "Real Estate": "房地产"}


def plain_events(facts, ov):
    """Market move + the biggest gainer and loser + (when there are four) the second gainer; no model needed."""
    sp = next((i for i in ov.get("indices", []) if i["name"].lower().startswith("s&p")), None)
    secs = ov.get("sectors") or []
    out = []
    if sp and len(secs) >= 2:
        e = {"facts": ["F1"], "kind": "market", "ticker": None, "topic": "nyse"}
        for lang in LANGS:
            best, worst = secs[0]["name"], secs[-1]["name"]
            if lang == "zh":
                best, worst = SECTOR_ZH.get(best, best), SECTOR_ZH.get(worst, worst)
            t, x = PLAIN[lang]["market"](_pct(sp["pct"]), best, worst)
            e[lang] = {"title": t, "text": x}
        out.append(e)
    picks = [(q, True) for q in (ov.get("gainers") or [])[:2]] + [(q, False) for q in (ov.get("losers") or [])[:1]]
    for q, up in picks[:3]:
        e = {"facts": [], "kind": "company", "ticker": q["symbol"], "topic": None}
        for lang in LANGS:
            t, x = PLAIN[lang]["mover"](q.get("name") or q["symbol"], q["symbol"], _pct(q["pct"]), up)
            e[lang] = {"title": t, "text": x}
        out.append(e)
    return out[:4]


# ── pictures ─────────────────────────────────────────────────────────────────

def _load_json(path, default):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _save_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(tmp, path)


def _get_json(url, params):
    import requests
    for attempt in range(3):
        r = requests.get(url, params=params, headers=UA, timeout=40)
        try:
            return r.json()
        except ValueError:
            time.sleep(8 * (attempt + 1))
    raise ValueError(f"no JSON from {url} ({r.status_code})")


def company_photo(ticker):
    """{file, page, author, license, thumb} of the company's Wikidata P18 photo (a raster with a free licence) or
    None. Remembered for 30 days per ticker."""
    cache = _load_json(PHOTOS, {})
    hit = cache.get(ticker)
    if hit and time.time() - hit.get("ts", 0) < 30 * 86400:
        return hit.get("photo")
    photo = None
    try:
        q = f"""SELECT ?img WHERE {{
          VALUES ?ex {{ wd:Q13677 wd:Q82059 wd:Q846626 }}
          ?item p:P414 ?st . ?st ps:P414 ?ex ; pq:P249 "{ticker}" .
          FILTER NOT EXISTS {{ ?st pq:P582 ?end }}
          ?item wdt:P18 ?img . }} LIMIT 3"""
        res = _get_json("https://query.wikidata.org/sparql", {"query": q, "format": "json"})
        files = [b["img"]["value"].rsplit("/", 1)[1] for b in res["results"]["bindings"]]
        from urllib.parse import unquote
        for f in files:
            f = unquote(f)
            info = _get_json("https://commons.wikimedia.org/w/api.php", {
                "action": "query", "format": "json", "titles": "File:" + f, "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1280})
            page = next(iter(info["query"]["pages"].values()))
            ii = (page.get("imageinfo") or [{}])[0]
            md = ii.get("extmetadata") or {}
            lic = (md.get("LicenseShortName") or {}).get("value", "")
            if ii.get("mime") not in ("image/jpeg", "image/png") or (ii.get("width") or 0) < 800 or not FREE.match(lic):
                continue
            photo = {"file": f, "page": ii.get("descriptionurl"), "license": lic,
                     "license_url": (md.get("LicenseUrl") or {}).get("value"),
                     "author": re.sub(r"<[^>]+>", "", (md.get("Artist") or {}).get("value", "")).strip()[:80] or None,
                     "thumb": ii.get("thumburl")}
            break
    except Exception as ex:
        logger.info("daily events: no company photo for %s (%s)", ticker, type(ex).__name__)
        return None                             # not remembered: try again next time
    cache[ticker] = {"ts": time.time(), "photo": photo}
    os.makedirs(DIR, exist_ok=True)
    _save_json(PHOTOS, cache)
    return photo


def _save_crops(photo, stem):
    """Download the photo once, save 1200x600 and 480x320 WebP crops as img/<stem>-lg/sm.webp. True on success."""
    import requests
    from PIL import Image
    lg, sm = os.path.join(IMG, f"{stem}-lg.webp"), os.path.join(IMG, f"{stem}-sm.webp")
    if os.path.exists(lg) and os.path.exists(sm):
        return True
    try:
        raw = requests.get(photo["thumb"], headers=UA, timeout=60).content
        img = Image.open(io.BytesIO(raw)).convert("RGB")
    except Exception as ex:
        logger.info("daily events: photo download failed (%s)", type(ex).__name__)
        return False
    for path, (w, h) in ((lg, (1200, 600)), (sm, (480, 320))):
        src_w, src_h = img.size
        if src_w / src_h > w / h:
            nw = int(src_h * w / h)
            box = ((src_w - nw) // 2, 0, (src_w - nw) // 2 + nw, src_h)
        else:
            nh = int(src_w * h / w)
            box = (0, max(0, (src_h - nh) // 3), src_w, max(0, (src_h - nh) // 3) + nh)   # keep the upper part (skylines)
        img.crop(box).resize((w, h), Image.LANCZOS).save(path, "WEBP", quality=78, method=6)
    return True


def picture(event, topic_list, sectors):
    """{lg, sm, credit} for one event."""
    t = event.get("ticker")
    if t:
        photo = company_photo(t)
        if photo:
            stem = "c-" + hashlib.sha1(photo["file"].encode()).hexdigest()[:16]
            if _save_crops(photo, stem):
                return {"lg": f"/api/home/events/img/{stem}-lg.webp", "sm": f"/api/home/events/img/{stem}-sm.webp",
                        "credit": {k: photo.get(k) for k in ("author", "license", "license_url", "page")}}
    key = event.get("topic") if event.get("topic") in topic_list else None
    if key is None and t:
        key = topic_list and next((k for k, v in topic_list.items() if sectors.get(t) in (v.get("sectors") or [])), None)
    if key is None:
        key = "nyse" if "nyse" in topic_list else next(iter(topic_list), None)
    if key is None:
        return None
    v = topic_list[key]
    return {"lg": v["lg"], "sm": v["sm"], "credit": v.get("credit")}


# ── build + schedule ─────────────────────────────────────────────────────────

def _sector_map():
    try:
        with open(os.path.join(BASE, "data", "us_gics_sectors.json")) as fh:
            return json.load(fh).get("sectors", {})
    except (OSError, ValueError):
        return {}


def build(client=None):
    """Make today's file. Returns the saved dict, or None when another build is running or nothing could be made."""
    if not _building.acquire(blocking=False):
        return None
    os.makedirs(IMG, exist_ok=True)
    lock = open(os.path.join(DIR, ".lock"), "w")
    try:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return None
        facts, ov, session = gather_facts()
        topic_list = topics()
        events, source = ask_model(facts, session, topic_list, client), "model"
        if not events:
            events, source = plain_events(facts, ov), "plain"
        if not events:
            return None
        sectors = _sector_map()
        for e in events:
            e["picture"] = picture(e, topic_list, sectors)
            e["link"] = (f"/stock/us/{e['ticker']}" if e.get("ticker") else "/macro" if e["kind"] == "economy"
                         else "/news")
        now = datetime.now(ET)
        data = {"date": now.date().isoformat(), "built_at": now.isoformat(timespec="seconds"), "source": source,
                "events": events}
        _save_json(LATEST, data)
        _save_json(os.path.join(DIR, f"{data['date']}.json"), data)
        logger.info("daily events built (%s): %s", source, [e["en"]["title"][:40] for e in events])
        return data
    finally:
        try:
            fcntl.flock(lock, fcntl.LOCK_UN)
        except OSError:
            pass
        lock.close()
        _building.release()


def latest():
    return _load_json(LATEST, None)


_UNSET = object()


def due(now=None, current=_UNSET):
    """True when no file exists, or the last one was built before the most recent 16:20 New York."""
    now = now or datetime.now(ET)
    current = latest() if current is _UNSET else current
    if not current:
        return True
    cutoff = now.replace(hour=BUILD_AFTER[0], minute=BUILD_AFTER[1], second=0, microsecond=0)
    if now < cutoff:
        cutoff -= timedelta(days=1)
    try:
        built = datetime.fromisoformat(current["built_at"])
    except (KeyError, ValueError):
        return True
    return built < cutoff


def _loop():
    time.sleep(180)                              # let the quote and news caches warm up after a restart
    while True:
        try:
            if due():
                build()
        except Exception as ex:
            logger.warning("daily events build failed: %s", ex)
        time.sleep(600)


def start():
    threading.Thread(target=_loop, daemon=True, name="daily-events").start()
