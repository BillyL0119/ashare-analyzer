from dotenv import load_dotenv
load_dotenv()
import os as _os
# AkShare draws tqdm progress bars on stderr for many calls; under pm2 they filled the error log
# (100+ MB) and buried real errors. Must be set before akshare/tqdm are imported.
_os.environ.setdefault("TQDM_DISABLE", "1")

# Default socket timeout. It does NOT cover akshare's `requests` calls: requests sets the socket
# timeout to None itself, so a data source that stops answering can still hang a worker thread
# (and, for cninfo/10jqka, the shared V8 lock). That default is set in services/js_runtime.py.
# This line only covers plain urllib/http.client/socket users without their own timeout;
# asyncio's sockets are non-blocking.
import socket as _socket
_socket.setdefaulttimeout(30)

import threading
import time
from collections import OrderedDict, deque

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, JSONResponse
from routers import stocks
from routers.indicators import router as indicators_router
from routers.simulation import router as simulation_router
from routers.financial import router as financial_router
from routers.us_stocks import router as us_stocks_router
from routers.global_stocks import hk_router, jp_router
from routers.us_market import router as us_market_router
from routers.similar import router as similar_router
from routers.news import router as news_router
from routers.radar import router as radar_router
from routers.knowledge import router as knowledge_router
from routers.market import router as market_router
from routers.export import router as export_router
from routers.calendar import router as calendar_router
from routers.paper_trading import router as paper_router
from routers.time_machine import router as time_machine_router
from routers.governor import router as governor_router
from routers.econ_cases import router as cases_router
from routers.classes import router as classes_router
from routers.move_reasons import router as moves_router
from routers.analytics import router as analytics_router
from routers.study import router as study_router
from routers.earnings import router as earnings_router
from routers.ai_teacher import router as ai_teacher_router
from routers.score import router as score_router
from routers.backtest import router as backtest_router
from routers.universities import router as universities_router
from routers.comments import router as comments_router
from routers.sectors import router as sectors_router
from routers.quotes import router as quotes_router
from routers.kline_analysis import router as kline_analysis_router
from routers.career import router as career_router
from routers.fundamentals import router as fundamentals_router
from routers.screener import router as screener_router

