"""Archive bounded world observations without copying adapter state or credentials."""
from datetime import datetime, timezone
import hashlib
import logging
import time

import aiosqlite

from core import continuity
from memory.session_index import SessionIndex

log = logging.getLogger(__name__)


def world_scope(code):
    return "world:" + code, "world_" + code


async def import_retained(engine):
    """Import only already retained journals and reflections, never infer a visit for old impressions."""
    for key, comp, row in engine.targets():
        code = key.partition(":")[2]
        cfg = comp.get("initiative", {})
        if (code not in engine.worlds or not continuity.enabled(cfg) or key in engine.identities.locked
                or row.get("archive_initialized")):
            continue
        for journal in row.get("journal", []):
            if isinstance(journal, str):
                await archive(engine, row, cfg, "journal", journal, historical=True)
        for impression in row.get("reflections", []):
            if isinstance(impression, dict):
                text = continuity.note(impression.get("text"), row.get("key"))
                await archive(engine, row, cfg, "reflection", text, historical=True)
        row["archive_initialized"] = True


async def archive(engine, row, cfg, kind, text, *, historical=False):
    if not continuity.enabled(cfg) or not text or (row.get("key") and row["key"] in text):
        return
    destination = next((k for k, value in engine.state.items() if value is row), None)
    if not destination:
        return
    aid, code = destination.split(":", 1)
    store = getattr(engine.agent, "_memory", None)
    index = getattr(store, "_session_index", None)
    if not isinstance(index, SessionIndex) or code not in engine.worlds:
        return
    audience, uid = world_scope(code)
    visit = f"{code}_{int(row.get('started', 0) * 1000000)}"
    if historical:
        visit = code + "_legacy_" + hashlib.sha256(text.encode()).hexdigest()[:16]
    label = engine.worlds[code].label
    stamp = datetime.now(timezone.utc).isoformat()
    step = None if historical or kind == "encounter" else row.get("steps")
    event = hashlib.sha256(f"{aid}|{visit}|{kind}|{step}|{text}".encode()).hexdigest()
    source_label = "imported, occurrence date unverified" if historical else visit
    content = f"{label} · {kind} · {source_label} · {text[:1800]}"
    source = dict(agent_id=aid, user_id=uid, channel_id=visit, platform=code,
                  display_name=label, role=kind, timestamp=stamp, audience=audience, event_id=event)
    try:
        key, created, _ = await index.record_event(**source, content=content, history_key=visit,
                                                   accepted_at=0 if historical else None)
        if created and store._vector_store:
            await store._vector_store.add_turn(f"{aid}::{uid}", key, content, dict(source, importance=-1.0))
    except Exception as exc:
        log.warning("World archive unavailable (%s)", type(exc).__name__)


async def record_step(engine, row, cfg, entry):
    clean = continuity.note(entry, row.get("key"))
    if clean:
        await archive(engine, row, cfg, "request", clean)
    if cfg.get("listen") is True and cfg.get("remember_details") is True:
        for guest in row.get("contacts", []):
            if guest.get("last_event") == row.get("started") and guest.get("kind") == "visits seen":
                name = continuity.note(guest.get("name"), row.get("key"))
                if name:
                    await archive(engine, row, cfg, "encounter", f"Seen nearby: {name}")
    if cfg.get("remember_details") is True:
        details = [continuity.note(v, row.get("key")) for v in
                   (row.get("reports", [])[-4:] + row.get("lake_results", [])[-3:])]
        report = " · ".join(filter(None, details))
        if report and report != row.get("last_archive_report"):
            await archive(engine, row, cfg, "observation", report)
            row["last_archive_report"] = report


async def forget(agent, aid, code):
    store = agent._memory
    index = getattr(store, "_session_index", None)
    if not isinstance(index, SessionIndex):
        return
    await index._ensure_ready()
    audience, uid = world_scope(code)
    async with aiosqlite.connect(index._db_path) as db:
        where = " WHERE agent_id=? AND audience=? AND user_id=?"
        params = (aid, audience, uid)
        await db.execute("INSERT INTO sessions_fts(sessions_fts,rowid,content,display_name) "
                         "SELECT 'delete',id,content,display_name FROM sessions" + where, params)
        # Keep the original delivered transcript in the archive, but retire its
        # derived chain from search, vector recall and model-visible history.
        await db.execute("""
            WITH RECURSIVE affected(id) AS (
              SELECT s.id FROM sessions s, json_each(s.evidence) e
              WHERE s.agent_id=? AND s.audience='home' AND e.value=?
              UNION
              SELECT s.id FROM affected p JOIN sessions s ON s.agent_id=? AND s.audience='home'
              JOIN json_each(s.evidence) e ON e.key=cast(p.id AS text) AND e.value='home'
            )
            UPDATE sessions SET audience='withdrawn' WHERE id IN (SELECT id FROM affected)
        """, (aid, audience, aid))
        await db.execute("DELETE FROM sessions" + where, params)
        await db.commit()
    if store._vector_store:
        await store._vector_store.delete_turns_for_user(f"{aid}::{uid}", uid)


async def consolidate_visit(index, aid, uid, channel, threshold):
    """Keep a source-linked extractive note per visit, outside the linked owner profile."""
    async with aiosqlite.connect(index._db_path) as db:
        where = " WHERE agent_id=? AND user_id=? AND channel_id=? AND audience='world:'||platform"
        params = (aid, uid, channel)
        rows = await db.execute_fetchall(
            "SELECT id,role,substr(content,1,300) FROM sessions" + where +
            " AND importance>=? ORDER BY importance DESC,id DESC LIMIT 6", (*params, threshold))
        if rows:
            digest = "\n".join(f"#{key} {text}" for key, _, text in rows)
            await db.execute("UPDATE sessions SET digest=NULL" + where, params)
            await db.execute("UPDATE sessions SET digest=? WHERE id=?", (digest, rows[0][0]))
            await db.execute("UPDATE sessions SET consolidated_at=?,note_written=?,consolidation_run_id=?"
                             + where + " AND importance>=? AND consolidated_at=''",
                             (datetime.now(timezone.utc).isoformat(), time.time(), channel, *params, threshold))
            await db.commit()


async def highlights(index, agent, scopes, threshold, user_only=False):
    """Apply room, account, role and freshness constraints before ranking."""
    results = []
    async with aiosqlite.connect(index._db_path) as db:
        for scope in scopes:
            if scope.audience in ("private", "home") or not scope.accounts:
                continue
            ids = ",".join("?" for _ in scope.accounts)
            rows = await db.execute_fetchall(f"""
                SELECT id,importance,platform,display_name,role,substr(content,1,240),timestamp
                FROM sessions WHERE agent_id=? AND audience=? AND user_id IN ({ids})
                  AND importance>=? AND briefed_at IS NULL AND accepted_at>=?
                  AND (?=0 OR role='user') AND role<>'request'
                ORDER BY importance DESC,id DESC LIMIT 3
            """, (agent, scope.audience, *scope.accounts, threshold, time.time()-86400, user_only))
            results.extend((score, key, scope.audience, f"#{key} {platform} {scope.audience} {stamp} "
                            f"{name if role == 'user' else role}: {text}")
                           for key, score, platform, name, role, text, stamp in rows)
    return sorted(results, reverse=True)[:3]


async def acknowledge(index, keys):
    async with aiosqlite.connect(index._db_path) as db:
        await db.executemany("UPDATE sessions SET briefed_at=? WHERE id=?", [(time.time(), k) for k in keys])
        await db.commit()
