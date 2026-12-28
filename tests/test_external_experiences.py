import json
import sqlite3
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from core import persona
from core.agent import AgentCore
from core.memory_access import resolve
from core.model_adapter import ModelResponse
from core.persona import MessageContext
from core.tool_handlers.session_search import search_context
from core.tool_handlers.session_query import handle_session_query
from core.tools import ToolRegistry
from memory import experiences
from memory.consolidator import MemoryConsolidator
from memory.file_store import FileMemoryStore
from memory.person_map import PersonMap
from memory.session_index import SessionIndex


def test_channel_routing():
    cfg = persona._legacy_to_registry({"default_agent_id": "pat", "agents": {
        "pat": {}, "sam": {"platform_bindings": {"discord": {"channels": ["42"]}}}}})
    assert persona.discord_agent(42, cfg) == "sam"
    assert persona.discord_agent(43, cfg) == "pat"
    cfg["agents"]["pat"]["platform_bindings"]["discord"]["channels"] = ["42"]
    assert not persona.discord_agent(42, cfg)


@pytest.mark.asyncio
async def test_other_adapter(tmp_path, monkeypatch):
    index = SessionIndex(tmp_path / "sessions.db")
    people = PersonMap({"Pat": ["chat_1", "command_user_p"]}, "Pat")
    cfg = {"agents": {"pal": {"platform_bindings": {"chat": {
        "owner_id": "chat_1", "enabled": True, "trusted_rooms": [["server", "room"]]}}}}}
    monkeypatch.setattr(persona, "get_agent_config", lambda: cfg)
    ctx = MessageContext("chat", "chat_1", "room", "Owner", "pal", external_instance="server", owner_account=True)
    await index.index_turn("chat_2", "room", "chat", "user", "joey joke", "2026", "Guest", "pal", ctx.audience)
    await index.index_turn("command_user_p", "home", "command", "user", "joey work", "2026", "Pat", "pal", "private")
    await resolve(ctx, None, people, index)
    result = await search_context("joey", 5, ctx, index)
    assert "joke" in result and "work" in result
    ctx.external_instance = "elsewhere"
    await resolve(ctx, None, people, index)
    assert not await search_context("joey", 5, ctx, index)
    ctx.external_instance = ""
    assert not ctx.audience


@pytest.mark.asyncio
async def test_visit_pipeline_and_home_privacy(tmp_path, monkeypatch):
    index = SessionIndex(tmp_path / "sessions.db")
    people = PersonMap({"Pat": ["command_user_p", "discord_1"]}, "Pat")
    store = FileMemoryStore(str(tmp_path), 20, index)
    settings = SimpleNamespace(memory_dir=str(tmp_path), proactive_recall="adaptive", importance_threshold=.5,
                               max_tokens=200)
    adapter = AsyncMock()
    adapter.create.return_value = ModelResponse("end_turn", "I saw an orchid")
    agent = AgentCore(adapter, store, ToolRegistry(settings, index), Mock(), settings, people)
    agent._append_stm_entry = AsyncMock()
    agent._adapter_for = lambda aid: adapter
    cfg = dict(command=True, continuity=True, hol=True, remember_details=True)
    row = {"started": 123, "key": "forbidden", "reports": ["shoreline", "forbidden"]}
    engine = SimpleNamespace(state={"pal:hol": row, "pal:command": {"target": ["command_user_p", "home"]}},
                             worlds={"hol": SimpleNamespace(label="Heart of the Lake")}, agent=agent)
    agent.initiative_state, agent.initiative_worlds = engine.state, engine.worlds
    monkeypatch.setattr(persona, "get_agent_config", lambda: {"agents": {"pal": {"initiative": cfg}}})
    monkeypatch.setattr("core.agent.get_companion_agent", lambda aid: {"initiative": cfg})
    await experiences.record_step(engine, row, cfg, "go east")
    await experiences.archive(engine, row, cfg, "reflection", "peaceful orchid")
    await experiences.archive(engine, row, cfg, "reflection", "peaceful orchid")
    await experiences.archive(engine, row, cfg, "journal", "forbidden")
    curator = AsyncMock()
    curator.score_turns.side_effect = lambda turns: {t["id"]: .9 for t in turns}
    worker = MemoryConsolidator(adapter, store, people, str(tmp_path), curator=curator,
                                session_index=index, memory_dir=str(tmp_path))
    await worker._score_batch("pal", "world_hol", time.time())
    with sqlite3.connect(index._db_path) as db:
        records = db.execute("select role,content,digest from sessions").fetchall()
        assert len(records) == 3 and "forbidden" not in str(records)
        assert "peaceful orchid" in next(d for _, _, d in records if d)
    home = MessageContext("command", "command_user_p", "home", "Pat", "pal")
    result = await agent.handle_message("Hello", home)
    assert "orchid" in result.text and home.home_only
    assert "peaceful orchid" in str(adapter.create.await_args.kwargs["system"])
    assert not await agent.home_highlights("pal", home.user_id, home.channel_id)
    agent._append_stm_entry.assert_not_called()
    with sqlite3.connect(index._db_path) as db:
        audience, evidence = db.execute("select audience,evidence from sessions where role='assistant'").fetchone()
        assert audience == "home" and "world:hol" in json.loads(evidence).values()
    assert "reflection" in await handle_session_query({"mode": "turns", "platform": "hol"}, home, index)
    dm = MessageContext("discord", "discord_1", "dm", "Pat", "pal", direct_message=True,
                        recall_ids=("discord_1", "command_user_p"))
    assert not await search_context("orchid", 5, dm, index)
    assert "shoreline" in await search_context("shoreline", 5, home, index)
    await experiences.forget(agent, "pal", "hol")
    assert not await search_context("shoreline", 5, home, index)
    assert not await search_context("orchid", 5, home, index)
    assert "orchid" not in str(await store.get_history(home.account_key, home.channel_id, agent_id="pal"))


