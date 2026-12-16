"""
News sentiment router — /api/news/{symbol}

Fetch Chinese A-share news from multiple sources, run keyword-based sentiment
analysis instantly, then call Claude for deeper per-item analysis.
Results cached 30 min; AI results cached 2 hours.
"""

from fastapi import APIRouter, HTTPException, Query
from typing import Optional
import akshare as ak
import requests
import json
import re
import time
import logging
import hashlib
import os
import threading
import xml.etree.ElementTree as ET

from services import news_gist
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
from concurrent.futures import ThreadPoolExecutor, as_completed

logger = logging.getLogger("news")
router = APIRouter()

# ── Caches ────────────────────────────────────────────────────────────────────
_result_cache: dict = {}   # symbol -> (ts, response_dict)
_ai_cache: dict = {}       # md5(title) -> (ts, ai_dict)
_name_cache: dict = {}     # code -> stock_name
_RESULT_TTL = 1800         # 30 min
_AI_TTL = 7200             # 2 hours
_AI_PER_HOUR = 400         # AI calls per hour from news pages, site-wide (each new stock or headline costs one)
_ai_calls: list = []
_ai_calls_lock = threading.Lock()


def _ai_budget_ok() -> bool:
    """Whether a news page may make another AI call this hour; past the cap it shows the keyword result."""
    now = time.time()
    with _ai_calls_lock:
        _ai_calls[:] = [t for t in _ai_calls if now - t < 3600]
        if len(_ai_calls) >= _AI_PER_HOUR:
            return False
        _ai_calls.append(now)
        return True

# ── Sentiment keywords ────────────────────────────────────────────────────────
_POS_KW = [
    "涨停", "业绩超预期", "利好", "增持", "回购", "突破", "创新高",
    "合作", "中标", "超预期", "大涨", "获批", "重大合同", "业绩增长",
    "分红", "高送转", "扭亏", "上调", "加仓", "战略合作",
]
_NEG_KW = [
    "跌停", "亏损", "利空", "减持", "调查", "违规", "退市风险",
    "下调", "业绩下滑", "暴跌", "处罚", "诉讼", "风险提示",
    "业绩预亏", "商誉减值", "被立案", "债务违约", "流动性危机",
]

SINA_HEADERS = {
    "Referer": "https://finance.sina.com.cn",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_stock_name(code: str) -> str:
    if code in _name_cache:
        return _name_cache[code]
    from services.stock_service import tencent_quotes
    q = tencent_quotes([code], timeout=3).get(code)
    if q and len(q["name"]) > 1:
        _name_cache[code] = q["name"]
        return q["name"]
    return code


def _keyword_sentiment(text: str) -> dict:
    pos = sum(1 for kw in _POS_KW if kw in text)
    neg = sum(1 for kw in _NEG_KW if kw in text)
    total = pos + neg
    if total == 0:
        return {"label": "neutral", "score": 0.0}
    score = round((pos - neg) / (pos + neg), 3)
    label = "positive" if score > 0.1 else "negative" if score < -0.1 else "neutral"
    return {"label": label, "score": score}


def _ai_sentiment(title: str, content: str = "") -> dict | None:
    """DeepSeek's reading of one headline (sentiment, impact, a short summary and reason), cached per
    title for 2h. None when there is no key, the hourly budget is spent or the call fails, so the
    caller falls back to the keyword reading (it used to return "neutral", which hid the keywords)."""
    cache_key = hashlib.md5(title.encode("utf-8", errors="ignore")).hexdigest()
    now = time.time()
    if cache_key in _ai_cache:
        ts, result = _ai_cache[cache_key]
        if now - ts < _AI_TTL:
            return result
    key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not key or not _ai_budget_ok():
        return None
    try:
        from openai import OpenAI
        client = OpenAI(api_key=key, base_url="https://api.deepseek.com", timeout=20, max_retries=0)
        input_text = title + ("\n" + content[:400] if content else "")
        resp = client.chat.completions.create(
            model="deepseek-chat", max_tokens=200, temperature=0.2,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": (
                    "你是A股投资分析师。分析以下新闻对相关股票的影响，"
                    "只返回合法JSON，不要任何其他文字：\n"
                    '{"sentiment":"positive/neutral/negative",'
                    '"impact":"high/medium/low",'
                    '"summary":"一句话总结(15字以内)",'
                    '"reason":"简短理由(25字以内)"}'
                )},
                {"role": "user", "content": input_text},
            ],
        )
        raw = ((resp.choices[0].message.content if resp and resp.choices else "") or "").strip()
        if "```" in raw:
            raw = raw.split("```")[1].removeprefix("json").strip()
        result = json.loads(raw)
        for k in ("sentiment", "impact", "summary", "reason"):
            result.setdefault(k, "")
        if result.get("sentiment") not in ("positive", "neutral", "negative"):
            result["sentiment"] = "neutral"
        if result.get("impact") not in ("high", "medium", "low"):
            result["impact"] = "low"
    except Exception as exc:
        logger.debug("AI news sentiment failed for '%s': %s", title[:40], exc)
        return None
    _ai_cache[cache_key] = (now, result)
    return result


def _ai_sentiments(items: list, limit: int = 8, deadline: float = 10.0) -> dict:
    """AI readings for the first `limit` headlines, fetched in parallel and waited on for at most
    `deadline` seconds: {index: reading}. Headlines without one keep their keyword reading."""
    out: dict = {}
    todo = list(enumerate(items[:limit]))
    if not todo:
        return out
    pool = ThreadPoolExecutor(max_workers=min(8, len(todo)))
    futs = {pool.submit(_ai_sentiment, it["title"], it.get("content", "")): i for i, it in todo}
    try:
        for f in as_completed(futs, timeout=deadline):
            try:
                r = f.result()
            except Exception:
                r = None
            if r:
                out[futs[f]] = r
    except Exception:
        pass                       # past the deadline: the rest stay on keywords (and fill the cache for next time)
    pool.shutdown(wait=False)
    return out


_SUMMARY_LANG = {"en": "English", "ja": "Japanese", "ko": "Korean", "fr": "French"}


