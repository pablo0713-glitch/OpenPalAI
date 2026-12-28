"""Owner-only archive inspection and account name preferences."""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal

import aiosqlite
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from core.persona import get_default_agent_id
from memory.metrics import latencies
from memory.curated import ledger
from memory.consolidator import (CONSOLIDATION_THRESHOLD, FIRST_CONSOLIDATION_THRESHOLD,
                                 NOTE_CHECK_SECONDS, NOTE_MAX_WAIT_SECONDS, PRIORITY_SCORE)


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=512)
    agent_id: str
    person: str = Field(min_length=1)
    q: str = ""
    id: int | None = Field(None, gt=0, le=2**63-1)
    platform: str = ""
    user_id: str = ""
    channel_id: str = ""
    role: str = ""
    start: date | None = None
    end: date | None = None
    minimum: float | None = Field(None, ge=0, le=1)
    maximum: float | None = Field(None, ge=0, le=1)
    state: Literal["", "unscored", "pending", "below", "processed", "withheld"] = ""
    limit: int = Field(25, ge=1, le=100)
    before: int | None = Field(None, gt=0, le=2**63-1)
    snapshot: int | None = Field(None, ge=0, le=2**63-1)


class AccountPreference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str = Field(min_length=1, max_length=512)
    preferred: str = Field(max_length=128)


class LinkChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str = Field(pattern=r"^(discord_|sl_)[A-Za-z0-9_-]+$", max_length=128)
    action: Literal["link", "unlink"]
    preview: str = ""
    confirm: bool = False
    confirm_conflict: bool = False


def authorize_owner(request: Request):
    token = os.getenv("DEBUG_OWNER_TOKEN", "").strip()
    if not token:
        raise HTTPException(403, "Set DEBUG_OWNER_TOKEN in .env and restart to enable owner tools.")
    provided = request.headers.get("authorization", "")
    if not secrets.compare_digest(provided.encode(), ("Bearer " + token).encode()):
        raise HTTPException(403, "Enter the owner token.")


