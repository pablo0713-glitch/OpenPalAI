"""Publish local changelog additions through the ordinary shared board."""
import hashlib
import re
from datetime import datetime, timezone

from config.paths import ROOT_DIR
from memory.board import database


def _entries(markdown):
    current = False
    for block in re.split(r"(?=^#{2,} |^- |^\* )", markdown, flags=re.M):
        if block.startswith("## "):
            current = block.splitlines()[0].strip() == "## Unreleased"
        elif block.startswith("### Changes by commit date"):
            current = False
        elif block.startswith(("- ", "* ")):
            lines = [block.splitlines()[0][2:]]
            for line in block.splitlines()[1:]:
                if not line.startswith((" ", "\t")):
                    break
                lines.append(line.strip())
            text = " ".join(" ".join(lines).split())
            if text:
                yield hashlib.sha256(text.encode()).digest(), text, current


def sync_updates(path=ROOT_DIR / "CHANGELOG.md"):
    entries = list(_entries(path.read_text(encoding="utf-8")))
    if not entries:
        return
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS changelog_seen(digest BLOB PRIMARY KEY)")
        root = db.execute("SELECT id FROM posts WHERE actor='platform' AND thread_id IS NULL").fetchone()

        def publish(thread, title, text):
            now = datetime.now(timezone.utc).isoformat()
            return db.execute("""
                INSERT INTO posts(thread_id,actor,name,title,text,media_id,giphy,created,updated)
                VALUES(?,'platform','OpenPalAI',?,?,'','',?,?)
            """, (thread, title, text, now, now)).lastrowid

        thread = root[0] if root else publish(
            None, "OpenPalAI platform updates",
            "New entries from CHANGELOG.md appear here. Sort replies by newest for the latest changes.")
        seen = {row[0] for row in db.execute("SELECT digest FROM changelog_seen")}
        batch = []
        for digest, text, current in entries:
            if digest in seen:
                continue
            db.execute("INSERT INTO changelog_seen VALUES(?)", (digest,))
            seen.add(digest)
            if root or current:
                batch.append("• " + text)
        if batch:
            body = "\n\n".join(batch)
            while len(body) > 30000:
                end = body.rfind("\n\n", 0, 30001)
                if end <= 0:
                    end = 30000
                publish(thread, "", body[:end])
                body = body[end:].lstrip()
            if body:
                publish(thread, "", body)
