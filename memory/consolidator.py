from __future__ import annotations

import asyncio
import tempfile
import logging
import os
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING


from core.memory_curator import MemoryCuratorAgent
from core.model_adapter import ModelAdapter
from core.model_scheduler import ModelCooldown
from core.persona import get_companion_agent, list_companion_agents
from memory.person_map import PersonMap, stable_links
from memory.session_index import SessionIndex

if TYPE_CHECKING:
    from memory.file_store import FileMemoryStore
    from memory.schemas import ConversationFile
    from memory.vector_store import VectorMemoryStore

logger = logging.getLogger(__name__)

CONSOLIDATION_THRESHOLD = 30       # total turns across all files for a person
FIRST_CONSOLIDATION_THRESHOLD = 15 # lower threshold when MEMORY.md doesn't exist yet
GATE_BYPASS_HOURS = 72             # bypass curator gate if last consolidation was this long ago
KEEP_TURNS_AFTER = 10
MEMORY_CAP = 2000   # chars cap for MEMORY.md
SCORE_POLL_SECONDS = 5
SCORE_RETRY_SECONDS = 60
MAX_CONSOLIDATION_ROWS = 300
TRANSCRIPT_LIMIT = 6000


class MemoryConsolidator:
    """
    Periodically reads conversation files for each known person, asks the model
    to extract what's worth remembering, saves the result as a Markdown note, then
    trims the source conversation files.

    Cross-platform consolidation: all user_ids linked to the same person
    (Discord + SL) are read together so the notes reflect the full picture.
    """

    def __init__(
        self,
        adapter: ModelAdapter,
        memory_store: FileMemoryStore,
        person_map: PersonMap,
        notes_dir: str,
        threshold: int = CONSOLIDATION_THRESHOLD,
        keep_turns: int = KEEP_TURNS_AFTER,
        curator: MemoryCuratorAgent | None = None,
        session_index: SessionIndex | None = None,
        vector_store: VectorMemoryStore | None = None,
        importance_threshold: float = 0.6,
        memory_dir: str | None = None,
    ) -> None:
        self._adapter = adapter
        self._store = memory_store
        self._person_map = person_map
        self._notes_dir = notes_dir
        self._threshold = threshold
        self._keep_turns = keep_turns
        self._curator = curator
        self._session_index = session_index
        self._vector_store = vector_store
        self._importance_threshold = importance_threshold
        # memory_dir is stored explicitly so paths don't depend on notes_dir's location.
        # Falls back to notes_dir/../memory for backward compatibility.
        self._memory_dir = Path(memory_dir) if memory_dir else Path(notes_dir).parent / "memory"

    @stable_links
    async def run_all(self) -> None:
        targets: dict[tuple[str, str], set[str]] = {}

        for agent in list_companion_agents():
            for person_id in self._person_map.all_persons():
                targets.setdefault((agent["id"], person_id), set())

        if self._session_index is not None:
            backlog_rows = [
                *await self._session_index.get_users_with_pending_consolidation(self._importance_threshold),
            ]
            for row in backlog_rows:
                user_id = row.get("user_id", "")
                agent_id = row.get("agent_id", "")
                if not user_id or not agent_id:
                    continue
                person_id = self._person_map.get_person_id(user_id) or user_id
                if person_id != user_id:
                    self._person_map.link_user_id(person_id, user_id)
                targets.setdefault((agent_id, person_id), set()).add(user_id)

        for (agent_id, person_id), extra_user_ids in sorted(targets.items()):
            try:
                await self._check_and_consolidate(agent_id, person_id, extra_user_ids=extra_user_ids)
            except Exception:
                logger.exception("Consolidation failed for agent '%s' person '%s'", agent_id, person_id)

    def _user_ids_for_person(self, person_id: str, extra_user_ids: set[str] | None = None) -> list[str]:
        user_ids = self._person_map.get_person_user_ids(person_id)
        merged = list(dict.fromkeys([*user_ids, *(extra_user_ids or set())]))
        return merged or [person_id]

    async def scoring_loop(self) -> None:
        """A commit wakes the single consumer. SQLite also covers lost wakeups."""
        ready = self._session_index.scoring_ready
        while True:
            ready.clear()
            try:
                if await self._score_round():
                    continue
            except Exception as exc:
                logger.warning("Scoring sweep failed (%s)", type(exc).__name__)
                await asyncio.sleep(SCORE_POLL_SECONDS)
                continue
            try:
                await asyncio.wait_for(ready.wait(), SCORE_POLL_SECONDS)
                await asyncio.sleep(1)  # Coalesce nearby commits without extending the wait on bursts.
            except asyncio.TimeoutError:
                pass

    async def _score_round(self) -> bool:
        now = time.time()
        served = set()
        for agent, uid in await self._session_index.scoring_targets(now):
            person = self._person_map.get_person_id(uid) or uid
            if person in served:
                continue
            if await self._score_batch(agent, uid, now):
                served.add(person)
        return bool(served)

    @stable_links
    async def _score_batch(self, agent, uid, now) -> bool:
        person = self._person_map.get_person_id(uid) or uid
        turns = await self._session_index.get_unscored_turns(
            uid, limit=MemoryCuratorAgent.BATCH_SIZE, agent_id=agent, due=now,
        )
        if not turns:
            return False
        delay = SCORE_RETRY_SECONDS
        try:
            scores = await self._curator.score_turns(turns)
        except ModelCooldown as exc:
            delay = max(delay, exc.seconds)
            scores = {}
        except Exception as exc:
            logger.warning("Curator unavailable (%s)", type(exc).__name__)
            scores = {}
        await self._session_index.finish_scoring(turns, scores, time.time() + delay)
        logger.info("Curator agent=%s attempted=%d accepted=%d deferred=%d",
                    agent, len(turns), len(scores), len(turns) - len(scores))
        if scores and self._vector_store:
            await self._vector_store.set_importance_batch(_memory_namespace(agent, person), scores)
        return True

    async def _check_and_consolidate(
        self,
        agent_id: str,
        person_id: str,
        *,
        extra_user_ids: set[str] | None = None,
    ) -> None:
        user_ids = self._user_ids_for_person(person_id, extra_user_ids)

        # Use a lower threshold for first consolidation (MEMORY.md doesn't exist yet).
        # Check both the agent-scoped path and the legacy flat path so local installs
        # that predate the multi-agent migration don't get a spurious first-consolidation.
        safe = self._person_map.memory_key(person_id).replace("/", "_").replace(":", "_")
        directory = self._memory_dir / "agents" / agent_id / safe
        journal = directory / ".pending_consolidation.json"
        if journal.exists():
            pending = json.loads(journal.read_text(encoding="utf-8"))
            await self._finish_batch(agent_id, person_id, directory, pending)
        mem_file = directory / "MEMORY.md"
        if not mem_file.exists():
            legacy_mem = self._memory_dir / safe / "MEMORY.md"
            if legacy_mem.exists():
                mem_file = legacy_mem
        effective_threshold = FIRST_CONSOLIDATION_THRESHOLD if not mem_file.exists() else self._threshold

        candidates = []
        if self._session_index:
            candidates = await self._session_index.get_unconsolidated_high_importance_turns(
                user_ids,
                threshold=self._importance_threshold,
                agent_id=agent_id,
                limit=MAX_CONSOLIDATION_ROWS,
                user_sources_only=self._person_map.user_sources_only(person_id),
            )

        retry = directory / ".retry"
        if not candidates:
            retry.unlink(missing_ok=True)
            return
        if len(candidates) < effective_threshold and not retry.exists():
            return
        logger.info(
            "Consolidating memory for '%s': %d pending high-importance rows (threshold %d)",
            f"{agent_id}:{person_id}", len(candidates), effective_threshold,
        )

        # A restart midway through a multi-batch run must also process its short tail.
        retry.touch()
        await self._consolidate(agent_id, person_id, candidates)
        retry.unlink(missing_ok=True)

        for uid in user_ids:
            uid = self._person_map.account_key(uid)
            convs = await self._store.get_all_conversations(uid, agent_id=agent_id)
            for conv in convs:
                await self._store.trim_history(uid, conv.channel_id, self._keep_turns, agent_id=agent_id)

        logger.info(
            "Consolidation complete for '%s'. Files trimmed to %d turns.",
            person_id, self._keep_turns,
        )

    async def _consolidate(
        self,
        agent_id: str,
        person_id: str,
        rows: list[dict],
    ) -> None:
        for ids, parts in _transcript_batches(agent_id, rows):
            await self._process_batch(agent_id, person_id, ids, parts)

    async def _process_batch(
        self, agent_id: str, person_id: str, source_ids: list[int], parts: list[str],
    ) -> None:
        directory = self._memory_dir / "agents" / agent_id / self._person_map.memory_key(person_id).replace("/", "_").replace(":", "_")
        directory.mkdir(parents=True, exist_ok=True)
        now = datetime.now(timezone.utc)
        record = {
            "run_id": now.strftime("%Y%m%dT%H%M%S%fZ"),
            "timestamp": now.isoformat(),
            "source_session_ids": source_ids,
            "importance_threshold": self._importance_threshold,
        }
        await asyncio.to_thread(_atomic_write, directory / ".last_attempt", str(time.time()))
        try:
            pending = await self._prepare_batch(agent_id, person_id, directory, parts, record)
            await asyncio.to_thread(
                _atomic_write, directory / ".pending_consolidation.json", json.dumps(pending),
            )
            await self._finish_batch(agent_id, person_id, directory, pending)
        except Exception as exc:
            (directory / ".retry").touch()
            await _append_run_manifest(self._notes_dir, agent_id, person_id, {
                **record, "status": "failed", "error": type(exc).__name__,
            })
            raise

    async def _prepare_batch(self, agent_id, person_id, agent_mem_dir, parts, record):
        safe = agent_mem_dir.name
        if self._curator:
            existing_text = ""
            mem_file = agent_mem_dir / "MEMORY.md"
            if not mem_file.exists():
                legacy_mem = self._memory_dir / safe / "MEMORY.md"
                if legacy_mem.exists():
                    mem_file = legacy_mem
            if mem_file.exists():
                existing_text = mem_file.read_text(encoding="utf-8")
            decisions = [await self._curator.should_consolidate(part, existing_text) for part in parts]
            if not any(decisions):
                last_ts = _read_last_consolidation_time(agent_mem_dir)
                secs_since = (time.time() - last_ts) if last_ts is not None else float("inf")
                if secs_since < GATE_BYPASS_HOURS * 3600:
                    logger.info("Curator gate: skipping consolidation for '%s' (no new value)", person_id)
                    return {"record": {**record, "status": "skipped_by_curator_gate"}}
                logger.info(
                    "Curator gate bypassed for '%s' — %.1fh since last consolidation (limit %dh)",
                    person_id, secs_since / 3600, GATE_BYPASS_HOURS,
                )

        # An oversized row is complete only when every part has been processed.
        notes = []
        for part in parts:
            result = await self._ask_model(agent_id, person_id, part)
            if not result or not result.strip():
                raise ValueError("Empty consolidation response")
            notes.append(result)
        notes_text = "\n".join(notes)

        # Append new bullet points into MEMORY.md (bounded, trim oldest to make room)
        memory_file = agent_mem_dir / "MEMORY.md"
        memory_file.parent.mkdir(parents=True, exist_ok=True)

        bullets = [
            line.lstrip("-•").strip()
            for line in notes_text.splitlines()
            if line.strip().startswith(("-", "•"))
        ]
        if not bullets:
            # No bullet list — treat the whole text as a single entry
            bullets = [notes_text.strip()]

        existing = memory_file.read_text(encoding="utf-8") if memory_file.exists() else ""
        from core.tool_handlers.memory import _entries, _join_entries, _add_entry, _scan_entry
        before = existing
        accepted = []
        for bullet in bullets:
            if not bullet or _scan_entry(bullet) or len(bullet) > MEMORY_CAP:
                continue
            accepted.append(bullet)
            existing = _add_entry(existing, bullet)
        # Enforce cap — trim oldest entries
        while len(existing) > MEMORY_CAP and _entries(existing):
            entries = _entries(existing)
            entries.pop(0)
            existing = _join_entries(entries)
        if not accepted or not existing:
            raise ValueError("No usable memory entries")
        return {
            "record": {**record, "status": "consolidated", "bullet_count": len(accepted),
                       "notes_chars": len(notes_text)},
            "before": before, "after": existing, "notes": notes_text,
        }

    async def _finish_batch(self, agent_id, person_id, directory, pending):
        """Replay exact prepared output, even if the model would answer differently."""
        record = pending["record"]
        ids = record["source_session_ids"]
        run_id = record["run_id"]
        if record["status"] == "consolidated":
            audit = Path(self._notes_dir) / agent_id / person_id / f"memories_{run_id}.md"
            record["audit_path"] = str(audit)
            header = f"<!-- source_session_ids: {','.join(map(str, ids))} -->\n\n"
            await asyncio.to_thread(_atomic_write, audit, header + pending["notes"])
            memory = directory / "MEMORY.md"
            current = memory.read_text(encoding="utf-8") if memory.exists() else ""
            if current != pending["after"]:
                if current != pending["before"]:
                    raise RuntimeError("Memory changed during recovery, pending review")
                await asyncio.to_thread(_atomic_write, memory, pending["after"])
            await asyncio.to_thread(_atomic_write, directory / ".last_consolidation", str(time.time()))

        if self._session_index:
            await self._session_index.mark_consolidated(ids, run_id, record["timestamp"])
        await _append_run_manifest(self._notes_dir, agent_id, person_id, record)
        (directory / ".pending_consolidation.json").unlink()

    async def _ask_model(self, agent_id: str, person_id: str, transcript: str) -> str:
        cfg = get_companion_agent(agent_id)
        agent_name = cfg.get("agent_name", "the agent")

        prompt = (
            f"You are {agent_name}. You're reviewing your conversation logs "
            f"with {person_id} across connected platforms.\n\n"
            f"Here are the conversations:\n\n{transcript}\n\n"
            f"Write your personal memory notes about {person_id}. Include:\n"
            f"- Important facts about them (name, preferences, context)\n"
            f"- Their interests and aesthetic tastes\n"
            f"- Ongoing projects or topics you've discussed\n"
            f"- Things that clearly matter to them\n"
            f"- Recurring themes or anything to carry forward\n"
            f"- How they use each platform and what they tend to talk about there\n\n"
            f"Write in first person as {agent_name}, as if writing in a personal journal. "
            f"Be selective — only keep what is genuinely worth remembering. "
            f"Do not include tool calls, raw JSON, or system messages."
        )

        return await self._adapter.create_simple(
            purpose="consolidation",
            system="",
            messages=[{"role": "user", "content": prompt}],
            max_tokens=4096,
        )


