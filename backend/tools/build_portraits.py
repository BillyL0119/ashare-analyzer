"""
The ink-and-gold portraits beside the quote of the day, and the memorial picture.

Each person quoted in backend/data/quotes.json gets a small drawing in one house style: navy ink for the lines and
the darkest parts, flat gold for the shade, white paper for the rest. The drawings are made by this program from
free-licence photographs and paintings on Wikimedia Commons (public domain, CC BY, CC BY-SA: nothing else), and every
source is credited on a public page.

What it writes
    frontend/public/img/portraits/<slug>.webp      the drawings, 320 x 320
    frontend/public/img/portraits/credits.html     file, author and licence of every source (the picture links here)
    frontend/public/img/memorial/<key>-lg.webp, -sm.webp     the memorial photograph, cut out and toned navy
    frontend/src/assets/memorial/<key>.webp        a 616 px copy the site carries inside a script (QuoteBanner.jsx)
    backend/data/quotes.json                       "portrait": "<slug>" on every quote of a person who has a drawing

How to run it (on a Mac: faces and cut-outs come from the Vision framework that ships with macOS)
    uv venv /tmp/portraits-venv --python 3.11
    uv pip install --python /tmp/portraits-venv/bin/python numpy pillow opencv-python-headless requests \
        pyobjc-framework-Vision pyobjc-framework-Quartz
    /tmp/portraits-venv/bin/python backend/tools/build_portraits.py              everything
    ... build_portraits.py draw ray-dalio howard-marks        only these drawings
    ... build_portraits.py memorial                           only the memorial picture
    ... build_portraits.py pages                              credits page and quotes.json (plain Python, any machine)
    ... build_portraits.py sheet /tmp/sheet.png               all drawings on one sheet, to look them over
    ... build_portraits.py grid ray-dalio /tmp/grid.png       the framed photo under a tenth-grid, to place boxes

Adding a person: find a photograph on Commons whose licence is in LICENCES, add a line to PEOPLE (the author exactly
as quotes.json spells it), run the tool, look at the sheet. A person with no usable free photograph goes into
NO_PORTRAIT with the reason: their quotes are shown without a picture. backend/tests/test_quotes.py fails when a
quoted author is in neither table, when a drawing or its credit is missing, or when a licence is not an allowed one.

Downloads are kept in backend/data/portrait_cache/ (not in git). Wikimedia limits scripts hard on original files and
odd sizes; the standard thumbnail widths (250, 330, 500, 960, 1280, 1920, 3840) come at once, so `width` below is one
of those wherever the file is larger. Requests carry a generic User-Agent and nothing about this site.
"""
import html
import json
import os
import sys
import time
from urllib.parse import quote as urlquote

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, "..", ".."))
OUT = os.path.join(ROOT, "frontend", "public", "img", "portraits")
MEMORIAL_OUT = os.path.join(ROOT, "frontend", "public", "img", "memorial")
MEMORIAL_SITE = os.path.join(ROOT, "frontend", "src", "assets", "memorial")
CACHE = os.path.join(ROOT, "backend", "data", "portrait_cache")
QUOTES = os.path.join(ROOT, "backend", "data", "quotes.json")
UA = {"User-Agent": "portrait-build-script/1.0 (educational project; one-off download of free-licence photos)"}
API = "https://commons.wikimedia.org/w/api.php"

# The only licences a source may have, with the page each is linked to. A drawing made from a share-alike source
# is offered under that same licence (the credits page says so).
LICENCES = {
    "Public domain": None,
    "CC BY 2.0": "https://creativecommons.org/licenses/by/2.0/",
    "CC BY 4.0": "https://creativecommons.org/licenses/by/4.0/",
    "CC BY-SA 2.0": "https://creativecommons.org/licenses/by-sa/2.0/",
    "CC BY-SA 3.0": "https://creativecommons.org/licenses/by-sa/3.0/",
    "CC BY-SA 4.0": "https://creativecommons.org/licenses/by-sa/4.0/",
}

