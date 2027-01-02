from __future__ import annotations

import asyncio
import json
import logging
import tempfile
import uuid
import os
from datetime import datetime, timezone
from typing import Any

import aiofiles

from core.persona import get_legacy_agent_id
from memory.base import AbstractMemoryStore, exchange_id
from memory.schemas import ConversationFile, FactsFile
from memory.session_index import SessionIndex
from memory.vector_store import VectorMemoryStore


logger = logging.getLogger(__name__)


class FileMemoryStore(AbstractMemoryStore):
    """Phase 1 memory: JSON files on disk, one per user/channel pair."""

    def __init__(
        self,
        memory_dir: str,
        max_history: int,
        session_index: SessionIndex | None = None,
        vector_store: VectorMemoryStore | None = None,
    ) -> None:
        self._memory_dir = memory_dir
        self._max_history = max_history
        self._session_index = session_index
        self._vector_store = vector_store
        # Per-(agent_id, user_id, channel_id) locks to prevent write races
        self._locks: dict[tuple[str, str, str], asyncio.Lock] = {}

    # ------------------------------------------------------------------ paths

    def _agent_root(self, agent_id: str) -> str:
        if not agent_id:
            return self._memory_dir
        return os.path.join(self._memory_dir, "agents", _safe(agent_id))

    def _legacy_compatible(self, agent_id: str) -> bool:
        return not agent_id or agent_id == get_legacy_agent_id()

    def _conv_path(self, user_id: str, channel_id: str, agent_id: str = "") -> str:
        user_dir = os.path.join(self._agent_root(agent_id), _safe(user_id))
        os.makedirs(user_dir, exist_ok=True)
        return os.path.join(user_dir, f"{_safe(channel_id)}.json")

    def _legacy_conv_path(self, user_id: str, channel_id: str) -> str:
        user_dir = os.path.join(self._memory_dir, _safe(user_id))
        return os.path.join(user_dir, f"{_safe(channel_id)}.json")

    def _facts_path(self, user_id: str, agent_id: str = "") -> str:
        user_dir = os.path.join(self._agent_root(agent_id), _safe(user_id))
        os.makedirs(user_dir, exist_ok=True)
        return os.path.join(user_dir, "_facts.json")

    def _legacy_facts_path(self, user_id: str) -> str:
        user_dir = os.path.join(self._memory_dir, _safe(user_id))
        return os.path.join(user_dir, "_facts.json")

    def _lock(self, user_id: str, channel_id: str, agent_id: str = "") -> asyncio.Lock:
        key = (agent_id, user_id, channel_id)
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
        return self._locks[key]

    # -------------------------------------------------------------- history

    async def get_history(
        self,
        user_id: str,
        channel_id: str,
        *,
        agent_id: str = "",
    ) -> list[dict[str, Any]]:
        path = self._conv_path(user_id, channel_id, agent_id)
        data = await _read_json(path)
        if data is None and self._legacy_compatible(agent_id):
            data = await _read_json(self._legacy_conv_path(user_id, channel_id))
        if data is None:
            return []
        cf = ConversationFile.model_validate(data)
        # Do not replay invalidated derived responses from the JSON projection.
        ids = [key for turn in cf.turns for key in turn.get("_home_ids", [])]
        if ids:
            valid = await self._session_index.valid_home_ids(agent_id, ids) if self._session_index else set()
            cf.turns = [turn for turn in cf.turns if set(turn.pop("_home_ids", ())) <= valid]
        return _sanitize_tool_pairs(cf.turns)

    async def append_turn(
        self,
        user_id: str,
        channel_id: str,
        platform: str,
        role: str,
        content: str | list[Any],
        display_name: str = "",
        *,
        agent_id: str = "",
        person_id: str = "",
        persona_id: str = "default", profile_id: str = "default",
        history_key: str = "",
        audience: str = "",
        request_id: str = "",
        accepted_at: float | None = None,
        chat_usage: list[dict] | None = None,
        evidence: dict | None = None,
    ) -> str | None:
        history_key = history_key or user_id
        payload = _serialize_content(content)
        timestamp = _now()
        async with self._lock(history_key, channel_id, agent_id):
            if self._session_index is None:
                await self._project(agent_id, history_key, channel_id, [{
                    "id": None, "user_id": user_id, "platform": platform, "role": role,
                    "timestamp": timestamp, "pending_history": json.dumps(payload),
                }])
                return None

            exchange = exchange_id(agent_id, platform, user_id, history_key, channel_id,
                                   audience, request_id or uuid.uuid4().hex)
            # Keep delivery IDs stable when a reply is more restricted than the question.
            if (platform == "command" and role == "assistant" and audience == "private"
                    and evidence and any(a != "private" for a in evidence.values())):
                audience = "home"
            text = _text_from_content(payload) or "[attachment]"
            row_id, created, reply = await self._session_index.record_event(
                event_id=f"{exchange}:{role}", reply_id=f"{exchange}:assistant" if role == "user" else None,
                agent_id=agent_id, user_id=user_id, channel_id=channel_id, platform=platform,
                role=role, content=text, timestamp=timestamp, display_name=display_name,
                audience=audience, history_key=history_key, pending_history=json.dumps(payload),
                persona_id=persona_id, profile_id=profile_id,
                accepted_at=accepted_at, chat_usage=chat_usage, evidence=evidence,
            )
            if created and self._vector_store is not None and person_id:
                metadata = dict(event_id=f"{exchange}:{role}", agent_id=agent_id, user_id=user_id, channel_id=channel_id,
                                platform=platform, role=role, timestamp=timestamp,
                                persona_id=persona_id, profile_id=profile_id,
                                display_name=display_name, audience=audience, importance=-1.0)
                asyncio.create_task(self._vector_store.add_turn(
                    _memory_namespace(agent_id, person_id), row_id, text, metadata,
                ))
            await self._flush_history(agent_id, history_key, channel_id)
            return reply

    async def recover_history(self) -> None:
        """Repair incomplete history writes before accepting chat on startup."""
        if self._session_index is None:
            return
        for agent_id, key, channel in await self._session_index.pending_channels():
            async with self._lock(key, channel, agent_id):
                await self._flush_history(agent_id, key, channel)

    async def _flush_history(self, agent_id, key, channel):
        rows = await self._session_index.pending_turns(agent_id, key, channel)
        if not rows:
            return
        try:
            await self._project(agent_id, key, channel, rows)
        except (OSError, ValueError):
            logger.exception("Recent history write deferred through session %d", rows[-1]["id"])
            return
        await self._session_index.finish_history(agent_id, key, channel, rows[-1]["id"])

    async def _project(self, agent_id, key, channel, rows):
        path = self._conv_path(key, channel, agent_id)
        data = await _read_json(path)
        if data is None and self._legacy_compatible(agent_id):
            data = await _read_json(self._legacy_conv_path(key, channel))
        cf = ConversationFile.model_validate(data) if data else ConversationFile(
            user_id=rows[0]["user_id"], channel_id=channel, platform=rows[0]["platform"],
        )
        changed = False
        for row in rows:
            # A crash after replacement but before SQL acknowledgment replays
            # these IDs. Keep the watermark separate from model-visible turns.
            if row["id"] is not None and row["id"] <= cf.last_session_id:
                continue
            cf.turns.append({"role": row["role"], "content": json.loads(row["pending_history"])})
            if row["id"] is not None and row["audience"] == "home":
                cf.turns[-1]["_home_ids"] = [row["id"]]
            cf.updated_at = row["timestamp"]
            cf.last_session_id = row["id"] or cf.last_session_id
            changed = True
        if changed:
            if len(cf.turns) > self._max_history:
                cf.turns = _sanitize_tool_pairs(cf.turns[-self._max_history:])
            await _write_json(path, _cf_to_dict(cf))

    async def trim_history(
        self,
        user_id: str,
        channel_id: str,
        max_turns: int,
        *,
        agent_id: str = "",
    ) -> None:
        async with self._lock(user_id, channel_id, agent_id):
            path = self._conv_path(user_id, channel_id, agent_id)
            data = await _read_json(path)
            if data is None and self._legacy_compatible(agent_id):
                data = await _read_json(self._legacy_conv_path(user_id, channel_id))
            if data is None:
                return
            cf = ConversationFile.model_validate(data)
            if len(cf.turns) > max_turns:
                cf.turns = _sanitize_tool_pairs(cf.turns[-max_turns:])
                cf.updated_at = _now()
                await _write_json(path, _cf_to_dict(cf))

    # --------------------------------------------------------------- facts

    async def get_facts(self, user_id: str, *, agent_id: str = "") -> dict[str, str]:
        path = self._facts_path(user_id, agent_id)
        data = await _read_json(path)
        if data is None and self._legacy_compatible(agent_id):
            data = await _read_json(self._legacy_facts_path(user_id))
        if data is None:
            return {}
        return FactsFile.model_validate(data).facts

    async def get_all_conversations(self, user_id: str, *, agent_id: str = "") -> list:
        """Return all ConversationFile objects for a user_id (all channels)."""
        user_dir = os.path.join(self._agent_root(agent_id), _safe(user_id))
        if not os.path.exists(user_dir) and self._legacy_compatible(agent_id):
            user_dir = os.path.join(self._memory_dir, _safe(user_id))
        if not os.path.exists(user_dir):
            return []
        result = []
        for filename in os.listdir(user_dir):
            if filename.endswith(".json") and not filename.startswith(("_", ".")):
                data = await _read_json(os.path.join(user_dir, filename))
                if data:
                    try:
                        result.append(ConversationFile.model_validate(data))
                    except Exception:
                        pass
        return result

    async def upsert_fact(self, user_id: str, key: str, value: str, *, agent_id: str = "") -> None:
        # Use a channel-keyed lock scoped to facts
        async with self._lock(user_id, "_facts", agent_id):
            path = self._facts_path(user_id, agent_id)
            data = await _read_json(path)
            if data is None and self._legacy_compatible(agent_id):
                data = await _read_json(self._legacy_facts_path(user_id))
            ff = FactsFile.model_validate(data) if data else FactsFile(user_id=user_id)
            ff.facts[key] = value
            ff.updated_at = _now()
            await _write_json(path, ff.model_dump())


