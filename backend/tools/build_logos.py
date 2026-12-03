"""
Company logos for US stocks, from Wikidata / Wikimedia Commons (free licences), saved on our own server:

    backend/.venv/bin/python backend/tools/build_logos.py            # ~10 min; rerun a few times a year

For every ticker we show (S&P 500 + the home page's list + the quant desk's universe when present):
  1. Wikidata: the company listed under that ticker on NYSE / Nasdaq / NYSE American (listings with an end date are
     ignored), its small logo or icon (P8972, P2910) and its logo (P154)
  2. the company must match the name we already show for the ticker (shared words), so a reused ticker does not get
     an old company's logo
  3. Commons: a PNG rendering of the file. A plain white background is made transparent. A wide logo whose symbol
     stands apart on the left (symbol + company name) is cut down to that symbol; other very wide word marks
     (unreadable in a small square) and mostly-white logos (made for dark backgrounds) are skipped
  4. trimmed, fitted into a 64x64 transparent PNG: frontend/public/logos/us/<TICKER>.png
Downloads are slow on purpose (Wikimedia rate limits) and cached in backend/data/logo_cache/, so a rerun only fetches
what is new.
  --cached-only  build from the downloads already in the cache (no new downloads; the rest show a letter)
Tickers Wikimedia has no square logo for get the icon the company publishes on its own website
(tools/logo_site_icons.py), found through Wikidata's official-website property.
Writes frontend/public/logos/us/index.json (tickers that have a logo, read by components/CompanyLogo.jsx) and
frontend/public/logos/CREDITS.md (file, licence and author of every logo). Tickers without one show their first
letter on the site.
"""
import io
import json
import os
import re
import sys
import time
import urllib.parse
from urllib.parse import urlparse
from datetime import date

import hashlib

import numpy as np
import requests
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.dirname(HERE)
sys.path.insert(0, BACKEND)
OUT = os.path.join(BACKEND, "..", "frontend", "public", "logos", "us")
CREDITS = os.path.join(BACKEND, "..", "frontend", "public", "logos", "CREDITS.md")
CACHE = os.path.join(BACKEND, "data", "logo_cache")
UA = {"User-Agent": "logo-build-script/1.0 (educational project; small batch download of free-licence logos)"}
SPARQL = "https://query.wikidata.org/sparql"
API = "https://commons.wikimedia.org/w/api.php"
SIZE, PAD = 64, 4
MAX_ASPECT = 3.2            # wider than this: a word mark that would be unreadable in a small square
# Checked by eye on the contact sheet (2026-12-01):
OVERRIDE = {"GOOGL": 'Google "G" logo.svg', "GOOG": 'Google "G" logo.svg',   # word mark on Wikidata; use the icon
            "ANT": "Anthropic logo.svg",                                         # listed 2026-11, not on Wikidata yet
            # square icons picked by eye from Commons search results (2026-12-01); Wikidata only has word marks
            "ORCL": "Oracle Corporation logo.svg", "PYPL": "PayPal-Logo-2022kinmm.png", "LCID": 'The Lucid "L" Icon.png',
            "VZ": "Verizon 2024 (symbol).svg", "DDOG": "Datadog Logo.png", "MDB": "Mongodb-icon.svg",
            "RBLX": "Roblox 2022 Logo.png", "HOOD": "Robinhood Logo.png", "DELL": "Dell Logo.svg",
            "XOM": "XOM square.svg", "TSM": "Tsmc-text.svg"}
BLOCK = {"CTSH", "IT"}      # CTSH's file is a photo, IT's symbol cut gives half a word ("Ga")
SITE_BLOCK = {"IR", "KNX", "CORT", "DOC", "IBRX", "MGY", "NLY", "TXNM"}   # website icons rejected by eye: unreadable
#   text (IR), the WordPress icon (KNX), an advert badge (DOC), too pale (CORT, MGY, NLY, TXNM), pixel noise (IBRX)
STOP = {"inc", "corp", "corporation", "co", "company", "the", "holdings", "holding", "group", "plc", "ltd", "limited",
        "class", "a", "b", "c", "sa", "nv", "ag", "se", "lp", "llc", "trust", "international", "technologies", "de"}


