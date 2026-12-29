"""Offline parity, revocation and isolation tests for capability policy."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core import persona
from core.capability_registry import CapabilityRegistry, PURPOSES, acting_as, registry, turn_grants
from core.model_adapter import ScheduledAdapter
from core.tools import ToolRegistry


@pytest.mark.asyncio
async def test_setup_chat_tool_revocation(config, monkeypatch):
    provider = ToolRegistry(SimpleNamespace(), object(), object(), object())
    ctx = persona.MessageContext("command", "u", "chat", "Name", "iris")
    ctx.turn_tools = provider.get_definitions(ctx)
    names = {"memory", "follow_up", "session_query", "session_search",
             "library_lookup", "library_list", "semantic_recall"}
    assert names <= {item["name"] for item in ctx.turn_tools}
    for key in ("memory", "follow_up", "session_history", "library", "semantic_recall"):
        config["tools"][key] = False
    assert names.isdisjoint(item["name"] for item in provider.get_definitions(ctx))
    invoke = AsyncMock()
    monkeypatch.setattr(provider, "_invoke", invoke)
    for name in names:
        assert "unavailable" in await provider.dispatch(name, {}, ctx, [])
    invoke.assert_not_awaited()


@pytest.fixture
def config(monkeypatch):
    cfg = persona._legacy_to_registry({"agents": {"iris": {"agent_name": "Iris"}}})
    monkeypatch.setattr(persona, "_agent_config_cache", cfg)
    return cfg["agents"]["iris"]


@pytest.mark.asyncio
async def test_chat_requires_both_initial_grant_and_live_policy(config, monkeypatch):
    provider = ToolRegistry(SimpleNamespace(search_provider="brave", search_api_key=""))
    ctx = persona.MessageContext("command", "u", "chat", "Name", "iris")
    ctx.turn_tools = provider.get_definitions(ctx)
    assert "web_search" not in {d["name"] for d in ctx.turn_tools}
    provider._settings.search_api_key = "configured-later"
    invoke = AsyncMock(return_value="ok")
    monkeypatch.setattr(provider, "_invoke", invoke)
    assert "unavailable" in await provider.dispatch("web_search", {}, ctx, [])
    config["tools"]["notes"] = False
    assert "unavailable" in await provider.dispatch("note_write", {}, ctx, [])
    config["platform_bindings"]["command"]["enabled"] = False
    assert not provider.get_definitions(ctx)
    assert "unavailable" in await provider.dispatch("memory", {}, ctx, [])
    invoke.assert_not_awaited()


def test_catalog_matches_executable_schemas(config):
    provider = ToolRegistry(SimpleNamespace(search_provider="serper", search_api_key="fake"),
                            object(), object(), object())
    for platform, channel in (("command", "direct"), ("command", "command_group_a"),
                              ("discord", "room"), ("sl", "place")):
        ctx = persona.MessageContext(platform, "u", channel, "Name", "iris", guild_id=3)
        items = registry.tools(provider, ctx)
        assert len({x.id for x in items}) == len(items)
        assert provider.get_definitions(ctx) == [x.schema for x in items if x.allowed]
        assert ("tool.follow_up" in {x.id for x in items if x.allowed}) == (ctx.audience == "private")
        if platform == "sl":
            schema = next(x.schema for x in items if x.id == "tool.sl_action")
            assert "mute_avatar" not in schema["input_schema"]["properties"]["action_type"]["enum"]


@pytest.mark.asyncio
async def test_provider_rejects_role_and_tool_escalation():
    raw = SimpleNamespace(create=AsyncMock(), create_simple=AsyncMock())
    adapter = ScheduledAdapter(raw, "openai", "test", "registry-test", False)
    with pytest.raises(PermissionError):
        await adapter.create_simple(purpose="unknown")
    with pytest.raises(PermissionError):
        await adapter.create_simple(purpose="chat")
    for purpose in PURPOSES.keys() - {"chat"}:
        with pytest.raises(PermissionError):
            await adapter.create_simple(purpose=purpose, tools=[{"name": "memory"}])
    with pytest.raises(PermissionError):
        await adapter.create(tools=[{"name": "memory"}])
    token = turn_grants.set(({"name": "session_search"},))
    try:
        with pytest.raises(PermissionError):
            await adapter.create(tools=[{"name": "session_search", "description": "changed"}])
    finally:
        turn_grants.reset(token)
    raw.create.assert_not_awaited()
    raw.create_simple.assert_not_awaited()


@pytest.mark.asyncio
async def test_health_is_bounded_scoped_and_redacted():
    policy = CapabilityRegistry()

    async def task(aid, fail):
        with acting_as(aid, "command"):
            await asyncio.sleep(0)
            with policy.observe("model.chat"):
                if fail:
                    raise ValueError("private sample")

    await asyncio.gather(task("a", True), task("b", False), return_exceptions=True)
    a = policy.history(("a", "command"))
    assert "private sample" not in repr(a)
    assert a["model.chat"]["failures"] == 1
    assert not policy.history(("a", "discord"))
    assert policy.history(("b", "command"))["model.chat"]["failures"] == 0
    policy.record("model.chat", True, ("a", "command"))
    recovered = policy.history(("a", "command"))["model.chat"]
    assert recovered["failures"] == 0 and recovered["last_success"] and recovered["last_failure"]
    for i in range(2050):
        policy.record(str(i), True)
    assert len(policy.history(("", "service"))) == 2048


def test_action_names_are_not_parsed_from_prose():
    assert registry.allowed_actions(["walk, post", "look", "leave"], {"step": "move"}) == {
        "look", "leave", "step"}
    assert registry.destinations("a", ["a:command", "b:discord"]) == {"command": "a:command"}


@pytest.mark.asyncio
async def test_report_health_and_model_roles_are_private(config, tmp_path, monkeypatch):
    from core.companion_status import prompt, snapshot
    from memory import reactions

    monkeypatch.setattr(reactions, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(registry, "_history", CapabilityRegistry()._history)
    provider = ToolRegistry(SimpleNamespace())
    agent = SimpleNamespace(_tools=provider, _settings=provider._settings, initiative_state={})
    registry.record("tool.note_read", False, ("iris", "command"))
    registry.record("tool.note_write", False, ("other", "command"))
    for channel in ("direct", "command_group_shared"):
        ctx = persona.MessageContext("command", "u", channel, "Name", "iris")
        rows = await snapshot(agent, ctx, provider.get_definitions(ctx))
        history = [r for r in rows if r["group"] == "Recent checks"]
        roles = [r["name"] for r in rows if r["group"] == "Model roles"]
        if channel == "direct":
            assert set(roles) == set(PURPOSES)
            assert [r["id"] for r in history] == ["tool.note_read"]
            assert "last attempt failed" in prompt(ctx, rows)
            assert history[0]["health"]["last_failure"] not in prompt(ctx, rows)
        else:
            assert not history and not roles
            assert "last attempt failed" not in prompt(ctx, rows)


@pytest.mark.asyncio
async def test_scoped_provider_can_use_granted_tools_and_cannot_reuse_grant(config):
    raw = SimpleNamespace(create=AsyncMock(return_value="reply"), create_simple=AsyncMock())
    adapter = ScheduledAdapter(raw, "openai", "test", "registry-roundtrip", False)
    ctx = persona.MessageContext("command", "u", "chat", "Name", "iris")
    schemas = ToolRegistry(SimpleNamespace()).get_definitions(ctx)
    token = turn_grants.set(tuple(schemas))
    try:
        with acting_as("iris", "command"):
            assert await adapter.create(tools=schemas) == "reply"
            await adapter.create_simple(purpose="librarian", system="Select a book")
    finally:
        turn_grants.reset(token)
    with pytest.raises(PermissionError):
        await adapter.create(tools=schemas)
    assert PURPOSES["librarian"] in raw.create_simple.await_args.kwargs["system"]
    assert "tools" not in raw.create_simple.await_args.kwargs
    raw.create.assert_awaited_once()