def attach_browser(router: APIRouter, core, index):
    previews = {}

    def authorize(request: Request):
        authorize_owner(request)
        if index is None:
            raise HTTPException(503, "Archive unavailable")

    @router.post("/debug/sessions/accounts/link")
    async def change_link(request: Request, body: LinkChange):
        authorize(request)
        people = core._person_map
        if not people:
            raise HTTPException(503, "Identity map unavailable")
        uid = body.user_id
        path = Path(index._db_path).resolve().as_uri() + "?mode=ro"
        async with aiosqlite.connect(path, uri=True) as db:
            db.row_factory = aiosqlite.Row
            rows = await db.execute_fetchall(
                "SELECT agent_id, count(*) AS turns, max(id) AS latest, min(timestamp) AS first_seen, "
                "max(timestamp) AS last_seen FROM sessions WHERE user_id=? GROUP BY agent_id ORDER BY agent_id",
                (uid,),
            )
        current = people.get_person_id(uid)
        owner = people.canonical_owner()
        linking = body.action == "link"
        if not rows and not current and not people.manual(uid):
            raise HTTPException(404, "Unknown account")
        if (current == owner) == linking:
            raise HTTPException(409, "Account already in the requested state. Reload accounts.")
        impact = dict(user_id=uid, action=body.action, current=current, owner=owner,
                      conflict=bool(linking and current), history=[dict(row) for row in rows],
                      affected=sorted(set(people.get_person_user_ids(owner) +
                                          (people.get_person_user_ids(current) if current else []) + [uid])))
        now = time.monotonic()
        if not body.confirm:
            if body.preview:
                raise HTTPException(422, "Explicit confirmation required")
            if len(previews) >= 32:
                previews.pop(next(iter(previews)))
            key = secrets.token_urlsafe(24)
            previews[key] = (now + 300, impact)
            return JSONResponse({**impact, "preview": key}, headers={"Cache-Control": "no-store"})
        expiry, previous = previews.pop(body.preview, (0, None))
        if expiry <= now or previous != impact or (impact["conflict"] and not body.confirm_conflict):
            raise HTTPException(409, "Review the current history and confirm the change again.")
        if people.active:
            raise HTTPException(409, "Chat or consolidation is active. Preview again when it finishes.")
        try:
            people.change_owner_link(uid, linking)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        previews.clear()
        for cache in ("_last_prompt", "_last_exchange"):
            for account in impact["affected"]:
                getattr(core, cache, {}).pop(account, None)
        return {"user_id": uid, "person": people.get_person_id(uid)}

    @router.get("/debug/sessions/accounts")
    async def accounts(request: Request):
        authorize(request)
        people = core._person_map
        if not people:
            raise HTTPException(503, "Identity map unavailable")
        owner = people.canonical_owner()
        observed = {}
        other = dict.fromkeys(people.detached_accounts(), 0)
        linked = dict.fromkeys(people.get_person_user_ids(owner), 0)
        path = Path(index._db_path).resolve().as_uri() + "?mode=ro"
        async with aiosqlite.connect(path, uri=True) as db:
            async with db.execute("SELECT user_id, count(*) FROM sessions GROUP BY user_id") as cur:
                async for uid, count in cur:
                    if people.get_person_id(uid) == owner:
                        linked[uid] = count
                    elif uid.startswith(("discord_", "sl_")):
                        other[uid] = count
            for uid in linked.keys() | other.keys():
                if not people.account_names(uid)["current"]:
                    recent = await db.execute_fetchall(
                        "SELECT display_name FROM sessions WHERE user_id=? AND role='user' "
                        "AND display_name<>'' ORDER BY id DESC LIMIT 1", (uid,),
                    )
                    if recent:
                        observed[uid] = recent[0][0]
        candidates = [
            dict(user_id=uid, turns=count, current=people.account_names(uid)["current"] or observed.get(uid, ""))
            for uid, count in other.items() if people.get_person_id(uid) != owner
        ]
        rows = []
        for uid, count in linked.items():
            if people.get_person_id(uid) != owner:
                continue
            platform = uid.partition("_")[0]
            names = people.account_names(uid)
            names["current"] = names["current"] or observed.get(uid, "")
            fallback = getattr(core._settings, f"owner_{platform}_name", "") if platform in ("sl", "discord") else ""
            rows.append(dict(user_id=uid, platform=platform, turns=count, **names,
                             fallback=fallback or names["current"]))
        return JSONResponse({"owner": owner, "accounts": rows, "candidates": candidates}, headers={"Cache-Control": "no-store"})

    @router.put("/debug/sessions/accounts/preference")
    async def preference(request: Request, body: AccountPreference):
        authorize(request)
        people = core._person_map
        if not people or people.get_person_id(body.user_id) != people.canonical_owner():
            raise HTTPException(404, "Account is not linked to the owner")
        if body.user_id not in people.get_person_user_ids(people.canonical_owner()):
            # Older Command Center sessions can resolve implicitly without a map entry.
            path = Path(index._db_path).resolve().as_uri() + "?mode=ro"
            async with aiosqlite.connect(path, uri=True) as db:
                if not await db.execute_fetchall("SELECT 1 FROM sessions WHERE user_id=? LIMIT 1", (body.user_id,)):
                    raise HTTPException(404, "Account is not linked to the owner")
        await people.update_names(body.user_id, preferred=body.preferred)
        return JSONResponse(people.account_names(body.user_id), headers={"Cache-Control": "no-store"})

    @router.get("/debug/sessions/rows")
    async def browse(request: Request):
        authorize(request)
        try:
            filters = Filters.model_validate(dict(request.query_params))
        except ValidationError:
            raise HTTPException(422, "Invalid search filters") from None
        path = Path(index._db_path).resolve().as_uri() + "?mode=ro"
        async with aiosqlite.connect(path, uri=True) as db:
            db.row_factory = aiosqlite.Row
            await db.execute("BEGIN")
            result = await search_rows(db, filters, core)
            if filters.id and result["rows"]:
                result["conversation"] = await conversation(db, result["rows"][0])
                counts = await search_rows(db, Filters(agent_id=filters.agent_id, person=filters.person,
                                                       state="pending", limit=1), core, oldest=True)
                result["history"] = await asyncio.to_thread(
                    history, core._settings, filters.person, result["rows"][0], counts["total"],
                    core._person_map.memory_key(filters.person) if core._person_map else filters.person,
                    counts["oldest"], counts["priority"],
                )
        return JSONResponse(result, headers={"Cache-Control": "no-store"})


