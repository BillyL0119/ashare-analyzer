"""
The desk's support and resistance as the routes serve them, and in words.

  view(s)          the levels of one series (services/levels.py), rounded the way the page writes prices, with the
                   record of such levels on this series' own history and, for a US stock on daily candles, the
                   record on many stocks (services/level_evidence.py). Kept in memory per set of bars.
  sentences(v)     the same figures as sentences, in English or Chinese: what the AI is given
  check(text)      why an AI text is refused, or None when it may be shown
  story(s, lang)   asks the AI to explain the figures (once more when its first text is refused) and keeps the answer

Every price and every share comes from the program, and so does the verdict. The AI only explains: its text is
dropped when it holds a number that is not among the figures, a distance measured from the level instead of from
the close, a forecast or advice, or when it leaves out the verdict the figures give. It is given few figures on
purpose (the nearest level of each side, the two sides together): the tables beside it show the rest, and every
figure it does not get is one it cannot put in the wrong place. The page shows the figures either way.
"""
import json
import logging
import os
import re
import threading
import time
from decimal import ROUND_HALF_UP, Decimal

from services import desk_markets, level_evidence, levels
from services import kline_story as ks

logger = logging.getLogger("level_story")

V = "v2"                    # raise when the sentences or the prompt change: answers kept under an older one are not used
SHOWN = 3                   # levels listed on each side of the close, nearest first
_views: dict = {}           # (levels.VERSION, inst, interval, stamp) -> view
_kept: dict = {}            # (V, inst, interval, stamp) -> (time, {"lines", "text"})
_lock = threading.Lock()
KEEP = 24 * 3600
KEEP_PARTIAL = 300          # the AI gave nothing: ask again soon
DAILY_CAP = 60
_calls = {"day": "", "n": 0}


# ── The figures ───────────────────────────────────────────────────────────────

def price_decimals(rows: list, look: int = 60) -> int:
    """Decimals a price of this instrument is written with: as many as its recent prices use, two to six (the
    page's own rule: components/quant/deskChartLayout.js priceDecimals)."""
    d = 2
    for r in rows[-look:]:
        for v in r[1:5]:
            if not isinstance(v, (int, float)) or v != v:
                continue
            while d < 6 and abs(v - round(v, d)) > 1e-9 * max(1.0, abs(v)):
                d += 1
    return d


def _half_up(x: float, d: int) -> float:
    """Rounded the way people round (a 5 goes up), so the page and the sentences write the same digits."""
    return float(Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP))


def view(s: dict) -> dict:
    """What GET /api/admin/quant/levels answers for the series `s` (desk_markets.series)."""
    stamp = desk_markets.stamp(s)
    key = (levels.VERSION, s["inst"], s["interval"], stamp)
    with _lock:
        hit = _views.get(key)
    if hit:
        return hit
    rows = desk_markets.page_rows(s)
    cols = list(zip(*[r[:5] for r in rows]))
    a = levels.analyse(list(cols[0]), cols[2], cols[3], cols[4])
    close = a["close"]
    d = (2 if abs(close) >= 1 else 4) if s["kind"] == "us" else price_decimals(rows)
    shown = []
    for side in ("resistance", "support"):
        mine = [v for v in a["levels"] if v["side"] == side]
        mine.sort(key=lambda v: abs(v["price"] - close))
        shown += mine[:SHOWN]
    shown.sort(key=lambda v: -v["price"])
    out = {
        "inst": s["inst"], "interval": s["interval"], "stamp": stamp, "kind": s["kind"], "code": s["code"],
        "zh": s["zh"], "en": s["en"], "forming": s["forming"], "as_of": a["as_of"], "decimals": d,
        "close": _half_up(close, d), "atr": _half_up(a["atr"], d) if a["atr"] else None,
        "levels": [{**v, "price": _half_up(v["price"], d), "lo": _half_up(v["lo"], d), "hi": _half_up(v["hi"], d)} for v in shown],
        "found": {"support": sum(1 for v in a["levels"] if v["side"] == "support"),
                  "resistance": sum(1 for v in a["levels"] if v["side"] == "resistance")},
        "control": _half_up(a["control"], d) if a["control"] is not None else None,
        "history": a["history"], "method": a["method"],
        "pooled": level_evidence.load() if s["kind"] == "us" and s["interval"] == "1d" else None,
    }
    with _lock:
        if len(_views) > 80:
            _views.clear()
        _views[key] = out
    return out


