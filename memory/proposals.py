"""Validate the writer's proposed changes before publishing a memory batch."""
from __future__ import annotations

import hashlib

from core.memory_output import decode_object
from core.tool_handlers.memory import _scan_entry
from memory.curated import MEMORY_CAP, PIN, body, entries as split_entries, fingerprint, join_entries


def entry_id(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


def entry_map(content: str) -> dict[str, str]:
    return {entry_id(body(text)): body(text) for text in split_entries(content)}


_FIELDS = {
    "add": {"action", "sources", "text"},
    "reinforce": {"action", "sources", "target"},
    "supersede": {"action", "sources", "target", "text"},
}


def parse_changes(raw: str, existing: dict, sources: dict) -> list[dict]:
    """The batch is atomic. Never interpret malformed output as a new fact."""
    data = decode_object(raw)
    if not isinstance(data, dict) or set(data) != {"changes"} or not isinstance(data["changes"], list):
        raise ValueError("Expected a changes array")
    for item in data["changes"]:
        action = item.get("action") if isinstance(item, dict) else None
        if not isinstance(action, str) or action not in _FIELDS or set(item) != _FIELDS[action]:
            raise ValueError("Invalid proposal schema")
        ids = item["sources"]
        if (not isinstance(ids, list) or not ids
                or any(type(i) is not int or i not in sources for i in ids)
                or len(ids) != len(set(ids))):
            raise ValueError("Invalid proposal sources")
        if "target" in item and (not isinstance(item["target"], str) or item["target"] not in existing):
            raise ValueError("Unknown memory target")
        if action == "supersede" and not any(sources[i]["role"] == "user" for i in ids):
            raise ValueError("A correction needs a user source")
        if "text" in item:
            text = item["text"]
            if (not isinstance(text, str) or not text.strip() or len(text) > MEMORY_CAP
                    or "§" in text or text.strip().startswith(PIN) or len(text.splitlines()) > 1 or _scan_entry(text)):
                raise ValueError("Invalid or unsafe memory text")
            item["text"] = text.strip()
    return data["changes"]


def merge_changes(content, snapshot, changes, sources, retired=frozenset()):
    """Apply validated actions to the latest file under its per-person lock."""
    current = entry_map(content)
    saved = {fingerprint(value): value for value in current.values()}
    entries = split_entries(content)
    pinned = {body(e) for e in entries if e.startswith(PIN)}
    history = []
    notes = []
    touched = set()
    for change in changes:
        action = change["action"]
        target = change.get("target")
        old = snapshot.get(target)
        if target and current.get(target) != old:
            raise ValueError("Memory target changed before commit")
        text = change.get("text", old)
        normalized = fingerprint(text)
        if normalized in retired:
            continue  # A later explicit save can restore this wording.
        if action == "add":
            text = saved.get(normalized, text)
        if action == "add" and text in current.values():
            action, target = "reinforce", entry_id(text)
        if action == "supersede" and text == old:
            action = "reinforce"
        if target in touched or entry_id(text) in touched:
            prior = next((p for p in history if p["text"] == text
                          and p.get("target") == target and p["action"] == action), None)
            if prior is None:
                raise ValueError("Conflicting changes in a single batch")
            prior["sources"] = sorted(set(prior["sources"] + change["sources"]))
            continue
        if action == "supersede":
            entries = [e for e in entries if body(e) != old]
            if old in pinned:
                entries = [e for e in entries if body(e) != text]
                entries.append(PIN + text)
        if not any(body(e) == text for e in entries):
            entries.append(text)
        item = {"action": action, "text": text, "entry": entry_id(text), "sources": change["sources"]}
        if target:
            item["target"] = target
            touched.add(target)
        if action == "supersede":
            item["previous"] = old
        touched.add(item["entry"])
        history.append(item)

    after = content if entries == split_entries(content) else join_entries(entries)
    if len(join_entries([e for e in entries if e.startswith(PIN)])) > MEMORY_CAP:
        raise ValueError("Pinned replacements exceed the prompt budget")
    for item in history:
        refs = ", ".join(f"#{i} {sources[i]['timestamp']}" for i in item["sources"])
        previous = f" (previously {item['previous']})" if "previous" in item else ""
        notes.append(f"- {item['action']} [{refs}] {item['text']}{previous}")
    return after, history, "\n".join(notes)