def _looks_chinese(text: str, lang: str) -> bool:
    han = sum(1 for c in text if "\u4e00" <= c <= "\u9fff")
    if lang == "ja":
        kana = sum(1 for c in text if "\u3040" <= c <= "\u30ff")
        return han > 6 and kana == 0
    return han > max(4, len(text) // 5)


def _ai_overall_summary(stock_name: str, headlines: list[str], lang: str = "zh") -> str:
    """One-sentence overall sentiment summary via DeepSeek (same provider as the AI teacher). "" on any failure."""
    key = os.environ.get("DEEPSEEK_API_KEY", "")
    if not key or not headlines:
        logger.warning("AI summary skipped: key set=%s headlines=%d", bool(key), len(headlines))
        return ""
    if not _ai_budget_ok():
        return ""
    try:
        from openai import OpenAI
        client = OpenAI(api_key=key, base_url="https://api.deepseek.com", timeout=75, max_retries=0)
        joined = "\n".join(f"- {h}" for h in headlines[:10])
        if lang == "zh":
            system = "你是投资分析师，请用一句话总结以下新闻对该股票的整体舆情影响（30字以内）："
            user = f"股票：{stock_name}\n新闻标题：\n{joined}"
        else:
            system = (f"You are an equity analyst. In ONE sentence (max 30 words), written in "
                      f"{_SUMMARY_LANG.get(lang, 'English')}, summarise how the following headlines are likely "
                      "to affect sentiment around this stock. The headlines may be in another language. No preamble.")
            lang_name = _SUMMARY_LANG.get(lang, "English")
            user = (f"Stock: {stock_name}\nHeadlines:\n{joined}\n\n"
                    f"Reply with one sentence in {lang_name} only. Do not reply in Chinese.")
        resp = client.chat.completions.create(
            model="deepseek-chat", max_tokens=120,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        text = (resp.choices[0].message.content or "").strip()
        # Chinese headlines sometimes pull the answer into Chinese; Japanese legitimately uses kanji,
        # so only reject when there is no kana at all.
        if lang != "zh" and _looks_chinese(text, lang):
            logger.warning("AI summary came back in Chinese for lang=%s; dropped", lang)
            return ""
        return text
    except Exception as exc:
        logger.warning("AI summary failed (%s): %s", type(exc).__name__, str(exc)[:200])
        return ""


def _count_summary(overall: dict, lang: str) -> str:
    """Instant wording from the sentiment counts, used until the AI sentence is ready."""
    pos, neg = overall.get("positive_count", 0), overall.get("negative_count", 0)
    total = pos + neg + overall.get("neutral_count", 0)
    if not total:
        return ""
    tone = "pos" if pos > neg else "neg" if neg > pos else "neu"
    words = {
        "zh": {"pos": f"整体舆情偏正面，共{total}条新闻，正面{pos}条", "neg": f"整体舆情偏负面，共{total}条新闻，负面{neg}条", "neu": f"整体舆情中性，共{total}条新闻"},
        "en": {"pos": f"Coverage leans positive: {pos} of {total} headlines are positive.", "neg": f"Coverage leans negative: {neg} of {total} headlines are negative.", "neu": f"Coverage is neutral across {total} headlines."},
        "ja": {"pos": f"全体的にポジティブ寄り：{total}件中{pos}件がポジティブ。", "neg": f"全体的にネガティブ寄り：{total}件中{neg}件がネガティブ。", "neu": f"全体的に中立：ニュース{total}件。"},
        "ko": {"pos": f"전반적으로 긍정적: 뉴스 {total}건 중 {pos}건이 긍정.", "neg": f"전반적으로 부정적: 뉴스 {total}건 중 {neg}건이 부정.", "neu": f"전반적으로 중립: 뉴스 {total}건."},
        "fr": {"pos": f"Tonalité plutôt positive : {pos} titres positifs sur {total}.", "neg": f"Tonalité plutôt négative : {neg} titres négatifs sur {total}.", "neu": f"Tonalité neutre sur {total} titres."},
    }
    return words.get(lang, words["en"])[tone]


_summary_inflight: set = set()


def _localized_news(resp: dict, lang: str) -> dict:
    """The cached response with the overall summary in the reader's language. A missing
    translation is generated in the background; until then the count-based sentence is shown."""
    sums = resp.setdefault("_sums", {})
    text = sums.get(lang)
    if text is None:
        base = resp.get("_base_lang")
        if base == lang and resp["overall"].get("ai_summary"):
            text = resp["overall"]["ai_summary"]
        else:
            text = _count_summary(resp["overall"], lang)
            key = (id(resp), lang)
            titles = [n["title"] for n in resp.get("news", [])]
            if titles and key not in _summary_inflight:
                _summary_inflight.add(key)

                def _fill(r=resp, lg=lang, name=resp.get("stock_name") or resp.get("symbol"), t=titles, k=key):
                    try:
                        out = _ai_overall_summary(name, t, lg)
                        if out:
                            r["_sums"][lg] = out
                    finally:
                        _summary_inflight.discard(k)

                import threading as _th
                _th.Thread(target=_fill, daemon=True, name="news-summary-l10n").start()
    out = {k: v for k, v in resp.items() if not k.startswith("_")}
    out["overall"] = {**resp["overall"], "ai_summary": text}
    return out


# ── News source fetchers ──────────────────────────────────────────────────────

def _fetch_em_news(symbol: str) -> list[dict]:
    """东方财富 stock_news_em（主力中文来源）."""
    try:
        df = ak.stock_news_em(symbol=symbol)
        if df is None or df.empty:
            return []
        rows = []
        for _, row in df.head(20).iterrows():
            title = str(row.get("新闻标题", row.get("title", ""))).strip()
            if not title or title == "nan":
                continue
            rows.append({
                "title": title,
                "content": str(row.get("新闻内容", row.get("content", "")))[:500],
                "source": str(row.get("文章来源", "东方财富")).strip(),
                "time": str(row.get("发布时间", row.get("time", ""))).strip(),
                "url": str(row.get("新闻链接", row.get("url", ""))).strip(),
                "lang": "zh",
            })
        logger.info("stock_news_em returned %d items for %s", len(rows), symbol)
        return rows
    except Exception as exc:
        logger.warning("stock_news_em failed for %s: %s", symbol, exc)
        return []


def _fetch_cls_alerts(symbol: str) -> list[dict]:
    """财联社快讯（备用中文来源）."""
    try:
        df = ak.stock_zh_a_alerts_cls(symbol=symbol)
        if df is None or df.empty:
            return []
        rows = []
        for _, row in df.head(15).iterrows():
            title = str(row.get("标题", row.get("title", ""))).strip()
            if not title or title == "nan":
                continue
            rows.append({
                "title": title,
                "content": str(row.get("内容", ""))[:300],
                "source": "财联社",
                "time": str(row.get("时间", row.get("time", ""))).strip(),
                "url": str(row.get("链接", row.get("url", ""))).strip(),
                "lang": "zh",
            })
        logger.info("cls_alerts returned %d items for %s", len(rows), symbol)
        return rows
    except Exception as exc:
        logger.warning("stock_zh_a_alerts_cls failed for %s: %s", symbol, exc)
        return []


def _fetch_yahoo_rss(symbol: str) -> list[dict]:
    """Yahoo Finance RSS — English, best-effort."""
    suffix = ".SS" if symbol.startswith(("60", "68")) else ".SZ"
    ticker = symbol + suffix
    url = (
        f"https://feeds.finance.yahoo.com/rss/2.0/headline"
        f"?s={ticker}&region=US&lang=en-US"
    )
    try:
        r = requests.get(url, timeout=10, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code != 200:
            return []
        root = ET.fromstring(r.text)
        items = root.findall(".//item")
        rows = []
        for item in items[:8]:
            title = (item.findtext("title") or "").strip()
            if not title:
                continue
            rows.append({
                "title": title,
                "content": (item.findtext("description") or "")[:300].strip(),
                "source": "Yahoo Finance",
                "time": (item.findtext("pubDate") or "").strip(),
                "url": (item.findtext("link") or "").strip(),
                "lang": "en",
            })
        logger.info("Yahoo RSS returned %d items for %s", len(rows), symbol)
        return rows
    except Exception as exc:
        logger.debug("Yahoo RSS failed for %s: %s", symbol, exc)
        return []


# ── Global news sources & cache ───────────────────────────────────────────────

_global_cache: dict = {}   # 'global' -> (ts, data)
_GLOBAL_TTL = 1800         # 30 min

_RSS_SOURCES = [
    ('Reuters Business',  'https://feeds.reuters.com/reuters/businessNews',           'en'),
    ('Yahoo Finance',     'https://finance.yahoo.com/news/rssindex',                  'en'),
    ('MarketWatch',       'https://feeds.marketwatch.com/marketwatch/topstories',     'en'),
    ('CNBC',              'https://www.cnbc.com/id/100003114/device/rss/rss.html',    'en'),
    ('BBC Business',      'https://feeds.bbci.co.uk/news/business/rss.xml',           'en'),
    ('Guardian Business', 'https://www.theguardian.com/uk/business/rss',              'en'),
]

_CAT_KW = {
    'market':  ['stock', 'market', 'shares', 'equity', 'rally', 'selloff', 'index', 'dow', 'nasdaq',
                 's&p', '股市', '涨', '跌', '大盘', '沪深', '指数'],
    'economy': ['economy', 'gdp', 'inflation', 'fed', 'interest rate', 'jobs', 'unemployment',
                 'trade', 'tariff', '经济', 'gdp', '通胀', '美联储', '利率', '就业', '贸易'],
    'company': ['earnings', 'revenue', 'profit', 'ceo', 'merger', 'acquisition', 'ipo', 'quarterly',
                 '财报', '营收', '利润', '并购', '上市'],
    'crypto':  ['bitcoin', 'crypto', 'ethereum', 'blockchain', 'defi', 'nft', 'binance',
                 '比特币', '加密', '以太坊', '区块链'],
}


def _classify(text: str) -> str:
    low = text.lower()
    for cat, kws in _CAT_KW.items():
        if any(kw in low for kw in kws):
            return cat
    return 'market'


_BJ = timezone(timedelta(hours=8))


def _bj_iso(dt: Optional[datetime] = None) -> str:
    """Beijing time with an explicit +08:00 offset, so every feed sorts and parses the same way.
    Naive datetimes are server-local, and the server runs in Asia/Shanghai."""
    dt = dt or datetime.now(_BJ)
    dt = dt.replace(tzinfo=_BJ) if dt.tzinfo is None else dt.astimezone(_BJ)
    return dt.isoformat(timespec='seconds')


def _rss_time_to_iso(s: str) -> str:
    if not s:
        return _bj_iso()
    try:
        import email.utils
        return _bj_iso(email.utils.parsedate_to_datetime(s))
    except Exception:
        return s


def _fetch_rss_source(name: str, url: str, lang: str, limit: int = 10) -> list[dict]:
    try:
        import feedparser
        feed = feedparser.parse(url)
        items = []
        for entry in feed.entries[:limit]:
            title = (entry.get('title') or '').strip()
            if not title:
                continue
            raw_summary = entry.get('summary') or entry.get('description') or ''
            summary = re.sub(r'<[^>]+>', '', raw_summary).strip()[:300]
            pub_iso = _rss_time_to_iso(entry.get('published') or entry.get('updated') or '')
            items.append({
                'title': title,
                'summary': summary,
                'source': name,
                'published_at': pub_iso,
                'url': (entry.get('link') or '').strip(),
                'lang': lang,
                'category': _classify(title + ' ' + summary),
            })
        return items
    except Exception as exc:
        logger.warning("RSS fetch failed [%s]: %s", name, exc)
        return []


# Sina's roll feed (feed.mix.sina.com.cn, pageid 153): the channel ids 2513 and 2514 this code used to read now give
# entertainment (ent.sina.com.cn film stories) and military news from 2023 (mil.news.sina.com.cn), which the pages
# showed as finance and "breaking" news (found 2026-12-15). Finance channels checked the same day, all items on
# finance.sina.com.cn and from the last hours: 2516 财经, 2517 股市, 2518 美股 / global markets. Whatever a channel
# turns into later, only finance.sina.com.cn articles of the last few days are kept.
_SINA_ROLL = 'https://feed.mix.sina.com.cn/api/roll/get'
SINA_GLOBAL_LID, SINA_STOCKS_LID, SINA_FINANCE_LID = 2518, 2517, 2516
_SINA_MAX_AGE = 3 * 86400


def _sina_published(item: dict, now: float) -> Optional[int]:
    """When a roll item was published (its mtime, else ctime), or None unless it is a finance.sina.com.cn article
    first published within the last few days."""
    host = (urlparse((item.get('url') or '').strip()).hostname or '').lower()
    if host != 'finance.sina.com.cn' and not host.endswith('.finance.sina.com.cn'):
        return None
    stamps = {}
    for k in ('mtime', 'ctime'):
        try:
            stamps[k] = int(item.get(k))
        except (TypeError, ValueError):
            pass
    if not stamps or now - min(stamps.values()) > _SINA_MAX_AGE or max(stamps.values()) > now + 3600:
        return None
    return stamps.get('mtime', stamps.get('ctime'))


def _sina_roll(lid: int, num: int, source: str, classify) -> list[dict]:
    """One Sina finance channel as news items (finance articles of the last few days only)."""
    try:
        r = requests.get(_SINA_ROLL, params={'pageid': 153, 'lid': lid, 'k': '', 'num': num, 'page': 1},
                         headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'https://finance.sina.com.cn'}, timeout=8)
        items_raw = (r.json().get('result') or {}).get('data') or []
    except Exception as exc:
        logger.warning("Sina roll lid=%s failed: %s", lid, exc)
        return []
    now = time.time()
    result = []
    for item in items_raw:
        title = (item.get('title') or '').strip()
        published = _sina_published(item, now)
        if not title or published is None:
            continue
        result.append({
            'title': title,
            'summary': (item.get('intro') or '')[:300],
            'source': source,
            'published_at': _bj_iso(datetime.fromtimestamp(published, _BJ)),
            'url': (item.get('url') or '').strip(),
            'lang': 'cn',
            'category': classify(title),
        })
    dropped = len(items_raw) - len(result)
    if dropped:
        logger.info("Sina roll lid=%s: kept %d, dropped %d (not finance.sina.com.cn or too old)", lid, len(result), dropped)
    return result


def _fetch_sina_global(limit: int = 15) -> list[dict]:
    return _sina_roll(SINA_GLOBAL_LID, limit, '新浪财经', _classify)


@router.get('/global')
def get_global_news(
    lang:     Optional[str] = Query('all', description='all / cn / en'),
    category: Optional[str] = Query('all', description='all / market / economy / company / crypto'),
):
    """Aggregate global financial news from RSS + Sina Finance. Cached 30 min."""
    now = time.time()
    ck = 'global'

    if ck not in _global_cache or now - _global_cache[ck][0] >= _GLOBAL_TTL:
        all_items: list[dict] = []
        with ThreadPoolExecutor(max_workers=6) as ex:
            futures = [ex.submit(_fetch_rss_source, name, url, lg) for name, url, lg in _RSS_SOURCES]
            futures.append(ex.submit(_fetch_sina_global, 15))
            for f in as_completed(futures):
                try:
                    all_items.extend(f.result())
                except Exception:
                    pass

        all_items.sort(key=lambda x: x.get('published_at', ''), reverse=True)
        payload = {
            'items': all_items,
            'total': len(all_items),
            'updated_at': datetime.utcnow().isoformat() + 'Z',
            'sources': sorted({i['source'] for i in all_items}),
        }
        _global_cache[ck] = (now, payload)
    else:
        payload = _global_cache[ck][1]

    items = payload['items']
    if lang and lang != 'all':
        items = [i for i in items if i['lang'] == lang]
    if category and category != 'all':
        items = [i for i in items if i['category'] == category]
    # The source's own lead stays on the server (as on /daily): only headline, link and metadata go out
    items = [{k: v for k, v in i.items() if k != 'summary'} for i in items]

    return {**payload, 'items': items, 'count': len(items)}


# ── Daily market news (A-share focused, richer Chinese sources) ───────────────

_daily_cache: dict = {}
_DAILY_TTL = 1200  # 20 min

# 5 categories for the daily page
_DAILY_CAT_KW = {
    'macro':    ['央行', '货币政策', '财政政策', '降准', '降息', '加息', 'gdp', 'cpi', 'ppi',
                 '宏观', '政策', '进出口', '汇率', '通胀', '就业', '财政',
                 'fed', 'interest rate', 'inflation', 'tariff', 'trade war'],
    'company':  ['营收', '利润', '财报', '并购', '重组', '增发', '回购', '分红', '高管',
                 '董事长', 'ceo', '任命', '公告', '业绩', '收购',
                 'earnings', 'revenue', 'profit', 'merger', 'acquisition', 'ipo'],
    'industry': ['行业', '板块', '芯片', '新能源', '医药', '房地产', '银行', '券商',
                 '汽车', '消费', '军工', '能源', '互联网', '半导体',
                 'sector', 'industry', 'tech', 'energy', 'semiconductor'],
    'breaking': ['突发', '紧急', '重大', '危机', '暴跌', '熔断', '违约', '制裁', '战争',
                 'breaking', 'urgent', 'crash', 'crisis', 'war', 'sanctions'],
}


def _classify_daily(text: str) -> str:
    low = text.lower()
    for cat, kws in _DAILY_CAT_KW.items():
        if any(kw in low for kw in kws):
            return cat
    return 'market'


def _fetch_em_market_flash() -> list[dict]:
    """新浪财经要闻（财经频道 lid=2516）."""
    return _sina_roll(SINA_FINANCE_LID, 20, '新浪财经要闻', _classify_daily)


def _fetch_sina_cn_stock() -> list[dict]:
    """新浪财经股市频道（lid=2517：A股、港股、美股）."""
    return _sina_roll(SINA_STOCKS_LID, 20, '新浪股市', _classify_daily)


def _fetch_eastmoney_market() -> list[dict]:
    """东方财富市场要闻（独立数据源）."""
    try:
        r = requests.get(
            'https://np-listapi.eastmoney.com/comm/web/getListInfo',
            params={
                'client': 'web', 'type': '1',
                'mTypeAndCode': '99|99',
                'pageSize': '20', 'pageIndex': '1',
            },
            headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                'Referer': 'https://www.eastmoney.com',
                'Origin': 'https://www.eastmoney.com',
            },
            timeout=8,
        )
        data = r.json()
        items_raw = (data.get('data') or {}).get('list') or []
        result = []
        for item in items_raw:
            title = (item.get('title') or '').strip()
            if not title:
                continue
            content = re.sub(r'<[^>]+>', '', item.get('digest') or item.get('content') or '').strip()[:300]
            pub_str = item.get('showTime') or item.get('pub_date') or ''
            try:
                pub_iso = _bj_iso(datetime.strptime(pub_str, '%Y-%m-%d %H:%M:%S'))
            except Exception:
                pub_iso = _bj_iso()
            result.append({
                'title': title,
                'summary': content,
                'source': '东方财富',
                'published_at': pub_iso,
                'url': (item.get('url') or item.get('Art_Url') or '').strip(),
                'lang': 'cn',
                'category': _classify_daily(title + ' ' + content),
            })
        logger.info("Eastmoney market news returned %d items", len(result))
        return result
    except Exception as exc:
        logger.warning("Eastmoney market news fetch failed: %s", exc)
        return []


# ── Deduplication ─────────────────────────────────────────────────────────────

def _titles_similar(t1: str, t2: str, threshold: float = 0.55) -> bool:
    """
    Token-overlap similarity: true when two titles likely report the same event.
    Works for both Chinese (character n-grams) and English (words).
    """
    # Fast exact-prefix check first
    if t1[:25].lower() == t2[:25].lower():
        return True
    a = set(re.findall(r'[\w\u4e00-\u9fa5]{2,}', t1.lower()))
    b = set(re.findall(r'[\w\u4e00-\u9fa5]{2,}', t2.lower()))
    if not a or not b:
        return False
    return len(a & b) / min(len(a), len(b)) >= threshold


def _deduplicate_news(items: list[dict]) -> list[dict]:
    """
    Remove near-duplicate items.
    Keeps the first occurrence (highest-priority source after time-sort).
    O(n²) but fine for ~200 items.
    """
    kept: list[dict] = []
    for item in items:
        title = item['title']
        if not any(_titles_similar(title, k['title']) for k in kept):
            kept.append(item)
    return kept


def _public(items: list, ui: Optional[str], bank: bool = False) -> tuple[list, int]:
    """Copies for the client: AI 速读 in the reader's language attached, the source's own lead
    removed (it is only the model's input; republishing it is what got summaries taken down)."""
    out = [dict(i) for i in items]
    pending = news_gist.attach(out, ui, bank=bank)
    for i in out:
        i.pop('summary', None)
    return out, pending


@router.get('/daily')
def get_daily_market_news(
    lang:     Optional[str] = Query('all', description='all / cn / en'),
    category: Optional[str] = Query('all', description='all / market / macro / company / industry / breaking'),
    ui:       Optional[str] = Query(None, description='reader language for AI 速读: zh / en / ja / ko / fr'),
):
    """
    Aggregate daily major market news from CLS flash, Sina Finance + RSS sources.
    Cached 20 min. Categories: market / macro / company / industry / breaking.
    """
    now = time.time()
    if 'daily' not in _daily_cache or now - _daily_cache['daily'][0] >= _DAILY_TTL:
        all_items: list[dict] = []
        with ThreadPoolExecutor(max_workers=12) as ex:
            futures = [ex.submit(_fetch_rss_source, name, url, lg) for name, url, lg in _RSS_SOURCES]
            futures.append(ex.submit(_fetch_sina_global, 20))
            futures.append(ex.submit(_fetch_sina_cn_stock))
            futures.append(ex.submit(_fetch_em_market_flash))
            futures.append(ex.submit(_fetch_eastmoney_market))
            for f in as_completed(futures):
                try:
                    items = f.result()
                    # re-classify with daily categories
                    for item in items:
                        item['category'] = _classify_daily(
                            item.get('title', '') + ' ' + item.get('summary', '')
                        )
                    all_items.extend(items)
                except Exception:
                    pass

        # Sort by time first so we keep the earliest/canonical version on dedup
        all_items.sort(key=lambda x: x.get('published_at', ''), reverse=True)
        deduped = _deduplicate_news(all_items)

        payload = {
            'items': deduped,
            'total': len(deduped),
            'updated_at': datetime.utcnow().isoformat() + 'Z',
            'sources': sorted({i['source'] for i in deduped}),
        }
        _daily_cache['daily'] = (now, payload)
    else:
        payload = _daily_cache['daily'][1]

    items = payload['items']
    if lang and lang != 'all':
        items = [i for i in items if i.get('lang') == lang]
    if category and category != 'all':
        items = [i for i in items if i.get('category') == category]

    items, pending = _public(items, ui)
    return {**payload, 'items': items, 'count': len(items), 'ai_pending': pending}


# ── Bank views (investment bank opinion aggregator) ───────────────────────────
#
# Pulls from the same public RSS/API sources as daily news, then filters to
# articles that (a) mention a named investment bank AND (b) contain
# view/opinion/rating language.  No proprietary research platforms accessed.

_BANKS = [
    {'en': 'Goldman Sachs',   'zh': '高盛',       'kw': ['goldman sachs', 'goldman', '高盛']},
    {'en': 'JPMorgan',        'zh': '摩根大通',   'kw': ['jpmorgan', 'jp morgan', 'j.p. morgan', 'jamie dimon', '摩根大通']},
    {'en': 'Morgan Stanley',  'zh': '摩根士丹利', 'kw': ['morgan stanley', '摩根士丹利']},
    {'en': 'Bank of America', 'zh': '美银美林',   'kw': ['bank of america', 'bofa', 'merrill lynch', '美银']},
    {'en': 'Citi',            'zh': '花旗',       'kw': ['citigroup', 'citibank', '花旗']},
    {'en': 'UBS',             'zh': '瑞银',       'kw': ['ubs', '瑞银']},
    {'en': 'Barclays',        'zh': '巴克莱',     'kw': ['barclays', '巴克莱']},
    {'en': 'Deutsche Bank',   'zh': '德意志银行', 'kw': ['deutsche bank', '德意志银行']},
    {'en': 'HSBC',            'zh': '汇丰',       'kw': ['hsbc', '汇丰']},
    {'en': 'Nomura',          'zh': '野村',       'kw': ['nomura', '野村']},
    {'en': 'BlackRock',       'zh': '贝莱德',     'kw': ['blackrock', '贝莱德']},
    {'en': 'Wells Fargo',     'zh': '富国银行',   'kw': ['wells fargo', '富国银行']},
]

# Per-ticker Yahoo Finance RSS — bypasses the blocked generic yahoo/reuters domains
# News fetched for a bank's own ticker is by definition about that bank
_BANK_TICKERS = [
    {'en': 'Goldman Sachs',   'zh': '高盛',       'ticker': 'GS'},
    {'en': 'JPMorgan',        'zh': '摩根大通',   'ticker': 'JPM'},
    {'en': 'Morgan Stanley',  'zh': '摩根士丹利', 'ticker': 'MS'},
    {'en': 'Bank of America', 'zh': '美银美林',   'ticker': 'BAC'},
    {'en': 'Citi',            'zh': '花旗',       'ticker': 'C'},
    {'en': 'UBS',             'zh': '瑞银',       'ticker': 'UBS'},
    {'en': 'Barclays',        'zh': '巴克莱',     'ticker': 'BARC.L'},
    {'en': 'Deutsche Bank',   'zh': '德意志银行', 'ticker': 'DB'},
    {'en': 'HSBC',            'zh': '汇丰',       'ticker': 'HSBC'},
    {'en': 'Nomura',          'zh': '野村',       'ticker': 'NMR'},
    {'en': 'BlackRock',       'zh': '贝莱德',     'ticker': 'BLK'},
    {'en': 'Wells Fargo',     'zh': '富国银行',   'ticker': 'WFC'},
]

# Keywords that signal a view/opinion rather than a passing mention
_VIEW_KW = [
    'upgrade', 'downgrade', 'outperform', 'underperform',
    'overweight', 'underweight', 'buy rating', 'sell rating',
    'target price', 'price target', 'raises target', 'cuts target', 'lifts target',
    'bullish', 'bearish', 'sees ', 'forecasts', 'expects ', 'warns ',
    'recommends', 'outlook', 'strategy note', 'research note', 'earnings estimate',
    '评级', '目标价', '目标股价', '上调', '下调',
    '买入评级', '卖出评级', '增持', '减持', '看多', '看空',
    '预测', '展望', '认为', '预期',
]

_BANK_ACTION_KW = {
    'rating':   ['upgrade', 'downgrade', 'outperform', 'underperform',
                 'overweight', 'underweight', 'buy rating', 'sell rating',
                 '评级', '上调评级', '下调评级', '增持', '减持'],
    'target':   ['target price', 'price target', 'raises target', 'cuts target', 'lifts target',
                 '目标价', '目标股价', '上调目标', '下调目标'],
    'macro':    ['gdp', 'inflation', 'interest rate', 'fed', 'recession',
                 'growth forecast', 'earnings estimate',
                 '宏观', '通胀', '利率', '经济', '美联储'],
    'strategy': ['bullish', 'bearish', 'strategy', 'outlook', 'recommends', 'allocation',
                 '看多', '看空', '策略', '展望', '配置'],
}


def _fetch_bank_ticker_news(bank_en: str, bank_zh: str, ticker: str) -> list[dict]:
    """
    Fetch Yahoo Finance per-ticker RSS for one bank stock.
    Articles about the bank's own ticker are naturally about that bank's actions/views.
    This endpoint works even when the generic yahoo.com domain is blocked on the server.
    """
    url = (
        f'https://feeds.finance.yahoo.com/rss/2.0/headline'
        f'?s={ticker}&region=US&lang=en-US'
    )
    try:
        r = requests.get(url, timeout=10, headers={'User-Agent': 'Mozilla/5.0'})
        if r.status_code != 200:
            return []
        root = ET.fromstring(r.text)
        result = []
        for item in root.findall('.//item')[:15]:
            title = (item.findtext('title') or '').strip()
            if not title:
                continue
            pub_raw = (item.findtext('pubDate') or '').strip()
            try:
                import email.utils as _eu
                pub_iso = _bj_iso(_eu.parsedate_to_datetime(pub_raw))
            except Exception:
                pub_iso = _bj_iso()
            search = title.lower()
            # Detect additional banks mentioned in title
            extra_en, extra_zh = _detect_banks(search)
            banks_en = list({bank_en} | set(extra_en))
            banks_zh = list({bank_zh} | set(extra_zh))
            result.append({
                'title':        title,
                'summary':      (item.findtext('description') or '')[:300].strip(),
                'source':       'Yahoo Finance',
                'published_at': pub_iso,
                'url':          (item.findtext('link') or '').strip(),
                'lang':         'en',
                'banks':        banks_en,
                'banks_zh':     banks_zh,
                'action_type':  _detect_bank_action(search),
            })
        logger.info("Bank ticker RSS [%s/%s]: %d items", ticker, bank_en, len(result))
        return result
    except Exception as exc:
        logger.warning("Bank ticker RSS failed [%s/%s]: %s", ticker, bank_en, exc)
        return []


def _detect_banks(text: str) -> tuple[list[str], list[str]]:
    """Return (names_en, names_zh) of investment banks mentioned in text."""
    low = text.lower()
    names_en: list[str] = []
    names_zh: list[str] = []
    for bank in _BANKS:
        for kw in bank['kw']:
            is_chinese = bool(re.search(r'[\u4e00-\u9fa5]', kw))
            found = (kw in low) if is_chinese else bool(re.search(r'\b' + re.escape(kw) + r'\b', low))
            if found:
                names_en.append(bank['en'])
                names_zh.append(bank['zh'])
                break
    return names_en, names_zh


def _detect_bank_action(text: str) -> str:
    low = text.lower()
    for action, kws in _BANK_ACTION_KW.items():
        if any(kw in low for kw in kws):
            return action
    return 'outlook'


_bank_views_cache: dict = {}
_BANK_VIEWS_TTL = 1200  # 20 min

def _build_bank_views() -> None:
    """Fetch, filter and summarise bank-view articles into _bank_views_cache (slow: ~5s)."""
    now = time.time()

    # ── Primary: per-ticker Yahoo Finance (reliable, bank-focused by design) ──
    ticker_items: list[dict] = []
    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = [
            ex.submit(_fetch_bank_ticker_news, b['en'], b['zh'], b['ticker'])
            for b in _BANK_TICKERS
        ]
        for f in as_completed(futs):
            try:
                ticker_items.extend(f.result())
            except Exception:
                pass

    # ── Secondary: general pool filtered for bank + view keyword ──
    pool_raw: list[dict] = []
    with ThreadPoolExecutor(max_workers=10) as ex:
        futs2 = [ex.submit(_fetch_rss_source, name, url, lg) for name, url, lg in _RSS_SOURCES]
        futs2 += [
            ex.submit(_fetch_sina_global, 20),
            ex.submit(_fetch_em_market_flash),
            ex.submit(_fetch_eastmoney_market),
        ]
        for f in as_completed(futs2):
            try:
                pool_raw.extend(f.result())
            except Exception:
                pass

    pool_filtered: list[dict] = []
    for item in pool_raw:
        search = (item.get('title', '') + ' ' + item.get('summary', '')).lower()
        names_en, names_zh = _detect_banks(search)
        if not names_en:
            continue
        if not any(kw in search for kw in _VIEW_KW):
            continue
        entry = dict(item)
        entry['banks']       = names_en
        entry['banks_zh']    = names_zh
        entry['action_type'] = _detect_bank_action(search)
        pool_filtered.append(entry)

    all_items = ticker_items + pool_filtered
    all_items.sort(key=lambda x: x.get('published_at', ''), reverse=True)
    deduped = _deduplicate_news(all_items)
    all_banks = sorted({b for it in deduped for b in it.get('banks', [])})

    logger.info(
        "bank-views: ticker=%d pool_raw=%d pool_filtered=%d deduped=%d",
        len(ticker_items), len(pool_raw), len(pool_filtered), len(deduped),
    )

    payload = {
        'items':      deduped,
        'total':      len(deduped),
        'updated_at': datetime.utcnow().isoformat() + 'Z',
        'banks':      all_banks,
    }
    _bank_views_cache['bv'] = (now, payload)


_bank_views_lock = threading.Lock()


@router.get('/bank-views')
def get_bank_views(bank: Optional[str] = Query('all'), ui: Optional[str] = Query(None)):
    """
    Aggregate investment bank view articles. Cached 20 min.

    Primary: per-ticker Yahoo Finance RSS for each major bank (GS, JPM, MS…).
    These work even when the generic yahoo.com RSS domain is blocked on the server.
    Secondary: existing RSS/Sina/Eastmoney pool filtered for bank+view keywords.
    No proprietary research platforms accessed.
    """
    # Stale-while-revalidate: only the first request after a restart waits for the ~5s build;
    # an expired cache is served as is while a background thread refreshes it.
    hit = _bank_views_cache.get('bv')
    if hit is None:
        with _bank_views_lock:
            if 'bv' not in _bank_views_cache:
                _build_bank_views()
    elif time.time() - hit[0] >= _BANK_VIEWS_TTL and _bank_views_lock.acquire(blocking=False):
        def _refresh():
            try:
                _build_bank_views()
            except Exception as exc:
                logger.warning("bank views refresh failed: %s", exc)
            finally:
                _bank_views_lock.release()
        threading.Thread(target=_refresh, daemon=True, name="bank-views-refresh").start()
    payload = _bank_views_cache['bv'][1]

    items = payload['items']
    if bank and bank != 'all':
        items = [i for i in items if bank in i.get('banks', [])]

    # Older app builds send no language and showed the Chinese one-liner
    items, pending = _public(items, ui or 'zh', bank=True)
    return {**payload, 'items': items, 'count': len(items), 'ai_pending': pending}


# ── Route ─────────────────────────────────────────────────────────────────────

_POS_KW_EN = [
    "beat estimates", "record high", "strong growth", "raised guidance",
    "buyback", "dividend increase", "upgraded", "outperform", "exceeds",
    "record revenue", "profit surge", "partnership", "acquisition approved",
]
_NEG_KW_EN = [
    "missed estimates", "downgrade", "layoffs", "investigation", "recall",
    "guidance cut", "debt", "loss", "below expectations", "revenue miss",
    "regulatory probe", "underperform", "decline", "warning",
]


def _keyword_sentiment_en(text: str) -> dict:
    text_lower = text.lower()
    pos = sum(1 for kw in _POS_KW_EN if kw in text_lower)
    neg = sum(1 for kw in _NEG_KW_EN if kw in text_lower)
    total = pos + neg
    if total == 0:
        return {"label": "neutral", "score": 0.0}
    score = round((pos - neg) / (pos + neg), 3)
    label = "positive" if score > 0.1 else "negative" if score < -0.1 else "neutral"
    return {"label": label, "score": score}


_NASDAQ_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/126 Safari/537.36",
    "Accept": "application/json",
}
_AGO_RE = re.compile(r"(\d+)\s+(minute|hour|day|week)s?\s+ago", re.I)


