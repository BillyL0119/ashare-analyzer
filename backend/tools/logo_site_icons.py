"""
Second source for company logos (used by tools/build_logos.py for tickers Wikimedia has no square logo for): the
icon the company itself publishes on its website for phones and browsers (apple-touch-icon, the web-app manifest's
icons, a large favicon). Found through the company's official website on Wikidata (P856). Saved on our server like
the other logos; the credits page names the website each icon came from. A logo identifies the company; the icon is
the company's own published image of it.
"""
import io
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse

import numpy as np
import requests
from PIL import Image

SPARQL = "https://query.wikidata.org/sparql"
UA_WD = {"User-Agent": "logo-build-script/1.0 (educational project; company website addresses)"}
UA_WEB = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
          "Accept": "text/html,application/xhtml+xml,image/avif,image/webp,image/png,*/*;q=0.8"}
SITES = {"ANT": "https://www.anthropic.com"}       # not on Wikidata yet (listed 2026-11)
MIN_SIDE = 44                # shown at 18-26 px (36-52 on a retina screen): a 48 px favicon is enough


def official_sites(tickers):
    """{ticker: website} from Wikidata P856 of the company listed under the ticker on NYSE / Nasdaq / NYSE American."""
    out = dict((t, SITES[t]) for t in tickers if t in SITES)
    rest = [t for t in tickers if t not in out]
    for i in range(0, len(rest), 120):
        batch = rest[i:i + 120]
        values = " ".join(f'"{t}"' for t in batch) + " " + " ".join(f'"{t.replace(".", "-")}"' for t in batch if "." in t)
        q = f"""SELECT ?ticker ?site WHERE {{
          VALUES ?ticker {{ {values} }}
          VALUES ?ex {{ wd:Q13677 wd:Q82059 wd:Q846626 }}
          ?item p:P414 ?st . ?st ps:P414 ?ex ; pq:P249 ?ticker .
          FILTER NOT EXISTS {{ ?st pq:P582 ?end }}
          ?item wdt:P856 ?site . }}"""
        for attempt in range(4):
            r = requests.get(SPARQL, params={"query": q, "format": "json"}, headers=UA_WD, timeout=90)
            try:
                rows = r.json()["results"]["bindings"]
                break
            except ValueError:
                time.sleep(30 * (attempt + 1))
        else:
            continue
        for b in rows:
            t = b["ticker"]["value"].replace("-", ".")
            site = b["site"]["value"]
            if t not in out or len(site) < len(out[t]):            # the shortest address is usually the home page
                out[t] = site
        time.sleep(2)
    return out


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "link":
            a = dict(attrs)
            if a.get("href") and a.get("rel"):
                self.links.append(a)


def _size(s):
    m = re.search(r"(\d+)x(\d+)", s or "")
    return int(m.group(1)) if m else 0


def _candidates(base, html):
    """Icon URLs from the page, best first: apple-touch-icon, manifest icons, large favicons, then the usual paths."""
    p = _Links()
    try:
        p.feed(html)
    except Exception:
        pass
    found = []
    manifest = None
    for a in p.links:
        rel = a["rel"].lower()
        href = urljoin(base, a["href"])
        if "apple-touch-icon" in rel:
            found.append((0, -(_size(a.get("sizes")) or 180), href))
        elif rel.strip() in ("icon", "shortcut icon") and not href.lower().endswith(".svg"):
            found.append((2, -_size(a.get("sizes")), href))
        elif "manifest" in rel:
            manifest = href
    if manifest:
        try:
            m = requests.get(manifest, headers=UA_WEB, timeout=10).json()
            for ic in m.get("icons") or []:
                src = urljoin(manifest, ic.get("src", ""))
                if src and not src.lower().endswith(".svg"):
                    found.append((1, -_size(ic.get("sizes")), src))
        except Exception:
            pass
    found.sort()
    urls = [u for _, _, u in found]
    for path in ("/apple-touch-icon.png", "/apple-touch-icon-precomposed.png", "/favicon.ico"):
        urls.append(urljoin(base, path))
    return list(dict.fromkeys(urls))


def _open_icon(raw):
    img = Image.open(io.BytesIO(raw))
    if img.format == "ICO":
        sizes = img.info.get("sizes") or set()
        if sizes:
            img.size = max(sizes)                      # the largest picture inside the .ico
    img = img.convert("RGBA")
    return img


def _usable(img):
    """Large enough, roughly square, and not blank (one colour)."""
    w, h = img.size
    if min(w, h) < MIN_SIDE or max(w, h) > 2.2 * min(w, h):
        return False
    a = np.asarray(img.resize((64, 64)), dtype=float)
    seen = a[..., 3] > 32
    if seen.mean() < 0.05:
        return False
    if seen.mean() < 0.98:              # a shape on a transparent background: one colour is fine (the shape is the logo)
        return True
    lum = a[..., :3][seen] @ np.array([0.2126, 0.7152, 0.0722])
    return float(lum.std()) > 6         # a full square: must not be one flat colour


def icon_for(site):
    """(PIL image, icon url) for a company website, or (None, reason)."""
    host = urlparse(site if "://" in site else "https://" + site).netloc
    if not host:
        return None, "no host"
    base = f"https://{host}/"
    try:
        page = requests.get(base, headers=UA_WEB, timeout=12, allow_redirects=True)
        base = page.url
        html = page.text[:400_000] if "html" in page.headers.get("content-type", "") else ""
    except Exception:
        html = ""
    for url in _candidates(base, html)[:8]:
        try:
            r = requests.get(url, headers=UA_WEB, timeout=12)
            if r.status_code != 200 or not r.content:
                continue
            img = _open_icon(r.content)
        except Exception:
            continue
        if _usable(img):
            return img, url
    return None, "no usable icon"


def fit(img, size=64):
    """Transparent icons are trimmed and centred with a small margin; full-bleed icons (their own background) are
    resized whole."""
    arr = np.asarray(img)
    if arr[..., 3].min() < 250:
        box = img.getchannel("A").point(lambda v: 255 if v > 16 else 0).getbbox()
        if box:
            img = img.crop(box)
        w, h = img.size
        inner = size - 8
        s = min(inner / w, inner / h)
        img = img.resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        canvas.paste(img, ((size - img.width) // 2, (size - img.height) // 2), img)
        return canvas
    side = min(img.size)
    left, top = (img.width - side) // 2, (img.height - side) // 2
    return img.crop((left, top, left + side, top + side)).resize((size, size), Image.LANCZOS)


def fill(tickers, workers=8):
    """{ticker: (image 64x64, icon url, website)} for the tickers whose website gives a usable icon."""
    sites = official_sites(tickers)
    out = {}

    def one(t):
        img, url = icon_for(sites[t])
        return t, img, url

    with ThreadPoolExecutor(max_workers=workers) as ex:
        for t, img, url in ex.map(one, [t for t in tickers if t in sites]):
            if img is not None:
                out[t] = (fit(img), url, sites[t])
    return out


if __name__ == "__main__":
    import sys
    res = fill(sys.argv[1:] or ["SNAP", "HOOD", "AMD", "ANT"])
    print(json.dumps({t: [u, s] for t, (_, u, s) in res.items()}, indent=1))