# ------------------------------------------------------------------ helpers

def _build_transcript(
    agent_id: str,
    convs: list[ConversationFile],
    high_importance_content: set[str] | None = None,
) -> str:
    """Build a text transcript from conversation files.

    When high_importance_content is provided, only turns whose text starts with
    one of those snippets are included. This filters the transcript to scored
    high-importance content before passing it to the consolidation model.
    """
    cfg = get_companion_agent(agent_id)
    agent_name = cfg.get("agent_name", "Agent")
    parts: list[str] = []

    for conv in sorted(convs, key=lambda c: c.updated_at):
        header = f"[{conv.platform.upper()} | channel: {conv.channel_id} | last updated: {conv.updated_at[:10]}]"
        lines = [header]

        for turn in conv.turns:
            role_label = agent_name if turn["role"] == "assistant" else "User"
            content = turn.get("content", "")

            if isinstance(content, list):
                texts = [
                    b.get("text", "")
                    for b in content
                    if isinstance(b, dict) and b.get("type") == "text"
                ]
                content = " ".join(t for t in texts if t)

            if not content:
                continue

            if high_importance_content is not None:
                snippet = content[:200]
                if not any(snippet.startswith(hi[:200]) for hi in high_importance_content):
                    continue

            if len(content) > 500:
                content = content[:500] + "…"
            lines.append(f"{role_label}: {content}")

        if len(lines) > 1:
            parts.append("\n".join(lines))

    return "\n\n---\n\n".join(parts)


