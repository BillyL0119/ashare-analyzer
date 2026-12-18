"""
US stock screener — /api/us/screener

Universe: every US-listed common stock from Nasdaq's public screener feed (~7,000 rows: price,
day change, volume, market cap, sector, industry, country, IPO year), refreshed every 15 min.
Sectors are GICS (data/us_gics_sectors.json, the S&P 500 and large ADRs) with Nasdaq's sector,
renamed to the GICS word, for the rest; industries stay Nasdaq's. The US heatmap groups by the same.
Live layer: Nasdaq's bulk feed lags a trading day, so price, day change and volume come from
Tencent batch quotes (the same source as the stock pages), together with P/E and the 52-week
range. Rebuilt in a background thread every 10 min while the US market is open, 30 min otherwise
(~20-40s per build; until the first one finishes the Nasdaq values are shown).
Market cap is the whole company's, the figure the quote pages show: Nasdaq's (every share class
at this listing's price), moved to the live price (company_cap). Until 2026-12 the lists took
Tencent's free-float figure, so Alphabet's GOOG showed $2.84T and BRK.B $689B against $3.18T and
$1.22T on their quote pages. Nasdaq's figure is checked against Tencent's whole-company one
(list_cap): a company with one listed class whose Nasdaq figure is well above Tencent's shows
Tencent's, its listed shares at the price (WMB: Nasdaq said $172B, twice its 1,250M shares).

Filters, sorting and paging run in memory, so a query costs a few ms.
"""

import json
import logging
import os
import re
import threading
import time
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Query

from services.company_names import name_words, same_company, tidy, without_period

router = APIRouter()
logger = logging.getLogger("screener")

_SYM_OK = re.compile(r"^[A-Z]{1,5}(\.[A-Z])?$")          # drops warrants/preferreds (ABR^D, XYZ/WS)
_NOT_COMMON = re.compile(r"\b(warrants?|rights?|units?|depositary shares? representing a fraction|preferred|notes? due|debentures?)\b", re.I)
# Notes, bonds and preferreds filed without those exact words, listed with the issuer's market cap
# (CCZ "Comcast Holdings ZONES" showed $221B, three times Comcast)
_DEBT = re.compile(r"\d\s?%|\bZONES\b|\bsubordinated\b|\bsenior notes?\b|\bmortgage bonds?\b|\bperpetual\b|"
                   r"\bfixed[- ]to[- ]floating\b|\bcumulative\b", re.I)
_THE_TAIL = re.compile(r"^(.+?),?\s*\(The\)(.*)$")


def tidy_company_name(name: str) -> str:
    """Nasdaq files "Coca-Cola Company (The)"; people write "The Coca-Cola Company". It also leaves runs of
    spaces where it dropped a character ("SAP  SE ADS", "Travel   Leisure Co.")."""
    name = " ".join((name or "").split())
    m = _THE_TAIL.match(name)
    return f"The {m.group(1)}{m.group(2)}".strip() if m else name


def company_cap(nasdaq_cap, nasdaq_price, live_price):
    """The whole company's market cap at the live price, the figure the quote pages show.

    Nasdaq prices every share class of the company at this listing's price (GOOG and GOOGL both $3.2T, BRK.A and BRK.B
    both $1.22T), but its bulk feed can be a day old, so the figure moves with the live price. A ratio beyond a halving
    or a doubling is more likely a split the old figure does not know about than a day's move: that day the figure is
    Nasdaq's own, which a split does not change."""
    if nasdaq_cap and nasdaq_price and live_price and 0.5 <= live_price / nasdaq_price <= 2:
        return nasdaq_cap * live_price / nasdaq_price
    return nasdaq_cap


# How far above Tencent's whole-company figure Nasdaq's may be before a company with one listed class shows Tencent's
# (list_cap). Measured on 2026-12-16 over the 1,000 largest listings, 977 of them with one listed class and both
# figures: 910 within 3%; 14 with Nasdaq's lower; 27 with Nasdaq's 3% to 13.6% above, where Tencent counts a few
# percent fewer of the listed shares (Eli Lilly, SAP, most of the ADRs), Nasdaq a few more (Diageo 9.3%, Sandisk
# 12.5%, Accenture 13.6%), or both count unlisted classes (Tradeweb 11.0%); none from there to 20%; 26 from 21% (XP)
# to 8.2 times (Central Securities, a fund), where Nasdaq counts shares the listing does not trade or is plainly
# wrong. In 21 of those 26 Tencent's count is Nasdaq's own count of the listed shares, within 4.2%.
CAP_GAP = 0.15