def universe():
    syms = set(json.load(open(os.path.join(BACKEND, "data", "us_gics_sectors.json")))["sectors"])
    from routers.us_market import US_UNIVERSE
    syms |= set(US_UNIVERSE)
    sig = os.path.join(BACKEND, "data", "quant", "signals.json")
    if os.path.exists(sig):
        syms |= {r["ticker"] for r in json.load(open(sig)).get("ranking", [])}
    syms |= set(OVERRIDE)
    return sorted(s for s in syms if re.match(r"^[A-Z][A-Z0-9.\-]{0,7}$", s))


def our_names(syms):
    from routers.us_market import us_quotes
    names = {}
    for i in range(0, len(syms), 60):
        try:
            for s, q in us_quotes(syms[i:i + 60]).items():
                if q.get("name"):
                    names[s] = q["name"]
        except Exception as e:                       # names only guard the matching; carry on without
            print("names batch failed:", e, file=sys.stderr)
    return names


def words(name):
    return {w for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if w not in STOP and len(w) > 1}


def wikidata(syms):
    """{ticker: [{item, label, files: [commons file names in order of preference]}]}"""
    out = {}
    for i in range(0, len(syms), 120):
        batch = syms[i:i + 120]
        values = " ".join(f'"{s}"' for s in batch) + " " + " ".join(f'"{s.replace(".", "-")}"' for s in batch if "." in s)
        q = f"""
        SELECT ?ticker ?item ?itemLabel ?icon ?icon2 ?logo WHERE {{
          VALUES ?ticker {{ {values} }}
          VALUES ?ex {{ wd:Q13677 wd:Q82059 wd:Q846626 }}
          ?item p:P414 ?st . ?st ps:P414 ?ex ; pq:P249 ?ticker .
          FILTER NOT EXISTS {{ ?st pq:P582 ?end }}
          OPTIONAL {{ ?item wdt:P8972 ?icon }}
          OPTIONAL {{ ?item wdt:P2910 ?icon2 }}
          OPTIONAL {{ ?item wdt:P154 ?logo }}
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
        }}"""
        for attempt in range(3):
            r = requests.get(SPARQL, params={"query": q, "format": "json"}, headers=UA, timeout=90)
            if r.status_code == 200:
                break
            time.sleep(5 * (attempt + 1))
        r.raise_for_status()
        for b in r.json()["results"]["bindings"]:
            t = b["ticker"]["value"].replace("-", ".")
            item = b["item"]["value"].rsplit("/", 1)[1]
            rec = next((x for x in out.setdefault(t, []) if x["item"] == item), None)
            if rec is None:
                rec = {"item": item, "label": b.get("itemLabel", {}).get("value", ""), "icons": [], "logos": []}
                out[t].append(rec)
            for key, dest in (("icon", "icons"), ("icon2", "icons"), ("logo", "logos")):
                if key in b:
                    f = urllib.parse.unquote(b[key]["value"].rsplit("/", 1)[1])
                    if f not in rec[dest]:
                        rec[dest].append(f)
        time.sleep(1)
    return out


def _same_company(label, name):
    """Shared words, or one name inside the other without spaces ("Supermicro" / "Super Micro Computer"), or the
    label being the initials of our name ("AMD" / "Advanced Micro Devices", "TSMC")."""
    if words(name) & words(label):
        return True
    flat = lambda x: re.sub(r"[^a-z]", "", (x or "").lower())          # noqa: E731
    a, b = flat(label), flat(name)
    if len(a) >= 4 and len(b) >= 4 and (a in b or b in a):
        return True
    initials = "".join(w[0] for w in re.findall(r"[a-z0-9]+", (name or "").lower()) if w not in {"inc", "corp", "the", "plc", "ltd", "co"})
    return len(a) >= 2 and len(initials) >= 2 and (initials.startswith(a) or a.startswith(initials))


