"""
The admin desk's chart: daily bars of US stocks, futures and crypto, and the list of what can be opened.

  us:AAPL      Nasdaq's ten years of daily bars (services/nasdaq.py): split-adjusted, completed sessions only.
  fut:GC       Sina's daily K-line of the continuous contract: the front contract's prices as they traded, NOT
               adjusted where one contract hands over to the next (the price steps there, so a back-test on these
               bars would book a step as profit or loss: the desk charts them and never back-tests them).
               The last row is the trading day in progress.
  crypto:BTC   Binance's public spot candles against USDT. A day is a UTC day; the last row is the day in progress.

What is done to the rows before anything is drawn or computed (clean_rows), so that the chart and the indicators
read the same bars:
  - a day needs a positive close, and its range is widened to hold the close;
  - Sina's open is outside the day's own high and low on a few percent of days (the open of another session or
    contract, by the look of it: on those days the close, high and low agree with each other and with the days
    around them). Stretching the range to such an open would draw a wick nobody traded and feed it to every
    range indicator, so the open is replaced instead: by the close before when that lies inside the day's range
    (on ordinary days Sina's open IS the close before), else by the nearer end of the range. The answer says how
    many days that was;
  - Sina sends volume 0 on every day of the CME contracts: that is "not known", so such a series has no volume
    and the volume indicators are not offered for it.

Every fetch keeps a copy on disk (backend/data/us_cache/desk_*.json, gitignored). When a source does not answer,
the last copy is served and marked stale rather than nothing.
"""
import json
import logging
import math
import os
import re
import threading
import time
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from services import indicator_lib as lib
from services import nasdaq as nq

log = logging.getLogger("desk_markets")

ET = ZoneInfo("America/New_York")
INTERVALS = ("1d", "1wk", "1mo")
MAX_BARS = 5200                         # about twenty years of sessions: enough for a chart, bounded for the page
FUT_TTL = 15 * 60
CRYPTO_TTL = 10 * 60
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126 Safari/537.36"}

# ── What can be opened ────────────────────────────────────────────────────────
# Futures: Sina's codes for the continuous contracts that answer with history (checked 2026-12-07). Names are
# Sina's own; the unit is what one price means. No bonds and no currencies: Sina has no history for them.
# Singapore iron ore (FEF) answers too and is left out: on 46% of its days the open is outside the day's range
# (the other contracts: 0.4% to 13%), so nearly half of its candle bodies would be this file's repair.

