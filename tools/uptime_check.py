#!/usr/bin/env python3
"""Uptime check for bestfriendstock.com, run by .github/workflows/uptime.yml (scheduled every 15 minutes, but GitHub starts it only every 4-8 hours in practice).

Read-only GETs against the public site. A check fails when the answer is not HTTP 200, takes longer
than --timeout seconds, or is empty: an empty body, or no data in it (no candles, no rows, only a
feed's neutral defaults), or stale (the newest candle, case or sentiment reading is older than the
check allows). Each failed check is tried once more after --retry-delay seconds, so one
slow call or a restart does not raise an alarm.

    python3 tools/uptime_check.py                   # check the live site, print a report
    python3 tools/uptime_check.py --base-url http://localhost:8001
    python3 tools/uptime_check.py --github-issue    # in Actions: open, comment on or close the issue
                                                    # labelled "uptime" (GitHub emails the owner)

Exit status 1 when a check fails; with --github-issue, only when the issue could not be updated.
Standard library only. Never add a POST or anything else that writes (paper orders, time-machine or
governor runs, classes, comments): this runs against production 96 times a day.
"""
import argparse
import http.client
import json
import os
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable
from datetime import date, datetime, timedelta, timezone

BASE_URL = "https://bestfriendstock.com"
BEIJING = timezone(timedelta(hours=8))                   # the server writes its timestamps in this zone, no offset
UA = "bestfriendstock-uptime/1.0 (+https://github.com/BillyL0119/ashare-analyzer)"
LABEL = "uptime"
MARK = re.compile(r"<!-- uptime-failing: (.*?) -->")     # which checks an issue text reports
ASSET = re.compile(r'<(?:script|link)\b[^>]*?\b(?:src|href)="(/assets/[^"]+\.(?:js|css))"')
TABLE = re.compile(r'<script type="application/json" id="bfs-chunks">(.*?)</script>', re.S)


class Bad(Exception):
    """The site answered, but not with what a student needs."""


def need(ok, problem):
    if not ok:
        raise Bad(problem)


class Site:
    def __init__(self, base_url: str, timeout: float):
        self.base = base_url.rstrip("/")
        self.timeout = timeout
        parts = urllib.parse.urlsplit(self.base)
        self.https, self.host = parts.scheme == "https", parts.hostname

    def fetch(self, path: str):
        """(body, headers) of a GET that answered 200 with a body in time; Bad otherwise."""
        req = urllib.request.Request(self.base + path, headers={"User-Agent": UA})
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                body, headers = r.read(), r.headers
        except urllib.error.HTTPError as e:
            raise Bad(f"HTTP {e.code}") from None
        took = time.monotonic() - t0
        need(took <= self.timeout, f"took {took:.1f}s")
        need(body.strip(), "empty body")
        return body, headers

    def get(self, path: str):
        """(body, content type) of the same."""
        body, headers = self.fetch(path)
        return body, headers.get("Content-Type", "")


# ── What a good answer looks like ─────────────────────────────────────────────
# Each takes (body, site) and returns a short detail for the report, or raises Bad.

def _obj(body) -> dict:
    try:
        d = json.loads(body)
    except ValueError:
        raise Bad("not JSON") from None
    need(isinstance(d, dict), "unexpected JSON")
    return d


def start_files(html: str) -> list:
    """The scripts and styles a page starts with. The scripts are listed in the page's own table under "@start"
    (the inline script in index.html downloads them and then starts the app: frontend/vite.config.js); a build
    from before 2026-12-09 has them as script tags, which this still reads."""
    paths = ASSET.findall(html)
    found = TABLE.search(html)
    if found:
        try:
            listed = json.loads(found.group(1)).get("@start", [])
        except (ValueError, AttributeError):
            raise Bad("the page's file table is not valid JSON") from None
        need(isinstance(listed, list) and all(isinstance(p, str) and p.startswith("/assets/") for p in listed), "the page's start list is malformed")
        paths += [p for p in listed if p not in paths]
    return paths