# ── The figures as sentences ──────────────────────────────────────────────────

_CANDLES = {"1d": ("daily", "日线"), "1wk": ("weekly", "周线"), "1mo": ("monthly", "月线")}


def _p(x: float, d: int) -> str:
    return f"{x:,.{d}f}"


def _signed(x: float) -> str:
    """+2.7 / −0.4 / 0.0, as the page writes a signed figure (no sign on a zero)."""
    s = f"{x:+.1f}".replace("-", "−")
    return "0.0" if s in ("+0.0", "−0.0") else s


def _level(v: dict, d: int, zh: bool, look: int) -> str:
    above = v["side"] == "resistance"
    dist = f"{abs(v['dist_pct']):.1f}%"
    atrs = f"{abs(v['dist_atr']):.1f}"
    if zh:
        return (f"{'上方最近的压力' if above else '下方最近的支撑'}：{_p(v['price'], d)}，最近 {look} 根 K 线里价格在这里回头过 {v['points']} 次。"
                f"它在最新收盘价{'上方' if above else '下方'} {dist}，合 {atrs} 个 ATR。"
                + ("最新收盘价就在这个价位的价位带（聚在一起的那几个波段点从最低到最高的范围）里。" if v["inside"] else ""))
    return (f"Nearest {'resistance above' if above else 'support below'} the close: {_p(v['price'], d)}, where the price turned "
            f"{v['points']} times in the last {look} candles. It is {dist} {'above' if above else 'below'} the last close, {atrs} ATRs."
            + (" The last close is inside this level's zone (the range from the lowest to the highest of the swing points grouped there)."
               if v["inside"] else ""))


_VERDICT = {
    "en": {"same": "A gap of this size is within what chance gives: on this history the levels cannot be told from lines drawn anywhere.",
           "more": "The gap is wider than chance usually gives. Tests that follow each other are not independent, so the evidence is weaker than this figure suggests.",
           "less": "The levels turned the price less often than the control lines did.",
           "few": "Too few decided tests to compare the two (at least 30 of each are needed)."},
    "zh": {"same": "这个差距在运气的范围内：在这段历史上，这些价位和随手画的线分不出差别。",
           "more": "这个差距超出了运气通常能给出的范围。相邻的测试并不独立，所以实际的把握比这个数字显示的要低。",
           "less": "价位让价格回头的次数比对照线还少。",
           "few": "分出结果的测试太少，没法比较（两边各需要至少 30 次）。"},
}
_POOLED = {
    "en": {"same": "the levels cannot be told from the control lines", "more": "the levels turned the price more often than the control lines, beyond chance",
           "less": "the levels turned the price less often than the control lines", "few": "there are too few quarters to judge"},
    "zh": {"same": "价位和对照线分不出差别", "more": "价位让价格回头的次数比对照线多，超出了运气的范围",
           "less": "价位让价格回头的次数比对照线少", "few": "季度太少，下不了结论"},
}


