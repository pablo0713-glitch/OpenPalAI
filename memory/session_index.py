from __future__ import annotations

import asyncio
import json
import time
import logging
import uuid
from pathlib import Path

import aiosqlite

from memory.followups import SCHEMA as FOLLOWUP_SCHEMA

logger = logging.getLogger(__name__)

_SCHEMA_STMTS = [
    FOLLOWUP_SCHEMA,
    "CREATE INDEX IF NOT EXISTS followups_due ON followups(agent_id, memory_key, due, id) "
    "WHERE state='open' AND shown IS NULL",
    """
    CREATE TABLE IF NOT EXISTS sessions (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        agent_id     TEXT NOT NULL DEFAULT '',
        user_id      TEXT NOT NULL,
        channel_id   TEXT NOT NULL,
        platform     TEXT NOT NULL,
        role         TEXT NOT NULL,
        content      TEXT NOT NULL,
        timestamp    TEXT NOT NULL,
        display_name TEXT NOT NULL DEFAULT ''
    )
    """,
    """
    CREATE VIRTUAL TABLE IF NOT EXISTS sessions_fts
        USING fts5(content, display_name, content=sessions, content_rowid=id)
    """,
    """
    CREATE TRIGGER IF NOT EXISTS sessions_ai
        AFTER INSERT ON sessions BEGIN
            INSERT INTO sessions_fts(rowid, content, display_name)
            VALUES (new.id, new.content, new.display_name);
        END
    """,
    "CREATE INDEX IF NOT EXISTS idx_sessions_agent_user ON sessions(agent_id, user_id)",
    "CREATE INDEX IF NOT EXISTS idx_sessions_agent_display_name ON sessions(agent_id, display_name)",
]

# Migration: run once against existing DBs that predate the display_name column.
_MIGRATE_STMTS = [
    "ALTER TABLE sessions ADD COLUMN display_name TEXT NOT NULL DEFAULT ''",
    "DROP TABLE IF EXISTS sessions_fts",
    "DROP TRIGGER IF EXISTS sessions_ai",
    """
    CREATE VIRTUAL TABLE sessions_fts
        USING fts5(content, display_name, content=sessions, content_rowid=id)
    """,
    """
    CREATE TRIGGER sessions_ai
        AFTER INSERT ON sessions BEGIN
            INSERT INTO sessions_fts(rowid, content, display_name)
            VALUES (new.id, new.content, new.display_name);
        END
    """,
    "INSERT INTO sessions_fts(sessions_fts) VALUES('rebuild')",
]

# Migration: add importance scoring column (sentinel -1.0 = not yet scored).
_MIGRATE_IMPORTANCE_STMTS = [
    "ALTER TABLE sessions ADD COLUMN importance REAL NOT NULL DEFAULT -1.0",
]

_MIGRATE_AGENT_ID_STMTS = [
    "ALTER TABLE sessions ADD COLUMN agent_id TEXT NOT NULL DEFAULT ''",
]

_MIGRATE_CONSOLIDATION_STMTS = [
    "ALTER TABLE sessions ADD COLUMN consolidated_at TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE sessions ADD COLUMN consolidation_run_id TEXT NOT NULL DEFAULT ''",
]

_SEARCH_SQL = """
SELECT s.id, s.agent_id, s.platform, s.channel_id, s.timestamp, s.role, s.user_id, s.display_name,
       snippet(sessions_fts, 0, '[', ']', '…', 20) AS snippet
FROM sessions_fts
JOIN sessions s ON s.id = sessions_fts.rowid
WHERE sessions_fts MATCH ? AND s.agent_id = ?
ORDER BY rank
LIMIT ?
"""


