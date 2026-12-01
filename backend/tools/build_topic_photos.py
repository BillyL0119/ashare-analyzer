"""
Topic photos for the news page's 今日大事 (services/daily_events.py picks one per event when the event is not about a
single company with its own photo). Downloaded once from Wikimedia Commons, cropped, saved as WebP:

    backend/.venv/bin/python backend/tools/build_topic_photos.py

Writes frontend/public/img/topics/<key>-lg.webp (1200x600) and -sm.webp (480x320), and manifest.json with every
topic's description (given to the model), files, credit and the GICS sectors it stands for. The four home-page
photos are listed too (they live in /img/home/). Each photo is public domain, CC0, CC BY or CC BY-SA; picked by eye
from search results on 2026-12-01. The licence is checked again on every run.
"""
import io
import json
import os
import re
import sys
import time

import requests
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "..", "frontend", "public", "img", "topics")
UA = {"User-Agent": "photo-build-script/1.0 (educational project; small batch download of free-licence photos)"}
API = "https://commons.wikimedia.org/w/api.php"
FREE = re.compile(r"^(public domain|pd|cc0|cc by(-sa)? [0-9.]+)", re.I)
LICENSE_URLS = {"CC BY 2.0": "https://creativecommons.org/licenses/by/2.0/", "CC BY 3.0": "https://creativecommons.org/licenses/by/3.0/",
                "CC BY 4.0": "https://creativecommons.org/licenses/by/4.0/", "CC BY-SA 3.0": "https://creativecommons.org/licenses/by-sa/3.0/",
                "CC BY-SA 4.0": "https://creativecommons.org/licenses/by-sa/4.0/"}

# key: (Commons file, description for the model, GICS sectors it stands for)
TOPICS = {
    "capitol": ("Late summer at the United States Capitol, Washington, D.C LCCN2010642046.tif",
                "the US Congress, laws, the federal budget, a government shutdown", []),
    "white_house": ("Aerial view of the White House, Washington, D.C LCCN2011632834.tif",
                    "the US president, White House decisions, tariffs announced by the government", []),
    "treasury": ("U.S. Treasury Department Building, Washington, D.C LCCN2011635063.jpg",
                 "the US Treasury, government debt, bond yields, the dollar", []),
    "port": ("Container ship NYK Themis at the Port of Los Angeles.jpg",
             "trade, tariffs, imports and exports, shipping and supply chains", []),
    "oil": ("Oil Well Lake Arrowhead State Park Texas 2024.jpg", "oil and gas prices, energy companies, OPEC", ["Energy"]),
    "gold": ("Gold Ingots on white background.jpg", "gold, silver and other commodity prices", []),
    "china": ("20191112 Lujiazui skyline-16.jpg", "China's economy, Chinese companies and stocks, Chinese policy", []),
    "hongkong": ("Hong Kong Island Skyline 2009.jpg", "Hong Kong's market and economy", []),
    "japan": ("Minato City, Tokyo, Japan.jpg", "Japan's economy, the Bank of Japan, the yen, Japanese stocks", []),
    "europe": ("European Central Bank Frankfurt Germany 18 Feb 2023.jpg",
               "Europe's economy, the European Central Bank, the euro, the UK", []),
    "chips": ("IMaGe 31072R – Silicon Wafer 20120926.jpg", "semiconductors and chip makers", []),
    "datacenter": ("Brazil data center of the Wikimedia Foundation.png",
                   "artificial intelligence, cloud computing, data centres, software and big tech",
                   ["Information Technology", "Communication Services"]),
    "cars": ("001 Car factory assembly line - Opel factory in Gliwice, Poland.jpg", "carmakers and electric vehicles", []),
    "bank": ("Entrance to the 1920 Federal Reserve Bank building in Dallas, Texas.jpg",
             "banks, lending, credit, insurers and other financial firms", ["Financials"]),
    "health": ("CDC scientist transfers H7N9.png", "drug makers, health care and medical research", ["Health Care"]),
    "shopping": ("Galeria shopping mall interior 26.jpg", "shoppers, retail sales, consumer spending, holiday sales",
                 ["Consumer Discretionary", "Consumer Staples"]),
    "housing": ("New construction framing and sheathing underway.jpg", "housing, home building, mortgages, real estate",
                ["Real Estate"]),
    "factory": ("Film - The Romance of Iron and Steel (1938) - workers on rolling mill line.jpg",
                "factories, manufacturing, industry, jobs and workers", ["Industrials", "Materials", "Utilities"]),
}
HOME = {   # already on the site (frontend/public/img/home/, tools/build_home_photos.py)
    "nyse": ("nyse-floor", "the stock market as a whole, Wall Street, stock exchanges, trading",
             {"author": "Carol M. Highsmith / Library of Congress", "license": "Public domain",
              "page": "https://commons.wikimedia.org/wiki/File:New_York_Stock_Exchange_trading_floor_on_Wall_Street,_New_York,_New_York_LCCN2011634218.tif"}),
    "fed": ("fed-eccles", "the Federal Reserve, interest rates, inflation, central banks",
            {"author": "Federal Reserve", "license": "Public domain",
             "page": "https://commons.wikimedia.org/wiki/File:Eccles_Building_(26088200676).jpg"}),
    "crisis": ("lehman-2008", "banks in trouble, financial crises, bankruptcies, market crashes",
               {"author": "Robert Scoble", "license": "CC BY 2.0", "license_url": LICENSE_URLS["CC BY 2.0"],
                "page": "https://commons.wikimedia.org/wiki/File:Lehman_Brothers-NYC-20080915.jpg"}),
    "news": ("newsboys-1908", "media and newspapers, general news without a better picture",
             {"author": "Lewis Hine / Library of Congress", "license": "Public domain",
              "page": "https://commons.wikimedia.org/wiki/File:Lewis_Hine,_Newsboys_with_base-ball_extra,_Cincinnati,_Ohio,_1908.jpg"}),
}


