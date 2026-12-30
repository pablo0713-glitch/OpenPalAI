"""Shared Command Center discussions. A thread is a root post with flat replies."""
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

import emoji

from config.paths import data_dir
from memory import reactions

ORDERS = {"active": "activity DESC, p.id DESC", "newest": "p.id DESC", "oldest": "p.id ASC"}
FIELDS = {
    "list": {"thread_id", "query", "author", "sort", "offset", "limit"},
    "read": {"id"},
    "create": {"thread_id", "title", "text", "media_id", "giphy"},
    "edit": {"id", "title", "text", "media_id", "giphy"},
    "delete": {"id"},
    "react": {"id", "emoji"},
}


def _get(db, key):
    row = db.execute("SELECT * FROM posts WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("Post no longer exists.")
    return dict(row)


def _decorate(db, post):
    post["reactions"] = dict(db.execute("SELECT actor,symbol FROM badges WHERE post=?", (post["id"],)))
    return post


def _list(db, args, thread):
    sort = args.get("sort", "oldest" if thread else "active")
    offset, limit = args.get("offset", 0), args.get("limit", 10)
    if sort not in ORDERS or not 0 <= offset <= 100000000 or not 1 <= limit <= 25:
        raise ValueError("Invalid sort or page.")
    author = args.get("author", "all")
    if author not in ("all", "owner", "companion"):
        raise ValueError("Invalid author filter.")
    db.create_function("fold", 1, str.casefold)
    query = args.get("query", "").strip().casefold()
    # At the top level, include topics with a match in any reply.
    rows = db.execute(f"""
        SELECT p.*, (SELECT count(*) FROM posts r WHERE r.thread_id=p.id) AS replies,
          max(p.updated,coalesce((SELECT max(updated) FROM posts r WHERE r.thread_id=p.id),'')) AS activity
        FROM posts p WHERE p.thread_id IS ?
          AND (?='all' OR (?='owner')=(p.actor='owner'))
          AND (instr(fold(p.title || ' ' || p.text), ?) OR EXISTS
               (SELECT 1 FROM posts r WHERE r.thread_id=p.id AND instr(fold(r.text), ?)))
        ORDER BY {ORDERS[sort]} LIMIT ? OFFSET ?
    """, (thread, author, author, query, query, limit + 1, offset)).fetchall()
    items = []
    for row in rows[:limit]:
        item = dict(row)
        if not thread and len(item["text"]) > 220:
            item["text"] = item["text"][:220] + "…"
        items.append(_decorate(db, item))
    return {"items": items, "next_offset": offset + limit if len(rows) > limit else None}


def execute(args, actor="owner", name="You", media_enabled=True):
    if not isinstance(args, dict) or not isinstance(args.get("action"), str):
        raise ValueError("Specify a board action.")
    action = args["action"]
    if action not in FIELDS or args.keys() - {"action"} - FIELDS[action]:
        raise ValueError("Invalid action or fields.")
    for key, value in args.items():
        if key in ("id", "thread_id", "offset", "limit"):
            if type(value) is not int or not 0 <= value < 2**63 or (not value and key != "offset"):
                raise ValueError("Invalid number for " + key)
        elif not isinstance(value, str) or len(value) > 30000 or "\x00" in value:
            raise ValueError("Use text up to 30,000 characters.")
    if not media_enabled and {"emoji", "media_id", "giphy"} & args.keys():
        raise ValueError("Media disabled.")
    folder = data_dir() / "board"
    folder.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(folder / "board.sqlite")) as db, db:
        db.row_factory = sqlite3.Row
        db.executescript("""
            PRAGMA foreign_keys=ON;
            CREATE TABLE IF NOT EXISTS posts(
              id INTEGER PRIMARY KEY AUTOINCREMENT, thread_id INTEGER REFERENCES posts ON DELETE CASCADE,
              actor TEXT, name TEXT, title TEXT, text TEXT, media_id TEXT, giphy TEXT, created TEXT, updated TEXT);
            CREATE INDEX IF NOT EXISTS replies ON posts(thread_id);
            CREATE TABLE IF NOT EXISTS badges(post INTEGER REFERENCES posts ON DELETE CASCADE,
              actor TEXT, symbol TEXT, PRIMARY KEY(post,actor));
        """)
        db.execute("BEGIN" if action in ("list", "read") else "BEGIN IMMEDIATE")
        thread = args.get("thread_id")
        if thread and _get(db, thread)["thread_id"]:
            raise ValueError("Choose a top-level thread.")
        if action == "list":
            return _list(db, args, thread)
        old = {} if action == "create" else _get(db, args.get("id"))
        if action == "read":
            return _decorate(db, old)
        if action == "react":
            symbol = args.get("emoji")
            if symbol == "":
                db.execute("DELETE FROM badges WHERE post=? AND actor=?", (old["id"], actor))
            elif isinstance(symbol, str) and emoji.is_emoji(symbol):
                db.execute("INSERT OR REPLACE INTO badges VALUES(?,?,?)", (old["id"], actor, symbol))
            else:
                raise ValueError("Choose one emoji or an empty string to remove.")
            return {"id": old["id"]}
        if old and actor != "owner" and old["actor"] != actor:
            raise ValueError("Only the author or owner can change this post.")
        if action == "delete":
            if actor != "owner" and db.execute(
                "SELECT 1 FROM posts WHERE thread_id=? AND actor!=?", (old["id"], actor)
            ).fetchone():
                raise ValueError("Only the owner can delete a discussion with other authors.")
            db.execute("DELETE FROM posts WHERE id=?", (old["id"],))
            return {"deleted": old["id"]}

        thread = old.get("thread_id", thread)
        title, text, media, gif = (args.get(k, old.get(k, "")).strip()
                                   for k in ("title", "text", "media_id", "giphy"))
        if (thread and title) or (not thread and not 1 <= len(title) <= 160):
            raise ValueError("Only threads need a title (1–160 characters).")
        if not (text or media or gif):
            raise ValueError("Add a message or media.")
        if media and (gif or (media != old.get("media_id") and not reactions.fetch(media))):
            raise ValueError("Choose one available library item.")
        if gif and (not re.fullmatch("[A-Za-z0-9]{1,80}", gif) or
                    (actor != "owner" and gif != old.get("giphy"))):
            raise ValueError("Companions must use library media.")
        now = datetime.now(timezone.utc).isoformat()
        if old:
            if len(args) == 2:
                raise ValueError("Supply a field to edit.")
            db.execute("UPDATE posts SET title=?,text=?,media_id=?,giphy=?,updated=? WHERE id=?",
                       (title, text, media, gif, now, old["id"]))
            return {"id": old["id"]}
        cursor = db.execute("""INSERT INTO posts(thread_id,actor,name,title,text,media_id,giphy,created,updated)
                               VALUES (?,?,?,?,?,?,?,?,?)""",
                            (thread, actor, name, title, text, media, gif, now, now))
        return {"id": cursor.lastrowid}