FUTURES = (
    ("index", "股指", "Stock indexes", (
        ("ES", "标普 500 指数期货", "S&P 500 futures", "指数点", "index points"),
        ("NQ", "纳斯达克 100 指数期货", "Nasdaq-100 futures", "指数点", "index points"),
        ("YM", "道琼斯指数期货", "Dow Jones futures", "指数点", "index points"),
        ("HSI", "恒生指数期货", "Hang Seng Index futures", "指数点", "index points"),
        ("NK", "日经 225 指数期货", "Nikkei 225 futures", "指数点", "index points"),
        ("VX", "VIX 波动率指数期货", "VIX futures", "指数点", "index points"),
    )),
    ("metal", "金属", "Metals", (
        ("GC", "纽约黄金", "Gold (COMEX)", "美元/盎司", "USD per troy ounce"),
        ("SI", "纽约白银", "Silver (COMEX)", "美元/盎司", "USD per troy ounce"),
        ("HG", "美铜", "Copper (COMEX)", "美分/磅", "US cents per pound"),
        ("XAU", "伦敦金（现货）", "London gold (spot)", "美元/盎司", "USD per troy ounce"),
        ("XAG", "伦敦银（现货）", "London silver (spot)", "美元/盎司", "USD per troy ounce"),
        ("XPT", "纽约铂金", "Platinum (NYMEX)", "美元/盎司", "USD per troy ounce"),
        ("XPD", "纽约钯金", "Palladium (NYMEX)", "美元/盎司", "USD per troy ounce"),
        ("CAD", "伦铜", "Copper (LME)", "美元/吨", "USD per tonne"),
        ("AHD", "伦铝", "Aluminium (LME)", "美元/吨", "USD per tonne"),
        ("NID", "伦镍", "Nickel (LME)", "美元/吨", "USD per tonne"),
        ("ZSD", "伦锌", "Zinc (LME)", "美元/吨", "USD per tonne"),
        ("PBD", "伦铅", "Lead (LME)", "美元/吨", "USD per tonne"),
        ("SND", "伦锡", "Tin (LME)", "美元/吨", "USD per tonne"),
    )),
    ("energy", "能源", "Energy", (
        ("CL", "纽约原油 WTI", "WTI crude oil", "美元/桶", "USD per barrel"),
        ("OIL", "布伦特原油", "Brent crude oil", "美元/桶", "USD per barrel"),
        ("NG", "美国天然气", "Natural gas (US)", "美元/百万英热", "USD per MMBtu"),
    )),
    ("agri", "农产品", "Agriculture", (
        ("C", "美国玉米", "Corn", "美分/蒲式耳", "US cents per bushel"),
        ("S", "美国大豆", "Soybeans", "美分/蒲式耳", "US cents per bushel"),
        ("W", "美国小麦", "Wheat", "美分/蒲式耳", "US cents per bushel"),
        ("BO", "美国豆油", "Soybean oil", "美分/磅", "US cents per pound"),
        ("SM", "美国豆粕", "Soybean meal", "美元/短吨", "USD per short ton"),
        ("CT", "美国棉花", "Cotton", "美分/磅", "US cents per pound"),
        ("KC", "美国咖啡", "Coffee", "美分/磅", "US cents per pound"),
        ("CC", "可可", "Cocoa", "美元/吨", "USD per tonne"),
        ("RS", "美国原糖", "Raw sugar", "美分/磅", "US cents per pound"),
        ("LHC", "美国瘦肉猪", "Lean hogs", "美分/磅", "US cents per pound"),
        ("FCPO", "马来西亚棕榈油", "Palm oil (Malaysia)", "林吉特/吨", "MYR per tonne"),
    )),
    ("other", "其他", "Other", (
        ("EUA", "欧洲碳排放配额", "EU carbon allowances", "欧元/吨", "EUR per tonne of CO2"),
        ("BTC", "比特币期货（CME）", "Bitcoin futures (CME)", "美元/枚", "USD per bitcoin"),
    )),
)
FUT = {code: {"code": code, "group": g, "zh": zh, "en": en, "unit_zh": uzh, "unit_en": uen}
       for g, _, _, items in FUTURES for code, zh, en, uzh, uen in items}

# Crypto: Binance spot pairs against USDT with a few years of history (checked 2026-12-07).
CRYPTO = (
    ("BTC", "比特币", "Bitcoin"), ("ETH", "以太坊", "Ethereum"), ("BNB", "币安币", "BNB"), ("SOL", "Solana", "Solana"),
    ("XRP", "瑞波币", "XRP"), ("DOGE", "狗狗币", "Dogecoin"), ("ADA", "艾达币", "Cardano"), ("TRX", "波场", "TRON"),
    ("LINK", "Chainlink", "Chainlink"), ("AVAX", "雪崩", "Avalanche"), ("LTC", "莱特币", "Litecoin"),
    ("BCH", "比特币现金", "Bitcoin Cash"), ("DOT", "波卡", "Polkadot"), ("XLM", "恒星币", "Stellar"),
    ("UNI", "Uniswap", "Uniswap"), ("NEAR", "NEAR", "NEAR Protocol"), ("HBAR", "Hedera", "Hedera"),
    ("AAVE", "Aave", "Aave"), ("SUI", "Sui", "Sui"), ("ATOM", "Cosmos", "Cosmos"),
)
COIN = {code: {"code": code, "zh": zh, "en": en, "unit_zh": "USDT", "unit_en": "USDT"} for code, zh, en in CRYPTO}

US_EXAMPLES = ("SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMZN", "GOOGL", "META", "TSLA", "BRK.B")


