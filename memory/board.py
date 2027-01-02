"""Shared Community Center discussions. A thread is a root post with flat replies."""
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timezone

import emoji

from config.paths import data_dir
from memory import reactions

ORDERS = {"active": "activity DESC, p.id DESC", "newest": "p.id DESC", "oldest": "p.id ASC"}
FIELDS = {
    "list": {"thread_id", "query", "author", "sort", "offset", "limit"},
    "read": {"id"},
    "create": {"thread_id", "reply_to", "quote", "title", "text", "media_id", "giphy"},
    "edit": {"id", "title", "text", "media_id", "giphy"},
    "delete": {"id"},
    "react": {"id", "emoji"},
    "resolve": {"id", "resolved"},
}


def _get(db, key):
    row = db.execute("SELECT * FROM posts WHERE id=?", (key,)).fetchone()
    if not row:
        raise ValueError("Post no longer exists.")
    return dict(row)


def _files(db, key):
    return [dict(row) for row in db.execute(
        "SELECT id,name,mime,length(content) AS size FROM attachments WHERE post=? ORDER BY id", (key,))]


def fetch_file(key):
    with database() as db:
        return db.execute("SELECT name,mime,content FROM attachments WHERE id=?", (key,)).fetchone()


def _decorate(db, post):
    post["files"] = _files(db, post["id"])
    post["reactions"] = dict(db.execute("SELECT actor,symbol FROM badges WHERE post=?", (post["id"],)))
    if not post["thread_id"]:
        post["resolved"] = bool(db.execute("SELECT 1 FROM resolved WHERE post=?", (post["id"],)).fetchone())
        if "replies" not in post:
            post["replies"] = db.execute("SELECT count(*) FROM posts WHERE thread_id=?", (post["id"],)).fetchone()[0]
    else:
        source = db.execute("""SELECT p.id,p.name,p.text,p.media_id,p.giphy,l.quoted
                               FROM reply_links l LEFT JOIN posts p ON p.id=l.source
                               WHERE l.reply=?""", (post["id"],)).fetchone()
        if source:
            post["source"] = dict(source)
            post["source"]["files"] = _files(db, source["id"])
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
          AND (?='all' OR (?='owner' AND p.actor='owner')
               OR (?='companion' AND p.actor LIKE 'agent:%'))
          AND (instr(fold(p.title || ' ' || p.text), ?) OR EXISTS
               (SELECT 1 FROM posts r WHERE r.thread_id=p.id AND instr(fold(r.text), ?)))
        ORDER BY {ORDERS[sort]} LIMIT ? OFFSET ?
    """, (thread, author, author, author, query, query, limit + 1, offset)).fetchall()
    items = []
    for row in rows[:limit]:
        item = dict(row)
        if not thread and len(item["text"]) > 220:
            item["text"] = item["text"][:220] + "…"
        items.append(_decorate(db, item))
    return {"items": items, "next_offset": offset + limit if len(rows) > limit else None}


@contextmanager
def database():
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
            CREATE TABLE IF NOT EXISTS attachments(
              id INTEGER PRIMARY KEY AUTOINCREMENT, post INTEGER NOT NULL REFERENCES posts ON DELETE CASCADE,
              name TEXT NOT NULL, mime TEXT NOT NULL, content BLOB NOT NULL);
            CREATE INDEX IF NOT EXISTS attachment_post ON attachments(post);
            CREATE TABLE IF NOT EXISTS reply_links(
              reply INTEGER PRIMARY KEY REFERENCES posts ON DELETE CASCADE,
              source INTEGER REFERENCES posts ON DELETE SET NULL, quoted INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS badges(post INTEGER REFERENCES posts ON DELETE CASCADE,
              actor TEXT, symbol TEXT, PRIMARY KEY(post,actor));
            CREATE TABLE IF NOT EXISTS seen(post INTEGER REFERENCES posts ON DELETE CASCADE,
              actor TEXT, version TEXT, PRIMARY KEY(post,actor));
            CREATE TABLE IF NOT EXISTS resolved(post INTEGER PRIMARY KEY REFERENCES posts ON DELETE CASCADE);
            CREATE TABLE IF NOT EXISTS digests(post INTEGER PRIMARY KEY REFERENCES posts ON DELETE CASCADE,
              summary TEXT);
            CREATE TABLE IF NOT EXISTS indexed_posts(post INTEGER PRIMARY KEY, version TEXT);
            CREATE TRIGGER IF NOT EXISTS invalidate_insert AFTER INSERT ON posts BEGIN
              DELETE FROM digests WHERE post=new.thread_id;
            END;
            CREATE TRIGGER IF NOT EXISTS invalidate_update AFTER UPDATE ON posts BEGIN
              DELETE FROM digests WHERE post=coalesce(new.thread_id,new.id);
            END;
            CREATE TRIGGER IF NOT EXISTS invalidate_delete AFTER DELETE ON posts BEGIN
              DELETE FROM digests WHERE post=old.thread_id;
            END;
        """)
        yield db