def _fetch_nasdaq_symbol_news(symbol: str, limit: int = 40) -> list[dict]:
    """Nasdaq.com articles tagged with `symbol` (rows carry primarysymbol, related_symbols, relative 'ago'
    times). The only per-stock US feed: Yahoo's RSS answers 400 now. Nasdaq takes 1-5 s from the server."""
    try:
        r = requests.get(
            "https://api.nasdaq.com/api/news/topic/articlebysymbol",
            params={"q": f"{symbol.lower()}|stocks", "offset": 0, "limit": limit, "fallback": "true"},
            headers=_NASDAQ_HEADERS, timeout=(5, 15),
        )
        if r.status_code != 200:
            logger.warning("Nasdaq news for %s: HTTP %s", symbol, r.status_code)
            return []
        rows = ((r.json() or {}).get("data") or {}).get("rows") or []
    except Exception as exc:
        logger.warning("Nasdaq news failed for %s: %s", symbol, exc)
        return []
    now = datetime.now(timezone.utc)
    out = []
    for row in rows:
        title = (row.get("title") or "").strip()
        if not title:
            continue
        m = _AGO_RE.search(row.get("ago") or "")
        unit = m.group(2).lower() if m else ""
        if unit in ("minute", "hour"):
            dt = now - timedelta(**{unit + "s": int(m.group(1))})
        else:
            # "3 days ago", "1 week ago" or no "ago": only the day is known. Midnight UTC of Nasdaq's own date
            # stands for "that day, time unknown" (the pages show the day without a made-up time of day).
            try:
                dt = datetime.strptime(row.get("created") or "", "%b %d, %Y").replace(tzinfo=timezone.utc)
            except ValueError:
                day = now - timedelta(**{unit + "s": int(m.group(1))}) if m else now
                dt = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        url = row.get("url") or ""
        out.append({
            "title": title,
            "content": "",
            "source": row.get("publisher") or "Nasdaq",
            # Same RFC 822 shape as the Yahoo RSS items
            "time": dt.strftime("%a, %d %b %Y %H:%M:%S +0000"),
            "url": url if url.startswith("http") else "https://www.nasdaq.com" + url,
            "lang": "en",
            "_related": [x.split("|")[0] for x in row.get("related_symbols") or []],
            "_primary": re.sub(r"[^A-Z0-9]", "", (row.get("primarysymbol") or "").upper()),
        })
    return out