def pick_item(cands, name):
    """The candidate that is the same company as our name; a lone candidate without an English label (shown as its
    Q number) is accepted. None when nothing matches."""
    if not cands:
        return None
    if not name:
        return cands[0] if len(cands) == 1 else None
    for c in sorted(cands, key=lambda c: -len(words(name) & words(c["label"]))):
        if _same_company(c["label"], name):
            return c
    if len(cands) == 1 and re.fullmatch(r"Q\d+", cands[0]["label"] or ""):
        return cands[0]
    return None


def commons_info(files):
    """{file: {thumb, width, height, license, artist, page}} via the Commons API, 50 titles per call."""
    info = {}
    files = list(dict.fromkeys(files))
    for i in range(0, len(files), 20):
        titles = "|".join("File:" + f for f in files[i:i + 20])
        q = None
        for attempt in range(6):
            r = requests.get(API, params={"action": "query", "format": "json", "titles": titles, "prop": "imageinfo",
                                          "iiprop": "url|size|extmetadata", "iiurlwidth": 330, "maxlag": 5},
                             headers=UA, timeout=60)
            try:
                q = r.json().get("query", {})
                break
            except ValueError:
                print(f"commons api {r.status_code}; waiting {60 * (attempt + 1)} s", file=sys.stderr)
                time.sleep(60 * (attempt + 1))
        if q is None:
            print("commons api: gave up on one batch", file=sys.stderr)
            continue
        norm = {n["to"]: n["from"] for n in q.get("normalized", [])}
        for p in q.get("pages", {}).values():
            if "imageinfo" not in p:
                continue
            ii = p["imageinfo"][0]
            md = ii.get("extmetadata") or {}
            title = norm.get(p["title"], p["title"])[5:]
            info[title] = {"thumb": ii.get("thumburl") or ii.get("url"), "width": ii.get("width"), "height": ii.get("height"),
                           "license": (md.get("LicenseShortName") or {}).get("value", ""),
                           "artist": re.sub("<[^>]+>", "", (md.get("Artist") or {}).get("value", "")).strip()[:80],
                           "page": ii.get("descriptionurl")}
        time.sleep(3)
    return info


def cached_json(name, make):
    path = os.path.join(CACHE, name)
    if os.path.exists(path):
        with open(path) as fh:
            return json.load(fh)
    data = make()
    with open(path, "w") as fh:
        json.dump(data, fh)
    return data


CACHED_ONLY = "--cached-only" in sys.argv     # build from what is already downloaded; no new image downloads


def fetch_image(url):
    """The thumbnail's bytes, from the cache or Commons (waits and retries when rate limited)."""
    path = os.path.join(CACHE, "raw", hashlib.sha1(url.encode()).hexdigest())
    if os.path.exists(path):
        with open(path, "rb") as fh:
            return fh.read()
    if CACHED_ONLY:
        raise LookupError("not downloaded yet")
    for attempt in range(4):
        r = requests.get(url, headers=UA, timeout=30)
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
            with open(path, "wb") as fh:
                fh.write(r.content)
            time.sleep(1.0)
            return r.content
        wait = 60 * (attempt + 1) if r.status_code == 429 else 5
        print(f"image {r.status_code}; waiting {wait} s", file=sys.stderr)
        time.sleep(wait)
    raise RuntimeError(f"download failed ({r.status_code})")


def _trim(img):
    box = img.getchannel("A").point(lambda a: 255 if a > 16 else 0).getbbox()
    return img.crop(box) if box else img


def _symbol_at_an_end(img):
    """The symbol of a wide 'symbol + name' mark: on the left, or else on the right (Walmart's spark)."""
    part = _symbol_on_the_left(img)
    if part is None:
        flipped = _symbol_on_the_left(img.transpose(Image.FLIP_LEFT_RIGHT))
        part = flipped.transpose(Image.FLIP_LEFT_RIGHT) if flipped is not None else None
    return part


