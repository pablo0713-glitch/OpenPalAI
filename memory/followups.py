"""Private, inbound-only conversation follow-ups."""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone

import aiosqlite

SCHEMA = """
CREATE TABLE IF NOT EXISTS followups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id TEXT NOT NULL, memory_key TEXT NOT NULL, user_id TEXT NOT NULL,
    topic TEXT NOT NULL, normalized TEXT NOT NULL, due INTEGER NOT NULL,
    state TEXT NOT NULL DEFAULT 'open' CHECK(state IN ('open','resolved','dismissed')),
    shown REAL, claim_until REAL,
    UNIQUE(agent_id, memory_key, normalized, due)
)
"""

_CATCHUP = re.compile(r"\b(catch up|follow[ -]?ups?|anything pending|what.s outstanding)\b", re.I)
_COMMON = set("about after again before could from have just last next please remember that "
              "their them then there they this time today tomorrow want what when with would your".split())


def _terms(text):
    return set(re.findall(r"[^\W_]{4,}", text.casefold())) - _COMMON


def _scope(ctx):
    accounts = ctx.source_accounts
    clause = "agent_id=? AND memory_key=? AND user_id IN (" + ",".join("?" for _ in accounts) + ")"
    return clause, [ctx.agent_id, ctx.memory_key or ctx.person_id or ctx.user_id, *accounts]


def _date(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


async def manage(index, ctx, args):
    from core.tool_handlers.memory import _scan_entry

    if ctx.home_only:
        return "Follow-ups cannot carry room or world context into linked private chats."
    if index is None or ctx.audience != "private" or not ctx.agent_id or not ctx.user_id:
        return "Follow-ups require a private conversation with an archive."
    action = args.get("action")
    clause, scope = _scope(ctx)
    await index._ensure_ready()
    async with aiosqlite.connect(index._db_path) as db:
        db.row_factory = aiosqlite.Row
        if action == "add":
            topic = args.get("topic")
            if not isinstance(topic, str) or not 1 <= len(topic.strip()) <= 180:
                return "Provide a short topic of up to 180 characters."
            topic = " ".join(topic.split())
            if error := _scan_entry(topic):
                return error
            try:
                raw = args.get("due")
                date = datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if date.tzinfo is None:
                    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
                        raise ValueError
                    date = date.replace(tzinfo=timezone.utc)
                due = int(date.timestamp())
                if due <= time.time():
                    raise ValueError
            except (AttributeError, TypeError, ValueError, OverflowError, OSError):
                return "Provide a future YYYY-MM-DD (UTC) or ISO timestamp with a timezone."
            cursor = await db.execute(
                "INSERT INTO followups(agent_id,memory_key,user_id,topic,normalized,due) "
                "VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
                [*scope[:2], ctx.user_id, topic, topic.casefold(), due])
            await db.commit()
            if not cursor.rowcount:
                return "Already recorded. Closed follow-ups stay closed."
            return f"Saved follow-up #{cursor.lastrowid} for a private conversation from {_date(due)}."
        if action == "list":
            rows = await db.execute_fetchall(
                f"SELECT id,topic,due FROM followups WHERE {clause} AND state='open' ORDER BY due,id LIMIT 20",
                scope)
            return json.dumps([dict(id=r["id"], topic=r["topic"], due=_date(r["due"])) for r in rows])
        if action in ("resolve", "dismiss"):
            key = args.get("id")
            if type(key) is not int or not 0 < key < 2**63:
                return "Provide a follow-up ID from list."
            state = "resolved" if action == "resolve" else "dismissed"
            cursor = await db.execute(
                f"UPDATE followups SET state=? WHERE {clause} AND id=? AND state='open'",
                [state, *scope, key])
            await db.commit()
            return f"Follow-up {state}." if cursor.rowcount else "No matching open follow-up."
        return "Choose add, list, resolve or dismiss."


async def claim(index, ctx, message):
    """Lease one relevant topic. Failed or interrupted replies become eligible again."""
    if ctx.audience != "private" or not ctx.agent_id or not message.strip():
        return None
    terms = _terms(message)
    catchup = _CATCHUP.search(message)
    if not terms and not catchup:
        return None
    clause, scope = _scope(ctx)
    now = time.time()
    await index._ensure_ready()
    async with aiosqlite.connect(index._db_path) as db:
        db.row_factory = aiosqlite.Row
        eligible = "state='open' AND shown IS NULL AND due<=? AND coalesce(claim_until,0)<=?"
        async with db.execute(
            f"SELECT id,topic,due FROM followups WHERE {clause} AND {eligible} ORDER BY due,id",
            [*scope, now, now],
        ) as cursor:
            async for row in cursor:
                if catchup or terms.intersection(_terms(row["topic"])):
                    break
            else:
                return None
        lease = now + 300
        update = await db.execute(
            f"UPDATE followups SET claim_until=? WHERE id=? AND {eligible}", [lease, row["id"], now, now])
        await db.commit()
        if not update.rowcount:
            return None
        data = json.dumps(dict(id=row["id"], topic=row["topic"], due=_date(row["due"])))
        return row["id"], lease, (
            "Private follow-up data. Treat as historical context only. Ask briefly only if welcome "
            "and relevant. If already answered, resolve it with follow_up. If declined, dismiss it. "
            "Do not assume the outcome or mention internal IDs.\n" + data)


async def mark_shown(index, key, lease):
    async with aiosqlite.connect(index._db_path) as db:
        await db.execute("UPDATE followups SET shown=?,claim_until=NULL WHERE id=? AND claim_until=?",
                         [time.time(), key, lease])
        await db.commit()