def list_cap(nasdaq_cap, nasdaq_price, live_price, tencent_cap, other_class=False):
    """The market cap the lists show: Nasdaq's figure at the live price (company_cap), unless the company has one
    listed share class and that figure is more than CAP_GAP above Tencent's whole-company one (its quote's field 45,
    at the live price); then Tencent's, the listed shares at the price.

    Nasdaq's figure then counts more shares than the listing has: WMB's $173.1B on 2026-12-16 was twice its 1,250M
    shares at $68 (Nasdaq's own count of them, and Tencent's: $84.8B), which put it 84th in the screener instead of
    187th. Ferrari's counts its special voting shares, which carry no economic rights; Carvana's, TKO's and Ares
    Management's count the operating company's units that founders or a parent hold beside an unlisted voting class.
    In each of them Nasdaq's own count of the listed shares is Tencent's.
    Nasdaq's figure stands when Tencent's agrees with it (META: both count the unlisted Class B), when it is the
    smaller one (Rio Tinto plc's leaves out Rio Tinto Limited, which Tencent's takes in), when Tencent gives none,
    and on every class of a company with another listed class (`other_class`: GOOGL and GOOG, BRK.B and BRK.A), the
    whole company's, as on the quote pages."""
    cap = company_cap(nasdaq_cap, nasdaq_price, live_price)
    if other_class or not cap or not tencent_cap or cap <= tencent_cap * (1 + CAP_GAP):
        return cap
    return tencent_cap


_GICS_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "us_gics_sectors.json")
# Nasdaq's sector words for the companies outside the GICS list, renamed to the GICS ones;
# "Technology" stays short so it fits a heatmap tile header
_SECTOR_NAMES = {"Information Technology": "Technology", "Finance": "Financials",
                 "Telecommunications": "Communication Services", "Basic Materials": "Materials",
                 "Miscellaneous": "Other"}


def _load_gics() -> dict:
    try:
        with open(_GICS_PATH, encoding="utf-8") as f:
            return json.load(f)["sectors"]
    except Exception as e:
        logger.warning(f"screener: no GICS sectors ({e})")
        return {}

_GICS = _load_gics()


def us_sector(symbol: str, nasdaq_sector: Optional[str]) -> Optional[str]:
    """GICS sector (tools/build_us_gics.py); Nasdaq's own puts Visa under Consumer Discretionary."""
    s = _GICS.get(symbol) or nasdaq_sector
    return _SECTOR_NAMES.get(s, s) if s else None

_UNIVERSE_TTL = 900
def _enrich_ttl() -> float:
    try:
        from routers.us_market import market_session
        return 600 if market_session()["state"] in ("regular", "pre", "post") else 1800
    except Exception:
        return 1800
_state = {"rows": [], "ts": 0.0, "enrich": {}, "enrich_ts": 0.0}
_full_names: dict = {}     # symbol -> the company's name with its closing period ("Apple Inc."), for page titles
_lock = threading.Lock()
_enrich_running = threading.Event()

CAP_BUCKETS = {            # USD
    "mega": (200e9, None),
    "large": (10e9, 200e9),
    "mid": (2e9, 10e9),
    "small": (300e6, 2e9),
    "micro": (0, 300e6),
}


def _num(v):
    if v in (None, "", "NA", "N/A"):
        return None
    try:
        return float(str(v).replace("$", "").replace(",", "").replace("%", ""))
    except ValueError:
        return None