# slug: author (as in quotes.json), file (its title on Commons), width (of the copy that is downloaded), by (who
# made it), year, licence (as Commons states it; checked again at every download), opts (drawing options, see
# DEFAULTS), note (shown on the credits page).
PEOPLE = {
    "warren-buffett": dict(
        author="Warren Buffett", width=1920, by="Anthony Quintano", year="2010", licence="CC BY 4.0",
        file='Warren Buffett "Wall Street Money Never Sleeps" Premiere, New York City, 2010 (55362076477).jpg'),
    "charlie-munger": dict(
        author="Charlie Munger", width=477, by="Nick, on Flickr", year="2010", licence="CC BY 2.0",
        file="Charlie Munger (cropped).jpg"),
    "ray-dalio": dict(
        author="Ray Dalio", width=1920, by="Web Summit", year="2018", licence="CC BY 2.0",
        file="Web Summit 2018 - Forum - Day 2, November 7 HM1 7481 (44858045925).jpg",
        # his raised hand is painted over as jacket; the headset arm along the jaw is taken off
        opts=dict(heal=((0.17, 0.725, 0.435, 1.0, 0.0), (0.35, 0.575, 0.44, 0.68)), trim=((0.33, 0.575, 0.44, 0.68),))),
    "george-soros": dict(
        author="George Soros", width=1162, by="Aris Oikonomou, © European Union", year="2017", licence="CC BY 4.0",
        file="George Soros - May 31, 2017.jpg"),
    "benjamin-graham": dict(
        author="Benjamin Graham", width=330, by="Unknown photographer", year="1950", licence="Public domain",
        file="Benjamin Graham (1894-1976) portrait on 23 March 1950.jpg",
        opts=dict(erase=((0.30, 0.51, 0.368, 0.655),))),          # the edge of the chair beside his jaw
    "jesse-livermore": dict(
        author="Jesse Livermore", width=359, by="Acme Photo", year="1940", licence="Public domain",
        file="Press photo of Jesse Livermore in 1940 (cropped).jpg"),
    "baron-rothschild": dict(
        author="Baron Rothschild", width=1802, by="Moritz Daniel Oppenheim (painting)", year="1853",
        licence="Public domain", file="Nathan Mayer Rothschild by Moritz Daniel Oppenheim 1853.jpg",
        note="Nathan Mayer Rothschild (1777–1836), to whom the saying is usually credited."),
    "paul-tudor-jones": dict(
        author="Paul Tudor Jones", width=960, by="U.S. Department of the Interior", year="2006",
        licence="Public domain", file="Paul Tudor Jones 2006.jpg"),
    "howard-marks": dict(
        author="Howard Marks", width=500, by="Kelly Writers House", year="2012", licence="CC BY 2.0",
        file="Howard Marks 2.17.12 (cropped).jpg",
        # the microphone in front of his tie, and a glass at the bottom left
        opts=dict(heal=((0.485, 0.685, 0.62, 0.83), (0.575, 0.80, 0.70, 1.0), (0.0, 0.86, 0.40, 1.0)))),
    "benjamin-franklin": dict(
        author="Benjamin Franklin", width=1920, by="Joseph Siffred Duplessis (painting)", year="about 1785",
        licence="Public domain", file="Joseph Siffrein Duplessis - Benjamin Franklin - Google Art Project.jpg"),
    "niccolo-machiavelli": dict(
        author="Niccolo Machiavelli", width=1244, by="Santi di Tito (painting)", year="16th century",
        licence="Public domain", file="Portrait of Niccolò Machiavelli by Santi di Tito.jpg"),
    "albert-einstein": dict(
        author="Albert Einstein", width=1920, by="Ferdinand Schmutzer, restored by Adam Cuerden", year="1921",
        licence="Public domain", file="Einstein 1921 by F Schmutzer - restoration.jpg"),
    "john-bogle": dict(
        author="John Bogle", width=500, by="Bill Cramer", year="2007", licence="CC BY-SA 4.0",
        file="Photo of a John C. Bogle By Bill Cramer.jpg",
        # a deeply lined face: fewer, calmer strokes
        opts=dict(line_t=0.014, smooth=5, keep=0.09, line_keep=0.05)),
    "li-ka-shing": dict(
        author="Li Ka-shing", width=1280, by="EdTech, Stanford University School of Medicine", year="2010",
        licence="CC BY 2.0", file="Li Ka Shing.jpg",
        opts=dict(erase=((0.0, 0.5, 0.34, 1.0),))),              # his clasped hands at the left
    "ren-zhengfei": dict(
        author="Ren Zhengfei", width=833, by="Georges Boulougouris, © European Union", year="2016",
        licence="CC BY 4.0", file="Ren Zhengfei (2016).jpg"),
    "jack-ma": dict(
        author="Jack Ma", width=960, by="Foundations World Economic Forum", year="2018", licence="CC BY 2.0",
        file="Enabling eCommerce- Small Enterprises, Global Players (39008130265) (cropped).jpg"),
    "wang-jianlin": dict(
        author="Wang Jianlin", width=1920, by="World Economic Forum", year="2009", licence="CC BY-SA 2.0",
        file="Wang Jianlin - Annual Meeting of the New Champions Dalian 2009.jpg",
        # the interpreter's earpiece and its cable; his hand at the bottom
        opts=dict(heal=((0.705, 0.40, 0.86, 0.555), (0.60, 0.85, 0.88, 1.0)), trim=((0.78, 0.50, 1.0, 0.67),))),
    "robert-arnott": dict(
        author="Robert Arnott", width=1280, by="Gage Skidmore", year="2016", licence="CC BY-SA 2.0",
        file="Rob Arnott.jpg",
        opts=dict(heal=((0.30, 0.80, 0.43, 1.0),))),             # the clip-on microphone
    "john-maynard-keynes": dict(
        author="John Maynard Keynes", width=500, by="Unknown photographer", year="1929", licence="Public domain",
        file="John Maynard Keynes (1929).jpg"),
    "steve-jobs": dict(
        author="Steve Jobs", width=1280, by="Matthew Yohe, cropped by MetalGearLiquid", year="2010",
        licence="CC BY-SA 3.0", file="Steve Jobs Headshot 2010-CROP2.jpg"),
    "elon-musk": dict(
        author="Elon Musk", width=1280, by="Gage Skidmore", year="2025", licence="CC BY-SA 4.0",
        file="Elon Musk (54816836217) (cropped 2) (b).jpg"),
    "jeff-bezos": dict(
        author="Jeff Bezos", width=500, by="Seattle City Council", year="2018", licence="CC BY 2.0",
        file="Jeff Bezos at Amazon Spheres Grand Opening in Seattle - 2018 (39074799225) (cropped).jpg"),
    "mark-zuckerberg": dict(
        author="Mark Zuckerberg", width=1280, by="Jeff Sainlar / Meta", year="2025", licence="CC BY-SA 4.0",
        file="Mark Zuckerberg (2025) (cropped).jpg"),
    "cao-dewang": dict(
        author="Cao Dewang", width=960, by="Wang Ping / Voice of America", year="2017", licence="Public domain",
        file="曹德旺.jpg"),
    "mark-twain": dict(
        author="Mark Twain", width=1920, by="Unknown photographer / Library of Congress", year="1907",
        licence="Public domain", file="MarkTwain.LOC.jpg",
        opts=dict(fit=False, face_h=0.33)),                       # the hair needs the room
}

# Quoted people without a drawing, and why (looked for on Commons on 2 December 2026). Their quotes are shown
# without a picture.
NO_PORTRAIT = {
    "Peter Lynch": "no photograph on Commons",
    "John Templeton": "no photograph on Commons",
    "Duan Yongping": "no photograph on Commons",
    "Elroy Dimson": "no photograph on Commons",
    "William Bernstein": "no photograph on Commons",
    "Carl Icahn": "the one file is a 1980s press-conference scan uploaded as the uploader's own work: licence doubtful",
    "Harry Markowitz": "only a 1945 yearbook print, too coarse to draw from",
}

