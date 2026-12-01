"""
Photos for the home page's "practice and games" block (components/home/PracticeGames.jsx), downloaded once from
Wikimedia Commons and saved small enough for the web:

    backend/.venv/bin/python backend/tools/build_home_photos.py

Every photo is public domain or CC BY (credited on the page and in frontend/public/img/home/CREDITS.md).
Each is saved twice as WebP: a large one for the feature tile and a small one for the list rows.
"""
import io
import os
import sys

import requests
from PIL import Image

OUT = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "public", "img", "home")
UA = {"User-Agent": "photo-build-script/1.0 (educational project; one-off download of free-licence photos)"}
API = "https://commons.wikimedia.org/w/api.php"

PHOTOS = {
    # key: (Commons file, credit, licence, focus: horizontal crop centre 0..1)
    "lehman-2008": ("Lehman Brothers-NYC-20080915.jpg", "Robert Scoble", "CC BY 2.0", 0.5),
    "fed-eccles": ("Eccles Building (26088200676).jpg", "Federal Reserve", "Public domain", 0.5),
    "nyse-floor": ("New York Stock Exchange trading floor on Wall Street, New York, New York LCCN2011634218.tif",
                   "Carol M. Highsmith / Library of Congress", "Public domain", 0.5),
    "newsboys-1908": ("Lewis Hine, Newsboys with base-ball extra, Cincinnati, Ohio, 1908.jpg",
                      "Lewis Hine / Library of Congress", "Public domain", 0.5),
}
SIZES = {"lg": (1200, 600), "sm": (480, 320)}          # 2:1 feature, 3:2 list row


def thumb_url(title, width=1600):
    r = requests.get(API, params={"action": "query", "format": "json", "titles": f"File:{title}", "prop": "imageinfo",
                                  "iiprop": "url|extmetadata", "iiurlwidth": width}, headers=UA, timeout=30)
    page = next(iter(r.json()["query"]["pages"].values()))
    ii = page["imageinfo"][0]
    lic = ii["extmetadata"]["LicenseShortName"]["value"]
    return ii["thumburl"], ii["descriptionurl"], lic


def cover(img, w, h, focus):
    """Crop to w:h around the horizontal focus point, then resize."""
    src_w, src_h = img.size
    target = w / h
    if src_w / src_h > target:                      # too wide: cut the sides
        new_w = int(src_h * target)
        left = int(min(max(focus * src_w - new_w / 2, 0), src_w - new_w))
        img = img.crop((left, 0, left + new_w, src_h))
    else:                                           # too tall: cut top and bottom evenly
        new_h = int(src_w / target)
        top = (src_h - new_h) // 2
        img = img.crop((0, top, src_w, top + new_h))
    return img.resize((w, h), Image.LANCZOS)


def main():
    os.makedirs(OUT, exist_ok=True)
    credits = ["# Home page photos", "", "Downloaded from Wikimedia Commons by backend/tools/build_home_photos.py.", ""]
    for key, (title, who, expected, focus) in PHOTOS.items():
        url, page, lic = thumb_url(title)
        if lic != expected:
            print(f"{key}: licence on Commons is now {lic!r}, expected {expected!r}; skipped", file=sys.stderr)
            continue
        img = Image.open(io.BytesIO(requests.get(url, headers=UA, timeout=60).content)).convert("RGB")
        for size, (w, h) in SIZES.items():
            path = os.path.join(OUT, f"{key}-{size}.webp")
            cover(img, w, h, focus).save(path, "WEBP", quality=78, method=6)
            print(f"{key}-{size}.webp {os.path.getsize(path) // 1024} KB")
        credits.append(f"- `{key}`: {who}, {lic}. {page}")
    with open(os.path.join(OUT, "CREDITS.md"), "w") as fh:
        fh.write("\n".join(credits) + "\n")


if __name__ == "__main__":
    main()