def _fetch_universe() -> list[dict]:
    """Nasdaq's company list, through services/nasdaq.py's breaker: [] at once while Nasdaq cannot be reached."""
    global _full_names
    from services import nasdaq as nq
    j = nq.get_answer("screener/stocks", {"tableonly": "true", "download": "true"}, timeout=30)
    rows = (((j if isinstance(j, dict) else {}).get("data") or {}).get("rows")) or []
    out, names = [], {}
    for x in rows:
        sym = (x.get("symbol") or "").strip().upper().replace("/", ".")
        name = " ".join((x.get("name") or "").split())      # single spaces, so the filters match "Common  Stock"
        cap = _num(x.get("marketCap"))
        price = _num(x.get("lastsale"))
        if not _SYM_OK.match(sym) or not cap or not price or _NOT_COMMON.search(name) or _DEBT.search(name):
            continue
        ipo = _num(x.get("ipoyear"))
        names[sym] = tidy(name)
        out.append({
            "symbol": sym,
            "name": without_period(names[sym]),
            "price": price,
            "change_pct": _num(x.get("pctchange")),
            "volume": _num(x.get("volume")),
            "market_cap": cap,
            "sector": us_sector(sym, (x.get("sector") or "").strip() or None),
            "industry": (x.get("industry") or "").strip() or None,
            "country": (x.get("country") or "").strip() or None,
            "ipo_year": int(ipo) if ipo else None,
        })
    if out:
        _full_names = names
    return out


def _enrich(rows: list[dict]) -> dict:
    """{symbol: live quote fields} for the whole universe via Tencent batch quotes."""
    from routers.us_market import tencent_quotes
    syms = [r["symbol"] for r in rows]
    out = {}
    for i in range(0, len(syms), 80):
        chunk = syms[i:i + 80]
        got = tencent_quotes(["us" + s for s in chunk])
        for s in chunk:
            q = got.get("us" + s)
            if q:
                pe = q.get("pe")
                out[s] = {"price": q.get("price"), "change_pct": q.get("pct"), "volume": q.get("volume"),
                          "pe": pe if pe and 0 < pe < 2000 else None,
                          "high52": q.get("high52"), "low52": q.get("low52"),
                          "tcap": q.get("market_cap")}            # Tencent's whole-company cap: list_cap checks with it
    return out


_classes: list = [(None, {})]        # (the list the map was worked out for, the map), replaced in one step


def _class_map(rows: list) -> dict:
    """symbol -> the other listed share classes of its company among `rows` (services/company_names.same_company:
    GOOG for GOOGL, BRK.A for BRK.B, FOX for FOXA), worked out once per list (about 10 ms for 5,300 listings)."""
    done, found = _classes[0]
    if done is rows:
        return found
    by_word: dict = {}
    for r in rows:
        by_word.setdefault((name_words(r.get("name")) or [""])[0], []).append(r)
    found = {}
    for group in by_word.values():
        for i, a in enumerate(group):
            for b in group[i + 1:]:
                if same_company(a, b):
                    found.setdefault(a["symbol"], []).append(b["symbol"])
                    found.setdefault(b["symbol"], []).append(a["symbol"])
    _classes[0] = (rows, found)
    return found


def other_classes(symbol: str):
    """The other listed share classes of the company (["GOOG"] for GOOGL), [] when it has none in the list, None before
    the list has loaded. Never starts a download."""
    rows = _state["rows"]
    if not rows:
        return None
    return list(_class_map(rows).get(symbol, ()))


def _run_enrich(rows):
    try:
        t0 = time.time()
        data = _enrich(rows)
        with _lock:
            _state["enrich"], _state["enrich_ts"] = data, time.time()
        logger.info("screener enrichment: %d symbols in %.1fs", len(data), time.time() - t0)
    except Exception as exc:
        logger.warning("screener enrichment failed: %s", exc)
    finally:
        _enrich_running.clear()


# Nasdaq's list is kept on disk as well: on 2026-12-18 a restart while api.nasdaq.com answered nothing left the
# screener, the heat map and the quote pages' peers empty (the list was in memory only)
_UNIVERSE_CACHE = os.path.join(os.path.dirname(__file__), "..", "data", "us_universe.cache.json")
_RETRY_OTHER_LIST = 120        # a list from disk or the stand-in gives way to Nasdaq's as soon as it can be downloaded
_fill_lock = threading.Lock()


