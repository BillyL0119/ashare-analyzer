"""
今日大事 for the news page — /api/home/events

  GET /api/home/events?lang=zh          the day's four events in one language (built by services/daily_events.py)
  GET /api/home/events/img/<file>.webp  a company photo cropped for an event (topic photos are static files)
"""
import os
import re

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse

from services import daily_events as D

router = APIRouter()
_IMG = re.compile(r"^c-[0-9a-f]{16}-(lg|sm)\.webp$")


@router.get("")
def events(lang: str = Query("en")):
    data = D.latest()
    if not data or not data.get("events"):
        return JSONResponse({"events": []}, headers={"Cache-Control": "public, max-age=60"})
    part = lang if lang in D.LANGS else "en"
    out = []
    for e in data["events"]:
        text = e.get(part) or e.get("en") or {}
        out.append({"kind": e.get("kind"), "ticker": e.get("ticker"), "title": text.get("title"), "text": text.get("text"),
                    "link": e.get("link"), "picture": e.get("picture")})
    return JSONResponse({"date": data.get("date"), "built_at": data.get("built_at"), "source": data.get("source"),
                         "events": out}, headers={"Cache-Control": "public, max-age=300"})


@router.get("/img/{name}")
def image(name: str):
    if not _IMG.match(name):
        raise HTTPException(404, "not found")
    path = os.path.join(D.IMG, name)
    if not os.path.exists(path):
        raise HTTPException(404, "not found")
    return FileResponse(path, media_type="image/webp", headers={"Cache-Control": "public, max-age=604800"})