def sentences(v: dict, lang: str = "en") -> list:
    """The figures of a view as sentences. The first names the series; the rest are the facts."""
    zh = lang == "zh"
    d, m = v["decimals"], v["method"]
    name = v["zh"] if zh else v["en"]
    label = f"{name}（{v['code']}）" if zh and name != v["code"] else f"{name} ({v['code']})" if name != v["code"] else v["code"]
    candles = _CANDLES[v["interval"]][1 if zh else 0]
    out = []
    if zh:
        out.append(f"{label}，{candles}，截至 {v['as_of']}{'（最后一根还在进行中）' if v['forming'] else ''}。最新收盘价 {_p(v['close'], d)}。"
                   + (f"ATR（{m['atr']}）是一根 K 线通常的波动幅度，现在是 {_p(v['atr'], d)}。" if v["atr"] else ""))
    else:
        out.append(f"{label}, {candles} candles to {v['as_of']}{' (the last one is still in progress)' if v['forming'] else ''}. Last close "
                   f"{_p(v['close'], d)}." + (f" ATR ({m['atr']}), the usual size of one candle's range, is {_p(v['atr'], d)}." if v["atr"] else ""))
    for side in ("resistance", "support"):
        mine = sorted((x for x in v["levels"] if x["side"] == side), key=lambda x: abs(x["dist_atr"]))
        if not mine:
            out.append((f"{'上方' if side == 'resistance' else '下方'}没有符合条件的价位：最近 {m['look']} 根 K 线里，"
                        f"{'高于' if side == 'resistance' else '低于'}最新收盘价的地方没有哪个价位让价格回头过两次。") if zh else
                       (f"No {side} {'above' if side == 'resistance' else 'below'} the close: no price {'above' if side == 'resistance' else 'below'} it "
                        f"turned the market twice in the last {m['look']} candles."))
            continue
        out.append(_level(mine[0], d, zh, m["look"]))
    h = v["history"]
    if not h:
        out.append((f"这段行情太短，没法检验这类价位（需要 {m['start'] + m['horizon']} 根以上的 K 线），所以对这些价位下不了结论。") if zh else
                   (f"This series is too short to test such levels (it needs more than {m['start'] + m['horizon']} candles), so nothing "
                    f"can be concluded about them."))
    else:
        out.append((f"用同样的方法在 {v['code']} 自己的历史上检验这类价位（{h['from']} 到 {h['to']}，每一根 K 线只用它之前已经知道的数据）。"
                    f"一根 K 线碰到最近的支撑或压力位算一次测试；之后 {m['horizon']} 根 K 线内，收盘价先往回走 1 个 ATR 算回头，先继续走 1 个 ATR 算没守住。"
                    f"对照线画在支撑和压力的正中间，那里没有波段点聚集，测试方法完全一样。") if zh else
                   (f"Levels found this way were tested on {v['code']}'s own history ({h['from']} to {h['to']}; each candle uses only what was "
                    f"known before it). A test starts when a candle reaches the nearest support or resistance; it turned when a close one ATR "
                    f"back came first within {m['horizon']} candles, and went on when a close one ATR further came first. Control lines sit "
                    f"halfway between support and resistance, where no swing points gather, and are tested the same way."))
        b = h["both"]
        lv, ct = b["level"], b["control"]
        n1, n2 = lv["turned"] + lv["went_on"], ct["turned"] + ct["went_on"]
        if b["gap"] is not None:
            # no z when every decided test went the same way (a handful of tests on a short series)
            z_zh = f"（z {_signed(b['z'])}）" if b["z"] is not None else ""
            z_en = f" (z {_signed(b['z'])})" if b["z"] is not None else ""
            out.append((f"支撑和压力两侧合计，分出结果的测试里：价位 {n1} 次里 {lv['share']:.1f}% 回头，对照线 {n2} 次里 {ct['share']:.1f}% 回头，"
                        f"相差 {_signed(b['gap'])} 个百分点{z_zh}。" + _VERDICT['zh'][b['verdict']]) if zh else
                       (f"Support and resistance together, of the tests that were decided: {lv['share']:.1f}% of {n1} level "
                        f"{'test' if n1 == 1 else 'tests'} turned and {ct['share']:.1f}% of {n2} control {'test' if n2 == 1 else 'tests'}, a gap of "
                        f"{_signed(b['gap'])} percentage points{z_en}. " + _VERDICT['en'][b['verdict']]))
        else:
            out.append(_VERDICT["zh" if zh else "en"]["few"])
    p = v.get("pooled")
    if p and p["both"]["gap"] is not None:
        q, b = p["quarters"], p["both"]
        if zh:
            out.append(f"同样的检验放到 {p['stocks']} 只美股大盘股上（{p['from']} 到 {p['as_of']}）：两侧合计价位 {b['level']['share']:.1f}% 回头，"
                       f"对照线 {b['control']['share']:.1f}% 回头，相差 {_signed(b['gap'])} 个百分点。"
                       + (f"同一个季度里的测试会一起涨跌，所以按季度来判断：{q['n']} 个季度，t 值 {_signed(q['t'])}（门槛是 2）："
                          f"{_POOLED['zh'][p['verdict']]}。" if q["t"] is not None else ""))
        else:
            out.append(f"The same test on {p['stocks']} large US stocks ({p['from']} to {p['as_of']}): both sides together {b['level']['share']:.1f}% "
                       f"of level tests turned against {b['control']['share']:.1f}% for control lines, a gap of {_signed(b['gap'])} percentage points."
                       + (f" Tests in the same quarter move together, so the gap is judged quarter by quarter: {q['n']} quarters, "
                          f"t {_signed(q['t'])} (the bar is 2): {_POOLED['en'][p['verdict']]}." if q["t"] is not None else ""))
    if not h:                           # nothing was tested: nothing to say about a test
        out.append("这些价位只说明价格过去在哪里回头过。" if zh else "These levels only show where the price turned before.")
    else:
        out.append("如果价位没有任何作用，大约一半（50%）的测试会回头。回头 1 个 ATR 不等于赚到钱：这个检验没有算交易成本，也没有检验怎么买进卖出。" if zh else
                   "If a level meant nothing, about half (50%) of the tests would turn. A turn of one ATR is not a profit: the test counts no "
                   "trading costs and tests no way of getting in or out.")
    return out


