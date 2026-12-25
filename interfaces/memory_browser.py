"""Owner-only, read-only inspection of archived turns."""
from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal

import aiosqlite
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from memory.consolidator import CONSOLIDATION_THRESHOLD, FIRST_CONSOLIDATION_THRESHOLD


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
    state: Literal["", "unscored", "pending", "below", "processed"] = ""
    limit: int = Field(25, ge=1, le=100)
    before: int | None = Field(None, gt=0, le=2**63-1)
    snapshot: int | None = Field(None, ge=0, le=2**63-1)


def attach_browser(router: APIRouter, core, index):
    @router.get("/debug/sessions/rows")
    async def browse(request: Request):
        token = os.getenv("DEBUG_OWNER_TOKEN", "").strip()
        if not token:
            raise HTTPException(403, "Set DEBUG_OWNER_TOKEN in .env and restart to enable browsing.")
        provided = request.headers.get("authorization", "")
        if not secrets.compare_digest(provided.encode(), ("Bearer " + token).encode()):
            raise HTTPException(403, "Enter the owner token to browse records.")
        if index is None:
            raise HTTPException(503, "Archive unavailable")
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
                counts = await search_rows(db, Filters(agent_id=filters.agent_id, person=filters.person,
                                                       state="pending", limit=1), core)
                result["history"] = await asyncio.to_thread(
                    history, core._settings, filters.person, result["rows"][0], counts["total"],
                )
        return JSONResponse(result, headers={"Cache-Control": "no-store"})


async def search_rows(db, f: Filters, core):
    threshold = core._settings.importance_threshold
    accounts = []
    async with db.execute("SELECT DISTINCT user_id FROM sessions WHERE agent_id=?", (f.agent_id,)) as cur:
        async for row in cur:
            uid = row["user_id"]
            person = core._person_map.get_person_id(uid) if core._person_map else None
            if (person or uid) == f.person:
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
                   content, timestamp, importance, consolidated_at, consolidation_run_id,
                   CASE WHEN importance=-1 THEN 'unscored'
                        WHEN consolidated_at<>'' THEN 'processed'
                        WHEN importance>=? THEN 'pending' ELSE 'below' END AS state
            FROM sessions
        )
    """
    params.insert(0, threshold)
    where = " FROM turns WHERE " + " AND ".join(clauses)
    total = (await db.execute_fetchall(query + "SELECT count(*)" + where, params))[0][0]
    if f.before is not None:
        where += " AND id<?"
        params.append(f.before)
    rows = await db.execute_fetchall(query + "SELECT *" + where + " ORDER BY id DESC LIMIT ?",
                                     [*params, f.limit + 1])
    return dict(total=total, snapshot=snapshot, threshold=threshold,
                more=len(rows) > f.limit, rows=[dict(r) for r in rows[:f.limit]])


def history(settings, person, row, pending):
    """Only use paths derived from the matched account and known run filenames."""
    agent = row["agent_id"]
    result = {"outcome": "unknown", "pending": pending, "next_check": None}
    if any(part in (".", "..") or re.search(r"[/\\\x00]", part) for part in (agent, person)):
        return result
    root = Path(settings.memory_dir)
    safe = person.replace(":", "_")
    directory = root / "agents" / agent / safe
    has_memory = any((d / "MEMORY.md").is_file() for d in (directory, root / safe))
    result["required"] = CONSOLIDATION_THRESHOLD if has_memory else FIRST_CONSOLIDATION_THRESHOLD
    if (directory / ".retry").exists():
        result["required"] = 1
    try:
        last = float((root / ".last_consolidation").read_text().strip())
        # Estimate from the current six-hour sweep in main.py. Startup may run sooner.
        result["next_check"] = datetime.fromtimestamp(last + 6 * 3600, timezone.utc).isoformat()
    except (ValueError, OSError, OverflowError):
        pass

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