# Extra words that identify a company in headlines (products, brands, former names).
_US_NAME_ALIASES = {
    "AAPL": ["Apple", "iPhone", "iPad", "Mac", "App Store"],
    "MSFT": ["Microsoft", "Azure", "Copilot"],
    "GOOGL": ["Alphabet", "Google", "YouTube", "Waymo", "Gemini"],
    "GOOG": ["Alphabet", "Google", "YouTube", "Waymo", "Gemini"],
    "AMZN": ["Amazon", "AWS"],
    "META": ["Meta", "Facebook", "Instagram", "WhatsApp"],
    "NVDA": ["Nvidia"],
    "TSLA": ["Tesla"],
    "BRK.B": ["Berkshire"],
    "JPM": ["JPMorgan"],
    "AMD": ["AMD"],
    "NFLX": ["Netflix"],
}
_NAME_SUFFIX_RE = re.compile(
    r"[,.]?\s+(Inc|Incorporated|Corp|Corporation|Co|Company|Ltd|Limited|plc|PLC|Holdings?|Group|"
    r"Platforms|Technologies|Technology|Class [A-C]|N\.?V|S\.?A|AG|SE|L\.?P)\.?\b.*$"
)


def _us_name_keywords(symbol: str) -> list[str]:
    words = list(_US_NAME_ALIASES.get(symbol, []))
    try:
        from routers.us_market import us_quotes
        name = (us_quotes([symbol]).get(symbol) or {}).get("name") or ""
    except Exception:
        name = ""
    core = _NAME_SUFFIX_RE.sub("", name).strip(" ,.")
    if len(core) >= 3:
        words.append(core)
    return words


