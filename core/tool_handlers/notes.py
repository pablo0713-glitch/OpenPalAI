from __future__ import annotations

import json
import os
from datetime import datetime, timezone
import aiofiles

from core.persona import MessageContext, get_legacy_agent_id, _normalize_agent_id


def _private_base(notes_base: str, context: MessageContext) -> str:
    if not context.agent_id or context.agent_id != _normalize_agent_id(context.agent_id):
        raise ValueError("Invalid companion ID")
    return os.path.join(notes_base, ".private", context.agent_id)


def _notes_dir_for_user(notes_base: str, user_id: str) -> str:
    safe_uid = user_id.replace("/", "_").replace(":", "_")
    if safe_uid in ("", ".", "..") or "\\" in safe_uid:
        raise ValueError("Invalid note owner")
    d = os.path.join(notes_base, safe_uid)
    os.makedirs(d, exist_ok=True)
    return d


def _note_path(notes_base: str, user_id: str, title: str) -> str:
    safe_title = title.replace("/", "_").replace("\\", "_").replace(":", "_")
    return os.path.join(_notes_dir_for_user(notes_base, user_id), f"{safe_title}.txt")


async def handle_note_write(
    tool_input: dict,
    context: MessageContext,
    notes_base: str,
) -> str:
    if not context.audience:
        return "No notes for an unknown audience."
    title = tool_input.get("title", "").strip()
    content = tool_input.get("content", "").strip()

    if not title:
        return "A title is required to save a note."
    if not content:
        return "Content cannot be empty."

    path = _note_path(_private_base(notes_base, context), context.note_key, title)
    async with aiofiles.open(path, "w", encoding="utf-8") as f:
        await f.write(content)
    # Preserve the plain-text note format and keep metadata out of the model's text.
    source = dict(agent_id=context.agent_id, platform=context.platform, channel_id=context.channel_id,
                  audience="home" if context.home_only else context.storage_audience, user_id=context.user_id,
                  evidence=context.evidence,
                  event_id=context.source_event or None, created_at=datetime.now(timezone.utc).isoformat())
    async with aiofiles.open(path + ".source.json", "w", encoding="utf-8") as f:
        await f.write(json.dumps(source))

    return f"Note '{title}' saved."


async def handle_note_read(
    tool_input: dict,
    context: MessageContext,
    notes_base: str,
) -> str:
    if not context.audience:
        return "No notes for an unknown audience."
    title = tool_input.get("title", "").strip()
    if not title:
        return "Specify a note title to read."

    path = _note_path(_private_base(notes_base, context), context.note_key, title)
    if not os.path.exists(path) and context.agent_id == get_legacy_agent_id():
        path = _note_path(notes_base, context.note_key, title)
    if not os.path.exists(path):
        return f"No note found with title '{title}'."

    if os.path.exists(path + ".source.json"):
        async with aiofiles.open(path + ".source.json", "r", encoding="utf-8") as meta:
            source = json.loads(await meta.read())
        expected = "home" if context.home_only else context.storage_audience
        if source.get("agent_id") != context.agent_id or source.get("audience") != expected:
            return "Note unavailable in this conversation."
        for key, scope in source.get("evidence", {}).items():
            context.cite(scope, key)
    async with aiofiles.open(path, "r", encoding="utf-8") as f:
        content = await f.read()
    return f"Note '{title}':\n{content}"


async def handle_note_list(
    tool_input: dict,
    context: MessageContext,
    notes_base: str,
) -> str:
    if not context.audience:
        return "No notes for an unknown audience."
    dirs = [_notes_dir_for_user(_private_base(notes_base, context), context.note_key)]
    if context.agent_id == get_legacy_agent_id():
        dirs.append(_notes_dir_for_user(notes_base, context.note_key))
    files = {f[:-4] for d in dirs for f in os.listdir(d) if f.endswith(".txt")}

    if not files:
        return "No notes saved yet."

    return "Saved notes:\n" + "\n".join(f"- {t}" for t in sorted(files))
