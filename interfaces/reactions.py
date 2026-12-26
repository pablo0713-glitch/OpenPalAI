from functools import lru_cache

import emoji
from fastapi import APIRouter, Form, HTTPException, Response, UploadFile

from memory import reactions

router = APIRouter(prefix="/command")


@router.get("/emoji")
@lru_cache(maxsize=1)
def emojis():
    return [[symbol, data["en"].strip(":").replace("_", " "), data.get("alias", [])]
            for symbol, data in emoji.EMOJI_DATA.items()
            if data["status"] == emoji.STATUS["fully_qualified"] and "en" in data]


@router.get("/media")
def catalog(q: str = "", offset: int = 0):
    return reactions.catalog(q[:120], offset=max(0, offset))


@router.post("/media")
def upload(file: UploadFile, title: str = Form(""), tags: str = Form(""), discord: bool = Form(False)):
    try:
        mid = reactions.save(file.file.read(reactions.MAX_BYTES + 1),
                             title or file.filename or "Reaction", tags, discord)
        return {"id": mid}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/media/{mid}")
def download(mid: str):
    item = reactions.fetch(mid)
    if not item:
        raise HTTPException(404, "Media removed")
    return Response(item["content"], media_type=item["mime"],
                    headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.delete("/media/{mid}")
def remove(mid: str):
    reactions.remove(mid)
    return {"ok": True}
