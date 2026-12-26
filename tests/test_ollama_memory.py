"""Synthetic Ollama HTTP exchanges. No model, network, or owner data required."""
import asyncio
import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from openai import AsyncOpenAI

from config.settings import load_settings
from core.memory_curator import MemoryCuratorAgent
from core.memory_output import ollama_options
from core.model_adapter import make_adapter
from core.model_scheduler import ModelScheduler
from memory.consolidator import MemoryConsolidator, _retry_seconds
from memory.person_map import PersonMap
from memory.proposals import parse_changes
from memory.session_index import SessionIndex


@pytest.mark.asyncio
async def test_ollama_wire_contract_and_normal_chat(caplog):
    sent = []
    replies = iter([
        ('{"scores":[{"id":1,"score":0.9}]}', "stop"),
        ('{"consolidate":true}', "stop"),
        ('{"changes":[]}', "stop"),
        ('{"changes":[]}', "length"),
        ("<think>private</think>", "stop"),
        ("sufficient", "stop"),
        ("Hello", "stop"),
    ])

    def respond(request):
        sent.append(json.loads(request.content))
        text, finish = next(replies)
        return httpx.Response(200, json={"id": "test", "created": 0, "model": sent[-1]["model"],
            "object": "chat.completion", "choices": [{"index": 0, "finish_reason": finish,
            "message": {"role": "assistant", "content": text}}]})

    url = "http://ollama.test/v1"
    settings = SimpleNamespace(model_provider="ollama", ollama_base_url=url, ollama_model="gemma4:12b")
    writer = make_adapter(settings)
    scorer = make_adapter(settings, model_name="qwen3.5:9b")
    caplog.set_level(logging.INFO, logger="core.model_adapter")
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        for adapter in (writer, scorer):
            await adapter.adapter._client.close()
            adapter.adapter._client = AsyncOpenAI(api_key="test", base_url=url, http_client=http)
        curator = MemoryCuratorAgent(scorer)
        assert await curator.score_turns([dict(id=1, role="user", content="private")]) == {1: .9}
        assert await curator.should_consolidate("private", "")
        args = dict(system="private", messages=[], max_tokens=4096)
        assert await writer.create_simple(purpose="consolidation", **args) == '{"changes":[]}'
        for reason in ["Truncated", "Empty"]:
            with pytest.raises(ValueError, match=reason):
                await writer.create_simple(purpose="consolidation", **args)
        assert await writer.create_simple(**args) == "sufficient"
        assert (await writer.create(**args, tools=[], tool_choice={"type": "none"})).text == "Hello"
    assert len(sent) == 7
    for body, key in zip(sent[:3], ["scores", "consolidate", "changes"]):
        assert body["reasoning_effort"] == "none"
        assert body["response_format"]["type"] == "json_schema"
        assert body["response_format"]["json_schema"]["schema"]["required"] == [key]
    for body in sent[-2:]:
        assert "reasoning_effort" not in body and "response_format" not in body
    assert "private" not in caplog.text


def test_settings_and_unknown_model(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MEMORY_JSON", "false")
    monkeypatch.setenv("LOCAL_BACKGROUND_TIMEOUT", "300")
    monkeypatch.setenv("LOCAL_SUPPORT_TIMEOUT", "30")
    adapter = make_adapter(load_settings())
    assert not adapter.adapter.ollama_structured
    assert (adapter.background_timeout, adapter.support_timeout) == (300, 30)
    assert "reasoning_effort" not in ollama_options("unknown", "curator")
    assert ollama_options("gemma4:12b", "stm") == {}


@pytest.mark.asyncio
async def test_gate_timeout_releases_slot():
    scheduler = ModelScheduler(True)
    with pytest.raises(TimeoutError):
        await scheduler.run("ollama", "test", "curator_gate", asyncio.Event().wait, {},
                            background_timeout=.01)
    assert scheduler.active == 0 and scheduler.background is None


def test_strict_fenced_output_and_retry_cap():
    assert parse_changes('```json\n{"changes":[]}\n```', {}, {}) == []
    for raw in ['preface {"changes":[]}', '```json\n{"changes":[]}', '{"changes":[]} {}',
                '```json\n{"changes":[{"action":"add","text":"bad","sources":[99]}]}\n```']:
        with pytest.raises(ValueError):
            parse_changes(raw, {}, {})
    assert [_retry_seconds(n) for n in range(6)] == [60, 120, 240, 480, 900, 900]
    assert _retry_seconds(5, 1200) == 1200


@pytest.mark.asyncio
async def test_scoring_backoff_is_per_row_and_survives_restart(tmp_path):
    path = tmp_path / "sessions.db"
    index = SessionIndex(path)
    curator = AsyncMock()
    curator.score_turns.return_value = {}
    worker = MemoryConsolidator(AsyncMock(), None, PersonMap({}), str(tmp_path),
                                curator=curator, session_index=index)
    with patch("memory.consolidator.time.time", return_value=1000):
        await index.index_turn("alex", "chat", "command", "user", "one", "2026", agent_id="pal")
        await worker._score_round()
    with patch("memory.consolidator.time.time", return_value=1060):
        await index.index_turn("alex", "chat", "command", "user", "two", "2026", agent_id="pal")
        await worker._score_round()
    index = SessionIndex(path)
    assert [r["content"] for r in await index.get_unscored_turns("alex", agent_id="pal", due=1120)] == ["two"]
    assert len(await index.get_unscored_turns("alex", agent_id="pal", due=1180)) == 2