def info(title):
    for attempt in range(6):
        r = requests.get(API, params={"action": "query", "format": "json", "titles": "File:" + title, "prop": "imageinfo",
                                      "iiprop": "url|extmetadata", "iiurlwidth": 1600}, headers=UA, timeout=60)
        try:
            page = next(iter(r.json()["query"]["pages"].values()))
            ii = page["imageinfo"][0]
            md = ii.get("extmetadata") or {}
            time.sleep(2)
            return {"thumb": ii["thumburl"], "page": ii["descriptionurl"],
                    "license": (md.get("LicenseShortName") or {}).get("value", ""),
                    "author": re.sub(r"<[^>]+>", "", (md.get("Artist") or {}).get("value", "")).strip()[:80]}
        except (ValueError, KeyError):
            time.sleep(60 * (attempt + 1))
    raise RuntimeError(f"no answer for {title}")


def download(url):
    for attempt in range(6):
        r = requests.get(url, headers=UA, timeout=90)
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
            time.sleep(2)
            return r.content
        time.sleep(60 * (attempt + 1))
    raise RuntimeError(f"download failed for {url}")


def crops(img, stem):
    for size, (w, h) in (("lg", (1200, 600)), ("sm", (480, 320))):
        sw, sh = img.size
        if sw / sh > w / h:
            nw = int(sh * w / h)
            box = ((sw - nw) // 2, 0, (sw - nw) // 2 + nw, sh)
        else:
            nh = int(sw * h / w)
            box = (0, (sh - nh) // 2, sw, (sh - nh) // 2 + nh)
        img.crop(box).resize((w, h), Image.LANCZOS).save(os.path.join(OUT, f"{stem}-{size}.webp"), "WEBP", quality=78, method=6)


def main():
    os.makedirs(OUT, exist_ok=True)
    manifest = {"note": "Picture topics for 今日大事 (backend/services/daily_events.py); built by backend/tools/build_topic_photos.py.",
                "topics": {}}
    for key, (stem, desc, credit) in HOME.items():
        manifest["topics"][key] = {"desc": desc, "lg": f"/img/home/{stem}-lg.webp", "sm": f"/img/home/{stem}-sm.webp",
                                   "credit": credit, "sectors": []}
    for key, (title, desc, sectors) in TOPICS.items():
        meta = info(title)
        if not FREE.match(meta["license"]):
            print(f"{key}: licence is now {meta['license']!r}; skipped", file=sys.stderr)
            continue
        if not (os.path.exists(os.path.join(OUT, f"{key}-lg.webp")) and os.path.exists(os.path.join(OUT, f"{key}-sm.webp"))):
            crops(Image.open(io.BytesIO(download(meta["thumb"]))).convert("RGB"), key)
        credit = {"author": meta["author"] or None, "license": meta["license"], "page": meta["page"]}
        if meta["license"] in LICENSE_URLS:
            credit["license_url"] = LICENSE_URLS[meta["license"]]
        manifest["topics"][key] = {"desc": desc, "lg": f"/img/topics/{key}-lg.webp", "sm": f"/img/topics/{key}-sm.webp",
                                   "credit": credit, "sectors": sectors}
        print(f"{key}: {meta['license']}, {meta['author'][:40]}", flush=True)
    with open(os.path.join(OUT, "manifest.json"), "w") as fh:
        json.dump(manifest, fh, indent=1, ensure_ascii=False)
    print(f"manifest: {len(manifest['topics'])} topics")


if __name__ == "__main__":
    main()