def _relevance(item: dict, symbol: str, keywords: list[str]) -> int:
    """3 = Nasdaq files it under this ticker, or the headline names the company; 2 = summary does;
    1 = tagged with few tickers incl. this one."""
    if item.get("_primary") and item["_primary"] == re.sub(r"[^A-Z0-9]", "", symbol.upper()):
        return 3                                  # (BRK.B may be filed as BRK/B or BRK-B)
    pats = [re.compile(r"\b" + re.escape(symbol) + r"\b")] + [
        re.compile(r"\b" + re.escape(k) + r"(?:'s|’s)?\b", re.I) for k in keywords
    ]
    if any(p.search(item["title"]) for p in pats):
        return 3
    if any(p.search(item.get("content") or "") for p in pats):
        return 2
    rel = item.get("_related")
    if rel and symbol.lower() in rel and len(rel) <= 3:
        return 1
    return 0


_news_pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="us-news")
_nasdaq_cache: dict = {}        # symbol -> (ts, rows)
_NASDAQ_BUDGET = 14.0           # seconds the response waits for Nasdaq (it took 4.3 s on the server; a 2 s wait
                                # answered "no news" for every ticker)
_NAME_LOOKUP_WAIT = 4.0         # the company-name lookup only sharpens relevance: never wait long for it