class SessionIndex:
    """SQLite FTS5-backed index of all conversation turns."""

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = str(db_path)
        self._init_lock = asyncio.Lock()
        self._ready = False
        self.scoring_ready = asyncio.Event()

    async def _ensure_ready(self) -> None:
        if self._ready:
            return
        async with self._init_lock:
            if self._ready:
                return
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
            async with aiosqlite.connect(self._db_path) as db:
                await db.execute("PRAGMA journal_mode=WAL")
                for stmt in _SCHEMA_STMTS:
                    await db.execute(stmt)
                await db.commit()

                cols = {row[1] async for row in await db.execute("PRAGMA table_info(sessions)")}

                if "audience" not in cols:
                    await db.execute("ALTER TABLE sessions ADD COLUMN audience TEXT NOT NULL DEFAULT ''")
                    # The old Community Center used distinct chat and group prefixes.
                    await db.execute(
                        "UPDATE sessions SET audience='private' WHERE platform='command' "
                        "AND channel_id GLOB 'command_chat_*'"
                    )
                    await db.commit()

                # Migrate: display_name column
                if "display_name" not in cols:
                    logger.info("SessionIndex: migrating sessions.db to add display_name")
                    for stmt in _MIGRATE_STMTS:
                        try:
                            await db.execute(stmt)
                        except Exception as exc:
                            logger.warning("Migration step failed (may be harmless): %s", exc)
                    await db.commit()
                    cols = {row[1] async for row in await db.execute("PRAGMA table_info(sessions)")}

                # Migrate: importance column
                if "importance" not in cols:
                    logger.info("SessionIndex: migrating sessions.db to add importance column")
                    for stmt in _MIGRATE_IMPORTANCE_STMTS:
                        try:
                            await db.execute(stmt)
                        except Exception as exc:
                            logger.warning("Importance migration step failed (may be harmless): %s", exc)
                    await db.commit()
                    cols = {row[1] async for row in await db.execute("PRAGMA table_info(sessions)")}

                if "agent_id" not in cols:
                    logger.info("SessionIndex: migrating sessions.db to add agent_id column")
                    for stmt in _MIGRATE_AGENT_ID_STMTS:
                        try:
                            await db.execute(stmt)
                        except Exception as exc:
                            logger.warning("agent_id migration step failed (may be harmless): %s", exc)
                    await db.commit()
                    cols = {row[1] async for row in await db.execute("PRAGMA table_info(sessions)")}

                if "consolidated_at" not in cols or "consolidation_run_id" not in cols:
                    logger.info("SessionIndex: migrating sessions.db to add consolidation tracking columns")
                    for stmt in _MIGRATE_CONSOLIDATION_STMTS:
                        try:
                            await db.execute(stmt)
                        except Exception as exc:
                            logger.warning("consolidation tracking migration step failed (may be harmless): %s", exc)
                    await db.commit()

                for column in ("accepted_at", "searchable_at", "scoring_started", "score_saved",
                               "note_started", "note_written", "note_after"):
                    if column not in cols:
                        await db.execute(f"ALTER TABLE sessions ADD COLUMN {column} REAL")
                for column in ("score_retries", "note_retries"):
                    if column not in cols:
                        await db.execute(f"ALTER TABLE sessions ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0")
                if "score_after" not in cols:
                    await db.execute("ALTER TABLE sessions ADD COLUMN score_after REAL NOT NULL DEFAULT 0")
                await db.execute(
                    "CREATE INDEX IF NOT EXISTS sessions_due ON sessions(agent_id, user_id, id, score_after) "
                    "WHERE importance = -1.0"
                )

                # Legacy rows retain NULL IDs. The partial index keeps startup
                # recovery proportional to the number of unfinished JSON writes.
                for column in ("persona_id", "profile_id"):
                    if column not in cols:
                        await db.execute(f"ALTER TABLE sessions ADD COLUMN {column} TEXT NOT NULL DEFAULT 'default'")
                for column in ("event_id", "history_key", "pending_history", "chat_usage", "stage_error", "score_history", "evidence", "digest", "briefed_at"):
                    if column not in cols:
                        await db.execute(f"ALTER TABLE sessions ADD COLUMN {column} TEXT")
                await db.execute("CREATE UNIQUE INDEX IF NOT EXISTS sessions_event ON sessions(event_id)")
                await db.execute(
                    "CREATE INDEX IF NOT EXISTS sessions_episode ON sessions("
                    "agent_id, user_id, platform, channel_id, id)"
                )
                await db.execute(
                    "CREATE INDEX IF NOT EXISTS sessions_pending_history "
                    "ON sessions(agent_id, history_key, channel_id, id) WHERE pending_history IS NOT NULL"
                )
                await db.commit()

            self._ready = True

    async def index_turn(
        self,
        user_id: str,
        channel_id: str,
        platform: str,
        role: str,
        content: str,
        timestamp: str,
        display_name: str = "",
        agent_id: str = "",
        audience: str = "",
    ) -> int | None:
        """Index an archive-only turn. Empty text is skipped. Storage failures propagate."""
        if not content or not content.strip():
            return None
        row_id, _, _ = await self.record_event(
            event_id=uuid.uuid4().hex, user_id=user_id, channel_id=channel_id, platform=platform,
            role=role, content=content, timestamp=timestamp, display_name=display_name,
            agent_id=agent_id, audience=audience,
        )
        return row_id

    async def record_event(
        self, *, event_id: str, user_id: str, channel_id: str, platform: str,
        role: str, content: str, timestamp: str, display_name: str, agent_id: str,
        persona_id: str = "default", profile_id: str = "default",
        audience: str, history_key: str | None = None, pending_history: str | None = None,
        reply_id: str | None = None, accepted_at: float | None = None,
        chat_usage: list[dict] | None = None, evidence: dict | None = None,
    ) -> tuple[int, bool, str | None]:
        """Atomically create the searchable, unscored turn and its pending JSON work."""
        accepted_at = time.time() if accepted_at is None else accepted_at
        await self._ensure_ready()
        async with aiosqlite.connect(self._db_path) as db:
            cursor = await db.execute(
                "INSERT INTO sessions (persona_id, profile_id, event_id, agent_id, user_id, channel_id, platform, role, "
                "content, timestamp, display_name, audience, history_key, pending_history, accepted_at, chat_usage, evidence) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(event_id) DO NOTHING",
                (persona_id, profile_id, event_id, agent_id, user_id, channel_id, platform, role, content, timestamp,
                 display_name, audience, history_key, pending_history, accepted_at,
                 json.dumps(chat_usage) if chat_usage else None, json.dumps(evidence) if evidence else None),
            )
            created = cursor.rowcount == 1
            row_id = cursor.lastrowid
            reply = None
            if not created:
                existing = (await db.execute_fetchall(
                    "SELECT id, content FROM sessions WHERE event_id=?", (event_id,)
                ))[0]
                row_id = existing[0]
                if existing[1] != content:
                    raise ValueError("Event ID already used for different content")
                if reply_id:
                    found = await db.execute_fetchall(
                        "SELECT content FROM sessions WHERE event_id=? AND role='assistant' AND audience<>'withdrawn'", (reply_id,)
                    )
                    reply = found[0][0] if found else None
            await db.commit()
            if created:
                # FTS and the row are visible now. A telemetry failure must never reject a saved turn.
                visible = time.time()
                self.scoring_ready.set()
                try:
                    await db.execute("UPDATE sessions SET searchable_at=? WHERE id=?", (visible, row_id))
                    await db.commit()
                except aiosqlite.Error:
                    logger.warning("Could not record search availability for row %s", row_id)
            return row_id, created, reply

    async def pending_channels(self):
        await self._ensure_ready()
        async with aiosqlite.connect(self._db_path) as db:
            return await db.execute_fetchall(
                "SELECT DISTINCT agent_id, history_key, channel_id FROM sessions "
                "WHERE pending_history IS NOT NULL"
            )

    async def pending_turns(self, agent_id, history_key, channel_id):
        await self._ensure_ready()
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            return await db.execute_fetchall(
                "SELECT id, user_id, platform, role, timestamp, pending_history, audience FROM sessions "
                "WHERE pending_history IS NOT NULL AND agent_id=? AND history_key=? "
                "AND channel_id=? ORDER BY id", (agent_id, history_key, channel_id),
            )

    async def finish_history(self, agent_id, history_key, channel_id, through_id):
        async with aiosqlite.connect(self._db_path) as db:
            await db.execute(
                "UPDATE sessions SET pending_history=NULL WHERE pending_history IS NOT NULL "
                "AND agent_id=? AND history_key=? AND channel_id=? AND id<=?",
                (agent_id, history_key, channel_id, through_id),
            )
            await db.commit()

    async def backfill_display_names(self, avatar_map: dict[str, str]) -> None:
        """Set display_name on existing rows where it is empty, using a {user_id: name} map.
        Rebuilds the FTS index afterwards so the names become searchable immediately.
        """
        if not avatar_map:
            return
        await self._ensure_ready()
        try:
            async with aiosqlite.connect(self._db_path) as db:
                for user_id, name in avatar_map.items():
                    await db.execute(
                        "UPDATE sessions SET display_name = ? "
                        "WHERE user_id = ? AND display_name = ''",
                        (name, user_id),
                    )
                await db.commit()
                await db.execute("INSERT INTO sessions_fts(sessions_fts) VALUES('rebuild')")
                await db.commit()
            logger.info("SessionIndex: backfilled display names for %d user(s)", len(avatar_map))
        except Exception as exc:
            logger.warning("SessionIndex.backfill_display_names failed: %s", exc)

    async def backfill_agent_ids(self, default_agent_id: str) -> None:
        await self._ensure_ready()
        try:
            async with aiosqlite.connect(self._db_path) as db:
                await db.execute(
                    "UPDATE sessions SET agent_id = ? WHERE agent_id = ''",
                    (default_agent_id,),
                )
                await db.commit()
            logger.info("SessionIndex: backfilled default agent_id '%s'", default_agent_id)
        except Exception as exc:
            logger.warning("SessionIndex.backfill_agent_ids failed: %s", exc)

    async def set_importance(self, session_id: int, score: float) -> None:
        """Set the importance score for a single session row."""
        await self.set_importance_batch({session_id: score})

    async def set_importance_batch(self, scores: dict[int, float]) -> None:
        """Set importance scores for multiple rows in a single transaction."""
        if not scores:
            return
        await self._ensure_ready()
        try:
            async with aiosqlite.connect(self._db_path) as db:
                await db.execute("PRAGMA journal_mode=WAL")
                for session_id, score in scores.items():
                    await db.execute(
                        """UPDATE sessions SET importance=?1,
                           score_history=json_insert(coalesce(score_history,'[]'),'$[#]',
                             json_object('at',?2,'source','direct update','previous',importance,'value',?1))
                           WHERE id=?3""",
                        (max(0.0, min(1.0, score)), time.time(), session_id),
                    )
                await db.commit()
        except Exception as exc:
            logger.warning("SessionIndex.set_importance_batch failed: %s", exc)

    async def saved_score(self, session_id: int) -> float | None:
        await self._ensure_ready()
        async with aiosqlite.connect(self._db_path) as db:
            rows = await db.execute_fetchall(
                "SELECT importance FROM sessions WHERE id=? AND importance>=0", (session_id,)
            )
            return rows[0][0] if rows else None

    async def scoring_targets(self, now: float):
        """Oldest eligible account first, including archive rows from before R1."""
        await self._ensure_ready()
        async with aiosqlite.connect(self._db_path) as db:
            return await db.execute_fetchall(
                "SELECT agent_id, user_id FROM sessions WHERE importance = -1.0 AND score_after <= ? "
                "GROUP BY agent_id, user_id ORDER BY MIN(id)", (now,)
            )

    async def start_stage(self, ids, *, notes=False):
        column = "note_started" if notes else "scoring_started"
        async with aiosqlite.connect(self._db_path) as db:
            now = time.time()
            await db.executemany(
                f"UPDATE sessions SET {column}=coalesce({column}, ?) WHERE id=?",
                [(now, i) for i in ids],
            )
            await db.commit()

    async def defer_notes(self, ids, retry_at, error):
        async with aiosqlite.connect(self._db_path) as db:
            await db.executemany(
                "UPDATE sessions SET note_retries=note_retries+1, note_after=?, stage_error=? "
                "WHERE id=? AND consolidated_at=''", [(retry_at, error, i) for i in ids],
            )
            await db.commit()

    async def finish_scoring(self, turns, scores, retry_at: float, error="No valid score", *, deadlines=None, scorer="curator"):
        """Only update attempted rows still awaiting their first valid score."""
        async with aiosqlite.connect(self._db_path) as db:
            await db.executemany(
                """UPDATE sessions SET score_history=json_insert(coalesce(score_history,'[]'),'$[#]',
                    json_object('at',?,'source',?,'previous',importance,'value',?,'error',?)),
                    importance=?, score_after=?, score_saved=?, """
                "score_retries=score_retries+?, stage_error=? WHERE id=? AND importance=-1.0",
                [(time.time(), scorer, scores.get(i), None if i in scores else error,
                  scores.get(i, -1.0), 0 if i in scores else (deadlines or {}).get(i, retry_at),
                  time.time() if i in scores else None, int(i not in scores), None if i in scores else error, i)
                 for i in (turn["id"] for turn in turns)],
            )
            await db.commit()

    async def get_unscored_turns(self, user_id: str, limit: int = 200, *, agent_id: str = "", due: float | None = None) -> list[dict]:
        """Return turns with importance == -1.0 (not yet scored) for a user."""
        await self._ensure_ready()
        try:
            async with aiosqlite.connect(self._db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT id, agent_id, user_id, role, content, timestamp, platform, channel_id, "
                    "audience, history_key, score_retries FROM sessions "
                    "WHERE user_id = ? AND agent_id = ? AND importance = -1.0 "
                    "AND score_after <= ? ORDER BY id ASC LIMIT ?",
                    (user_id, agent_id, float("inf") if due is None else due, limit),
                ) as cur:
                    rows = await cur.fetchall()
            return [dict(r) for r in rows]
        except Exception as exc:
            logger.warning("SessionIndex.get_unscored_turns failed: %s", exc)
            return []

    async def scoring_episode(self, uid, *, agent_id, due, limit, user_sources_only):
        """One conversation per curator call. Keep prior evidence outside the target IDs."""
        due_rows = await self.get_unscored_turns(uid, limit=limit, agent_id=agent_id, due=due)
        if not due_rows:
            return []
        first = due_rows[0]
        fields = ("platform", "channel_id", "audience", "history_key")
        if user_sources_only:
            # An archived assistant may quote a previously linked account.
            fields += ("role",)
        targets = [r for r in due_rows if all(r[k] == first[k] for k in fields)]
        if not first["audience"] or (user_sources_only and first["role"] != "user"):
            return targets

        # Include already scored or deferred neighbors, even after a restart.
        # Earlier targets already appear in the same chronological prompt.
        seen = {r["id"] for r in targets}
        remaining = 1200
        async with aiosqlite.connect(self._db_path) as db:
            for row in targets:
                if not remaining:
                    break
                if row["id"] - 1 in seen:
                    continue  # No intervening turn since the preceding target.
                previous = await db.execute_fetchall(
                    "SELECT id,role,substr(content,1,200) FROM sessions "
                    "WHERE agent_id=? AND user_id=? AND platform=? AND channel_id=? "
                    "AND audience=? AND history_key IS ? AND id<? AND (?=0 OR role='user') "
                    "ORDER BY id DESC LIMIT 3",
                    (agent_id, uid, first["platform"], first["channel_id"], first["audience"],
                     first["history_key"], row["id"], user_sources_only),
                )
                prior = []
                for source, role, text in previous:
                    if source in seen or not remaining:
                        continue
                    seen.add(source)
                    snippet = text[:remaining]
                    remaining -= len(snippet)
                    prior.append({"role": role, "content": snippet})
                if prior:
                    row["prior"] = prior[::-1]
        return targets

    async def get_users_with_unscored_turns(self) -> list[dict]:
        """Return user/agent pairs that still have unscored turns."""
        await self._ensure_ready()
        try:
            async with aiosqlite.connect(self._db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT user_id, agent_id, COUNT(*) AS unscored "
                    "FROM sessions WHERE importance = -1.0 "
                    "GROUP BY user_id, agent_id ORDER BY user_id, agent_id"
                ) as cur:
                    rows = await cur.fetchall()
            return [dict(r) for r in rows]
        except Exception as exc:
            logger.warning("SessionIndex.get_users_with_unscored_turns failed: %s", exc)
            return []

    async def get_users_with_pending_consolidation(self, threshold: float = 0.6) -> list[dict]:
        """Return user/agent pairs with scored high-importance rows not yet consolidated."""
        await self._ensure_ready()
        try:
            async with aiosqlite.connect(self._db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT user_id, agent_id, COUNT(*) AS pending "
                    "FROM sessions WHERE importance >= ? AND consolidated_at = '' AND audience='private' "
                    "GROUP BY user_id, agent_id ORDER BY user_id, agent_id",
                    (threshold,),
                ) as cur:
                    rows = await cur.fetchall()
            return [dict(r) for r in rows]
        except Exception as exc:
            logger.warning("SessionIndex.get_users_with_pending_consolidation failed: %s", exc)
            return []

    async def get_interaction_stats(self, user_id: str, *, agent_id: str = "") -> dict:
        """Return visit frequency stats for a user.

        Uses distinct calendar days as the visit unit — one long argument and one
        brief greeting both count as a single day, preventing turn-count inflation
        from distorting relationship tier.

        Returns keys: distinct_days, first_seen, last_seen, days_since_last.
        Returns {} when the user has no history.
        """
        await self._ensure_ready()
        try:
            async with aiosqlite.connect(self._db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    """
                    SELECT
                        COUNT(DISTINCT date(timestamp))                              AS distinct_days,
                        MIN(timestamp)                                               AS first_seen,
                        MAX(timestamp)                                               AS last_seen,
                        CAST(julianday('now') - julianday(MAX(timestamp)) AS INTEGER) AS days_since_last
                    FROM sessions
                    WHERE user_id = ? AND agent_id = ? AND role = 'user'
                    """,
                    (user_id, agent_id),
                ) as cur:
                    row = await cur.fetchone()
            if row and row["distinct_days"]:
                return dict(row)
            return {}
        except Exception as exc:
            logger.warning("SessionIndex.get_interaction_stats failed: %s", exc)
            return {}

    async def get_high_importance_turns(
        self,
        user_id: str,
        threshold: float = 0.6,
        *,
        agent_id: str = "",
    ) -> list[dict]:
        """Return turns with importance >= threshold for a user."""
        await self._ensure_ready()
        try:
            async with aiosqlite.connect(self._db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT id, agent_id, user_id, role, content, timestamp, platform, importance "
                    "FROM sessions WHERE user_id = ? AND agent_id = ? AND importance >= ? ORDER BY timestamp ASC",
                    (user_id, agent_id, threshold),
                ) as cur:
                    rows = await cur.fetchall()
            return [dict(r) for r in rows]
        except Exception as exc:
            logger.warning("SessionIndex.get_high_importance_turns failed: %s", exc)
            return []

    async def get_unconsolidated_high_importance_turns(
        self,
        user_ids: list[str],
        threshold: float = 0.6,
        *,
        agent_id: str = "",
        limit: int = 300,
        user_sources_only: bool = False,
    ) -> list[dict]:
        """Return high-importance rows that have not yet been considered for MEMORY.md."""
        user_ids = [uid for uid in dict.fromkeys(user_ids) if uid]
        if not user_ids:
            return []
        await self._ensure_ready()
        placeholders = ",".join("?" for _ in user_ids)
        params = [*user_ids, agent_id, threshold, user_sources_only, limit]
        try:
            async with aiosqlite.connect(self._db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(
                    "SELECT id, agent_id, user_id, role, content, timestamp, platform, "
                    "channel_id, audience, event_id, evidence, display_name, importance, score_saved, note_after, note_retries "
                    f"FROM sessions WHERE user_id IN ({placeholders}) "
                    "AND agent_id = ? AND importance >= ? AND consolidated_at = '' AND audience='private' "
                    "AND (? = 0 OR role = 'user') ORDER BY timestamp ASC, id ASC LIMIT ?",
                    params,
                ) as cur:
                    rows = await cur.fetchall()
            return [dict(r) for r in rows]
        except Exception as exc:
            logger.warning("SessionIndex.get_unconsolidated_high_importance_turns failed: %s", exc)
            return []

    async def mark_consolidated(self, session_ids: list[int], run_id: str, timestamp: str, *, written=False) -> None:
        """Mark session rows as having been considered by a consolidation run."""
        session_ids = [int(sid) for sid in dict.fromkeys(session_ids) if sid]
        if not session_ids:
            return
        await self._ensure_ready()
        try:
            async with aiosqlite.connect(self._db_path) as db:
                await db.execute("PRAGMA journal_mode=WAL")
                completed = time.time() if written else None
                for session_id in session_ids:
                    await db.execute(
                        "UPDATE sessions SET consolidated_at=?, consolidation_run_id=?, note_written=coalesce(note_written, ?), "
                        "note_after=NULL, stage_error=NULL WHERE id=?",
                        (timestamp, run_id, completed, session_id),
                    )
                await db.commit()
        except Exception as exc:
            logger.warning("SessionIndex.mark_consolidated failed: %s", exc)
            raise

    async def query(
        self,
        mode: str,
        date_from: str = "",
        date_to: str = "",
        platform: str = "",
        include_names: list[str] | None = None,
        exclude_names: list[str] | None = None,
        limit: int = 20,
        agent_id: str = "",
        user_ids: tuple[str, ...] | None = None,
        audience: str | None = None,
        user_sources_only: bool = False,
    ) -> list[dict]:
        """Structured query against sessions table.

        mode='speakers' — one row per unique person: display_name, platform,
                          first_seen, last_seen, turn_count.
        mode='turns'    — individual message rows with content snippet.
                          When include_names is set, returns BOTH sides of the
                          conversation (user turns AND assistant replies) so the
                          full exchange is visible, not just one speaker.
        """
        await self._ensure_ready()

        # Reusable date/platform filter fragments
        time_parts: list[str] = []
        time_params: list = []
        if audience is not None:
            if not audience:
                return []
            time_parts.append("audience = ?")
            time_params.append(audience)
        if user_ids is not None:
            time_parts.append("user_id IN (" + ",".join("?" for _ in user_ids) + ")")
            time_params.extend(user_ids)
        if user_sources_only:
            time_parts.append("role = 'user'")
        if agent_id or user_ids is not None:
            time_parts.append("agent_id = ?")
            time_params.append(agent_id)
        if date_from:
            time_parts.append("timestamp >= ?")
            time_params.append(date_from)
        if date_to:
            time_parts.append("timestamp < ?")
            time_params.append(date_to + "T23:59:59" if "T" not in date_to else date_to)
        if platform:
            time_parts.append("platform = ?")
            time_params.append(platform)

        if mode == "speakers":
            clauses = ["role = 'user'", "display_name != ''"] + time_parts
            params: list = list(time_params)
            if include_names:
                placeholders = ",".join("?" * len(include_names))
                clauses.append(f"display_name IN ({placeholders})")
                params.extend(include_names)
            if exclude_names:
                placeholders = ",".join("?" * len(exclude_names))
                clauses.append(f"display_name NOT IN ({placeholders})")
                params.extend(exclude_names)
            where = " AND ".join(clauses)
            sql = (
                f"SELECT max(id) AS id, display_name, user_id, platform, "
                f"MIN(timestamp) AS first_seen, MAX(timestamp) AS last_seen, COUNT(*) AS turns "
                f"FROM sessions WHERE {where} "
                f"GROUP BY user_id ORDER BY last_seen DESC LIMIT ?"
            )
            params.append(limit)

        elif include_names:
            # turns mode with a name filter — return the full conversation (both
            # sides). Subquery resolves named display_names → user_ids, then the
            # outer query fetches ALL turns (user + assistant) for those user_ids
            # so the replies are visible alongside the user messages.
            name_phs = ",".join("?" * len(include_names))
            clauses = [
                f"user_id IN (SELECT DISTINCT user_id FROM sessions "
                f"WHERE role = 'user' AND display_name IN ({name_phs}) AND {' AND '.join(time_parts) or '1'})"
            ] + time_parts
            params = list(include_names) + time_params + time_params
            where = " AND ".join(clauses)
            sql = (
                f"SELECT id, display_name, user_id, platform, timestamp, role, "
                f"substr(content, 1, 300) AS snippet "
                f"FROM sessions WHERE {where} "
                f"ORDER BY timestamp ASC LIMIT ?"
            )
            params.append(limit)

        else:
            # World records retain their actual kind instead of impersonating a user.
            clauses = ["display_name != ''"] + time_parts
            if not (audience or "").startswith("world:"):
                clauses.append("role = 'user'")
            params = list(time_params)
            if exclude_names:
                placeholders = ",".join("?" * len(exclude_names))
                clauses.append(f"display_name NOT IN ({placeholders})")
                params.extend(exclude_names)
            where = " AND ".join(clauses)
            sql = (
                f"SELECT id, display_name, user_id, platform, timestamp, role, "
                f"substr(content, 1, 300) AS snippet "
                f"FROM sessions WHERE {where} "
                f"ORDER BY timestamp DESC LIMIT ?"
            )
            params.append(limit)

        try:
            async with aiosqlite.connect(self._db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(sql, params) as cur:
                    rows = await cur.fetchall()
            return [dict(r) for r in rows]
        except Exception as exc:
            logger.warning("SessionIndex.query failed: %s", exc)
            return []

    async def valid_home_ids(self, agent, ids):
        await self._ensure_ready()
        async with aiosqlite.connect(self._db_path) as db:
            rows = await db.execute_fetchall(
                "SELECT id FROM sessions WHERE agent_id=? AND audience='home' "
                "AND id IN (SELECT value FROM json_each(?))", (agent, json.dumps(ids)))
        return {r[0] for r in rows}

    async def prior_home(self, agent, history_key, channel):
        await self._ensure_ready()
        async with aiosqlite.connect(self._db_path) as db:
            rows = await db.execute_fetchall(
                "SELECT id FROM sessions WHERE agent_id=? AND history_key=? AND channel_id=? "
                "AND audience='home' ORDER BY id DESC LIMIT 1", (agent, history_key, channel))
            revoked = await db.execute_fetchall(
                "SELECT max(id) FROM sessions WHERE agent_id=? AND audience='withdrawn'", (agent,))
        return (rows[0][0] if rows else None), (revoked[0][0] or 0)

    async def room_accounts(self, agent_id, room):
        """Only explicit room audiences. Never include private or legacy unclassified rows."""
        await self._ensure_ready()
        async with aiosqlite.connect(self._db_path) as db:
            return await db.execute_fetchall("""
                SELECT DISTINCT audience, user_id FROM sessions WHERE agent_id=?
                AND (audience=? OR ? IS NULL) AND (
                    (platform='discord' AND (audience GLOB 'guild:*:*' OR audience GLOB 'trusted:guild:*:*'))
                    OR (platform='command' AND audience GLOB 'group:*')
                    OR audience GLOB 'room:[[]*' OR audience GLOB 'trusted:room:[[]*')
                ORDER BY audience, user_id
            """, (agent_id, room, room))

    async def recall_rows(self, ids, *, agent_id, user_ids, audience, user_sources_only, exclude_event):
        """Reauthorize candidate IDs against SQLite, including legacy rows without event IDs."""
        if not ids or not agent_id or not user_ids or not audience:
            return {}
        await self._ensure_ready()
        sql = f"""
            SELECT id, timestamp, role, display_name, platform, user_id, channel_id, history_key, importance,
                   substr(content, 1, 500) AS snippet
            FROM sessions WHERE id IN ({','.join('?' for _ in ids)})
              AND agent_id=? AND audience=? AND user_id IN ({','.join('?' for _ in user_ids)})
              AND (?=0 OR role='user') AND (? IS NULL OR event_id IS NOT ?)
        """
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            rows = await db.execute_fetchall(sql, [*ids, agent_id, audience, *user_ids,
                                                   user_sources_only, exclude_event, exclude_event])
        return {r["id"]: dict(r) for r in rows}

    async def recall_neighbors(self, selected, *, agent_id, audience, user_sources_only, exclude_event):
        """Only expand authorized hits with a known conversation revision, within ten minutes."""
        neighbors = {}
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            for row in selected:
                if not row["history_key"]:
                    continue
                for op, order in (("<", "DESC"), (">", "ASC")):
                    result = await db.execute_fetchall(f"""
                        SELECT * FROM (SELECT id, timestamp, role, display_name, platform, user_id, substr(content,1,300) AS snippet
                        FROM sessions WHERE agent_id=? AND audience=? AND user_id=? AND platform=?
                          AND channel_id=? AND history_key=? AND id {op} ?
                          AND (?=0 OR role='user') AND (? IS NULL OR event_id IS NOT ?)
                        ORDER BY id {order} LIMIT 1)
                        WHERE abs(julianday(timestamp)-julianday(?))*86400 <= 600.001
                    """, [agent_id, audience, row["user_id"], row["platform"], row["channel_id"],
                          row["history_key"], row["id"], user_sources_only, exclude_event,
                          exclude_event, row["timestamp"]])
                    if result:
                        neighbors[result[0]["id"]] = dict(result[0])
        return neighbors

    async def search(self, query: str, limit: int = 5, *, agent_id: str = "",
                     user_ids: tuple[str, ...] | None = None, user_sources_only: bool = False,
                     audience: str | None = None, exclude_event: str | None = None) -> list[dict]:
        clauses = []
        params = [query, agent_id]
        if exclude_event:
            clauses.append("s.event_id IS NOT ?")
            params.append(exclude_event)
        if audience is not None:
            if not audience:
                return []
            clauses.append("s.audience = ?")
            params.append(audience)
        if user_ids is not None:
            clauses.append("s.user_id IN (" + ",".join("?" for _ in user_ids) + ")")
            params.extend(user_ids)
        if user_sources_only:
            clauses.append("s.role = 'user'")
        filters = "".join(" AND " + clause for clause in clauses)
        sql = _SEARCH_SQL.replace("ORDER BY rank", filters + " ORDER BY rank")
        await self._ensure_ready()
        try:
            async with aiosqlite.connect(self._db_path) as db:
                db.row_factory = aiosqlite.Row
                async with db.execute(sql, [*params, limit]) as cur:
                    rows = await cur.fetchall()
            return [dict(r) for r in rows]
        except Exception as exc:
            logger.warning("SessionIndex.search failed: %s", exc)
            return []
