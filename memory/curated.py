"""Editable, unabridged Markdown and bounded views for model requests."""
from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path

from memory.note_files import _atomic_write

MEMORY_CAP = 2000
USER_CAP = 1200
PIN = "[pinned] "
SEPARATOR = "\n§\n"


def entries(content: str) -> list[str]:
    return [part.strip() for part in content.split("§") if part.strip()]


def join_entries(items: list[str]) -> str:
    return SEPARATOR.join(items)


def body(entry: str) -> str:
    return entry.removeprefix(PIN).strip()


def _terms(text):
    return set(re.findall(r"\w{4,}", text.casefold()))


def select_entries(content: str, cap: int, query: str = "") -> str:
    """Reserve space for pins, then match query terms, breaking ties by recency."""
    items = entries(content)
    if len(content) <= cap and len(join_entries(items)) <= cap:
        return join_entries(items)
    query_terms = _terms(query)
    pinned = [i for i, text in enumerate(items) if text.startswith(PIN)]
    ordinary = [i for i, text in enumerate(items) if not text.startswith(PIN)]
    ordinary.reverse()
    if query_terms:
        ordinary.sort(key=lambda i: len(query_terms & _terms(items[i])), reverse=True)
    chosen = []
    for i in pinned + ordinary:
        cost = len(items[i]) + (len(SEPARATOR) if chosen else 0)
        if cost <= cap:
            chosen.append(i)
            cap -= cost
    return join_entries([items[i] for i in sorted(chosen)])


def fingerprint(text: str) -> str:
    normalized = " ".join(body(text).casefold().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def ledger(path: Path) -> Path:
    return path.with_name(f".{path.name}.seen.json")


def known_entries(path: Path) -> set[str]:
    try:
        saved = json.loads(ledger(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return set()
    if not isinstance(saved, list) or not all(isinstance(item, str) for item in saved):
        raise ValueError("Invalid curated entry ledger")
    return set(saved)


def observe(path: Path, content: str, *, previous: str = "") -> set[str]:
    """Remember hashes, never an alternate copy that could restore deleted text.

    Called under the file lock. A previously observed entry absent from the
    editable file is retired. Re-adding it explicitly makes it active again.
    """
    known = known_entries(path)
    active = {fingerprint(item) for item in entries(content)}
    observed = active | {fingerprint(item) for item in entries(previous)}
    if observed - known:
        _atomic_write(ledger(path), json.dumps(sorted(known | observed)))
    return known - active


def read_view(path: Path, cap: int, query: str) -> str:
    content = path.read_text(encoding="utf-8")
    try:
        observe(path, content)
    except (OSError, ValueError):
        # Read-only Markdown is still usable. Never overwrite a damaged ledger.
        logging.getLogger(__name__).warning("Could not record curated entry fingerprints")
    return select_entries(content, cap, query)


def overview(path: Path) -> dict:
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        content = ""
    items = entries(content)
    return dict(preview=select_entries(content, MEMORY_CAP), characters=len(content),
                count=len(items), pinned=sum(e.startswith(PIN) for e in items), budget=MEMORY_CAP)
