import asyncio
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import persona
from core.activity import operation
from core.agent import AgentCore, AgentResponse
from core.capabilities import capabilities, temperature, validate_registry
from core.model_adapter import AnthropicAdapter, OpenAICompatibleAdapter, ModelResponse, ToolCall
from core.supporting_agent import make_supporting_adapter
from interfaces.community_center import _chat_events, create_community_center_router


def test_capabilities():
    assert all(v is None for v in capabilities("ollama", "gpt-4o").values())
    assert temperature(dict(model_provider="ollama", model_name="custom", temperature=3)) == 3
    assert temperature(dict(model_provider="openai", model_name="o3")) is None
    for provider, model, value in [
        ("openai", "o3", 1), ("openai", "gpt-4o", 2.1),
        ("anthropic", "claude-sonnet-4-6", 1.1), ("ollama", "custom", -1),
        ("ollama", "custom", float("nan")), ("ollama", "custom", True),
    ]:
        with pytest.raises(ValueError):
            temperature(dict(model_provider=provider, model_name=model, temperature=value))


def test_reload_and_independent_settings(tmp_path, monkeypatch):
    path = tmp_path / "config.json"
    monkeypatch.setattr(persona, "_AGENT_CONFIG_PATH", path)
    monkeypatch.setattr(persona, "_agent_config_cache", None)
    cfg = persona.get_default_config()
    companion = cfg["agents"][cfg["default_agent_id"]]
    companion["model_override"] = dict(model_provider="openai", model_name="gpt-4o", temperature=0)
    cfg["supporting_agents"]["librarian"] = dict(temperature="inherit")
    cfg["supporting_agents"]["memory_curator"] = dict(temperature=0.4)
    settings = NS(model_provider="openai", openai_model="gpt-4o", openai_api_key="fake")
    for value in (0, 1.5):
        companion["model_override"]["temperature"] = value
        path.write_text(json.dumps(cfg))
        persona.reload_agent_config()
        loaded = persona.get_agent_config()
        for role, expected in [("librarian", value), ("memory_curator", .4), ("semantic_recall", None)]:
            adapter = make_supporting_adapter(settings, loaded, role)
            assert adapter.adapter.temperature == expected
    cfg["supporting_agents"]["librarian"].update(model_provider="anthropic", model_name="claude-sonnet-4-6")
    with pytest.raises(ValueError, match="Step 2"):
        validate_registry(cfg)


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["openai", "anthropic"])
@pytest.mark.parametrize("value", [None, 0, .8])
async def test_requests(provider, value):
    text = "<think>private</think>answer"
    if provider == "openai":
        msg = NS(content=text, tool_calls=[])
        create = AsyncMock(return_value=NS(choices=[NS(message=msg, finish_reason="stop")]))
        adapter = OpenAICompatibleAdapter("http://localhost", "test")
        adapter._client = NS(chat=NS(completions=NS(create=create)))
    else:
        create = AsyncMock(return_value=NS(content=[NS(type="text", text=text)], stop_reason="end_turn"))
        adapter = AnthropicAdapter(NS(messages=NS(create=create)), "test")
    adapter.temperature = value
    args = dict(messages=[], max_tokens=32, system="")
    assert await adapter.create_simple(**args) == "answer"
    result = await adapter.create(**args, tools=[], tool_choice={"type": "none"})
    assert result.text == "answer" and "private" not in str(result.history_content)
    for call in create.await_args_list:
        assert ("temperature" in call.kwargs) == (value is not None)
        assert call.kwargs.get("temperature") == value


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", [True, False])
async def test_loop_events(fail):
    context = NS()
    dispatch = AsyncMock(return_value="private result", side_effect=RuntimeError("secret") if fail else None)
    core = NS(_tools=NS(dispatch=dispatch, get_definitions=lambda ctx: []), _settings=NS(max_tokens=64))
    adapter = NS(create=AsyncMock(side_effect=[
        ModelResponse("tool_use", "", [ToolCall("id", "session_search", {"query": "secret"})]),
        ModelResponse("end_turn", "final answer"),
    ]))

    async def chat():
        reply, _ = await AgentCore._run_tool_loop(core, [], [], context, [], adapter, [])
        return dict(ok=True, reply=reply)

    events = [json.loads(line) async for line in _chat_events(context, chat)]
    assert [e["type"] for e in events] == ["started", "tool_started",
        "tool_failed" if fail else "tool_completed", "error" if fail else "final"]
    assert "secret" not in str(events) and "private result" not in str(events)
    dispatch.assert_awaited_once()


@pytest.mark.asyncio
async def test_disconnect():
    ctx = NS()
    stopped = asyncio.Event()

    async def chat():
        with operation(ctx, "library_lookup"):
            try:
                await asyncio.Event().wait()
            finally:
                stopped.set()

    run = AsyncMock(side_effect=chat)
    stream = _chat_events(ctx, run)
    await anext(stream)
    await anext(stream)
    await stream.aclose()
    assert stopped.is_set() and ctx.activity is None
    run.assert_awaited_once()


def test_routes(tmp_path):
    app = FastAPI()
    agent = NS(handle_message=AsyncMock(return_value=AgentResponse("reply")))
    app.include_router(create_community_center_router(agent, NS(memory_dir=tmp_path, library_dir=tmp_path)))
    with TestClient(app) as client:
        legacy = client.post("/command/chat", data={"message": "hello"}).json()
        stream = client.post("/command/chat/stream", data={"message": "hello"})
        assert json.loads(stream.text.splitlines()[-1]) == dict(legacy, type="final")
        assert legacy["reply"] == "reply"
        assert agent.handle_message.await_count == 2


def test_invalid_save_before_writes(monkeypatch):
    from interfaces import setup_server
    from unittest.mock import Mock
    writer = Mock()
    monkeypatch.setattr(setup_server, "_write_dotenv", writer)
    app = FastAPI()
    app.include_router(setup_server.create_setup_router())
    override = dict(model_provider="openai", model_name="o3", temperature=.2)
    with TestClient(app) as client:
        response = client.post("/setup/config", json={
            "env": {}, "agent_config": {"agents": {"pal": {"model_override": override}}},
        })
        assert response.status_code == 400
        assert "Step 2" in response.json()["error"]
    writer.assert_not_called()