def parse(inst: str):
    """'fut:gc' -> ('fut', 'GC'); None when it names nothing the desk can chart."""
    kind, _, code = (inst or "").strip().partition(":")
    kind, code = kind.lower(), code.strip().upper()
    if kind == "us":
        sym = nq.clean_symbol(code)
        return ("us", sym) if sym else None
    if kind == "fut":
        return ("fut", code) if code in FUT else None
    if kind == "crypto":
        return ("crypto", code) if code in COIN else None
    return None


def describe(kind: str, code: str) -> dict:
    """Names and what a price means, for the page."""
    if kind == "fut":
        return {k: FUT[code][k] for k in ("zh", "en", "unit_zh", "unit_en")}
    if kind == "crypto":
        return {k: COIN[code][k] for k in ("zh", "en", "unit_zh", "unit_en")}
    return {"zh": code, "en": code, "unit_zh": "美元", "unit_en": "USD"}


def catalogue() -> dict:
    return {
        "us": {"examples": list(US_EXAMPLES)},
        "futures": [{"group": g, "zh": zh, "en": en,
                     "items": [{"inst": f"fut:{c}", "code": c, "zh": z, "en": e, "unit_zh": uz, "unit_en": ue}
                               for c, z, e, uz, ue in items]} for g, zh, en, items in FUTURES],
        "crypto": [{"inst": f"crypto:{c}", "code": c, "zh": z, "en": e} for c, z, e in CRYPTO],
        "intervals": list(INTERVALS),
    }


# ── Parsers (pure) ────────────────────────────────────────────────────────────

_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_JSONP = re.compile(r"\(\s*(\[.*\])\s*\)", re.S)