async def search_rows(db, f: Filters, core, *, oldest=False):
    threshold = core._settings.importance_threshold
    accounts = []
    async with db.execute("SELECT DISTINCT user_id FROM sessions WHERE agent_id=?", (f.agent_id,)) as cur:
        async for row in cur:
            uid = row["user_id"]
            person = core._person_map.get_person_id(uid) if core._person_map else None
            if uid.startswith("world_") and core._person_map and core._person_map.canonical_owner() == f.person:
                accounts.append(uid)
            elif (person or uid) == f.person:
                accounts.append(uid)

    snapshot = f.snapshot
    if snapshot is None:
        snapshot = (await db.execute_fetchall("SELECT coalesce(max(id),0) FROM sessions"))[0][0]
    clauses = ["agent_id=?", "id<=?", "user_id IN (" + ",".join("?" for _ in accounts) + ")"]
    params = [f.agent_id, snapshot, *accounts]
    for field in ("id", "platform", "user_id", "channel_id", "role"):
        value = getattr(f, field)
        if value:
            clauses.append(field + "=?")
            params.append(value)
    for clause, value in (
        ("date(timestamp)>=?", f.start), ("date(timestamp)<=?", f.end),
        ("importance>=?", f.minimum), ("importance<=?", f.maximum),
        ("instr(lower(content),lower(?))>0", f.q or None),
        ("state=?", f.state or None),
    ):
        if value is not None:
            clauses.append(clause)
            params.append(str(value) if isinstance(value, date) else value)
    query = """
        WITH turns AS (
            SELECT id, agent_id, user_id, display_name, platform, channel_id, role,
                   content, timestamp, importance, audience, event_id, score_history, evidence, digest, consolidated_at, consolidation_run_id,
                   accepted_at, searchable_at, scoring_started, score_saved, note_started, note_written,
                   score_retries, score_after, note_retries, note_after, stage_error, chat_usage,
                   CASE WHEN importance=-1 THEN 'unscored'
                        WHEN consolidated_at<>'' THEN 'processed'
                        WHEN audience<>'private' OR (? AND role<>'user') THEN 'withheld'
                        WHEN importance>=? THEN 'pending' ELSE 'below' END AS state
            FROM sessions
        )
    """
    params[:0] = [bool(core._person_map and core._person_map.user_sources_only(f.person)), threshold]
    where = " FROM turns WHERE " + " AND ".join(clauses)
    if oldest:
        row = (await db.execute_fetchall(
            query + "SELECT count(*), min(CAST(strftime('%s',timestamp) AS INTEGER)), "
            "max(CASE WHEN role='user' AND score_saved IS NOT NULL THEN importance END)" + where, params,
        ))[0]
        return {"total": row[0], "oldest": row[1], "priority": PRIORITY_SCORE <= (row[2] or 0) <= 1}
    counts = (await db.execute_fetchall(query + """
        SELECT count(*) AS total,
               count(*) FILTER (WHERE state='unscored') AS unscored,
               count(*) FILTER (WHERE state='pending') AS pending,
               min(coalesce(accepted_at, cast(strftime('%s',timestamp) AS REAL)))
                   FILTER (WHERE state='unscored') AS oldest_score,
               min(coalesce(accepted_at, cast(strftime('%s',timestamp) AS REAL)))
                   FILTER (WHERE state='pending') AS oldest_note
    """ + where, params))[0]
    recent = await db.execute_fetchall(
        query + "SELECT accepted_at,searchable_at,scoring_started,score_saved,note_written" +
        where + " ORDER BY id DESC LIMIT 500", params,
    )
    if f.before is not None:
        where += " AND id<?"
        params.append(f.before)
    rows = await db.execute_fetchall(query + "SELECT *" + where + " ORDER BY id DESC LIMIT ?",
                                     [*params, f.limit + 1])
    results = [dict(r) for r in rows[:f.limit]]
    for row in results:
        row["usage"] = summarize_usage(row.pop("chat_usage"))
    key = core._person_map.memory_key(f.person) if core._person_map else f.person
    topics = await db.execute_fetchall(
        "SELECT id,topic,due,state,shown FROM followups WHERE agent_id=? AND memory_key=? "
        "AND user_id IN (" + ",".join("?" for _ in accounts) + ") "
        "ORDER BY state='open' DESC, due DESC LIMIT 50", [f.agent_id, key, *accounts])
    return dict(total=counts["total"], snapshot=snapshot, threshold=threshold,
                followups=[dict(r) for r in topics],
                backlog=dict(counts), latency=latencies(recent),
                more=len(rows) > f.limit, rows=results)