# ── What an AI text must pass ─────────────────────────────────────────────────

_LIMIT = {"zh": 480, "en": 1400}
_BANNED = {
    "zh": ["目标价", "建议", "应该买", "应该卖", "值得买", "买入机会", "卖出机会", "后市", "将会", "有望", "预计", "看好", "看空", "止损", "止盈",
           "加仓", "减仓", "抄底", "必涨", "必跌", "一定会", "肯定会", "大概率会", "很可能会"],
    "en": [r"price target", r"\brecommend", r"\bshould (?:buy|sell|hold|consider|place|set)\b",
           r"\bwill (?:rise|fall|continue|likely|probably|go|keep|rebound|recover|drop|hold|break|bounce|turn|find)\b",
           r"\b(?:is|are) (?:likely|expected) to\b", r"\boutlook\b", r"good time to", r"buying opportunity", r"\badvice\b",
           r"\bstop[- ]loss\b", r"\btake[- ]profit\b"],
}


# A distance measured from the level ("the close is 4.0% below the resistance"): the facts measure every distance
# from the last close, and the same gap is a different percentage of the other price.
_FROM_LEVEL = {
    "en": re.compile(r"\d\s*%\s+(?:below|above|under|over|beneath|short of)\s+(?:the|its|that|this)\s+(?:nearest\s+|closest\s+)?"
                     r"(?:resistance|support|level|zone)", re.I),
    "zh": re.compile(r"(?:压力|支撑|价位)[位带]?\s*[\d,.]*\s*的?(?:下方|上方|之下|之上|以下|以上)\s*[\d.]+\s*[%％]"
                     r"|比[^，。；、]{0,14}(?:压力|支撑)[^，。；、]{0,14}[低高]\s*[\d.]+\s*[%％]"),
}
# The verdict is the program's. The text has to carry it in the facts' own words: (what to look for, how to say it).
_ANCHOR = {
    "same": {"en": (r"cannot be told", "the levels cannot be told from lines drawn anywhere (the control lines)"),
             "zh": (r"分不出差别", "这些价位和随手画的线（对照线）分不出差别")},
    "more": {"en": (r"not independent", "tests that follow each other are not independent, so the evidence is weaker than the figure suggests"),
             "zh": (r"不独立", "相邻的测试并不独立，所以实际的把握比这个数字显示的要低")},
    "less": {"en": (r"less often", "the levels turned the price less often than the control lines did"),
             "zh": (r"比对照线[还更]?少", "价位让价格回头的次数比对照线还少")},
    "few": {"en": (r"too few", "there are too few decided tests to compare the two"), "zh": (r"太少", "分出结果的测试太少，没法比较")},
    "short": {"en": (r"too short", "the series is too short to test such levels"), "zh": (r"太短", "这段行情太短，没法检验这类价位")},
    "pooled_more": {"en": (r"beyond chance", "on the many stocks the levels turned the price more often than the control lines, beyond chance"),
                    "zh": (r"超出了运气", "在许多股票上，价位让价格回头的次数比对照线多，超出了运气的范围")},
    "pooled_few": {"en": (r"too few quarters", "on the many stocks there are too few quarters to judge"), "zh": (r"季度太少", "许多股票的检验季度太少，下不了结论")},
}