def _f(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def sina_rows(text: str) -> list:
    """Sina's JSONP answer -> [{"date", "open", "high", "low", "close", "volume"}] ([] when it is not one)."""
    m = _JSONP.search(text or "")
    if not m:
        return []
    try:
        rows = json.loads(m.group(1))
    except ValueError:
        return []
    return [{"date": r.get("date"), "open": _f(r.get("open")), "high": _f(r.get("high")), "low": _f(r.get("low")),
             "close": _f(r.get("close")), "volume": _f(r.get("volume"))} for r in rows if isinstance(r, dict)]


def binance_rows(klines) -> list:
    """Binance klines ([openTime, open, high, low, close, volume, closeTime, ...]) -> rows dated by UTC day."""
    out = []
    for k in klines or []:
        try:
            day = datetime.fromtimestamp(int(k[0]) / 1000, timezone.utc).date().isoformat()
        except (TypeError, ValueError, IndexError, OverflowError, OSError):
            continue
        out.append({"date": day, "open": _f(k[1]), "high": _f(k[2]), "low": _f(k[3]), "close": _f(k[4]),
                    "volume": _f(k[5])})
    return out


def clean_rows(rows: list, repair_open: bool = False, zero_volume_is_unknown: bool = False):
    """(bars, repaired): bars are [date, open, high, low, close, volume] oldest first, one per day, each with a
    positive close inside its own range; `repaired` lists the days whose open was replaced (see the module text)."""
    by_day = {}
    for r in rows or []:
        day = r.get("date")
        if isinstance(day, str) and _DAY.match(day):
            by_day[day] = r                                   # a day sent twice: the later row stands
    out, repaired, prev = [], [], None
    for day in sorted(by_day):
        r = by_day[day]
        c = r.get("close")
        if c is None or c <= 0:
            continue
        o, h, l = (v if v is not None and v > 0 else None for v in (r.get("open"), r.get("high"), r.get("low")))
        hi, lo = (c if h is None else max(h, c)), (c if l is None else min(l, c))
        if o is None:
            o = c
        elif o > hi or o < lo:
            if repair_open and h is not None and l is not None:
                o = prev if prev is not None and lo <= prev <= hi else min(max(o, lo), hi)
                repaired.append(day)
            else:
                hi, lo = max(hi, o), min(lo, o)
        v = r.get("volume")
        out.append([day, o, hi, lo, c, None if v is None or v < 0 else v])
        prev = c
    if zero_volume_is_unknown:
        recent = out[-250:]
        if recent and sum(1 for b in recent if not b[5]) > len(recent) / 2:
            for b in out:
                b[5] = None
    return out, repaired


def sig(x, digits: int = 6):
    """A price for the page: at least four decimals and at least `digits` significant digits (a coin at 0.05
    keeps 0.0501234, an index at 59,750 keeps 59750.0)."""
    if x is None:
        return None
    if x == 0:
        return 0.0
    return round(x, max(4, digits - 1 - int(math.floor(math.log10(abs(x))))))


def _vol(v):
    if v is None:
        return None
    return int(round(v)) if v >= 1e6 or float(v).is_integer() else round(v, 2)


def next_day(day: str, every_day: bool) -> str:
    """The first day after `day` on which the market can add a bar: tomorrow for a market that never closes,
    the next weekday otherwise (holidays are not known here and do not matter for what this is used for)."""
    d = date.fromisoformat(day) + timedelta(days=1)
    while not every_day and d.weekday() >= 5:
        d += timedelta(days=1)
    return d.isoformat()


def period_key(day: str, interval: str) -> str:
    """The week (its Monday) or the month a day belongs to: the K-line view's rule (routers/quote_kline.py)."""
    d = date.fromisoformat(day)
    if interval == "1wk":
        return (d - timedelta(days=d.weekday())).isoformat()
    return d.replace(day=1).isoformat()


def aggregate(bars: list, interval: str, forming: bool, every_day: bool):
    """(rows, forming) at the interval asked for. Weekly and monthly rows gather the days of a period: first open,
    highest high, lowest low, last close, summed volume, dated with the first day, the last day as a 7th value.
    The last row is still forming when its last day is, or when the period can still get another day."""
    if interval == "1d":
        return [[d, o, h, l, c, v] for d, o, h, l, c, v in bars], forming
    out, key = [], None
    for d, o, h, l, c, v in bars:
        k = period_key(d, interval)
        if k != key:
            key = k
            out.append([d, o, h, l, c, v, d])
            continue
        b = out[-1]
        b[2], b[3], b[4], b[6] = max(b[2], h), min(b[3], l), c, d
        if v is not None:
            b[5] = v if b[5] is None else b[5] + v
    if out and not forming:
        last = out[-1][6]
        forming = period_key(next_day(last, every_day), interval) == period_key(last, interval)
    return out, forming


# ── Sources ───────────────────────────────────────────────────────────────────

SINA = "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_X=/GlobalFuturesService.getGlobalFuturesDailyKLine"
BINANCE = ("https://data-api.binance.vision", "https://api.binance.com")
BINANCE_FROM = 1483228800000            # 2017-01-01 UTC: before Binance's first candle


def fetch_futures(code: str, tries: int = 3) -> list:
    """Sina's whole daily history of one continuous contract ([] when it does not answer). Sina sometimes sends
    an empty answer for a code that worked a minute ago, so the call is tried a few times."""
    for attempt in range(tries):
        try:
            r = requests.get(SINA, params={"symbol": code}, timeout=12,
                             headers={**UA, "Referer": "https://finance.sina.com.cn/"})
            rows = sina_rows(r.text)
            if rows:
                return rows
        except Exception as exc:
            log.debug("sina %s failed: %s", code, exc)
        if attempt + 1 < tries:
            time.sleep(1.2)
    return []


def fetch_crypto(code: str, since_ms: int = BINANCE_FROM) -> list:
    """Binance's daily candles of CODE against USDT from `since_ms` on ([] when neither host answers)."""
    for host in BINANCE:
        out, start = [], since_ms
        try:
            for _ in range(8):                                    # 1,000 days a call
                r = requests.get(f"{host}/api/v3/klines", timeout=12, headers=UA,
                                 params={"symbol": f"{code}USDT", "interval": "1d", "limit": 1000, "startTime": start})
                page = r.json()
                if not isinstance(page, list) or not page:
                    break
                out += page
                if len(page) < 1000:
                    break
                start = int(page[-1][0]) + 86400000
        except Exception as exc:
            log.debug("binance %s at %s failed: %s", code, host, exc)
            out = []
        if out:
            return binance_rows(out)
    return []


# ── Kept copies ───────────────────────────────────────────────────────────────

_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "us_cache")
_mem: "OrderedDict[str, dict]" = OrderedDict()
_MEM_MAX = 8
_lock = threading.Lock()
_key_locks: dict = {}