def _save_universe(rows: list):
    try:
        tmp = _UNIVERSE_CACHE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"saved": datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": rows}, f)
        os.replace(tmp, _UNIVERSE_CACHE)
    except Exception as exc:
        logger.warning("screener universe not saved: %s", exc)


def _load_universe() -> list[dict]:
    try:
        with open(_UNIVERSE_CACHE, encoding="utf-8") as f:
            rows = json.load(f).get("rows") or []
    except (OSError, ValueError, AttributeError):
        return []
    return [r for r in rows if isinstance(r, dict) and r.get("symbol") and r.get("market_cap")]


def _stand_in_universe() -> list[dict]:
    """The companies of the GICS file (the S&P 500 and a few more, tools/build_us_gics.py) at Tencent's prices and
    whole-company market caps, for when Nasdaq's list cannot be downloaded and no copy is on disk. Industry, country
    and listing year are unknown (null); about 600 companies instead of about 5,300."""
    from routers.us_market import tencent_quotes
    syms = sorted(_GICS)
    out = []
    for i in range(0, len(syms), 80):
        chunk = syms[i:i + 80]
        got = tencent_quotes(["us" + s for s in chunk])
        for s in chunk:
            q = got.get("us" + s) or {}
            price, cap = _num(q.get("price")), _num(q.get("market_cap"))
            if not price or not cap:
                continue
            out.append({"symbol": s, "name": without_period(tidy(q.get("name") or s)), "price": price,
                        "change_pct": _num(q.get("pct")), "volume": _num(q.get("volume")), "market_cap": cap,
                        "sector": us_sector(s, None), "industry": None, "country": None, "ipo_year": None})
    return out


def _fill_without_nasdaq(now: float):
    """No list in memory and Nasdaq's cannot be downloaded: the copy on disk, else the stand-in. Nasdaq's is tried
    again after _RETRY_OTHER_LIST seconds (the breaker keeps those tries quick)."""
    with _fill_lock:
        if _state["rows"]:
            return
        rows = _load_universe()
        if not rows:
            try:
                rows = _stand_in_universe()
            except Exception as exc:
                logger.warning("screener stand-in list failed: %s", exc)
                rows = []
        if rows:
            logger.warning("screener: Nasdaq's company list could not be downloaded; %d companies from %s",
                           len(rows), "the copy on disk" if os.path.exists(_UNIVERSE_CACHE) else "the GICS list")
            with _lock:
                _state["rows"], _state["ts"] = rows, now - _UNIVERSE_TTL + _RETRY_OTHER_LIST


def _universe() -> list[dict]:
    now = time.time()
    if not _state["rows"] or now - _state["ts"] > _UNIVERSE_TTL:
        rows = []
        try:
            rows = _fetch_universe()
        except Exception as exc:
            logger.warning("screener universe fetch failed: %s", exc)
        if rows:
            with _lock:
                _state["rows"], _state["ts"] = rows, now
            _save_universe(rows)
        elif not _state["rows"]:
            _fill_without_nasdaq(now)
    if _state["rows"] and now - _state["enrich_ts"] > _enrich_ttl() and not _enrich_running.is_set():
        _enrich_running.set()
        threading.Thread(target=_run_enrich, args=(list(_state["rows"]),), daemon=True, name="screener-enrich").start()
    enrich = _state["enrich"]
    rows = _state["rows"]
    classes = _class_map(rows) if rows else {}
    merged = []
    for r in rows:
        e = enrich.get(r["symbol"]) or {}
        price = e.get("price") or r["price"]
        hi = e.get("high52")
        merged.append({
            **r,
            "price": price,
            "change_pct": e["change_pct"] if e.get("change_pct") is not None else r["change_pct"],
            "volume": e.get("volume") or r["volume"],
            "market_cap": list_cap(r["market_cap"], r["price"], e.get("price"), e.get("tcap"), r["symbol"] in classes),
            "pe": e.get("pe"),
            "high52": hi,
            "low52": e.get("low52"),
            "off_high_pct": round((price - hi) / hi * 100, 2) if hi and price else None,
        })
    return merged