def _symbol_on_the_left(img):
    """For a wide 'symbol + name' logo: the part left of the first clear vertical gap, when it is roughly square and
    nearly as tall as the whole mark. None when there is no such part."""
    a = np.array(img.getchannel("A")) > 16
    h, w = a.shape
    cols = a.any(axis=0)
    min_gap = max(2, int(0.025 * w))
    x, seen = 0, False
    while x < w:
        if cols[x]:
            seen = True
            x += 1
            continue
        run = x
        while run < w and not cols[run]:
            run += 1
        if seen and run - x >= min_gap and run < w:
            part = _trim(img.crop((0, 0, x, h)))
            pw, ph = part.size
            if ph >= 0.6 * h and 0.5 <= pw / ph <= 1.8:
                return part
            return None
        x = run
    return None


WIDE_H = 56                 # word marks: 56 px tall (shown at 28), at most 8 times as wide


def make_wide(raw):
    """A word mark (too wide for a square) trimmed onto a transparent strip WIDE_H tall, or (None, reason)."""
    img = Image.open(io.BytesIO(raw)).convert("RGBA")
    arr = np.array(img)
    if arr[..., 3].min() == 255:
        corners = np.concatenate([arr[0, 0, :3], arr[0, -1, :3], arr[-1, 0, :3], arr[-1, -1, :3]])
        if corners.min() > 235:
            arr[..., 3] = np.where(arr[..., :3].min(axis=2) > 240, 0, 255)
            img = Image.fromarray(arr)
    img = _trim(img)
    w, h = img.size
    if not w or not h or w / h > 12:
        return None, "too wide"
    small = np.asarray(img.resize((min(w, 160), min(h, 40))), dtype=float)
    seen = small[..., 3] > 128
    if seen.any() and float((small[..., :3][seen] / 255 @ np.array([0.2126, 0.7152, 0.0722])).mean()) > 0.9:
        return None, "white"
    scale = WIDE_H / h
    return img.resize((max(1, round(w * scale)), WIDE_H), Image.LANCZOS), None