def page(body, _site):
    html = body.decode("utf-8", "replace")
    need('id="root"' in html and any(p.endswith(".js") for p in start_files(html)), "not the app's page (no root or script)")
    return f"{len(body) // 1024} KB"


def app_files(body, site):
    """The scripts and styles the home page loads: a broken build leaves a blank page.

    Their caching headers are checked as well. The app downloads a page's files first and imports them from the
    browser's cache afterwards (frontend/src/utils/lazyRetry.js): that needs a long-lived answer, and one that does
    not vary by Origin (Safari sends that header with a module request and not with a download, so every file
    would be fetched twice)."""
    paths = start_files(body.decode("utf-8", "replace"))
    need(any(p.endswith(".js") for p in paths), "no app script in the home page")
    for p in paths:
        try:
            headers = site.fetch(p)[1]
        except Bad as e:
            raise Bad(f"{p}: {e}") from None
        ctype = headers.get("Content-Type", "")
        kind = "javascript" if p.endswith(".js") else "css"
        need(kind in ctype, f"{p} came back as {ctype or 'no type'}")
        cache = (headers.get("Cache-Control") or "").lower()
        age = re.search(r"max-age=(\d+)", cache)
        need(age and int(age.group(1)) >= 86400 and "no-store" not in cache, f"{p} is not cached for long ({cache or 'no Cache-Control'})")
        need("origin" not in (headers.get("Vary") or "").lower(), f"{p} varies by Origin: phones would download it twice")
    return f"{len(paths)} files"


def _age_days(day: str) -> int:
    try:
        return (datetime.now(timezone.utc).date() - date.fromisoformat(str(day)[:10])).days
    except ValueError:
        raise Bad(f"bad date {day!r}") from None


def candles(key: str, max_age_days: int, min_rows: int = 20):
    """At least min_rows daily candles, the newest at most max_age_days old (long holidays included)."""
    def check(body, _site):
        rows = _obj(body).get(key) or []
        need(len(rows) >= min_rows, f"{len(rows)} candles, need {min_rows}")
        last = str(rows[-1].get("date", ""))[:10]
        age = _age_days(last)
        need(age <= max_age_days, f"newest candle {last} is {age} days old")
        return f"{len(rows)} candles, newest {last}"
    return check


def sentiment(body, _site):
    """The market page's indices. The feed once fell back to a default '50 Neutral' for hours and
    kept answering 200, so the reading must carry real closes and a recent timestamp."""
    d = _obj(body)
    closes = [i for i in d.get("indices") or [] if isinstance(i.get("close"), (int, float)) and i["close"] > 0]
    need(len(closes) >= 8, f"only {len(closes)} indices have a close, need 8")
    stamp = d.get("updated_at") or ""
    try:
        age = datetime.now(BEIJING) - datetime.fromisoformat(stamp).replace(tzinfo=BEIJING)
    except ValueError:
        raise Bad(f"bad updated_at {stamp!r}") from None
    need(age <= timedelta(hours=2), f"updated_at {stamp[:16]} is {age.total_seconds() / 3600:.1f} h old")
    return f"{len(closes)} indices, updated {int(age.total_seconds() // 60)} min ago"


def news(body, _site):
    items = _obj(body).get("news") or []
    need(items, "no news items")
    return f"{len(items)} news items"


def newest_case(max_age_days: int):
    """The case library is written daily; an old newest case means the writer has stopped."""
    def check(body, _site):
        cases = _obj(body).get("cases") or []
        need(cases, "no cases")
        last = max(str(c.get("date", ""))[:10] for c in cases)
        age = _age_days(last)
        need(age <= max_age_days, f"newest case {last} is {age} days old")
        return f"{len(cases)} cases, newest {last}"
    return check


def listing(key: str, what: str):
    def check(body, _site):
        items = _obj(body).get(key) or []
        need(items, f"no {what}")
        return f"{len(items)} {what}"
    return check


def training_chart(body, _site):
    """A dealt round: candles, the closes before them, and the last candle at 100 (a GET that stores nothing)."""
    d = _obj(body)
    bars = d.get("bars") or []
    need(d.get("id") and len(bars) >= 60 and len(d.get("lead") or []) > 100, "no chart was dealt")
    need(bars[-1][3] == 100, "the last candle does not close at 100")
    return f"{len(bars)} candles"


