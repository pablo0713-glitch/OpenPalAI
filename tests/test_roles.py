import asyncio
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import httpx
import pytest
from fastapi import FastAPI

from core import persona
from core.agent import AgentCore
from core.tools import ToolRegistry
from interfaces import setup_server
from interfaces.community_center import create_community_center_router
from memory.file_store import FileMemoryStore
from memory.session_index import SessionIndex
from memory.vector_store import _safe_id


@pytest.fixture
def registry(tmp_path, monkeypatch):
    for module in (persona, setup_server):
        monkeypatch.setattr(module, "_AGENTS_DIR", tmp_path / "agents")
        monkeypatch.setattr(module, "_IDENTITY_DIR", tmp_path / "identity")
    config, files = setup_server._build_registry_from_payload({"agents": {"aria": {
        "identity": {"persona_md": "Base", "user_md": "Original"},
        "additional_context": "Ordinary world",
        "personas": {
            "mage": {"name": "Mage", "text": "Wizard", "additional_context": "Castle"},
            "bard": {"name": "Bard", "text": "Sing", "memory": "isolated"},
            "ghost": {"name": "Ghost", "memory": "excluded"},
        },
        "profiles": {"hero": {"name": "Hero", "text": "Knight"}},
    }}})
    setup_server._write_identities(config, files)
    monkeypatch.setattr(persona, "_agent_config_cache", config)
    return config


@pytest.mark.asyncio
async def test_setup_round_trip(registry, tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    monkeypatch.setattr(setup_server, "_CONFIG_PATH", path)
    monkeypatch.setattr(persona, "_AGENT_CONFIG_PATH", path)
    monkeypatch.setattr(setup_server, "_ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(setup_server, "_migrate_owner_key", Mock())
    setup_server._write_registry(registry)
    app = FastAPI()
    app.include_router(setup_server.create_setup_router())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        body = (await client.get("/setup/config")).json()
        agent = body["agent_config"]["agents"]["aria"]
        agent.update(persona_id="mage", profile_id="hero")
        agent["personas"]["mage"]["text"] = "Sorcerer"
        assert (await client.post("/setup/config", json=body)).json()["ok"]
        restored = (await client.get("/setup/config")).json()["agent_config"]["agents"]["aria"]
        assert restored["personas"]["mage"]["text"] == "Sorcerer"
        assert restored["profiles"]["hero"]["text"] == "Knight"
        assert restored["identity"]["user_md"] == "Original"
        assert persona.resolve_roles(restored) == ("mage", "hero", "aria")


def test_identity(registry):
    ctx = persona.MessageContext("command", "u", "c", "U", agent_id="aria",
                                 persona_id="mage", profile_id="hero")
    prompt = persona.build_system_prompt_blocks(ctx, {})[0]["text"]
    assert all(word in prompt for word in ("Wizard", "Castle", "Knight"))
    assert "Base" not in prompt and "Original" not in prompt and "Ordinary world" not in prompt
    assert "text" not in registry["agents"]["aria"]["personas"]["mage"]
    with pytest.raises(ValueError):
        persona.role_settings({"personas": {"../escape": {}}})
    prefix = "aria__persona__" + "a" * 60
    assert _safe_id(prefix + "::one") != _safe_id(prefix + "::two")


@pytest.mark.asyncio
async def test_chat_memory(registry, tmp_path):
    settings = SimpleNamespace(library_dir=tmp_path, memory_dir=tmp_path, proactive_recall=False)
    index = SessionIndex(tmp_path / "sessions.db")
    store = FileMemoryStore(str(tmp_path), 50, index)
    tools = ToolRegistry(settings, index)
    agent = AgentCore(Mock(), store, tools, Mock(), settings)
    agent._append_stm_entry = AsyncMock()
    agent._run_tool_loop = AsyncMock(return_value=("ok", [{"role": "assistant", "content": "ok"}]))
    app = FastAPI()
    app.include_router(create_community_center_router(agent, settings))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for role in ("mage", "bard", "ghost", "missing"):
            response = await client.post("/command/chat", data={
                "message": role, "persona_id": role, "profile_id": "hero",
            })
            assert response.status_code == (400 if role == "missing" else 200), response.text
            if role == "bard":
                _, _, isolated, *_ = agent._run_tool_loop.call_args.args
                assert "No matching" in await tools.dispatch("session_search", {"query": "mage"}, isolated, [])
                assert "bard" in await tools.dispatch("session_search", {"query": "bard"}, isolated, [])
            if role == "ghost":
                messages, _, context, *_ = agent._run_tool_loop.call_args.args
                assert len(messages) == 1
                assert not {t["name"] for t in tools.get_definitions(context)} & {"memory", "session_search", "note_write"}
        registry["agents"]["aria"]["persona_id"] = "bard"
        group = await client.post("/command/group-chat", data={"message": "story", "agent_ids": "aria"})
        assert group.status_code == 400 and "shared" in group.text
        for role, expected in (("default", ["mage", "ok"]), ("bard", ["bard", "ok"]), ("ghost", [])):
            response = await client.get("/command/history", params={"persona_id": role, "conversation_id": "default", "command_user_id": ""})
            assert [m["text"] for m in response.json()["messages"]] == expected
    assert agent._append_stm_entry.await_count == 2
    await index._ensure_ready()
    for _ in range(100):
        with sqlite3.connect(tmp_path / "sessions.db") as db:
            rows = db.execute("SELECT agent_id, persona_id, profile_id FROM sessions ORDER BY persona_id").fetchall()
        if len(rows) == 4:
            break
        await asyncio.sleep(.02)
    assert rows == [("aria__persona__bard", "bard", "hero")] * 2 + [("aria", "mage", "hero")] * 2


@pytest.mark.asyncio
async def test_switch_tool(registry, tmp_path):
    settings = SimpleNamespace(library_dir=tmp_path, memory_dir=tmp_path,
                               proactive_recall=False, max_tokens=200)
    adapter = AsyncMock()
    call = SimpleNamespace(name="switch_persona", input={"name": "Bard"}, id="test")
    adapter.create.return_value = SimpleNamespace(
        stop_reason="tool_use", text="", history_content=[], tool_calls=[call])
    store = FileMemoryStore(str(tmp_path), 20)
    tools = ToolRegistry(settings)
    agent = AgentCore(adapter, store, tools, Mock(), settings)
    app = FastAPI()
    app.include_router(create_community_center_router(agent, settings))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        result = await client.post("/command/chat", data={"message": "Please switch to Bard."})
        assert result.json()["next_persona_id"] == "bard"
        assert "isolated" in result.json()["reply"]
        assert any(t["name"] == "switch_persona" for t in adapter.create.call_args.kwargs["tools"])
        result = await client.post("/command/chat", data={"message": "/persona Default", "persona_id": "bard"})
        assert result.json()["next_persona_id"] == "default"
        adapter.create.assert_awaited_once()
        assert not list(tmp_path.rglob("*__persona__bard"))

    ctx = persona.MessageContext("command", "u", "c", "U", agent_id="aria")
    ctx.switch_request = "Tell me about Bard."
    await tools.dispatch(call.name, call.input, ctx, [])
    assert not ctx.next_persona_id
    ctx.switch_request = "Switch to Bard"
    ctx.group_participants = [{"id": "aria"}]
    assert not any(t["name"] == call.name for t in tools.get_definitions(ctx))
    await tools.dispatch(call.name, call.input, ctx, [])
    assert not ctx.next_persona_id