def make_square(raw):
    """Trim, cut a wide mark down to its symbol, reject white or unreadably wide marks, fit into SIZE x SIZE.
    Returns (image, None) or (None, reason)."""
    img = Image.open(io.BytesIO(raw)).convert("RGBA")
    arr = np.array(img)
    if arr[..., 3].min() == 255:                       # opaque: a plain white background becomes transparent
        corners = np.concatenate([arr[0, 0, :3], arr[0, -1, :3], arr[-1, 0, :3], arr[-1, -1, :3]])
        if corners.min() > 235:
            arr[..., 3] = np.where(arr[..., :3].min(axis=2) > 240, 0, 255)
            img = Image.fromarray(arr)
    img = _trim(img)
    w, h = img.size
    if w == 0 or h == 0:
        return None, "empty"
    if w / h > MAX_ASPECT:
        part = _symbol_at_an_end(img)
        if part is None:
            return None, "wide"
        img = part
        w, h = img.size
    small = np.asarray(img.resize((min(w, 80), min(h, 80))), dtype=float)
    seen = small[..., 3] > 128
    if seen.any():
        rgb = small[..., :3][seen] / 255
        if float((rgb @ np.array([0.2126, 0.7152, 0.0722])).mean()) > 0.9:
            return None, "white"
    inner = SIZE - 2 * PAD
    scale = min(inner / w, inner / h)
    img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas.paste(img, ((SIZE - img.width) // 2, (SIZE - img.height) // 2), img)
    return canvas, None


def write_credits_page(rows):
    """frontend/public/logos/credits.html: every logo's file, licence and author (linked from the site footer; some
    Commons licences ask for this). It also links to the portrait credits, which tools/build_portraits.py writes."""
    import html
    body = "\n".join(
        f"<tr><td>{html.escape(s)}</td><td><a href=\"{html.escape(page or '')}\">{html.escape(f)}</a></td>"
        f"<td>{html.escape(lic or '')}</td><td>{html.escape(who or '—')}</td></tr>" for s, f, page, lic, who in rows)
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>Logo credits</title>
<style>
:root {{ color-scheme: light dark; --bg: #f3f6fb; --fg: #0a1f44; --muted: #566b92; --line: #d9e2f0; --link: #1a4aa8; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg: #0e1625; --fg: #dde3ee; --muted: #8494b2; --line: #223049; --link: #8ab7ff; }} }}
body {{ margin: 0; padding: 24px 16px; background: var(--bg); color: var(--fg); font: 14px/1.5 system-ui, sans-serif; }}
main {{ max-width: 960px; margin: 0 auto; }} h1 {{ font-size: 20px; font-weight: 600; margin: 0 0 6px; }}
p {{ color: var(--muted); margin: 0 0 16px; }} a {{ color: var(--link); }}
.wrap {{ overflow-x: auto; }} table {{ border-collapse: collapse; width: 100%; font-size: 13px; }}
th, td {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }}
th {{ color: var(--muted); font-weight: 500; }} td:first-child {{ font-weight: 600; white-space: nowrap; }}
</style></head><body><main>
<h1>Company logo credits</h1>
<p>Logos come from Wikimedia Commons (found through Wikidata) and were resized for this site on {date.today().isoformat()}.
They are trademarks of their companies, shown only to identify them.</p>
<p>The portraits beside the quote of the day are credited on <a href="/img/portraits/credits.html">their own page</a>.</p>
<div class="wrap"><table><thead><tr><th>Ticker</th><th>File</th><th>Licence</th><th>Author</th></tr></thead>
<tbody>
{body}
</tbody></table></div></main></body></html>
"""
    with open(os.path.join(os.path.dirname(CREDITS), "credits.html"), "w") as fh:
        fh.write(page)


def main():
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(os.path.join(CACHE, "raw"), exist_ok=True)
    syms = universe()
    print(f"{len(syms)} tickers")
    names = cached_json(f"names-{date.today().isoformat()}.json", lambda: our_names(syms))
    print(f"names for {len(names)}")
    wd = cached_json(f"wikidata-{date.today().isoformat()}.json", lambda: wikidata(syms))
    chosen = {}
    for s in syms:
        if s in BLOCK:
            continue
        rec = pick_item(wd.get(s, []), names.get(s))
        if s in OVERRIDE:
            rec = {"item": None, "label": s, "icons": [OVERRIDE[s]], "logos": []}
        if rec and (rec["icons"] or rec["logos"]):
            chosen[s] = rec
    print(f"wikidata: {len(wd)} tickers listed, {len(chosen)} matched with an image")
    files = [f for r in chosen.values() for f in r["icons"] + r["logos"]]
    known = cached_json("commons-info.json", lambda: {})
    missing = [f for f in dict.fromkeys(files) if f not in known]
    if missing:
        known.update(commons_info(missing))
        with open(os.path.join(CACHE, "commons-info.json"), "w") as fh:
            json.dump(known, fh)
    info = known
    made, skipped, credits, credit_rows = [], {}, [], []
    wide_made, wide_dir = [], os.path.join(OUT, "wide")
    os.makedirs(wide_dir, exist_ok=True)
    for s, rec in sorted(chosen.items()):
        wide_candidate = None
        for f in rec["icons"] + rec["logos"]:
            meta = info.get(f)
            if not meta or not meta["thumb"]:
                skipped[f"{s}: no file"] = 1
                continue
            try:
                img, why = make_square(fetch_image(meta["thumb"]))
            except Exception as e:
                img, why = None, f"error {type(e).__name__}"
            if img is None:
                skipped[f"{s}: {why}"] = 1
                if why == "wide" and wide_candidate is None:
                    wide_candidate = (f, meta)
                continue
            img.save(os.path.join(OUT, f"{s}.png"), "PNG", optimize=True)
            made.append(s)
            credits.append(f"| {s} | [{f}]({meta['page']}) | {meta['license']} | {meta['artist'] or '—'} |")
            credit_rows.append((s, f, meta["page"], meta["license"], meta["artist"]))
            break
        else:
            if wide_candidate:                      # no square logo: keep the word mark for the quote page
                f, meta = wide_candidate
                try:
                    img, why = make_wide(fetch_image(meta["thumb"]))
                except Exception:
                    img = None
                if img is not None:
                    img.save(os.path.join(wide_dir, f"{s}.png"), "PNG", optimize=True)
                    wide_made.append(s)
                    credits.append(f"| {s} (word mark) | [{f}]({meta['page']}) | {meta['license']} | {meta['artist'] or '—'} |")
                    credit_rows.append((s, f, meta["page"], meta["license"], meta["artist"]))
    # second source: the icon each remaining company publishes on its own website (tools/logo_site_icons.py);
    # kept in the cache so later runs (and --cached-only) reuse it; SITE_BLOCK lists icons rejected by eye
    site_dir = os.path.join(CACHE, "site")
    os.makedirs(site_dir, exist_ok=True)
    site_meta_path = os.path.join(CACHE, "site_icons.json")
    site_meta = cached_json("site_icons.json", lambda: {})
    missing = [s for s in syms if s not in made and s not in SITE_BLOCK]      # BLOCK is for Commons files only
    if not CACHED_ONLY or "--site-icons" in sys.argv:          # --cached-only --site-icons: websites yes, Commons no
        todo = [s for s in missing if s not in site_meta]
        if todo:
            from tools.logo_site_icons import fill
            for s, (img, url, site) in fill(todo).items():
                img.save(os.path.join(site_dir, f"{s}.png"), "PNG", optimize=True)
                site_meta[s] = {"url": url, "site": site}
            for s in todo:
                site_meta.setdefault(s, {"url": None})            # tried: no usable icon (not retried every run)
            with open(site_meta_path, "w") as fh:
                json.dump(site_meta, fh)
    site_made = []
    for s in missing:
        m = site_meta.get(s) or {}
        src = os.path.join(site_dir, f"{s}.png")
        if m.get("url") and os.path.exists(src):
            Image.open(src).save(os.path.join(OUT, f"{s}.png"), "PNG", optimize=True)
            made.append(s)
            site_made.append(s)
            host = urlparse(m.get("site") or m["url"]).netloc
            credits.append(f"| {s} | [website icon]({m['url']}) | company's own icon, {host} | — |")
            credit_rows.append((s, f"Website icon ({host})", m["url"], "The company's own website icon", None))
    print(f"website icons used for {len(site_made)} tickers")
    for f in os.listdir(OUT):                       # logos from an earlier run that no longer pass
        if f.endswith(".png") and f[:-4] not in made:
            os.remove(os.path.join(OUT, f))
    for f in os.listdir(wide_dir):
        if f.endswith(".png") and f[:-4] not in wide_made:
            os.remove(os.path.join(wide_dir, f))
    with open(os.path.join(OUT, "index.json"), "w") as fh:
        json.dump({"updated": date.today().isoformat(), "source": "Wikidata / Wikimedia Commons", "tickers": made,
                   "wide": wide_made}, fh,
                  separators=(",", ":"))
    with open(CREDITS, "w") as fh:
        fh.write("# Company logos\n\nFrom Wikimedia Commons (via Wikidata), built by backend/tools/build_logos.py on "
                 f"{date.today().isoformat()}. Logos are trademarks of their companies, shown only to identify them.\n\n"
                 "| Ticker | File | Licence | Author |\n|---|---|---|---|\n" + "\n".join(credits) + "\n")
    write_credits_page(credit_rows)
    reasons = {}
    for k in skipped:
        r = k.split(": ", 1)[1]
        reasons[r] = reasons.get(r, 0) + 1
    print(f"logos made: {len(made)} of {len(syms)}, word marks for {len(wide_made)} more; skipped files by reason: {reasons}")


if __name__ == "__main__":
    main()