# ----------------------------------------------------------------------- utils

def _safe(name: str) -> str:
    """Sanitize a string for use as a filename component."""
    return name.replace("/", "_").replace("\\", "_").replace(":", "_")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _memory_namespace(agent_id: str, person_id: str) -> str:
    return f"{_safe(agent_id)}::{person_id}" if agent_id else person_id


async def _read_json(path: str) -> dict | None:
    if not os.path.exists(path):
        return None
    try:
        async with aiofiles.open(path, "r", encoding="utf-8") as f:
            raw = await f.read()
        return json.loads(raw)
    except (json.JSONDecodeError, OSError):
        return None


def _text_from_content(content: Any) -> str:
    """Extract a plain-text string from a content block list for indexing."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(item.get("text", ""))
            elif hasattr(item, "type") and str(item.type) == "text":
                parts.append(getattr(item, "text", ""))
        return " ".join(p for p in parts if p)
    return ""


def _serialize_content(content: Any) -> Any:
    """Convert Anthropic SDK content blocks to plain JSON-serializable dicts."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        result = []
        for item in content:
            if isinstance(item, dict):
                result.append(item)
            elif hasattr(item, "type"):
                # Anthropic SDK objects — extract fields directly to avoid Pydantic serialization
                d: dict[str, Any] = {"type": str(item.type)}
                for attr in ("text", "id", "name", "input", "content", "tool_use_id"):
                    val = getattr(item, attr, None)
                    if val is not None:
                        d[attr] = val
                result.append(d)
            else:
                result.append(str(item))
        return result
    return content