def anchors(v: dict) -> dict:
    """What the AI's text has to say about a view, per language: the verdict on the series' own history and, when
    there is one, the verdict on the many stocks."""
    h, p = v.get("history"), v.get("pooled")
    keys = ["short" if not h else h["both"]["verdict"] if h["both"]["gap"] is not None else "few"]
    if p and p["both"]["gap"] is not None and p["quarters"]["t"] is not None:
        keys.append({"more": "pooled_more", "few": "pooled_few"}.get(p["verdict"], p["verdict"]))
    return {lang: [_ANCHOR[k][lang] for k in dict.fromkeys(keys)] for lang in ("en", "zh")}


def check(text: str, lang: str, allowed: set, allowed_pct: set, need: list | tuple = ()) -> str | None:
    """Why `text` may not be shown, in words that can be sent back to the AI; None when it may. A number has to be
    one of the figures', a percentage one of their percentages; a bare count up to ten is let through. With `need`
    (anchors) the text has to carry each verdict."""
    if not text:
        return "the text is empty"
    if len(text) > _LIMIT[lang]:
        return "the text is too long (Chinese: at most 300 characters; English: at most 170 words): keep to the nearest levels, the two shares, the gap and the verdict"
    if lang == "zh" and not ks._CJK.search(text):
        return "the Chinese text is not in Chinese"
    if lang == "en" and ks._CJK.search(text):
        return "the English text has Chinese characters"
    bare = ks._DISCLAIMER.sub("", text)
    for word in _BANNED[lang]:
        hit = re.search(word, bare, re.I)
        if hit:
            return f"it uses “{hit.group(0)}”: no forecasts and no advice"
    if ks._WORDED[lang].search(text):
        return "it writes a percentage in words: write every figure in digits, exactly as it is in the facts"
    bad = []
    for m in ks._TOKEN.finditer(text):
        n, pct, money = ks._norm(m.group(2)), bool(m.group(3)), bool(m.group(1) or m.group(4))
        if pct:
            if n not in allowed_pct:
                bad.append(m.group(2) + "%")
        elif n not in allowed and not (not money and n.isdigit() and int(n) <= 10):
            bad.append(m.group(2))
    if bad:
        return "it has numbers that are not in the facts: " + ", ".join(sorted(set(bad)))
    hit = _FROM_LEVEL[lang].search(text)
    if hit:
        return (f"“{hit.group(0)}” measures a distance from the level: the facts give every distance from the last close, "
                "so say that the level is that far above or below the close")
    for pattern, words in need:
        if not re.search(pattern, text, re.I):
            return f"it leaves out the verdict the facts give. Say, in the facts' own words, that {words}"
    return None


# ── The AI ────────────────────────────────────────────────────────────────────

SYSTEM = (
    "You explain to the owner of a private research desk what the support and resistance levels drawn on a price "
    "chart mean. He is learning to invest. A program worked out every level and every figure from the chart's own "
    "bars; you are given them as facts, in English and in Chinese. You never work out a level or a figure yourself: "
    "you only put the given ones into plain words. The figures are shown in tables beside your text, so do not list "
    "them all: pick out what matters and say what it means.\n"
    "Write one paragraph of at most 6 sentences (Chinese: 120 to 300 characters; English: 70 to 170 words), in three parts:\n"
    "1. Where the price stands: the last close against the nearest support and the nearest resistance (how far away "
    "each is, in percent and in ATRs) and what each is made of (how many times the price turned there). When a side "
    "has no level, say so.\n"
    "2. How much such levels have been worth: the share of level tests that turned on this instrument's own history "
    "against the share for the control lines and the gap between them, and, when the facts give it, the same on the "
    "many stocks. Say in one clause what a control line is; do not repeat how a test is counted. The verdict "
    "is the program's: give it in the facts' own words (for example “cannot be told from lines drawn anywhere”, "
    "“这些价位和随手画的线分不出差别”), never a stronger or a weaker one. When the facts say the gap is within chance or "
    "that the levels cannot be told from the control lines, say that plainly: these levels then describe where the "
    "price turned before and are no evidence of where it turns next. When the facts say the gap is wider than chance "
    "gives, say how big it is in plain terms (out of 100 tests, how many more turned) and keep the facts' warning "
    "that tests which follow each other are not independent. When the facts say there are too few tests or the "
    "series is too short, say that nothing can be concluded.\n"
    "3. One sentence on what the test does not show: a turn of one ATR is not a profit. Leave this part out when the "
    "facts report no test.\n"
    "Rules. Use ONLY the facts: no other prices, levels, events, reasons, numbers or dates. Write each figure you use "
    "exactly as it is in the facts (no rounding, no new figures worked out from them, no percentages in words); a date "
    "may be written out in words. Every distance in the facts is "
    "measured from the last close: write that a level is so many percent above or below the close, never that the "
    "close is so many percent below or above a level. Keep each level's figures with that level. Say each thing "
    "once and never correct yourself inside the text. Do not predict what the price will do, do not say what to buy "
    "or sell or where to place an order, do not call any other price a level, and do not add a disclaimer. Explain "
    "ATR in a few words the first time you use it.\n"
    'Return one JSON object only: {"zh": "...", "en": "..."}. "zh" is in Simplified Chinese and follows the wording of '
    'the Chinese facts; "en" is in English and says the same.'
)


