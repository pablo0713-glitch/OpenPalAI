"""Companion-authored, audience-safe reflections. Setup shares the writer lock."""
import asyncio
import logging
from pathlib import Path
from tempfile import NamedTemporaryFile

from core import persona

writer_lock = asyncio.Lock()
logger = logging.getLogger(__name__)


def _update(aid, args):
    text = args.get("text")
    previous = args.get("replace")
    if (set(args) - {"text", "replace"} or not isinstance(text, str)
            or not text.strip() or len(text) > 400 or any(ord(c) < 32 for c in text)):
        return "Self unchanged. Supply one line of 1–400 characters."
    text = text.strip()
    path = persona.get_agent_identity_dir(aid) / "self.md"
    current = path.read_text(encoding="utf-8").strip() if path.exists() else ""
    entries = current.split("\n\n") if current else []
    if previous is not None:
        if not isinstance(previous, str) or entries.count(previous) != 1:
            return "Self unchanged. Match one current paragraph exactly."
        entries[entries.index(previous)] = text
    else:
        entries.append(text)
    updated = "\n\n".join(entries)
    if updated == current or entries.count(text) > 1:
        return "Self unchanged. Reflection already present."
    if len(updated) > 2000:
        return "Self unchanged. Revise an existing paragraph to stay within 2,000 characters."
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8", delete=False)
    stage = Path(tmp.name)
    try:
        with tmp:
            tmp.write(updated)
        stage.replace(path)
    finally:
        stage.unlink(missing_ok=True)
    return "Updated self.md."


async def handle_update(args, context, provider):
    from core.capability_registry import registry

    async with writer_lock:
        # A settings save may have revoked access while this call waited.
        if not registry.tool_grant(provider, context, "update_self", args):
            return "Tool unavailable for this companion and platform."
        try:
            result = await asyncio.to_thread(_update, context.agent_id, args)
        except (OSError, UnicodeError):
            logger.exception("Unable to write Self")
            return "Self unchanged. Identity storage unavailable."
        if result == "Updated self.md.":
            try:
                await provider.self_event(context.agent_id)
            except Exception:
                logger.exception("Unable to persist Self update notification")
                return result + " Activity notification could not be saved."
        return result