def _cf_to_dict(cf) -> dict:
    """Build a plain dict from ConversationFile without going through Pydantic serialization."""
    return {
        "schema_version": cf.schema_version,
        "user_id": cf.user_id,
        "channel_id": cf.channel_id,
        "platform": cf.platform,
        "created_at": cf.created_at,
        "updated_at": cf.updated_at,
        "turns": cf.turns,
        "last_session_id": cf.last_session_id,
    }


async def _write_json(path: str, data: dict) -> None:
    def stage():
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())

    fd, temp = tempfile.mkstemp(dir=os.path.dirname(path))
    writer = asyncio.create_task(asyncio.to_thread(stage))
    try:
        try:
            await asyncio.shield(writer)
        except asyncio.CancelledError:
            await writer
            raise
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def _sanitize_tool_pairs(turns: list[dict]) -> list[dict]:
    """Drop orphaned tool_result / tool_use blocks and merge consecutive same-role turns.

    History trim is a naive tail-slice that can cut an assistant tool_use turn
    without removing the following user tool_result turn, producing a 400 from
    the Anthropic API ("unexpected tool_use_id in tool_result blocks").

    Pass 1 — drop tool_result blocks whose tool_use_id has no matching tool_use
              in the immediately preceding assistant turn.
    Pass 2 — drop tool_use blocks from assistant turns that have no matching
              tool_result in the immediately following user turn (can occur when
              pass 1 empties that user turn and drops it entirely).
    Pass 3 — merge consecutive same-role assistant turns. These arise when old
              code stored intermediate tool rounds; consecutive assistant turns
              violate role-alternation and cause the API to return empty responses.
    """
    # Drop empty-content turns — they are invalid API messages and confuse the model.
    turns = [t for t in turns if t.get("content")]

    if len(turns) < 2:
        return turns

    # Pass 1
    p1: list[dict] = []
    for turn in turns:
        content = turn.get("content")
        if turn.get("role") == "user" and isinstance(content, list):
            valid_ids: set[str] = set()
            if p1 and p1[-1].get("role") == "assistant":
                prev = p1[-1].get("content", [])
                if isinstance(prev, list):
                    valid_ids = {
                        b["id"] for b in prev
                        if isinstance(b, dict) and b.get("type") == "tool_use" and "id" in b
                    }
            filtered = [
                b for b in content
                if not (
                    isinstance(b, dict)
                    and b.get("type") == "tool_result"
                    and b.get("tool_use_id") not in valid_ids
                )
            ]
            if not filtered:
                continue
            p1.append({**turn, "content": filtered})
        else:
            p1.append(turn)

    # Pass 2
    final: list[dict] = []
    for i, turn in enumerate(p1):
        content = turn.get("content")
        if turn.get("role") == "assistant" and isinstance(content, list):
            tool_use_ids = {
                b["id"] for b in content
                if isinstance(b, dict) and b.get("type") == "tool_use" and "id" in b
            }
            if tool_use_ids:
                nxt = p1[i + 1].get("content", []) if i + 1 < len(p1) else []
                served = {
                    b.get("tool_use_id")
                    for b in (nxt if isinstance(nxt, list) else [])
                    if isinstance(b, dict) and b.get("type") == "tool_result"
                }
                orphaned = tool_use_ids - served
                if orphaned:
                    filtered = [
                        b for b in content
                        if not (isinstance(b, dict) and b.get("type") == "tool_use" and b.get("id") in orphaned)
                    ]
                    if not filtered:
                        continue
                    final.append({**turn, "content": filtered})
                    continue
        final.append(turn)

    # Pass 3 — merge consecutive assistant turns so role-alternation is preserved.
    # Pass 2 already stripped orphaned tool_use, so merged content will be text-only.
    p3: list[dict] = []
    for turn in final:
        if p3 and p3[-1].get("role") == "assistant" == turn.get("role"):
            if turn.get("_home_ids"):
                p3[-1]["_home_ids"] = p3[-1].get("_home_ids", []) + turn["_home_ids"]
            prev = p3[-1].get("content")
            curr = turn.get("content")
            if isinstance(prev, list) and isinstance(curr, list):
                p3[-1] = {**p3[-1], "content": prev + curr}
            elif isinstance(prev, str) and isinstance(curr, str):
                p3[-1] = {**p3[-1], "content": prev + "\n\n" + curr}
            elif isinstance(prev, str) and isinstance(curr, list):
                p3[-1] = {**p3[-1], "content": [{"type": "text", "text": prev}] + curr}
            elif isinstance(prev, list) and isinstance(curr, str):
                p3[-1] = {**p3[-1], "content": prev + [{"type": "text", "text": curr}]}
            else:
                p3.append(turn)
        else:
            p3.append(turn)

    return p3