def _ask(messages: list) -> dict | None:
    """One DeepSeek call: the parsed JSON, or None (no key, the daily cap, an error)."""
    api_key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not api_key:
        return None
    today = time.strftime("%Y-%m-%d")
    with _lock:
        if _calls["day"] != today:
            _calls.update(day=today, n=0)
        if _calls["n"] >= DAILY_CAP:
            return None
        _calls["n"] += 1
    try:
        from openai import OpenAI
        client = OpenAI(api_key=api_key, base_url="https://api.deepseek.com", timeout=45, max_retries=0)
        resp = client.chat.completions.create(model="deepseek-chat", max_tokens=1500, temperature=0.1,
                                              response_format={"type": "json_object"}, messages=messages)
        return ks.parse(resp.choices[0].message.content or "")
    except Exception as e:
        logger.warning("levels: the AI call failed: %s", type(e).__name__)
        return None


def write(lines: dict, ask=None, need: dict | None = None) -> dict | None:
    """{"zh", "en"} told from the sentences (lines: {"en": [...], "zh": [...]}), or None. A text that fails
    check() is sent back once with the reason; a second failure means no text. `need` is anchors(view)."""
    ask = ask or _ask
    need = need or {"en": (), "zh": ()}
    facts = ("FACTS (English)\n" + "\n".join(lines["en"]) + "\n\nFACTS (Chinese, the same facts)\n" + "\n".join(lines["zh"])).replace("−", "-")
    en = "\n".join(lines["en"])
    allowed, allowed_pct = ks.numbers(en), ks.percents(en)
    facts += '\n\nAnswer with one JSON object that has both keys: {"zh": "...", "en": "..."}'
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": facts}]
    for attempt in (1, 2):
        out = ask(messages)
        if not out:
            return None
        zh, en_text = str(out.get("zh") or "").strip(), str(out.get("en") or "").strip()
        why = check(zh, "zh", allowed, allowed_pct, need["zh"]) or check(en_text, "en", allowed, allowed_pct, need["en"])
        if not why:
            return {"zh": ks.tidy(zh, "zh"), "en": ks.tidy(en_text)}
        logger.info("levels: text refused (attempt %d): %s", attempt, why)
        messages = messages[:2] + [
            {"role": "assistant", "content": json.dumps({"zh": zh, "en": en_text}, ensure_ascii=False)},
            {"role": "user", "content": f"That answer cannot be shown: {why}. Write it again and follow every rule."}]
    return None


def story(s: dict, lang: str = "en", ask=None) -> dict:
    """What POST /api/admin/quant/levels/explain answers: the AI's explanation of the levels of the series `s`
    in the language asked for, or "text": None when it gave nothing that may be shown."""
    v = view(s)
    key = (V, v["inst"], v["interval"], v["stamp"], bool(v.get("pooled")))
    now = time.time()
    with _lock:
        hit = _kept.get(key)
    if hit and now - hit[0] < (KEEP if hit[1]["text"] else KEEP_PARTIAL):
        kept = hit[1]
    else:
        lines = {"en": sentences(v, "en"), "zh": sentences(v, "zh")}
        kept = {"lines": lines, "text": write(lines, ask, anchors(v))}
        with _lock:
            if len(_kept) > 200:
                _kept.clear()
            _kept[key] = (now, kept)
    part = "zh" if lang == "zh" else "en"
    return {"inst": v["inst"], "interval": v["interval"], "stamp": v["stamp"], "lang": part,
            "text": kept["text"][part] if kept["text"] else None}