def _path(key: str) -> str:
    return os.path.join(_DIR, f"desk_{key}.json")


def _read(key: str):
    try:
        with open(_path(key), encoding="utf-8") as f:
            v = json.load(f)
        return v if isinstance(v, dict) and v.get("rows") else None
    except (OSError, ValueError):
        return None


def _keep(key: str, val: dict, write: bool):
    with _lock:
        _mem[key] = val
        _mem.move_to_end(key)
        while len(_mem) > _MEM_MAX:
            _mem.popitem(last=False)
    if write:
        try:
            os.makedirs(_DIR, exist_ok=True)
            with open(_path(key) + ".tmp", "w", encoding="utf-8") as f:
                json.dump(val, f)
            os.replace(_path(key) + ".tmp", _path(key))
        except OSError:
            pass


def _stored(key: str, ttl: float, fetch, now: float = None):
    """{"at", "rows"} for a key: the kept copy while it is younger than ttl, else a new fetch; when the fetch
    brings nothing, the old copy with "stale": True; None when there has never been one. `fetch(old_rows)`."""
    now = time.time() if now is None else now
    with _lock:
        hit = _mem.get(key)
        klock = _key_locks.setdefault(key, threading.Lock())
    if hit and now - hit["at"] < ttl:
        return hit
    with klock:                                                # two requests for one cold key: one fetch
        with _lock:
            hit = _mem.get(key)
        if hit and now - hit["at"] < ttl:
            return hit
        old = hit or _read(key)
        if old and now - old["at"] < ttl:
            _keep(key, old, write=False)
            return old
        rows = fetch(old["rows"] if old else None)
        if rows:
            val = {"at": now, "rows": rows}
            _keep(key, val, write=True)
            return val
        return {**old, "stale": True} if old else None


def _crypto_fetch(code: str):
    def fetch(old):
        if not old:
            return fetch_crypto(code)
        # the history is already here: ask only for the last thousand days and join on the day
        recent = fetch_crypto(code, since_ms=int((time.time() - 999 * 86400) * 1000))
        if not recent:
            return []
        first = recent[0]["date"]
        return [r for r in old if r["date"] < first] + recent
    return fetch


def raw_rows(kind: str, code: str):
    """({"at", "rows", "stale"?}) straight from the source or its kept copy; None when there is nothing."""
    if kind == "us":
        rows = nq.daily_history(code)
        return {"at": time.time(), "rows": rows} if rows else None
    if kind == "fut":
        return _stored(f"fut_{code}", FUT_TTL, lambda _old: fetch_futures(code))
    return _stored(f"crypto_{code}", CRYPTO_TTL, _crypto_fetch(code))


# ── The series the routes serve ───────────────────────────────────────────────

SOURCES = {"us": "Nasdaq", "fut": "Sina", "crypto": "Binance"}
VOLUME_UNIT = {"us": "shares", "fut": "contracts", "crypto": "coins"}