# The memorial photograph (services/daily_quote.py MEMORIAL["photo"] names the key). crop: top and bottom of the
# part of the photo that is kept, as shares of its height.
MEMORIAL = {
    "buffett": dict(
        name="Warren Buffett", width=1281, by="U.S. International Trade Administration", year="2015",
        licence="Public domain", file="Warren Buffett at the 2015 SelectUSA Investment Summit.jpg",
        crop=(0.0, 0.92), note="A still from the agency's video of the SelectUSA Investment Summit."),
}


# ---------------------------------------------------------------------------------------------------------------
# Plain Python: the credits page and the data file. Nothing below this line up to the next rule needs the Mac.

def page_url(title):
    return "https://commons.wikimedia.org/wiki/File:" + urlquote(title.replace(" ", "_"), safe="_(),-.")


def _credit_line(rec):
    lic = rec["licence"]
    link = LICENCES[lic]
    licence = f'<a href="{html.escape(link)}" rel="license">{html.escape(lic)}</a>' if link else html.escape(lic)
    note = f' {html.escape(rec["note"])}' if rec.get("note") else ""
    return (f'<a href="{html.escape(page_url(rec["file"]))}">{html.escape(rec["file"])}</a>, '
            f'{html.escape(rec["by"])}, {html.escape(rec["year"])}. {licence}.{note}')