def _transcript_batches(agent_id: str, rows: list[dict]):
    """Pack whole turns. Keep all fragments of an oversized turn in one commit."""
    agent_name = get_companion_agent(agent_id).get("agent_name", "Agent")
    ids, text = [], ""
    for row in rows:
        row_id = int(row["id"])
        speaker = agent_name if row.get("role") == "assistant" else row.get("display_name")
        content = str(row.get("content") or "").strip() or "[empty turn]"
        header = (
            f"[session:{row_id} | {str(row.get('platform', '?'))[:32].upper()} | "
            f"{str(row.get('timestamp', ''))[:19]} | importance:{row.get('importance', '?')}]\n"
            f"{str(speaker or 'User')[:128]}: "
        )
        turn = header + content
        separator = "\n\n---\n\n"
        if ids and len(text) + len(separator) + len(turn) > TRANSCRIPT_LIMIT:
            yield ids, [text]
            ids, text = [], ""
        if len(turn) > TRANSCRIPT_LIMIT:
            size = TRANSCRIPT_LIMIT - len(header) - 48
            chunks = [content[i:i + size] for i in range(0, len(content), size)]
            yield [row_id], [
                f"{header}[part {i}/{len(chunks)}] {chunk}"
                for i, chunk in enumerate(chunks, 1)
            ]
        else:
            ids.append(row_id)
            text = text + separator + turn if text else turn
    if ids:
        yield ids, [text]


def _memory_namespace(agent_id: str, person_id: str) -> str:
    return f"{agent_id.replace('/', '_').replace(':', '_')}::{person_id}" if agent_id else person_id


def _read_last_consolidation_time(person_dir: Path) -> float | None:
    stamp = person_dir / ".last_consolidation"
    try:
        return float(stamp.read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temp = Path(tmp.name)
    try:
        with tmp as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


async def _append_run_manifest(notes_dir: str, agent_id: str, person_id: str, record: dict) -> None:
    def append():
        manifest = Path(notes_dir) / agent_id / person_id / "consolidation_runs.jsonl"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        with manifest.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            f.flush()
            os.fsync(f.fileno())

    await asyncio.to_thread(append)