def us_quote(body, _site):
    price = _obj(body).get("price")
    need(isinstance(price, (int, float)) and price > 0, f"no price ({price!r})")
    return f"price {price}"


def score(body, _site):
    d = _obj(body)
    need(isinstance(d.get("total"), (int, float)) and d.get("dimensions"), "no score")
    return f"score {d['total']}"


def financial(body, _site):
    ratios = _obj(body).get("profitability") or {}
    need(ratios, "no profitability ratios")
    return f"{len(ratios)} ratios"


def radar(body, _site):
    scores = _obj(body).get("scores") or {}
    need(scores, "no scores")
    need(any(v != 50 for v in scores.values()), "every score is the neutral 50: no data behind them")
    return f"{len(scores)} scores"


def heatmap(body, _site):
    d = _obj(body)
    need(d.get("count") and d.get("sectors"), "no tiles")
    return f"{d['count']} stocks in {len(d['sectors'])} sectors"


def screener(body, _site):
    d = _obj(body)
    need(d.get("rows"), "no rows")
    return f"{len(d['rows'])} of {d.get('total')} stocks"


def sitemap(body, _site):
    n = body.count(b"<loc>")
    need(b"<urlset" in body and n >= 5, f"{n} URLs")
    return f"{n} URLs"


def certificate(_body, site):
    """An expired HTTPS certificate locks every visitor out; Let's Encrypt renews at 30 days left."""
    if not site.https:
        return "not HTTPS, skipped"
    ctx = ssl.create_default_context()
    with socket.create_connection((site.host, 443), timeout=site.timeout) as sock:
        with ctx.wrap_socket(sock, server_hostname=site.host) as tls:
            not_after = tls.getpeercert()["notAfter"]
    days = (ssl.cert_time_to_seconds(not_after) - time.time()) / 86400
    need(days >= 14, f"certificate expires in {days:.0f} days ({not_after}): renewal is failing")
    return f"expires in {days:.0f} days"


@dataclass
class Check:
    name: str
    path: str | None          # None: the check makes its own connection
    validate: Callable


CHECKS = [
    # Pages: the app's HTML (nginx serves a copy per page with its own title)
    Check("Home page", "/", page),
    Check("Paper trading page", "/paper", page),
    Check("Time machine page", "/time-machine", page),
    Check("K-line training page", "/kline-training", page),
    Check("Fed chair page", "/governor", page),
    Check("Diagram lab page", "/diagrams", page),
    Check("Case library page", "/cases", page),
    Check("US stock page AAPL", "/stock/us/AAPL", page),
    Check("App scripts and styles", "/", app_files),
    Check("HTTPS certificate", None, certificate),
    # A-shares (Sina, Tencent, AkShare)
    Check("A-share K-line 600519", "/api/stocks/600519/history", candles("candles", 12)),
    Check("A-share score 600519", "/api/stock/score/600519", score),
    Check("A-share financials 600519", "/api/financial/600519", financial),
    Check("A-share radar 600519", "/api/radar/600519", radar),
    # US stocks
    Check("US quote AAPL", "/api/us/stock/AAPL/realtime", us_quote),
    Check("US 5-year K-line AAPL", "/api/us/stock/AAPL/history?period=5y", candles("data", 5, min_rows=1000)),
    Check("US news AAPL", "/api/news/AAPL?market=us&lang=en", news),
    # Market overviews: sentiment, Hong Kong, Japan
    Check("Market sentiment", "/api/market/sentiment", sentiment),
    Check("Hong Kong overview", "/api/hk/overview", listing("indices", "indices")),
    Check("Japan overview", "/api/jp/overview", listing("indices", "indices")),
    Check("Heatmap (US)", "/api/heatmap?market=us&limit=100", heatmap),
    Check("Screener (US)", "/api/us/screener?sort=market_cap&order=desc&limit=50&offset=0", screener),
    # Learning
    Check("Case library API", "/api/cases?lang=en&limit=5", newest_case(7)),
    Check("Fed chair scenarios", "/api/governor/scenarios?lang=en", listing("scenarios", "scenarios")),
    Check("Time machine scenarios", "/api/time-machine/scenarios?lang=en", listing("scenarios", "scenarios")),
    Check("K-line training chart", "/api/kline-training/round?h=20", training_chart),
    Check("Sitemap", "/sitemap.xml", sitemap),
]