def credits_html():
    rows = "\n".join(
        f'<li id="{slug}"><img src="{slug}.webp" alt="" width="72" height="72" loading="lazy">'
        f'<div><b>{html.escape(rec["author"])}</b><span>Drawn from {_credit_line(rec)}</span></div></li>'
        for slug, rec in sorted(PEOPLE.items(), key=lambda kv: kv[1]["author"]))
    memorial = "\n".join(
        f'<li id="memorial-{key}"><div><b>{html.escape(rec["name"])}</b><span>{_credit_line(rec)}</span></div></li>'
        for key, rec in MEMORIAL.items())
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><title>Portrait credits</title>
<style>
:root {{ color-scheme: light dark; --bg: #f3f6fb; --fg: #0a1f44; --muted: #566b92; --line: #d9e2f0; --link: #1a4aa8; --mark: #e4ebf7; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg: #0e1625; --fg: #dde3ee; --muted: #8494b2; --line: #223049; --link: #8ab7ff; --mark: #18243b; }} }}
body {{ margin: 0; padding: 24px 16px; background: var(--bg); color: var(--fg); font: 14px/1.5 system-ui, sans-serif; }}
main {{ max-width: 760px; margin: 0 auto; }} h1 {{ font-size: 20px; font-weight: 600; margin: 0 0 6px; }}
h2 {{ font-size: 16px; font-weight: 600; margin: 32px 0 6px; }}
p {{ color: var(--muted); margin: 0 0 12px; }} a {{ color: var(--link); }}
ul {{ list-style: none; margin: 16px 0 0; padding: 0; border-top: 1px solid var(--line); }}
li {{ display: flex; gap: 16px; align-items: center; padding: 12px 8px; border-bottom: 1px solid var(--line); }}
li:target {{ background: var(--mark); }}
li img {{ flex: none; width: 72px; height: 72px; border-radius: 50%; background: #fff; border: 1px solid #c9a24d; }}
li b {{ display: block; font-weight: 600; }} li span {{ display: block; color: var(--muted); font-size: 13px; overflow-wrap: anywhere; }}
</style></head><body><main>
<h1>Portrait credits</h1>
<p>The portraits beside the quote of the day are drawn by a program from the photographs and paintings listed here,
all from Wikimedia Commons: ink for the lines and the darkest parts, flat gold for the shade, the rest left white.
Each drawing is cropped from its source and much simplified.</p>
<p>A drawing made from a photograph under a share-alike licence (CC BY-SA) is offered under that same licence.
Company logos have <a href="/logos/credits.html">their own credits page</a>.</p>
<ul>
{rows}
</ul>
<h2>Memorial photograph</h2>
<p>Cut out of its background and toned in navy.</p>
<ul>
{memorial}
</ul>
</main></body></html>
"""


def apply_to_quotes(quotes):
    """`portrait` set on every quote of a person who has a drawing, and taken off every other quote."""
    slug_of = {rec["author"]: slug for slug, rec in PEOPLE.items()}
    out = []
    for q in quotes:
        q = {k: v for k, v in q.items() if k != "portrait"}
        if q.get("author") in slug_of:
            q["portrait"] = slug_of[q["author"]]
        out.append(q)
    return out


def write_pages():
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "credits.html"), "w", encoding="utf-8") as fh:
        fh.write(credits_html())
    with open(QUOTES, encoding="utf-8") as fh:
        quotes = json.load(fh)
    new = apply_to_quotes(quotes)
    unknown = sorted({q["author"] for q in new} - {r["author"] for r in PEOPLE.values()} - set(NO_PORTRAIT))
    if unknown:
        print("quoted but in neither PEOPLE nor NO_PORTRAIT:", ", ".join(unknown))
    with open(QUOTES, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(new, ensure_ascii=False, indent=2))          # as the file is kept: no newline at the end
    print(f"credits page written; {sum('portrait' in q for q in new)} of {len(new)} quotes have a portrait")


# ---------------------------------------------------------------------------------------------------------------
# Downloads

def _get(url, params=None, tries=5, wait=8):
    import requests
    for i in range(tries):
        r = requests.get(url, params=params, headers=UA, timeout=90)
        if r.status_code == 429:                                   # the limit for scripts: wait and ask again
            pause = min(int(r.headers.get("retry-after") or wait * (i + 1)), 120)
            print(f"  asked to wait {pause}s")
            time.sleep(pause)
            continue
        r.raise_for_status()
        return r
    raise RuntimeError(f"still rate-limited after {tries} tries: {url[:90]}")


def source_path(key):
    return os.path.join(CACHE, key + ".jpg")


def fetch(key, rec):
    """The source photo of one entry, from the cache or from Commons. Stops when Commons no longer states the
    licence written in the table: a person has to look before the picture is used again."""
    path = source_path(key)
    if os.path.exists(path):
        return path
    os.makedirs(CACHE, exist_ok=True)
    r = _get(API, {"action": "query", "format": "json", "titles": "File:" + rec["file"], "prop": "imageinfo",
                   "iiprop": "url|size|extmetadata", "iiurlwidth": rec["width"]})
    info = next(iter(r.json()["query"]["pages"].values()))["imageinfo"][0]
    stated = info["extmetadata"].get("LicenseShortName", {}).get("value", "")
    if stated != rec["licence"]:
        raise SystemExit(f"{key}: Commons now says '{stated}', the table says '{rec['licence']}'. Not downloaded.")
    time.sleep(1.0)
    img = _get(info.get("thumburl") or info["url"])
    if not img.headers.get("content-type", "").startswith("image/"):
        raise SystemExit(f"{key}: got {img.headers.get('content-type')} instead of a picture")
    with open(path, "wb") as fh:
        fh.write(img.content)
    print(f"  downloaded {key} ({len(img.content) // 1024} KB)")
    time.sleep(1.5)
    return path


# ---------------------------------------------------------------------------------------------------------------
# The Mac's vision framework: where the face is, and which pixels are the person. The models ship with macOS.

def _handler(path):
    import Vision
    from Foundation import NSURL
    return Vision.VNImageRequestHandler.alloc().initWithURL_options_(NSURL.fileURLWithPath_(path), None)


def _buffer_to_array(buf):
    import numpy as np
    import Quartz
    Quartz.CVPixelBufferLockBaseAddress(buf, Quartz.kCVPixelBufferLock_ReadOnly)
    try:
        w, h = Quartz.CVPixelBufferGetWidth(buf), Quartz.CVPixelBufferGetHeight(buf)
        bpr = Quartz.CVPixelBufferGetBytesPerRow(buf)
        fmt = Quartz.CVPixelBufferGetPixelFormatType(buf)
        raw = bytes(Quartz.CVPixelBufferGetBaseAddress(buf).as_buffer(bpr * h))
        if fmt == Quartz.kCVPixelFormatType_OneComponent8:
            return np.frombuffer(raw, np.uint8).reshape(h, bpr)[:, :w].astype(np.float32) / 255.0
        if fmt == Quartz.kCVPixelFormatType_OneComponent32Float:
            return np.frombuffer(raw, np.float32).reshape(h, bpr // 4)[:, :w].copy()
        raise ValueError(f"pixel format {fmt:#x}")
    finally:
        Quartz.CVPixelBufferUnlockBaseAddress(buf, Quartz.kCVPixelBufferLock_ReadOnly)


def _to_size(mask, size):
    import numpy as np
    from PIL import Image
    small = Image.fromarray((np.clip(mask, 0, 1) * 255).astype(np.uint8))
    return np.asarray(small.resize(size, Image.BICUBIC), np.float32) / 255.0


def faces(path):
    """[{"box": (x, y, w, h) from the top left, "eyes": ((x, y), (x, y)), "mouth": (x, y)}], the biggest first."""
    import numpy as np
    import Vision
    from PIL import Image
    w, h = Image.open(path).size
    req = Vision.VNDetectFaceLandmarksRequest.alloc().init()
    _handler(path).performRequests_error_([req], None)
    out = []
    for f in (req.results() or []):
        bb = f.boundingBox()                                       # shares of the picture, measured from the bottom left
        x, y, bw, bh = bb.origin.x * w, (1 - bb.origin.y - bb.size.height) * h, bb.size.width * w, bb.size.height * h
        lm = f.landmarks()

        def centre(region):
            if region is None:
                return None
            n = region.pointCount()
            pts = region.normalizedPoints()
            pts = pts.as_tuple(n) if hasattr(pts, "as_tuple") else pts
            p = np.array([(q.x, q.y) for q in pts[:n]], float)
            if not len(p):
                return None
            c = p.mean(axis=0)                                     # inside the face box, measured from its bottom left
            return (x + c[0] * bw, y + (1 - c[1]) * bh)

        le, re_, mo = (centre(lm.leftEye()), centre(lm.rightEye()), centre(lm.outerLips())) if lm is not None else (None,) * 3
        out.append({"box": (x, y, bw, bh), "eyes": (le, re_), "mouth": mo})
    return sorted(out, key=lambda f: -f["box"][2] * f["box"][3])


def person_masks(path):
    """One cut-out per person in the picture (0..1, at the picture's size); one of everybody on an older system."""
    import Quartz
    import Vision
    from Foundation import NSIndexSet
    from PIL import Image
    size = Image.open(path).size
    try:
        req = Vision.VNGeneratePersonInstanceMaskRequest.alloc().init()
        h = _handler(path)
        h.performRequests_error_([req], None)
        res = req.results() or []
        if res:
            obs, out = res[0], []
            idx = obs.allInstances()
            i = idx.firstIndex()
            while i != Quartz.NSNotFound and i < 64:
                buf, _ = obs.generateScaledMaskForImageForInstances_fromRequestHandler_error_(
                    NSIndexSet.indexSetWithIndex_(i), h, None)
                if buf is not None:
                    out.append(_to_size(_buffer_to_array(buf), size))
                i = idx.indexGreaterThanIndex_(i)
            if out:
                return out
    except Exception as e:                                         # the request is missing on this system
        print("  one cut-out per person is not available:", repr(e)[:100])
    req = Vision.VNGeneratePersonSegmentationRequest.alloc().init()
    req.setQualityLevel_(Vision.VNGeneratePersonSegmentationRequestQualityLevelAccurate)
    req.setOutputPixelFormat_(Quartz.kCVPixelFormatType_OneComponent8)
    _handler(path).performRequests_error_([req], None)
    res = req.results() or []
    return [_to_size(_buffer_to_array(res[0].pixelBuffer()), size)] if res else []


def subject_mask(path):
    """The main subject, for paintings in which the person request sees nobody."""
    import Vision
    from PIL import Image
    size = Image.open(path).size
    req = Vision.VNGenerateForegroundInstanceMaskRequest.alloc().init()
    h = _handler(path)
    h.performRequests_error_([req], None)
    res = req.results() or []
    if not res:
        return None
    buf, _ = res[0].generateScaledMaskForImageForInstances_fromRequestHandler_error_(res[0].allInstances(), h, None)
    return _to_size(_buffer_to_array(buf), size) if buf is not None else None


# ---------------------------------------------------------------------------------------------------------------
# The drawing. The person is cut out and framed from the face outwards, so every head has the same size and place.
# Tones are evened out against the face. The ink comes from two passes that both follow the edges of the picture
# (so lines stay lines instead of breaking into dots): one that also fills the darkest areas, one of thin strokes
# for eyes, glasses, hair and folds. The gold is the middle tones, simplified into a few large shapes. Both layers
# lose their specks and get rounded outlines.

SIZE = 1024                                   # the working canvas (square); saved at SAVE
SAVE = 320
INK = (10, 31, 68)                            # the site's navy, #0a1f44
GOLD = (201, 162, 77)                         # #c9a24d, also the rim of the round frame in quote.css
PAPER = (255, 255, 255)

DEFAULTS = dict(
    face=0,            # which face in the photo (0 = the biggest)
    face_h=0.37,       # height of the face box as a share of the canvas
    eye_y=0.44,        # where the eyes sit, from the top
    fit=True,          # move (then enlarge) the picture so the bust runs off the bottom of the canvas
    dx=0.0, dy=0.0,    # shift of the framing, in canvas widths (positive = picture moves right / down)
    skin=0.74,         # the tone the face is brought to (0..1); higher = less ink on the face
    smooth=3,          # passes of edge-keeping smoothing for the solid areas
    keep=0.06,         # tone steps smaller than this are smoothed away in the solid areas
    line_keep=0.035,   # the same for the stroke pass
    sigma=2.2,         # line scale in pixels of the canvas
    p=18.0,            # how strongly edges are sharpened
    eps=0.50,          # ink threshold: tones below it (after sharpening) turn to ink
    phi=9.0,           # softness of that threshold
    flow=5.0,          # how far lines are smoothed along their own direction
    line_sigma=1.5,    # scale of the stroke pass
    line_t=0.006,      # how strong an edge must be to become a stroke (lower = more strokes)
    rho=0.985,         # balance of the two blurs in the stroke pass
    hair=0.55,         # the stroke threshold in the hair, as a share of line_t (white hair has faint edges)
    bold=1,            # extra pixels of weight on every stroke
    flat=0.6,          # how much uneven lighting is taken out before the gold is laid (0 = none, 1 = all)
    gold=0.40,         # share of the face that takes gold
    gold_lo=0.42, gold_hi=0.70,   # limits of the gold threshold
    outline=3,         # half-width of the outline round the silhouette (a light head on white needs it), 0 = none
    speck=90, hole=70,            # smallest ink mark / smallest paper gap inside ink that is kept (pixels)
    gold_speck=900, gold_hole=500,
    mask="person",     # person | subject | none
    flip=False,
    # Boxes are (x0, y0, x1, y1) as shares of the canvas; `grid` shows where things are.
    erase=(),          # taken out of the cut-out before drawing (hands beside the body)
    trim=(),           # in these, thin things that stick out of the cut-out are taken off (a headset arm, a cable)
    trim_px=45,        # ... thinner than this many pixels
    heal=(),           # painted over with a blend of what surrounds the box; a fifth number paints one flat tone
                       # instead (0 = dark). For a microphone, or a hand in front of the jacket.
)


def _components(mask, min_area):
    """Drop the connected parts of a 0/1 mask that are smaller than min_area."""
    import cv2
    import numpy as np
    n, lab, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= min_area
    return keep[lab]


def _clean(mask, speck, hole):
    m = _components(mask, speck)
    return ~_components(~m, hole)


def _round(mask, sigma):
    """A rounded outline with a soft edge: blur, then a steep ramp around one half."""
    import cv2
    import numpy as np
    b = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), sigma)
    return np.clip((b - 0.5) * 6 + 0.5, 0, 1)


def _frame(img, mask, face, o):
    """Scale and shift so that the face has the same size and place in every drawing."""
    import cv2
    import numpy as np
    h, w = img.shape[:2]
    x, y, bw, bh = face["box"]
    le, re_ = face["eyes"]
    ex, ey = ((le[0] + re_[0]) / 2, (le[1] + re_[1]) / 2) if le and re_ else (x + bw / 2, y + bh * 0.38)
    s = o["face_h"] * SIZE / bh
    eye_y = o["eye_y"] + o["dy"]
    if o["fit"] and s * (h - ey) + SIZE * eye_y < SIZE:          # the photo ends above the bottom edge: a floating bust
        eye_y = min(1 - s * (h - ey) / SIZE, max(eye_y, 0.50))    # first lower the head a little
        if s * (h - ey) + SIZE * eye_y < SIZE:                    # then enlarge, by a third at most
            s = min(SIZE * (1 - eye_y) / (h - ey), s * 1.33)
    tx = SIZE * (0.5 + o["dx"]) - s * ex
    ty = SIZE * eye_y - s * ey
    M = np.float32([[s, 0, tx], [0, s, ty]])
    inter = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
    out = cv2.warpAffine(img, M, (SIZE, SIZE), flags=inter, borderMode=cv2.BORDER_REPLICATE)
    inside = cv2.warpAffine(np.ones((h, w), np.float32), M, (SIZE, SIZE), flags=cv2.INTER_LINEAR, borderValue=0)
    m = cv2.warpAffine(mask, M, (SIZE, SIZE), flags=cv2.INTER_LINEAR, borderValue=0) if mask is not None else inside.copy()
    return out, m * inside, (s * x + tx, s * y + ty, s * bw, s * bh), inside


def _flow(gray, sigma=4.0):
    """The direction across the edge at every pixel (and the one along it), from the smoothed structure tensor."""
    import cv2
    import numpy as np
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    jxx = cv2.GaussianBlur(gx * gx, (0, 0), sigma)
    jyy = cv2.GaussianBlur(gy * gy, (0, 0), sigma)
    jxy = cv2.GaussianBlur(gx * gy, (0, 0), sigma)
    theta = 0.5 * np.arctan2(2 * jxy, jxx - jyy)
    nx, ny = np.cos(theta).astype(np.float32), np.sin(theta).astype(np.float32)
    return nx, ny, -ny, nx


def _grid(shape):
    import numpy as np
    ys, xs = np.mgrid[0:shape[0], 0:shape[1]].astype(np.float32)
    return xs, ys


def _two_blurs_across(I, nx, ny, sigma, k=1.6):
    """The picture blurred at two scales (sigma and k sigma), sampled across the edge only."""
    import cv2
    import numpy as np
    xs, ys = _grid(I.shape)
    s2 = sigma * k
    T = int(np.ceil(2.5 * s2))
    A = np.zeros_like(I)
    B = np.zeros_like(I)
    wa = wb = 0.0
    for d in range(-T, T + 1):
        v = cv2.remap(I, xs + d * nx, ys + d * ny, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        ga, gb = np.exp(-d * d / (2 * sigma * sigma)), np.exp(-d * d / (2 * s2 * s2))
        A += ga * v
        B += gb * v
        wa += ga
        wb += gb
    return A / wa, B / wb


def _along(S, tx, ty, sigma):
    """Smoothing along the edge direction: lines become continuous strokes."""
    import cv2
    import numpy as np
    xs, ys = _grid(S.shape)
    L = int(np.ceil(2 * sigma))
    acc = S.copy()
    wsum = 1.0
    for sign in (1.0, -1.0):
        px, py = xs.copy(), ys.copy()
        dx, dy = sign * tx, sign * ty
        for step in range(1, L + 1):
            px += dx
            py += dy
            ntx = cv2.remap(tx, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            nty = cv2.remap(ty, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            f = np.where(ntx * dx + nty * dy < 0, -1.0, 1.0).astype(np.float32)
            dx, dy = ntx * f, nty * f
            g = np.exp(-step * step / (2 * sigma * sigma))
            acc += g * cv2.remap(S, px, py, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            wsum += g
    return acc / wsum


def _blend_in(L, hole, person):
    """The tones of `hole` replaced by a smooth blend of the person's own tones around it: blurred again and again,
    from coarse to fine, with the known pixels put back each time. The background takes no part."""
    import cv2
    import numpy as np
    core = cv2.erode(person.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
    known = core & ~hole
    w = known.astype(np.float32)
    den = cv2.GaussianBlur(w, (0, 0), 48)
    start = cv2.GaussianBlur(L * w, (0, 0), 48) / np.maximum(den, 1e-4)
    rest = float(np.median(L[known])) if known.any() else 0.5
    out = np.where(known, L, np.where(den > 1e-3, start, rest)).astype(np.float32)
    for sigma in (32, 16, 8, 4, 2):
        for _ in range(8):
            out = np.where(known, L, cv2.GaussianBlur(out, (0, 0), sigma)).astype(np.float32)
    return out


def _box(b):
    return slice(int(b[1] * SIZE), int(b[3] * SIZE)), slice(int(b[0] * SIZE), int(b[2] * SIZE))


def draw(path, **options):
    """-> {"image": the drawing (PIL, SIZE x SIZE), "photo": the framed photo, "mask": the cut-out}"""
    import cv2
    import numpy as np
    from PIL import Image
    o = {**DEFAULTS, **options}
    rgb = np.asarray(Image.open(path).convert("RGB"), np.float32) / 255.0
    fs = faces(path)
    if not fs:
        raise ValueError("no face found")
    face = fs[min(o["face"], len(fs) - 1)]
    x, y, bw, bh = [int(v) for v in face["box"]]
    mask = None
    if o["mask"] == "person":
        ms = person_masks(path)
        if ms:                                                     # the person this face belongs to
            on_face = lambda m: float(m[max(y, 0):y + bh, max(x, 0):x + bw].mean())
            mask = max(ms, key=on_face)
            if on_face(mask) < 0.5:
                mask = None
    if mask is None and o["mask"] in ("person", "subject"):
        mask = subject_mask(path)
    if o["flip"]:
        rgb = rgb[:, ::-1].copy()
        mask = mask[:, ::-1].copy() if mask is not None else None
        w = rgb.shape[1]
        fx, fy, fw, fh = face["box"]
        flipped = lambda p: (w - p[0], p[1]) if p else None
        face = {"box": (w - fx - fw, fy, fw, fh), "eyes": (flipped(face["eyes"][1]), flipped(face["eyes"][0])),
                "mouth": flipped(face["mouth"])}

    img, m, fbox, inside = _frame(rgb, mask, face, o)
    for b in o["erase"]:
        m[_box(b)] = 0
    if o["trim"]:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (int(o["trim_px"]),) * 2)
        opened = cv2.morphologyEx(m, cv2.MORPH_OPEN, k)
        for b in o["trim"]:
            m[_box(b)] = opened[_box(b)]
    m = cv2.GaussianBlur(m, (0, 0), 1.5)
    person = m > 0.5

    # tone: red and green carry the face (blue shows every blemish); a gain brings the face to one level in every
    # drawing and keeps the contrast inside it
    L = 0.45 * img[..., 0] + 0.45 * img[..., 1] + 0.10 * img[..., 2]
    fx, fy, fw, fh = fbox
    yy, xx = np.mgrid[0:SIZE, 0:SIZE]
    face_zone = (((xx - (fx + fw / 2)) / (fw * 0.36)) ** 2 + ((yy - (fy + fh * 0.52)) / (fh * 0.40)) ** 2 < 1) & person
    vals = L[person]
    lo, hi = np.percentile(vals, 1.5), np.percentile(vals, 99)
    L = np.clip((L - lo) / max(hi - lo, 1e-3), 0, 1)
    skin = float(np.median(L[face_zone])) if face_zone.any() else 0.6
    L = np.clip(L * float(np.clip(o["skin"] / max(skin, 0.08), 0.6, 3.0)), 0, 1)
    hole = np.zeros(L.shape, bool)
    for b in o["heal"]:
        if len(b) > 4:
            L[_box(b)] = b[4]
        else:
            hole[_box(b)] = True
    if hole.any():
        L = np.where(hole, _blend_in(L, hole, person), L)
    L = L * m + (1 - m)                                            # paper behind the person

    S0 = L.astype(np.float32)
    S1 = cv2.bilateralFilter(S0, 0, o["line_keep"], 3)             # for strokes: only noise and pores go
    S = S0
    for _ in range(int(o["smooth"])):                               # for the solid areas: flatter
        S = cv2.bilateralFilter(S, 0, o["keep"], 4)

    # uneven light (a window on one side) is taken out in part, so gold marks local shade and not half the picture
    big = max(fh * 0.45, 20)
    base = cv2.GaussianBlur(S * m, (0, 0), big) / np.maximum(cv2.GaussianBlur(m, (0, 0), big), 1e-3)
    level = float(np.median(base[face_zone])) if face_zone.any() else 0.7
    F = np.clip(S * (level / np.maximum(base, 0.08)) ** o["flat"], 0, 1)
    F = F * m + (1 - m)

    # ink 1: sharpened across the edge and thresholded softly; fills the darkest areas
    nx, ny, tx, ty = _flow(cv2.GaussianBlur(S, (0, 0), 1.2))
    A, B = _two_blurs_across(S, nx, ny, o["sigma"])
    X = _along((1 + o["p"]) * A - o["p"] * B, tx, ty, o["flow"])
    T = np.where(X >= o["eps"], 1.0, 1.0 + np.tanh(o["phi"] * (X - o["eps"])))
    darks = (T < 0.5) & (m > 0.35)

    # ink 2: thin strokes wherever there is an edge, whatever the tone around it
    A, B = _two_blurs_across(S1, nx, ny, o["line_sigma"])
    H = _along(A - o["rho"] * B, tx, ty, o["flow"])
    hair_zone = person & ~face_zone & (yy < fy + fh * 0.42)        # above the eyes and outside the face
    lines = (H < -np.where(hair_zone, o["line_t"] * o["hair"], o["line_t"])) & (m > 0.35)
    lines = _components(lines, o["speck"])
    if o["bold"]:
        kb = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * int(o["bold"]) + 1,) * 2)
        lines = cv2.dilate(lines.astype(np.uint8), kb).astype(bool)
    ink = darks | lines

    if o["outline"]:
        k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * o["outline"] + 1,) * 2)
        solid = (cv2.GaussianBlur(person.astype(np.float32), (0, 0), 3) > 0.5).astype(np.uint8)
        edge = cv2.dilate(solid, k).astype(bool) & ~cv2.erode(solid, k).astype(bool)
        edge[-o["outline"] * 2 - 2:, :] = False                    # not along the bottom of the canvas
        photo_ends = np.ones((4 * o["outline"] + 5,) * 2, np.uint8)
        edge &= cv2.erode((inside > 0.99).astype(np.uint8), photo_ends).astype(bool)   # nor where the photo itself ends
        ink |= edge
    ink = _clean(ink, o["speck"], o["hole"])

    G = cv2.GaussianBlur(F, (0, 0), 4.0)
    t = float(np.clip(np.percentile(G[face_zone], o["gold"] * 100) if face_zone.any() else 0.6, o["gold_lo"], o["gold_hi"]))
    gold = _clean((G < t) & person, o["gold_speck"], o["gold_hole"])

    a_ink, a_gold = _round(ink, 1.3), _round(gold, 2.6)
    out = np.empty((SIZE, SIZE, 3), np.float32)
    for c in range(3):
        out[..., c] = (PAPER[c] * (1 - a_gold) + GOLD[c] * a_gold) * (1 - a_ink) + INK[c] * a_ink
    return {"image": Image.fromarray(out.astype(np.uint8)), "photo": img, "mask": m}


def draw_person(slug):
    from PIL import Image
    rec = PEOPLE[slug]
    r = draw(fetch(slug, rec), **rec.get("opts", {}))
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, slug + ".webp")
    r["image"].resize((SAVE, SAVE), Image.LANCZOS).save(path, "WEBP", quality=90, method=6)
    print(f"  {slug}: {os.path.getsize(path) / 1024:.1f} KB")


# ---------------------------------------------------------------------------------------------------------------
# The memorial picture: the person cut out of the photograph and rendered in one colour family, navy to pale blue.
# The darkest parts are let through, so a dark suit merges with the navy behind it instead of ending at a cut edge.

SHADOW, MID, LIGHT = (9, 20, 42), (86, 112, 160), (236, 241, 250)


def draw_memorial(key):
    import cv2
    import numpy as np
    from PIL import Image
    rec = MEMORIAL[key]
    path = fetch("memorial-" + key, rec)
    rgb = np.asarray(Image.open(path).convert("RGB"), np.float32) / 255.0
    m = cv2.GaussianBlur(max(person_masks(path), key=lambda a: float(a.mean())), (0, 0), 1.2)
    g = 0.30 * rgb[..., 0] + 0.59 * rgb[..., 1] + 0.11 * rgb[..., 2]
    lo, hi = np.percentile(g[m > 0.5], 2), np.percentile(g[m > 0.5], 99.5)
    g = np.clip((g - lo) / (hi - lo), 0, 1)
    g = cv2.bilateralFilter(g.astype(np.float32), 0, 0.05, 2) ** 0.92      # video-still noise goes, detail stays
    t = g[..., None]
    shadow, mid, light = (np.array(c, np.float32) for c in (SHADOW, MID, LIGHT))
    col = np.where(t < 0.5, shadow + (mid - shadow) * (t / 0.5), mid + (light - mid) * ((t - 0.5) / 0.5))
    alpha = m * (0.15 + 0.85 * np.clip((g - 0.03) / 0.22, 0, 1))
    out = np.dstack([col, alpha[..., None] * 255]).astype(np.uint8)
    top, bottom = rec["crop"]
    im = Image.fromarray(out[int(top * out.shape[0]):int(bottom * out.shape[0])], "RGBA")
    os.makedirs(MEMORIAL_OUT, exist_ok=True)
    for name, height in (("lg", 900), ("sm", 520)):
        small = im.resize((round(im.width * height / im.height), height), Image.LANCZOS)
        dst = os.path.join(MEMORIAL_OUT, f"{key}-{name}.webp")
        small.save(dst, "WEBP", quality=84, method=6)
        print(f"  {key}-{name}.webp {small.size[0]} x {small.size[1]}, {os.path.getsize(dst) // 1024} KB")
    # The copy inside a script (frontend/src/components/QuoteBanner.jsx): a script under /assets/ is kept for a year
    # and asked for as soon as the page starts, while a file under /img/ (kept a day since 2026-12-16; no-store
    # before) is asked for only after the quote names it. 616 x 482 px: the phone card at 3 pixels per point.
    os.makedirs(MEMORIAL_SITE, exist_ok=True)
    site = im.resize((616, round(im.height * 616 / im.width)), Image.LANCZOS)
    dst = os.path.join(MEMORIAL_SITE, f"{key}.webp")
    site.save(dst, "WEBP", quality=80, method=6, alpha_quality=80)
    print(f"  src/assets/memorial/{key}.webp {site.size[0]} x {site.size[1]}, {os.path.getsize(dst) // 1024} KB")


# ---------------------------------------------------------------------------------------------------------------
# Looking at the results

def _medal(im, size):
    """The round frame the site shows a drawing in (quote.css .face): a paper disc with a thin gold rim."""
    from PIL import Image, ImageDraw
    face = im.resize((size, size), Image.LANCZOS)
    disc = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(disc).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    ring = Image.new("L", ((size + 4) * 4, (size + 4) * 4), 0)
    ImageDraw.Draw(ring).ellipse((0, 0, (size + 4) * 4 - 1, (size + 4) * 4 - 1), fill=255)
    out = Image.new("RGB", (size + 8, size + 8), "white")
    out.paste(GOLD, (2, 2), ring.resize((size + 4, size + 4), Image.LANCZOS))
    out.paste(face, (4, 4), disc.resize((size, size), Image.LANCZOS))
    return out


def sheet(dst, cols=5):
    """Every finished drawing with its round version at twice the size the site shows it."""
    from PIL import Image, ImageDraw
    cells = []
    for slug, rec in PEOPLE.items():
        path = os.path.join(OUT, slug + ".webp")
        if not os.path.exists(path):
            continue
        im = Image.open(path).convert("RGB")
        cell = Image.new("RGB", (400, 290), "white")
        cell.paste(im.resize((256, 256), Image.LANCZOS), (4, 4))
        cell.paste(_medal(im, 112), (268, 4))
        d = ImageDraw.Draw(cell)
        d.text((8, 266), rec["author"], fill=INK)
        d.text((268, 136), rec["licence"], fill=(110, 120, 140))
        cells.append(cell)
    rows = (len(cells) + cols - 1) // cols
    out = Image.new("RGB", (cols * 400, rows * 290), "white")
    for i, c in enumerate(cells):
        out.paste(c, ((i % cols) * 400, (i // cols) * 290))
    out.save(dst)
    print(dst, out.size)


def grid(slug, dst):
    """The framed photo of one person, the cut-out lit and a tenth-grid over it: for placing erase/trim/heal boxes."""
    import numpy as np
    from PIL import Image, ImageDraw
    rec = PEOPLE[slug]
    opts = {k: v for k, v in rec.get("opts", {}).items() if k not in ("erase", "trim", "heal")}
    r = draw(fetch(slug, rec), **opts)
    m = r["mask"][..., None]
    im = Image.fromarray((r["photo"] * 255 * (0.35 + 0.65 * m) + 255 * 0.65 * (1 - m)).astype(np.uint8)).resize((800, 800), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    for i in range(1, 10):
        colour = (255, 0, 0) if i == 5 else (255, 255, 0)
        d.line((i * 80, 0, i * 80, 800), fill=colour)
        d.line((0, i * 80, 800, i * 80), fill=colour)
        d.text((i * 80 + 3, 3), f".{i}", fill=(255, 255, 255))
        d.text((3, i * 80 + 3), f".{i}", fill=(255, 255, 255))
    im.save(dst)
    print(dst)


def main(argv):
    cmd = argv[0] if argv else "all"
    if cmd == "pages":
        write_pages()
    elif cmd == "sheet":
        sheet(argv[1])
    elif cmd == "grid":
        grid(argv[1], argv[2])
    elif cmd == "memorial":
        for key in MEMORIAL:
            draw_memorial(key)
    elif cmd in ("draw", "all"):
        slugs = argv[1:] if cmd == "draw" and len(argv) > 1 else list(PEOPLE)
        unknown = [s for s in slugs if s not in PEOPLE]
        if unknown:
            raise SystemExit("not in PEOPLE: " + ", ".join(unknown))
        for slug in slugs:
            draw_person(slug)
        if cmd == "all":
            for key in MEMORIAL:
                draw_memorial(key)
        write_pages()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
