"""Local reaction catalog. Normal chat uploads never enter this store."""
import io
import sqlite3
from contextlib import closing
from uuid import uuid4

from PIL import Image
from config.paths import data_dir

MAX_BYTES = 5 * 1024 * 1024


def database():
    directory = data_dir() / "reactions"
    directory.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(directory / "media.sqlite")
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS media(
        id TEXT PRIMARY KEY, title TEXT, tags TEXT, mime TEXT,
        discord INTEGER, content BLOB)""")
    return closing(db)


def image_type(raw):
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("Choose an image up to 5 MiB.")
    try:
        with Image.open(io.BytesIO(raw), formats=["GIF", "PNG", "JPEG", "WEBP"]) as image:
            if image.width * image.height > 16000000:
                raise ValueError("Too many pixels")
            mime = Image.MIME[image.format]
            image.verify()
        with Image.open(io.BytesIO(raw)) as image:
            image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("Use a valid GIF, JPEG, PNG or WebP up to 16 megapixels.") from exc
    return mime


def save(raw, title, tags, discord=False):
    mime = image_type(raw)
    mid = uuid4().hex
    with database() as db:
        db.execute("INSERT INTO media VALUES (?,?,?,?,?,?)",
                   (mid, title.strip()[:90] or "Reaction", tags.strip()[:240], mime, int(discord), raw))
        db.commit()
    return mid


def catalog(query="", public=False, limit=100, offset=0):
    with database() as db:
        rows = db.execute("""SELECT id,title,tags,mime,discord FROM media
            WHERE discord >= ? AND instr(lower(title || ' ' || tags || ' ' || mime),lower(?))
            ORDER BY rowid DESC LIMIT ? OFFSET ?""", (int(public), query, limit, offset))
        return [dict(r) for r in rows]


def fetch(mid, public=False):
    with database() as db:
        return db.execute("SELECT * FROM media WHERE id=? AND discord >= ?", (mid, int(public))).fetchone()


def remove(mid):
    with database() as db:
        db.execute("DELETE FROM media WHERE id=?", (mid,))
        db.commit()