# ── Running ───────────────────────────────────────────────────────────────────

@dataclass
class Result:
    check: Check
    ok: bool
    detail: str               # what was found, or the problem
    seconds: float
    first: str = ""           # the first try's problem when the retry was needed


def _network_problem(e: Exception, timeout: float) -> str:
    reason = e.reason if isinstance(e, urllib.error.URLError) else e
    if isinstance(reason, TimeoutError):
        return f"no answer within {timeout:.0f}s"
    if isinstance(reason, ssl.SSLError):
        return f"HTTPS failed: {getattr(reason, 'verify_message', None) or reason}"
    if isinstance(reason, ConnectionRefusedError):
        return "connection refused"
    if isinstance(reason, (ConnectionError, http.client.HTTPException)):
        return "connection dropped"
    return f"cannot connect: {reason}"


def attempt(check: Check, site: Site) -> Result:
    t0 = time.monotonic()
    try:
        body = site.get(check.path)[0] if check.path else None
        detail = check.validate(body, site)
        return Result(check, True, detail, time.monotonic() - t0)
    except Bad as e:
        problem = str(e)
    except (OSError, http.client.HTTPException) as e:
        problem = _network_problem(e, site.timeout)
    except Exception as e:                       # a surprise answer must not stop the other checks
        problem = f"{type(e).__name__}: {e}"
    return Result(check, False, problem, time.monotonic() - t0)


def run(checks, site: Site, retry_delay: float, workers: int = 4) -> list:
    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(lambda c: attempt(c, site), checks))
    failed = [i for i, r in enumerate(results) if not r.ok]
    if failed:
        time.sleep(retry_delay)
        with ThreadPoolExecutor(workers) as pool:
            again = list(pool.map(lambda i: attempt(results[i].check, site), failed))
        for i, r in zip(failed, again):
            r.first = results[i].detail
            results[i] = r
    return results


# ── Reports ───────────────────────────────────────────────────────────────────

def _where(r: Result) -> str:
    return r.check.path or "(TLS handshake)"


def _note(r: Result) -> str:
    if not r.first:
        return ""
    return " (both tries)" if r.first == r.detail else f" (first try: {r.first})"


def text_report(results, site: Site, when: str) -> str:
    bad = [r for r in results if not r.ok]
    lines = [f"{site.base} at {when}: {len(results) - len(bad)} of {len(results)} checks OK"]
    for r in sorted(results, key=lambda r: r.ok):
        lines.append(f"  {'ok  ' if r.ok else 'FAIL'} {r.seconds:5.1f}s  {r.check.name:<26} {_where(r)}  {r.detail}{_note(r)}")
    return "\n".join(lines)


def markdown_report(results, site: Site, when: str, retry_delay: float) -> str:
    bad = [r for r in results if not r.ok]
    head = (f"**{len(bad)} of {len(results)} checks failing** on {site.base} at {when} "
            f"(each failure was tried again {retry_delay:.0f} s later)." if bad else
            f"**All {len(results)} checks pass** on {site.base} at {when}.")
    rows = ["| | Check | Result | Time |", "|---|---|---|---|"]
    for r in sorted(results, key=lambda r: r.ok):
        detail = f"{r.detail}{_note(r)}".replace("|", "\\|")
        rows.append(f"| {'✅' if r.ok else '❌'} | {r.check.name} `{_where(r)}` | {detail} | {r.seconds:.1f} s |")
    return head + "\n\n" + "\n".join(rows)


# ── The GitHub issue that carries the alarm ───────────────────────────────────

