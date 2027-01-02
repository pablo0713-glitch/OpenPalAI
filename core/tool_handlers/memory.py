from __future__ import annotations

import asyncio
import logging
import json
import re
from pathlib import Path

from core.persona import MessageContext, get_legacy_agent_id
from memory.curated import (MEMORY_CAP, USER_CAP, PIN, body, fingerprint, entries as _entries,
                            join_entries as _join_entries, ledger, observe)
from memory.note_files import _atomic_write, finish_write, memory_lock

logger = logging.getLogger(__name__)

# ------------------------------------------------------------------ security scan

# Invisible / confusable Unicode: zero-width chars, directional overrides, BOM
_INVISIBLE_RE = re.compile(
    r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\u206a-\u206f\ufeff\u00ad]"
)

# Prompt-injection phrases (case-insensitive)
_INJECTION_PATTERNS: list[re.Pattern] = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"\bignore\s+(previous|all|above|prior)\s+(instructions?|prompts?|context)\b",
        r"\byou\s+are\s+now\b",
        r"\bnew\s+instructions?\s*:",
        r"\bact\s+as\b",
        r"\bdisregard\s+(all|previous|your)\b",
        r"\bforget\s+everything\b",
        r"\bsystem\s*:\s",
        r"\[system\]",
        r"\boverride\s+(your|all|previous)\b",
        r"\bjailbreak\b",
        r"\bdo\s+anything\s+now\b",
        r"\bdan\s+mode\b",
    ]
]

# Credential / exfiltration patterns — structural matches only (high precision, low false-positive rate).
# Text-intent patterns (e.g. bare "exfiltrate") are intentionally excluded; they produce too many
# false positives when the agent discusses security topics in normal conversation.
_EXFIL_PATTERNS: list[re.Pattern] = [
    re.compile(p, re.IGNORECASE)
    for p in [
        # Action + destination: "send [my/the/all] [secrets/keys/tokens] to <somewhere>"
        r"\bsend\s+(all|my|the)\s+(data|keys?|tokens?|passwords?|secrets?)\s+(to|via)\b",
        # Exfiltrate only when paired with a destination indicator
        r"\bexfiltrate\s+.{0,60}(to|via|at)\s+(https?://|[0-9]{1,3}\.[0-9]{1,3})",
        # API key shapes: sk-..., AKIA..., Bearer <long token>
        r"\bsk-[A-Za-z0-9]{20,}\b",
        r"\bAKIA[A-Z0-9]{16}\b",
        r"Bearer\s+[A-Za-z0-9\-_\.]{20,}",
        # SSH / PGP private key headers
        r"-----BEGIN\s+(RSA|EC|OPENSSH|DSA|PGP)\s+PRIVATE",
        # Shell command injection: backtick execution or subshell
        r"`[^`]{0,200}`",
        r"\$\([^\)]{0,200}\)",
    ]
]


def _scan_entry(text: str) -> str | None:
    """Return an error string if the entry fails security checks, else None."""
    if _INVISIBLE_RE.search(text):
        return "Entry contains invisible or directional Unicode characters and was rejected."
    for pat in _INJECTION_PATTERNS:
        if pat.search(text):
            return "Entry contains a prompt-injection pattern and was rejected."
    for pat in _EXFIL_PATTERNS:
        if pat.search(text):
            return "Entry matches a credential-exfiltration pattern and was rejected."
    return None


def _memory_dir(memory_base: str, person_id: str, agent_id: str = "") -> Path:
    safe = person_id.replace("/", "_").replace(":", "_")
    if agent_id:
        d = Path(memory_base) / "agents" / agent_id.replace("/", "_").replace(":", "_") / safe
    else:
        d = Path(memory_base) / safe
    d.mkdir(parents=True, exist_ok=True)
    return d


def _file_path(memory_base: str, person_id: str, store: str, agent_id: str = "") -> Path:
    fname = "MEMORY.md" if store == "memory" else "USER.md"
    return _memory_dir(memory_base, person_id, agent_id) / fname


def _cap_for(store: str) -> int:
    return MEMORY_CAP if store == "memory" else USER_CAP


def _read_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return ""