def _nasdaq_cached(symbol: str) -> list[dict]:
    hit = _nasdaq_cache.get(symbol)
    if hit and time.time() - hit[0] < _RESULT_TTL:
        return hit[1]
    rows = _fetch_nasdaq_symbol_news(symbol)
    if rows:
        _nasdaq_cache[symbol] = (time.time(), rows)
    return rows


def _us_symbol_news(symbol: str, want: int = 15) -> tuple[list[dict], bool]:
    """Nasdaq's articles for one ticker, keeping only items that are actually about it.
    Returns (items, complete). If Nasdaq misses its time budget the answer is empty (complete=False);
    the Nasdaq fetch keeps running and lands in its own cache for next time."""
    f_n = _news_pool.submit(_nasdaq_cached, symbol)
    f_k = _news_pool.submit(_us_name_keywords, symbol)
    items: list[dict] = []
    complete = True
    try:
        items = list(f_n.result(timeout=_NASDAQ_BUDGET) or [])
    except Exception:
        complete = False
    try:
        keywords = f_k.result(timeout=_NAME_LOOKUP_WAIT) or []
    except Exception:
        keywords = list(_US_NAME_ALIASES.get(symbol, []))

    import email.utils as _eu
    def _ts(it):
        try:
            return _eu.parsedate_to_datetime(it["time"]).timestamp()
        except Exception:
            return 0.0

    scored, seen = [], []
    for it in items:
        if any(_titles_similar(it["title"], t) for t in seen):
            continue
        seen.append(it["title"])
        scored.append((_relevance(it, symbol, keywords), _ts(it), it))

    strong = [x for x in scored if x[0] >= 2]
    # A thin feed still beats an empty card: top up with weakly tagged items, never with untagged noise.
    if len(strong) < 6:
        strong += [x for x in scored if x[0] == 1][: 6 - len(strong)]
    strong.sort(key=lambda x: x[1], reverse=True)
    out = []
    for _, _, it in strong[:want]:
        it = dict(it)
        it.pop("_related", None)
        it.pop("_primary", None)
        out.append(it)
    return out, complete