def github(method: str, path: str, payload=None):
    token = os.environ.get("GH_TOKEN") or os.environ["GITHUB_TOKEN"]
    req = urllib.request.Request(
        os.environ.get("GITHUB_API_URL", "https://api.github.com") + path, method=method,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": UA, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return json.loads(raw) if raw else None


def _last_reported(repo: str, issue: dict):
    """The failing set the issue last reported: from its newest marked comment, else its text."""
    texts = [issue.get("body") or ""]
    if issue.get("comments"):
        page = (issue["comments"] - 1) // 100 + 1
        texts += [c.get("body") or "" for c in
                  github("GET", f"/repos/{repo}/issues/{issue['number']}/comments?per_page=100&page={page}")]
    for t in reversed(texts):
        m = MARK.search(t)
        if m:
            return m.group(1)
    return None


def sync_issue(results, report: str, when: str) -> str:
    """One open issue while anything fails: opened on the first failure, a comment when the set of
    failing checks changes (the same failures again post nothing), closed when all pass."""
    repo = os.environ["GITHUB_REPOSITORY"]
    run_id = os.environ.get("GITHUB_RUN_ID")
    run_link = (f"\n\n[Run log]({os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{repo}/actions/runs/{run_id})"
                if run_id else "")
    bad = sorted(r.check.name for r in results if not r.ok)
    found = github("GET", f"/repos/{repo}/issues?labels={LABEL}&state=open&per_page=20")
    issue = next((i for i in found if "pull_request" not in i), None)
    if not bad:
        if not issue:
            return "all checks pass, no open issue"
        n = issue["number"]
        github("POST", f"/repos/{repo}/issues/{n}/comments",
               {"body": f"✅ All {len(results)} checks pass again ({when}). Closing.{run_link}"})
        github("PATCH", f"/repos/{repo}/issues/{n}", {"state": "closed", "state_reason": "completed"})
        return f"all checks pass, closed issue #{n}"
    sig = " | ".join(bad)
    text = f"{report}{run_link}\n\n<!-- uptime-failing: {sig} -->"
    if not issue:
        try:
            github("POST", f"/repos/{repo}/labels", {"name": LABEL, "color": "d73a4a",
                                                     "description": "Opened by the uptime check (.github/workflows/uptime.yml)"})
        except urllib.error.HTTPError as e:
            if e.code != 422:                    # 422: the label exists already
                raise
        owner = os.environ.get("GITHUB_REPOSITORY_OWNER")
        title = f"Site check failing: {bad[0]}" + (f" and {len(bad) - 1} more" if len(bad) > 1 else "")
        body = ((f"@{owner} " if owner else "") + "the site is failing its uptime checks. This "
                "issue gets a comment when the failing checks change and closes itself once all pass.\n\n" + text)
        new = github("POST", f"/repos/{repo}/issues", {"title": title, "body": body, "labels": [LABEL]})
        return f"opened issue #{new['number']}"
    n = issue["number"]
    if _last_reported(repo, issue) == sig:
        return f"issue #{n} already reports these failures, nothing posted"
    github("POST", f"/repos/{repo}/issues/{n}/comments", {"body": "The failing checks changed.\n\n" + text})
    return f"commented on issue #{n}"


def main() -> int:
    ap = argparse.ArgumentParser(description="Read-only uptime check of bestfriendstock.com.")
    ap.add_argument("--base-url", default=BASE_URL)
    ap.add_argument("--timeout", type=float, default=15, help="seconds before an answer counts as failed")
    ap.add_argument("--retry-delay", type=float, default=30, help="seconds before a failed check is tried again")
    ap.add_argument("--github-issue", action="store_true", help="open/comment/close the 'uptime' issue")
    args = ap.parse_args()

    site = Site(args.base_url, args.timeout)
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    results = run(CHECKS, site, args.retry_delay)
    print(text_report(results, site, when))
    report = markdown_report(results, site, when, args.retry_delay)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(report + "\n")
    bad = [r.check.name for r in results if not r.ok]
    if not args.github_issue:
        return 1 if bad else 0
    print(sync_issue(results, report, when))
    if bad:
        # The issue is the alarm. Failing the run as well would email again every 15 minutes.
        print(f"::error title=Site check failing::{', '.join(bad)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