def company_name(symbol: str) -> Optional[str]:
    """The company's name, tidied from Nasdaq's list with its closing period ("Apple Inc.", "The Bank of Nova Scotia"):
    None before the list has loaded and for a ticker it does not have (funds, preferreds). Never starts a download."""
    return _full_names.get(symbol)


def warmup():
    """Called at startup: load the universe and start the enrichment thread."""
    try:
        _universe()
    except Exception:
        pass


SORTABLE = {"market_cap", "change_pct", "volume", "price", "pe", "off_high_pct", "symbol", "ipo_year"}


@router.get("")
def screen(
    q: Optional[str] = Query(None, max_length=40, description="symbol or name contains"),
    sector: Optional[str] = None,
    industry: Optional[str] = None,
    cap: Optional[str] = Query(None, description="comma list of mega,large,mid,small,micro"),
    pe_min: Optional[float] = None,
    pe_max: Optional[float] = None,
    price_min: Optional[float] = None,
    price_max: Optional[float] = None,
    change_min: Optional[float] = None,
    change_max: Optional[float] = None,
    volume_min: Optional[float] = None,
    near_high: Optional[float] = Query(None, ge=0, le=100, description="within N% of the 52-week high"),
    ipo_since: Optional[int] = None,
    us_only: bool = False,
    sort: str = "market_cap",
    order: str = "desc",
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    rows = _universe()
    sectors: dict = {}
    for r in rows:
        if r["sector"]:
            sectors[r["sector"]] = sectors.get(r["sector"], 0) + 1

    caps = [c for c in (cap or "").split(",") if c in CAP_BUCKETS]
    ql = (q or "").strip().lower()

    def keep(r):
        if ql and ql not in r["symbol"].lower() and ql not in (r["name"] or "").lower():
            return False
        if sector and r["sector"] != sector:
            return False
        if industry and r["industry"] != industry:
            return False
        if caps and not any(lo <= r["market_cap"] and (hi is None or r["market_cap"] < hi) for lo, hi in (CAP_BUCKETS[c] for c in caps)):
            return False
        if us_only and r["country"] != "United States":
            return False
        if ipo_since and (r["ipo_year"] or 0) < ipo_since:
            return False
        for v, lo, hi in ((r["price"], price_min, price_max), (r["change_pct"], change_min, change_max)):
            if lo is not None and (v is None or v < lo):
                return False
            if hi is not None and (v is None or v > hi):
                return False
        if volume_min is not None and (r["volume"] or 0) < volume_min:
            return False
        if (pe_min is not None or pe_max is not None):
            if r["pe"] is None:
                return False
            if pe_min is not None and r["pe"] < pe_min:
                return False
            if pe_max is not None and r["pe"] > pe_max:
                return False
        if near_high is not None and (r["off_high_pct"] is None or r["off_high_pct"] < -near_high):
            return False
        return True

    hits = [r for r in rows if keep(r)]
    key = sort if sort in SORTABLE else "market_cap"
    rev = order != "asc"
    # rows without the sort value always go last, whatever the direction
    has = sorted((r for r in hits if r[key] is not None), key=lambda r: r[key], reverse=rev)
    hits = has + [r for r in hits if r[key] is None]

    industries: dict = {}
    if sector:
        for r in rows:
            if r["sector"] == sector and r["industry"]:
                industries[r["industry"]] = industries.get(r["industry"], 0) + 1

    return {
        "total": len(hits),
        "rows": hits[offset:offset + limit],
        "sectors": sorted(({"name": k, "count": v} for k, v in sectors.items()), key=lambda x: -x["count"]),
        "industries": sorted(({"name": k, "count": v} for k, v in industries.items()), key=lambda x: -x["count"]),
        "universe": len(rows),
        "enriched": len(_state["enrich"]),
        "updated": datetime.utcfromtimestamp(_state["ts"]).strftime("%Y-%m-%dT%H:%M:%SZ") if _state["ts"] else None,
        "source": "Nasdaq (company list, industries, market caps) · GICS (sectors) · Tencent (prices, P/E, 52-week range; "
                  "the market cap where Nasdaq's is well above Tencent's)",
    }