def execute(args, actor="owner", name="You", media_enabled=True, *, expected_activity=None,
            uploads=(), remove=()):
    if not isinstance(args, dict) or not isinstance(args.get("action"), str):
        raise ValueError("Specify a board action.")
    action = args["action"]
    if (uploads or remove) and (actor != "owner" or action not in ("create", "edit")):
        raise ValueError("Only the owner can attach files to posts.")
    if action not in FIELDS or args.keys() - {"action"} - FIELDS[action]:
        raise ValueError("Invalid action or fields.")
    for key, value in args.items():
        if key in ("resolved", "quote") and type(value) is bool:
            continue
        if key == "quote":
            raise ValueError("Quote must be a boolean.")
        if key in ("id", "thread_id", "reply_to", "offset", "limit"):
            if type(value) is not int or not 0 <= value < 2**63 or (not value and key != "offset"):
                raise ValueError("Invalid number for " + key)
        elif not isinstance(value, str) or len(value) > 30000 or "\x00" in value:
            raise ValueError("Use text up to 30,000 characters.")
    if not media_enabled and {"emoji", "media_id", "giphy"} & args.keys():
        raise ValueError("Media disabled.")
    with database() as db:
        db.execute("BEGIN" if action == "list" else "BEGIN IMMEDIATE")
        thread = args.get("thread_id")
        if expected_activity is not None and thread:
            latest = db.execute("SELECT max(updated) FROM posts WHERE id=? OR thread_id=?",
                                (thread, thread)).fetchone()[0]
            if latest != expected_activity or db.execute("SELECT 1 FROM resolved WHERE post=?", (thread,)).fetchone():
                return {"skipped": True}
        if thread and _get(db, thread)["thread_id"]:
            raise ValueError("Choose a top-level thread.")
        if action == "list":
            return _list(db, args, thread)
        old = {} if action == "create" else _get(db, args.get("id"))
        if action == "read":
            if actor != "owner":
                db.execute("INSERT OR REPLACE INTO seen VALUES(?,?,?)", (old["id"], actor, old["updated"]))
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
        if old.get("actor") == "platform" and action in ("edit", "delete"):
            raise ValueError("Platform announcements are permanent.")
        if old and actor != "owner" and old["actor"] != actor:
            raise ValueError("Only the author or owner can change this post.")
        if action == "resolve":
            if old["thread_id"] or type(args.get("resolved")) is not bool:
                raise ValueError("Choose a thread and a boolean resolution state.")
            db.execute("INSERT OR IGNORE INTO resolved VALUES(?)" if args["resolved"] else
                       "DELETE FROM resolved WHERE post=?", (old["id"],))
            return {"id": old["id"], "resolved": args["resolved"]}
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
        previous = {item["id"] for item in _files(db, old["id"])} if old else set()
        if not set(remove) <= previous:
            raise ValueError("Attachment unavailable. Refresh the board.")
        count = len(previous - set(remove)) + len(uploads)
        if count > 5:
            raise ValueError("Choose up to five files per post.")
        if not (text or media or gif or count):
            raise ValueError("Add a message or media.")
        if media and (gif or (media != old.get("media_id") and not reactions.fetch(media))):
            raise ValueError("Choose one available library item.")
        if gif and (not re.fullmatch("[A-Za-z0-9]{1,80}", gif) or
                    (actor != "owner" and gif != old.get("giphy"))):
            raise ValueError("Companions must use library media.")
        now = datetime.now(timezone.utc).isoformat()

        def save_files(key):
            db.executemany("DELETE FROM attachments WHERE post=? AND id=?", [(key, i) for i in remove])
            db.executemany("INSERT INTO attachments(post,name,mime,content) VALUES(?,?,?,?)",
                           [(key, *upload) for upload in uploads])

        if old:
            if len(args) == 2 and not (uploads or remove):
                raise ValueError("Supply a field to edit.")
            db.execute("UPDATE posts SET title=?,text=?,media_id=?,giphy=?,updated=? WHERE id=?",
                       (title, text, media, gif, now, old["id"]))
            save_files(old["id"])
            return {"id": old["id"]}
        source = args.get("reply_to")
        if source or args.get("quote"):
            if not thread or not source or (source != thread and _get(db, source)["thread_id"] != thread):
                raise ValueError("Choose a message in this thread.")
        cursor = db.execute("""INSERT INTO posts(thread_id,actor,name,title,text,media_id,giphy,created,updated)
                               VALUES (?,?,?,?,?,?,?,?,?)""",
                            (thread, actor, name, title, text, media, gif, now, now))
        if source:
            db.execute("INSERT INTO reply_links VALUES(?,?,?)", (cursor.lastrowid, source, args.get("quote", False)))
        save_files(cursor.lastrowid)
        return {"id": cursor.lastrowid}