@pytest.mark.asyncio
async def test_discord_routing_and_mid_reply_revocation(monkeypatch):
    from contextlib import nullcontext
    from interfaces.discord_bot.bot import OpenPalAIBot

    policy = {"enabled": True, "channels": ["42"]}
    cfg = persona._legacy_to_registry({"default_agent_id": "pat", "agents": {
        "pat": {}, "sam": {"platform_bindings": {"discord": {"channels": ["42"]}}}}})
    cfg["agents"]["sam"]["discord_memory"] = policy
    monkeypatch.setattr(persona, "get_agent_config", lambda: cfg)
    channel = SimpleNamespace(id=42, send=AsyncMock(), typing=nullcontext)
    message = SimpleNamespace(id=201, guild=SimpleNamespace(id=13), channel=channel,
                              author=SimpleNamespace(id=1, display_name="Pat"), content="Hello", mentions=[])
    settings = SimpleNamespace(discord_allowed_guild_ids=[], discord_active_channel_ids=[42], owner_discord_id="1")
    bot = SimpleNamespace(user=SimpleNamespace(id=9, mention="@bot"), _settings=settings)
    async def respond(content, ctx):
        assert ctx.agent_id == "sam"
        ctx.trusted_room = ctx.owner_account = True
        policy["enabled"] = False
        return SimpleNamespace(text="confidential")
    bot._agent = SimpleNamespace(handle_message=respond)
    await OpenPalAIBot.on_message(bot, message)
    channel.send.assert_not_called()


@pytest.mark.asyncio
async def test_import_preserves_impressions_without_new_highlights(tmp_path):
    index = SessionIndex(tmp_path / "sessions.db")
    store = FileMemoryStore(str(tmp_path), 20, index)
    row = {"journal": ["A misty morning"], "reflections": [{"text": "restful"}]}
    cfg = {"initiative": {"continuity": True}}
    engine = SimpleNamespace(state={"pal:hol": row}, identities=SimpleNamespace(locked={}),
                             worlds={"hol": SimpleNamespace(label="Lake")}, agent=SimpleNamespace(_memory=store),
                             targets=lambda: [("pal:hol", cfg, row)])
    await experiences.import_retained(engine)
    await experiences.import_retained(engine)
    with sqlite3.connect(index._db_path) as db:
        assert db.execute("select count(*) from sessions").fetchone()[0] == 2
        db.execute("update sessions set importance=1")
    from core.memory_access import Scope
    scopes = (Scope("world:hol", ("world_hol",), ("world_hol",)),)
    assert not await experiences.highlights(index, "pal", scopes, .4)
    assert await index.search("restful", agent_id="pal", audience="world:hol")