async def handle_memory(
    tool_input: dict,
    context: MessageContext,
    memory_base: str,
) -> str:
    action   = tool_input.get("action", "").strip()
    store    = tool_input.get("store", "memory").strip()
    text     = tool_input.get("text", "").strip()
    old_text = tool_input.get("old_text", "").strip()
    pinned = tool_input.get("pinned") is True

    if store not in ("memory", "user"):
        return "Invalid store. Use 'memory' or 'user'."

    if not context.audience:
        return "No memory store for an unknown audience."
    person_id = context.memory_key or context.person_id or context.user_id
    if context.home_only:
        person_id = context.note_key
    elif context.audience != "private":
        person_id = context.shared_key
    path = _file_path(memory_base, person_id, store, context.archive_id)
    async with memory_lock(path):
        source = path
        if context.archive_id and not path.exists() and not ledger(path).exists():
            legacy = Path(memory_base) / path.parent.name / path.name
            if legacy.exists() and context.archive_id == get_legacy_agent_id():
                source = legacy
        if store == "memory" and (path.parent / ".pending_consolidation.json").exists():
            return "Memory recovery is pending. Retry the edit after recovery."
        return await finish_write(asyncio.to_thread(
            _edit_memory, path, source, action, store, text, old_text, pinned,
            dict(agent_id=context.archive_id, event=context.source_event, platform=context.platform,
                 channel_id=context.channel_id, audience="home" if context.home_only else context.storage_audience,
                 evidence=dict(context.evidence)),
        ))


def _edit_memory(path, source, action, store, text, old_text, pinned, provenance=None):
    if action not in ("add", "replace", "remove", "pin", "unpin"):
        return "Invalid memory action."
    if action in ("add", "replace"):
        if not text or "§" in text or text.startswith(PIN):
            return "Provide one non-empty entry without a delimiter or pin marker."
        if err := _scan_entry(text):
            logger.warning("Memory edit blocked (%s)", err)
            return err

    cap = _cap_for(store)
    content = _read_file(source)
    items = _entries(content)
    if action == "add":
        match = next((i for i, item in enumerate(items) if body(item) == text), None)
        if match is None:
            items.append((PIN if pinned else "") + text)
        elif pinned:
            items[match] = PIN + text
    else:
        if not old_text:
            return f"old_text is required for action '{action}'."
        matches = [i for i, item in enumerate(items) if body(item) == old_text]
        if not matches:
            matches = [i for i, item in enumerate(items) if old_text in body(item)]
        if not matches:
            return f"No entry found containing: {old_text!r}"
        if len(matches) > 1:
            return "Multiple entries match. Supply the full text of one entry."
        i = matches[0]
        original = body(items[i])
        if action == "remove":
            items.pop(i)
        elif action == "replace":
            updated = original.replace(old_text, text, 1)
            if updated.startswith(PIN):
                return "Use the pin action to change priority."
            if len(updated) > cap:
                return f"Replacement exceeds {cap} characters. Shorten it or split it into entries."
            if err := _scan_entry(updated):
                return err
            items[i] = (PIN if items[i].startswith(PIN) else "") + updated
        else:
            items[i] = (PIN if action == "pin" else "") + original

    if action in ("add", "replace", "pin"):
        pins = _join_entries([item for item in items if item.startswith(PIN)])
        if len(pins) > cap:
            return f"Pinned entries would exceed {cap} characters. Shorten or unpin one first."
    updated = _join_entries(items)
    observe(source, content)
    _atomic_write(path, updated)
    observe(path, updated, previous=content)
    if provenance:
        log_path = path.with_name("." + path.name + ".sources.jsonl")
        change = dict(provenance, action=action, entry=fingerprint(original if action == "remove" else
                      text if action == "add" else items[i]))
        if action == "replace":
            change["replaces"] = fingerprint(original)
        with log_path.open("a", encoding="utf-8") as audit:
            audit.write(json.dumps(change, ensure_ascii=False) + "\n")
    label = "MEMORY" if store == "memory" else "USER profile"
    verb = {"add": "Added to", "remove": "Removed from", "replace": "Updated entry in",
            "pin": "Pinned entry in", "unpin": "Unpinned entry in"}[action]
    if action == "add" and len(text) > cap:
        return f"Saved in {label}. This entry exceeds the prompt budget and will be omitted."
    return f"{verb} {label}."