@router.get("/{symbol}")
def get_news(symbol: str, market: str = Query("cn"), lang: str = Query("")):
    """News for one stock. `lang` (zh/en/ja/ko/fr) picks the language of the overall summary;
    without it the summary keeps the market's own language (zh for A-shares, en for US)."""
    resp = _get_news_base(symbol, market)
    resp.setdefault("_base_lang", "en" if market == "us" else "zh")
    if lang not in ("zh", "en", "ja", "ko", "fr"):
        lang = resp.get("_base_lang") or ("en" if market == "us" else "zh")
    return _localized_news(resp, lang)


_loads: dict = {}             # cache key -> Event, while one request loads that stock's news
_loads_lock = threading.Lock()
_LOAD_WAIT = 30.0             # seconds a request waits for another one's load before loading the news itself


def _get_news_base(symbol: str, market: str):
    """The stock's news (_load_news_base), loaded once at a time per stock: a request that finds the same stock's
    news being loaded waits for that answer instead of loading it again. The app asks for a stock's news and its
    score (which reads the news, routers/score.py) at the same moment; two loads would fetch every source and make
    every AI call twice."""
    key = f"{symbol}_{market}"
    hit = _result_cache.get(key)
    if hit and time.time() - hit[0] < _RESULT_TTL:
        return hit[1]
    with _loads_lock:
        ev = _loads.get(key)
        owner = ev is None
        if owner:
            ev = _loads[key] = threading.Event()
    if not owner:
        ev.wait(_LOAD_WAIT)
        return _load_news_base(symbol, market)       # the other load's answer from the cache, unless it failed
    try:
        return _load_news_base(symbol, market)
    finally:
        with _loads_lock:
            _loads.pop(key, None)
        ev.set()


