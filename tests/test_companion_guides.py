"""Offline checks for the bundled companion documentation."""
from pathlib import Path
from shutil import copyfile

import pytest

from core.librarian_agent import LibrarianAgent
from memory.library_store import LibraryStore


@pytest.mark.asyncio
async def test_bundled_guides(tmp_path):
    root = Path(__file__).resolve().parents[1]
    topics = {
        "openpalai": "identity",
        "community_chat": "voice",
        "memory_system": "corrections",
        "initiative": "lake",
        "reference_tools": "mcp",
        "message_board": "moderation",
        "persona_growth": "growth",
        "personas": "roleplay",
        "model_profiles": "providers",
    }
    for name in topics:
        source = root / "data" / "library" / f"{name}.md"
        copyfile(source, tmp_path / source.name)
    store = LibraryStore(str(tmp_path))
    librarian = LibrarianAgent(None, store)
    assert not store.get_always_on("command")
    assert {m.category for m in store.load_all()} == {"OpenPalAI"}
    index = await librarian.get_module("openpalai")
    assert set(topics) == {m["id"] for m in store.list_modules()}
    directory = store.guide_directory(store.for_platform("command"), [{"name": "library_lookup"}])
    assert len(directory) < 500
    for name, term in topics.items():
        assert name in directory and term in directory
        assert name in index or name == "openpalai"
        assert name in [m.id for m in store.search(term)]
        text = await librarian.get_module(name)
        assert "## How I handle requests" in text
        assert "## How to guide the user" in text
    assert "No library module" in await librarian.get_module("missing")