class SafeJSONResponse(JSONResponse):
    """JSON that never fails on NaN / inf (an empty value from a data feed): they become null.
    The default encoder raises on them, turning a whole endpoint into a 500."""
    def render(self, content) -> bytes:
        import json as _json, math as _math

        def clean(o):
            if isinstance(o, float):
                return o if _math.isfinite(o) else None
            if isinstance(o, dict):
                return {k: clean(v) for k, v in o.items()}
            if isinstance(o, (list, tuple)):
                return [clean(v) for v in o]
            return o
        try:
            return _json.dumps(content, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        except ValueError:
            return _json.dumps(clean(content), ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


# The interactive API docs list every endpoint for anyone probing the site; only serve them when
# ENABLE_API_DOCS=1 (local development).
_DOCS = _os.getenv("ENABLE_API_DOCS") == "1"
app = FastAPI(
    docs_url="/docs" if _DOCS else None,
    redoc_url="/redoc" if _DOCS else None,
    openapi_url="/openapi.json" if _DOCS else None,
    title="Best Friend Ashare API",
    description="China A-share market data and technical analysis",
    version="1.0.0",
    default_response_class=SafeJSONResponse,
)


@app.on_event("startup")
async def preload_stock_list():
    """Preload the A-share stock list into cache so search fallback is ready."""
    from services.runtime import standby
    if standby():
        return
    import asyncio
    from services.stock_service import get_stock_list
    loop = asyncio.get_event_loop()
    loop.run_in_executor(None, get_stock_list)


@app.on_event("startup")
async def warmup_caches():
    """Pre-warm slow caches (sentiment) so first user request is fast."""
    from services.runtime import standby
    if standby():                   # the standby copy only answers requests (services/runtime.py)
        return
    import asyncio
    from routers.market import warmup_sentiment
    from routers.news import get_bank_views
    loop = asyncio.get_event_loop()
    loop.run_in_executor(None, warmup_sentiment)
    loop.run_in_executor(None, get_bank_views, 'all')   # ~5s build, so the first visitor doesn't wait

    def _warm_fundamentals():
        # Most-viewed US stocks: their fundamentals page then opens instantly (cold build ~4s each)
        import time as _t
        from routers.fundamentals import get_fundamentals
        for sym in ["AAPL", "MSFT", "NVDA", "GOOGL", "AMZN", "META", "TSLA", "AVGO", "JPM", "NFLX", "AMD", "PLTR"]:
            try:
                get_fundamentals(sym)
            except Exception:
                pass
            _t.sleep(1)
    loop.run_in_executor(None, _warm_fundamentals)
    from routers.quote_summary import warmup as _warm_quotes
    import threading as _th                      # its own thread: the loop never ends, so not the shared executor
    _th.Thread(target=_warm_quotes, daemon=True, name="quote-warm").start()   # quote pages: ~120 tickers' history
    from routers.screener import warmup as _warm_screener
    loop.run_in_executor(None, _warm_screener)   # stock list + P/E enrichment thread
    from routers.macro import warmup as _warm_macro
    loop.run_in_executor(None, _warm_macro)      # economic calendar, 2 weeks of days
    from routers.calendar import warmup as _warm_calendar
    loop.run_in_executor(None, _warm_calendar)   # A-share events (cninfo + IPO table)
    from services import econ_cases as _cases
    _cases.start()                               # essay-example library: new cases every 90 min
    from services import case_pages as _case_pages
    _case_pages.start()                          # frontend/dist/cases/<id>.html, rewritten after every build
    from services import daily_events as _daily_events
    _daily_events.start()                        # 今日大事 on the news page: built after the US close
    from services import alerts as _alerts
    _alerts.start()                              # price alerts every 2 min, earnings reminders at 17:00 ET
    from services import strategy_evidence as _evidence
    _evidence.start()                            # MA crossover and pairs on every S&P 500 stock, rebuilt weekly

from security import SecurityMiddleware, allowed_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)
# Added last so it is the outermost layer: rate limits and bans run before anything else.
app.add_middleware(SecurityMiddleware)

@app.get("/sitemap.xml", response_class=Response)
async def sitemap():
    from datetime import date
    from services import case_pages
    today = date.today().isoformat()
    # Every case in the essay-example library has its own page (services/case_pages.py)
    cases = "".join(f"""
  <url>
    <loc>{loc}</loc>
    <lastmod>{day}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.6</priority>
  </url>""" for loc, day in case_pages.sitemap_entries())
    content = f"""<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://bestfriendstock.com/</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>1.0</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/about</loc>
    <lastmod>2026-12-01</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.5</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/methodology</loc>
    <lastmod>2026-12-01</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.5</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/terms</loc>
    <lastmod>2026-12-01</lastmod>
    <changefreq>yearly</changefreq>
    <priority>0.3</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/privacy</loc>
    <lastmod>2026-12-01</lastmod>
    <changefreq>yearly</changefreq>
    <priority>0.3</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/contact</loc>
    <lastmod>2026-12-01</lastmod>
    <changefreq>yearly</changefreq>
    <priority>0.3</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/ai-teacher</loc>
    <lastmod>{today}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>0.8</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/universities</loc>
    <lastmod>{today}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.8</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/study</loc>
    <lastmod>{today}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>0.7</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/class</loc>
    <lastmod>{today}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/cases</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.7</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/diagrams</loc>
    <lastmod>{today}</lastmod>
    <changefreq>weekly</changefreq>
    <priority>0.7</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/governor</loc>
    <lastmod>{today}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.7</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/time-machine</loc>
    <lastmod>{today}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.7</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/kline-training</loc>
    <lastmod>{today}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.7</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/paper</loc>
    <lastmod>{today}</lastmod>
    <changefreq>monthly</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/news</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/career</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/bank_views</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/screener</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.9</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/heatmap</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.9</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/macro</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.8</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/AAPL</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/MSFT</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/NVDA</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/GOOGL</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/AMZN</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/META</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/TSLA</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/AMD</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/NFLX</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/AVGO</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/JPM</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/V</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/COST</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/DIS</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/BABA</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>
  <url>
    <loc>https://bestfriendstock.com/stock/us/PLTR</loc>
    <lastmod>{today}</lastmod>
    <changefreq>daily</changefreq>
    <priority>0.6</priority>
  </url>{cases}
</urlset>"""
    from services.seo_lang import with_language_versions
    # every S&P 500 stock page, so search engines can find them (the SPA has no crawlable links to them)
    from services.seo_lang import sp500_stock_entries
    content = content.replace("</urlset>", sp500_stock_entries(content, today) + "\n</urlset>")
    return Response(content=with_language_versions(content), media_type="application/xml")

@app.get("/robots.txt", response_class=Response)
async def robots():
    content = """User-agent: *
Allow: /
Disallow: /admin
Sitemap: https://bestfriendstock.com/sitemap.xml"""
    return Response(content=content, media_type="text/plain")

_SEO_CACHE: "OrderedDict[str, tuple]" = OrderedDict()   # ticker -> (time, quote or None), newest last
_SEO_LOOKUPS: deque = deque()                             # times of quote lookups in the last minute
_SEO_LOOKUPS_PER_MIN = 120                                # site-wide, so made-up tickers cannot flood the quote feed
_seo_lock = threading.Lock()


def _seo_quote(sym: str):
    """The quote for a ticker page's title: 2 minutes for a real ticker, an hour for an unknown one. Past
    the lookup budget, the last known quote (or none) is used and the page is the plain app shell."""
    from routers.us_market import us_quotes
    now = time.time()
    with _seo_lock:
        hit = _SEO_CACHE.get(sym)
        if hit and now - hit[0] < (120 if hit[1] else 3600):
            _SEO_CACHE.move_to_end(sym)
            return hit[1]
        while _SEO_LOOKUPS and now - _SEO_LOOKUPS[0] > 60:
            _SEO_LOOKUPS.popleft()
        if len(_SEO_LOOKUPS) >= _SEO_LOOKUPS_PER_MIN:
            return hit[1] if hit else None
        _SEO_LOOKUPS.append(now)
    try:
        q = us_quotes([sym]).get(sym)
    except Exception:
        q = hit[1] if hit else None
    with _seo_lock:
        _SEO_CACHE[sym] = (now, q)
        _SEO_CACHE.move_to_end(sym)
        while len(_SEO_CACHE) > 3000:
            _SEO_CACHE.popitem(last=False)
    return q


# A plain function, so FastAPI runs it in its thread pool: the quote lookup must not hold up the event loop
@app.api_route("/seo/stock/us/{symbol}", methods=["GET", "HEAD"], response_class=Response)
def seo_us_stock(symbol: str, lang: str = ""):
    """index.html with per-stock title/description/canonical/hreflang (nginx routes /stock/us/<TICKER> here); ?lang=en
    gives the English version (services/seo_stock.py)."""
    import re as _re, os as _os
    from services import seo_stock
    sym = symbol.upper()
    if not _re.fullmatch(r"[A-Z0-9.\-]{1,10}", sym):
        return Response(status_code=404)
    path = _os.path.join(_os.path.dirname(__file__), "..", "frontend", "dist", "index.html")
    try:
        page = open(path, encoding="utf-8").read()
    except OSError:
        return Response(status_code=404)
    q = _seo_quote(sym)
    if not q:  # unknown ticker: serve the plain SPA shell
        return Response(content=page, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})
    # The company's name from Nasdaq's list, tidied as the site's lists have it; the quote feed's own, mended, for a
    # ticker the list lacks (funds) or before it has loaded ("Jp Morgan Chase & Co." -> "JP Morgan Chase & Co.")
    from routers.screener import company_name
    from services.company_names import feed_name
    name = company_name(sym) or feed_name(q["name"]) or sym
    page = seo_stock.render(page, sym, name, q["price"], q["pct"], "en" if lang == "en" else "zh")
    return Response(content=page, media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

app.include_router(stocks.router, prefix="/api/stocks", tags=["stocks"])
app.include_router(indicators_router, prefix="/api/indicators", tags=["indicators"])
app.include_router(simulation_router, prefix="/api/simulation", tags=["simulation"])
app.include_router(financial_router, prefix="/api/financial", tags=["financial"])
app.include_router(us_market_router, prefix="/api/us/market", tags=["us_market"])
app.include_router(us_stocks_router, prefix="/api/us", tags=["us_stocks"])
app.include_router(hk_router, prefix="/api/hk", tags=["hk_stocks"])
app.include_router(jp_router, prefix="/api/jp", tags=["jp_stocks"])
app.include_router(similar_router, prefix="/api/similar", tags=["similar"])
app.include_router(news_router, prefix="/api/news", tags=["news"])
app.include_router(radar_router, prefix="/api/radar", tags=["radar"])
app.include_router(knowledge_router, prefix="/api/knowledge", tags=["knowledge"])
app.include_router(market_router, prefix="/api/market", tags=["market"])
app.include_router(export_router, prefix="/api/export", tags=["export"])
app.include_router(calendar_router, prefix="/api/calendar", tags=["calendar"])
app.include_router(paper_router, prefix="/api/paper", tags=["paper_trading"])
app.include_router(time_machine_router, prefix="/api/time-machine", tags=["time_machine"])
app.include_router(governor_router, prefix="/api/governor", tags=["governor"])
app.include_router(cases_router, prefix="/api/cases", tags=["econ_cases"])
app.include_router(classes_router, prefix="/api/classes", tags=["classes"])
app.include_router(moves_router, prefix="/api/moves", tags=["move_reasons"])
app.include_router(analytics_router, prefix="/api/analytics", tags=["analytics"])
app.include_router(study_router, prefix="/api/study", tags=["study"])
app.include_router(earnings_router, prefix="/api/earnings", tags=["earnings"])
app.include_router(ai_teacher_router, prefix="/api/ai", tags=["ai_teacher"])
app.include_router(score_router, prefix="/api/stock/score", tags=["score"])
app.include_router(backtest_router, prefix="/api/stock/backtest", tags=["backtest"])
app.include_router(universities_router, prefix="/api/universities", tags=["universities"])
app.include_router(comments_router, prefix="/api/comments", tags=["comments"])
app.include_router(sectors_router, prefix="/api/sectors", tags=["sectors"])
app.include_router(quotes_router, prefix="/api/quotes", tags=["quotes"])
app.include_router(kline_analysis_router, prefix="/api/analysis", tags=["kline_analysis"])
app.include_router(career_router, prefix="/api/career", tags=["career"])
app.include_router(fundamentals_router, prefix="/api/us/fundamentals", tags=["fundamentals"])
app.include_router(screener_router, prefix="/api/us/screener", tags=["screener"])
from routers.admin import auth_router, admin_router
from routers.quant import quant_router, health_router
from routers.journal import journal_router
from routers import home_lesson
from routers.daily_events import router as daily_events_router
from routers.contact import router as contact_router, admin_router as contact_admin_router
app.include_router(contact_router, prefix="/api/contact", tags=["contact"])
from routers.me import router as me_router
from routers.pairs import router as pairs_router
app.include_router(pairs_router, prefix="/api/pairs", tags=["pairs"])
from routers.evidence import router as evidence_router
app.include_router(evidence_router, prefix="/api/evidence", tags=["pairs"])
from routers.rule_lab import router as rule_lab_router
app.include_router(rule_lab_router, prefix="/api/rules", tags=["backtest"])   # build-your-own rules for the back-test
from routers.client_errors import router as client_errors_router, admin_router as client_errors_admin, health_router as client_errors_health
app.include_router(client_errors_router, prefix="/api/client-errors", tags=["errors"])
app.include_router(client_errors_admin, prefix="/api/admin/client-errors", tags=["errors"])
app.include_router(client_errors_health, prefix="/api/health", tags=["health"])
app.include_router(me_router, prefix="/api/me", tags=["account"])
app.include_router(contact_admin_router, prefix="/api/admin/contact", tags=["contact"])
app.include_router(daily_events_router, prefix="/api/home/events", tags=["daily_events"])
from routers.heatmap import router as heatmap_router
app.include_router(heatmap_router, prefix="/api/heatmap", tags=["heatmap"])
from routers.macro import router as macro_router
app.include_router(macro_router, prefix="/api/macro", tags=["macro"])
# Quote pages in the style of Yahoo Finance (Summary, Statistics, Historical data, Holders, Analysts) and the
# events calendar. Several routers share /api/us/quote; their paths never overlap.
from routers.quote_summary import router as quote_summary_router
from routers.quote_stats import router as quote_stats_router
from routers.quote_history import router as quote_history_router
from routers.quote_kline import router as quote_kline_router
from routers.quote_holders import router as quote_holders_router
from routers.events_calendar import router as events_calendar_router
from routers.factors import router as factors_router
app.include_router(quote_summary_router, prefix="/api/us/quote", tags=["quote"])
app.include_router(quote_stats_router, prefix="/api/us/quote", tags=["quote"])
app.include_router(quote_history_router, prefix="/api/us/quote", tags=["quote"])
app.include_router(quote_kline_router, prefix="/api/us/quote", tags=["quote"])
app.include_router(quote_holders_router, prefix="/api/us/quote", tags=["quote"])
app.include_router(events_calendar_router, prefix="/api/events", tags=["events"])
app.include_router(factors_router, prefix="/api/us/factors", tags=["factors"])
# The stretch on screen in the K-line view, told from facts the program works out (AI text is checked against them)
from routers.quote_story import router as quote_story_router
app.include_router(quote_story_router, prefix="/api/us/chart-story", tags=["quote"])
# K-line training: a hidden stretch of real history to judge, then the reveal (nothing is stored)
from routers.kline_training import router as kline_training_router
app.include_router(kline_training_router, prefix="/api/kline-training", tags=["practice"])
app.include_router(auth_router, prefix="/api/auth", tags=["auth"])
app.include_router(admin_router, prefix="/api/admin", tags=["admin"])
app.include_router(quant_router, prefix="/api/admin/quant", tags=["admin"])
app.include_router(health_router, prefix="/api/health", tags=["health"])
app.include_router(journal_router, prefix="/api/admin/journal", tags=["admin"])
app.include_router(home_lesson.router, prefix="/api/home", tags=["home"])