def summarize_usage(raw):
    if not raw:
        return None
    try:
        calls = json.loads(raw)
        peak = max(calls, key=lambda c: c["input"])
        measured = all(c.get("provider_ms") is not None for c in calls)
        return dict(model=peak["model"], calls=len(calls), peak=peak["input"],
                    provider_ms=round(sum(c["provider_ms"] for c in calls), 2) if measured else None,
                    input=sum(c["input"] for c in calls), output=sum(c["output"] for c in calls),
                    estimated_in=any(c["estimated_in"] for c in calls),
                    estimated_out=any(c["estimated_out"] for c in calls))
    except (ValueError, KeyError, TypeError):
        return None


async def conversation(db, selected):
    """Anchor the trend to one already authorized row and its history revision."""
    rows = await db.execute_fetchall("""
        SELECT s.id,s.chat_usage FROM sessions s JOIN sessions anchor ON anchor.id=?
        WHERE s.agent_id=anchor.agent_id AND s.user_id=anchor.user_id
          AND s.platform=anchor.platform AND s.channel_id=anchor.channel_id
          AND s.audience=anchor.audience AND s.history_key IS anchor.history_key
          AND s.role='assistant' AND s.chat_usage IS NOT NULL
        ORDER BY s.id DESC LIMIT 30
    """, (selected["id"],))
    return [dict(id=row[0], **usage) for row in reversed(rows)
            if (usage := summarize_usage(row[1]))]


def history(settings, person, row, pending, memory_key, oldest=None, priority=False):
    """Only use paths derived from the matched account and known run filenames."""
    agent = row["agent_id"]
    result = {"outcome": "unknown", "pending": pending, "next_check": None}
    if any(part in (".", "..") or re.search(r"[/\\\x00]", part) for part in (agent, person)):
        return result
    root = Path(settings.memory_dir)
    safe = memory_key.replace(":", "_")
    directory = root / "agents" / agent / safe
    has_memory = (directory / "MEMORY.md").is_file() or (
        not ledger(directory / "MEMORY.md").exists() and (root / safe / "MEMORY.md").is_file()
        and agent == get_default_agent_id()
    )
    result["required"] = CONSOLIDATION_THRESHOLD if has_memory else FIRST_CONSOLIDATION_THRESHOLD
    if (directory / ".retry").exists():
        result["required"] = 1
    result["priority"] = priority
    result["check_seconds"] = NOTE_CHECK_SECONDS
    if oldest is not None:
        due = oldest + NOTE_MAX_WAIT_SECONDS
        result["aged"] = time.time() >= due
        result["age_due"] = datetime.fromtimestamp(due, timezone.utc).isoformat()

    notes = Path(settings.notes_dir).resolve()
    folder = (notes / agent / person).resolve()
    if not folder.is_relative_to(notes):
        return result
    manifest = folder / "consolidation_runs.jsonl"
    if not manifest.is_file() or manifest.is_symlink():
        return result
    match = None
    with manifest.open(encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if not isinstance(item, dict):
                continue
            ids = item.get("source_session_ids")
            if not isinstance(ids, list) or row["id"] not in ids:
                continue
            run = item.get("run_id")
            if not isinstance(run, str) or not re.fullmatch(r"[0-9]+T[0-9]+Z", run):
                continue
            if row["consolidation_run_id"]:
                if run != row["consolidation_run_id"]:
                    continue
                if match and match.get("status") != "failed" and item.get("status") == "failed":
                    continue  # A later journal-cleanup failure does not undo a published note.
            elif item.get("status") != "failed":
                continue
            match = item
    if match:
        run = match["run_id"]
        outcome = match.get("status")
        result.update(outcome=outcome, run=run, timestamp=match.get("timestamp"),
                      sources=match["source_session_ids"])
        audit = folder / f"memories_{run}.md"
        if outcome == "consolidated" and audit.is_file() and not audit.is_symlink():
            text = audit.read_text(encoding="utf-8", errors="replace")
            result["notes"] = re.sub(r"^<!-- source_session_ids: [0-9,]+ -->\s*", "", text)
    return result