def series(inst: str, interval: str = "1d", now: datetime = None):
    """Everything about one instrument at one interval, or None when there are no bars.

    {"inst", "kind", "code", "zh", "en", "unit_zh", "unit_en", "interval", "bars" (unrounded lists: date, open,
     high, low, close, volume[, last day]), "forming" (the last bar is still being made), "ppy" (bars in a year),
     "volume" (its unit, None when there is none), "money_volume" (price x volume is money), "repaired_opens"
     (days whose open was replaced) out of "days" (daily bars the chart is built from, whatever the interval),
     "source", "adjusted", "stale", "fetched_at", "trimmed"}"""
    parsed = parse(inst)
    if not parsed or interval not in INTERVALS:
        return None
    kind, code = parsed
    got = raw_rows(kind, code)
    if not got:
        return None
    bars, repaired = clean_rows(got["rows"], repair_open=(kind == "fut"), zero_volume_is_unknown=(kind == "fut"))
    if not bars:
        return None
    trimmed = len(bars) > MAX_BARS
    if trimmed:
        bars = bars[-MAX_BARS:]
    repaired = sum(1 for d in repaired if d >= bars[0][0])         # only the ones still on the chart
    now = now or datetime.now(timezone.utc)
    last = bars[-1][0]
    if kind == "crypto":
        forming = last >= now.astimezone(timezone.utc).date().isoformat()
    elif kind == "fut":
        forming = last >= now.astimezone(ET).date().isoformat()
    else:
        forming = False                                         # Nasdaq's history holds completed sessions only
    # Volume counts when it is known on most bars: at least half of them, and on 30 of them (on every one of a
    # history shorter than that: a stock listed a few weeks ago has a volume, and before this its pane was missing)
    has_volume = sum(1 for b in bars if b[5] is not None) >= max(min(30, len(bars)), len(bars) // 2)
    rows, forming = aggregate(bars, interval, forming, every_day=(kind == "crypto"))
    return {
        "inst": f"{kind}:{code}", "kind": kind, "code": code, **describe(kind, code), "interval": interval,
        "bars": rows, "forming": forming,
        "ppy": {"1wk": 52.0, "1mo": 12.0}.get(interval, 365.0 if kind == "crypto" else 252.0),
        "volume": VOLUME_UNIT[kind] if has_volume else None, "money_volume": has_volume and kind != "fut",
        "repaired_opens": repaired, "days": len(bars), "source": SOURCES[kind],
        "adjusted": "splits" if kind == "us" else "none",
        "stale": bool(got.get("stale")), "trimmed": trimmed,
        "fetched_at": datetime.fromtimestamp(got["at"], timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def stamp(s: dict) -> str:
    """What identifies these bars, so the page can tell that an indicator answer belongs to the bars it holds."""
    b = s["bars"]
    return f"{len(b)}|{b[0][0]}|{b[-1][0]}|{sig(b[-1][4])}"


def page_rows(s: dict) -> list:
    """The bars rounded for the page."""
    return [[b[0], sig(b[1]), sig(b[2]), sig(b[3]), sig(b[4]), _vol(b[5])] + b[6:] for b in s["bars"]]


# ── Indicators on a series ────────────────────────────────────────────────────

def to_bars(s: dict) -> "lib.Bars":
    cols = list(zip(*[b[1:6] for b in s["bars"]]))
    return lib.Bars(cols[0], cols[1], cols[2], cols[3], cols[4] if s["volume"] else None, s["ppy"])


def indicators_for(s: dict, asked: list):
    """(computed, skipped) for [(id, params)] on one series. At most lib.MAX_PER_CALL are computed, the same
    indicator with the same parameters once; what is left out says why: "unknown" id, "needs_volume" (this
    series has none), "needs_money_volume" (its volume is not counted in units of what is priced), "too_many"."""
    b = to_bars(s)
    out, skipped, seen = [], [], set()
    for id, params in asked:
        spec = lib.REG.get(id)
        if spec is None:
            skipped.append({"id": id, "reason": "unknown"})
        elif not lib.available(spec, b.has_volume, s["money_volume"]):
            skipped.append({"id": id, "reason": "needs_volume" if not b.has_volume else "needs_money_volume"})
        elif len(out) >= lib.MAX_PER_CALL:
            skipped.append({"id": id, "reason": "too_many"})
        else:
            key = lib.key_of(id, lib.clean_params(spec, params))
            if key in seen:
                continue
            seen.add(key)
            out.append({"key": key, **lib.compute(id, b, params)})
    return out, skipped