def _load_news_base(symbol: str, market: str):
    """
    Return up to 20 recent news items with keyword + AI sentiment for `symbol`.
    Pass market=us to fetch English-only Yahoo Finance news for US stocks.
    Overall sentiment summary included. Cached 30 minutes.
    """
    try:
        now = time.time()
        cache_key = f"{symbol}_{market}"
        # Cache hit
        if cache_key in _result_cache:
            ts, cached = _result_cache[cache_key]
            if now - ts < _RESULT_TTL:
                logger.debug("Cache hit for news/%s market=%s", symbol, market)
                return cached

        # ── US market: English-only Yahoo Finance ──
        if market == "us":
            sym_upper = symbol.upper()
            news_raw, complete = _us_symbol_news(sym_upper)
            # Partial (Nasdaq was late) or empty: cache for ~60s only, so a bad moment is not kept for 30 minutes
            cache_ts = now if complete and news_raw else now - _RESULT_TTL + 60
            stock_name = sym_upper

            if not news_raw:
                response = {
                    "symbol": sym_upper,
                    "stock_name": stock_name,
                    "news": [],
                    "overall": {
                        "positive_count": 0,
                        "neutral_count": 0,
                        "negative_count": 0,
                        "sentiment_score": 0.0,
                        "ai_summary": "No news data available.",
                    },
                }
                if not complete:            # Nasdaq was too late: not "no news" (read by routers/score.py; the
                    response["_partial"] = True     # answer's "_" keys never leave the server, _localized_news)
                _result_cache[cache_key] = (cache_ts, response)
                return response

            processed = []
            for item in news_raw:
                kw = _keyword_sentiment_en(item["title"] + " " + item.get("content", ""))
                processed.append({
                    "title": item["title"],
                    "source": item["source"],
                    "time": item["time"],
                    "url": item["url"],
                    "lang": "en",
                    "keyword_sentiment": kw,
                    "ai_sentiment": {"sentiment": kw["label"], "reason": ""},
                    "final_sentiment": kw["label"],
                })

            pos = sum(1 for n in processed if n["final_sentiment"] == "positive")
            neu = sum(1 for n in processed if n["final_sentiment"] == "neutral")
            neg = sum(1 for n in processed if n["final_sentiment"] == "negative")
            total = len(processed)
            score = round((pos - neg) / total, 3) if total > 0 else 0.0

            # Answer now with the keyword summary; the LLM summary (several seconds) is filled in
            # from a background thread and shows up on the next request (same dict lives in the cache).
            ai_summary = (
                f"Overall sentiment is {'positive' if pos > neg else 'negative' if neg > pos else 'neutral'}. "
                f"{total} articles found."
            )

            response = {
                "symbol": sym_upper,
                "stock_name": stock_name,
                "news": processed,
                "overall": {
                    "positive_count": pos,
                    "neutral_count": neu,
                    "negative_count": neg,
                    "sentiment_score": score,
                    "ai_summary": ai_summary,
                },
            }
            _result_cache[cache_key] = (cache_ts, response)

            def _fill_summary(resp=response, name=stock_name, titles=[n["title"] for n in processed]):
                try:
                    text = _ai_overall_summary(name, titles, "en")
                    if text:
                        resp["overall"]["ai_summary"] = text
                        resp.setdefault("_sums", {})["en"] = text
                except Exception as exc:
                    logger.debug("background AI summary failed for %s: %s", name, exc)

            import threading as _th
            _th.Thread(target=_fill_summary, daemon=True, name="news-ai-summary").start()
            return response

        # ── CN market (original logic) ──
        stock_name = _get_stock_name(symbol)

        # ── Fetch from sources ──
        news_raw = _fetch_em_news(symbol)
        if not news_raw:
            news_raw = _fetch_cls_alerts(symbol)

        # Append English (Yahoo RSS) always
        yahoo = _fetch_yahoo_rss(symbol)
        news_raw = (news_raw + yahoo)[:20]

        # ── Empty state ──
        if not news_raw:
            response = {
                "symbol": symbol,
                "stock_name": stock_name,
                "news": [],
                "overall": {
                    "positive_count": 0,
                    "neutral_count": 0,
                    "negative_count": 0,
                    "sentiment_score": 0.0,
                    "ai_summary": "暂无新闻数据",
                },
            }
            _result_cache[cache_key] = (now, response)
            return response

        # ── Per-item sentiment ──
        processed = []
        ai_by_index = _ai_sentiments(news_raw)
        for idx, item in enumerate(news_raw):
            kw = _keyword_sentiment(item["title"] + " " + item.get("content", ""))
            ai = ai_by_index.get(idx)
            final = ai["sentiment"] if ai else kw["label"]
            if not ai:
                ai = {"sentiment": "", "impact": "", "summary": "", "reason": ""}
            processed.append({
                "title": item["title"],
                "source": item["source"],
                "time": item["time"],
                "url": item["url"],
                "lang": item["lang"],
                "keyword_sentiment": kw,
                "ai_sentiment": ai,
                "final_sentiment": final,
            })

        # ── Overall stats ──
        pos = sum(1 for n in processed if n["final_sentiment"] == "positive")
        neu = sum(1 for n in processed if n["final_sentiment"] == "neutral")
        neg = sum(1 for n in processed if n["final_sentiment"] == "negative")
        total = len(processed)
        score = round((pos - neg) / total, 3) if total > 0 else 0.0

        ai_summary = _ai_overall_summary(
            stock_name, [n["title"] for n in processed]
        )
        if not ai_summary:
            if pos > neg:
                ai_summary = f"整体舆情偏正面，共{total}条新闻，正面{pos}条"
            elif neg > pos:
                ai_summary = f"整体舆情偏负面，共{total}条新闻，负面{neg}条"
            else:
                ai_summary = f"整体舆情中性，共{total}条新闻"

        response = {
            "symbol": symbol,
            "stock_name": stock_name,
            "news": processed,
            "overall": {
                "positive_count": pos,
                "neutral_count": neu,
                "negative_count": neg,
                "sentiment_score": score,
                "ai_summary": ai_summary,
            },
        }
        _result_cache[cache_key] = (now, response)
        logger.info(
            "News done for %s: %d items, pos=%d neu=%d neg=%d",
            symbol, total, pos, neu, neg,
        )
        return response

    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("News route error for %s", symbol)
        from security import internal_error
        raise internal_error() from exc