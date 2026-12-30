import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core import initiative, persona
from core.memory_curator import MemoryCuratorAgent
from core.tools import ToolRegistry
from memory import board, board_memory as bm


@pytest.fixture
def topic(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENPALAI_DATA_DIR", str(tmp_path))
    return board.execute(dict(action="create", title="Garden", text="@Iris plant tomatoes"))["id"]


def test_seen_and_resolved(topic):
    def state():
        return bm.awareness("iris", "Iris")[0]

    assert state()["new_thread"] and state()["mentioned"]
    board.execute(dict(action="read", id=topic), "agent:iris")
    assert not state()["unread"]
    assert bm.awareness("bob", "Bob")[0]["unread"]
    board.execute(dict(action="edit", id=topic, text="Updated"))
    board.execute(dict(action="create", thread_id=topic, text="ok"), "agent:iris", "Iris")
    assert state()["participated"] and state()["unread"] == 1
    board.execute(dict(action="resolve", id=topic, resolved=True))
    assert not state()["open"] and not bm.awareness("iris", "Iris", scheduled=True)
    board.execute(dict(action="resolve", id=topic, resolved=False))
    assert state()["open"]


@pytest.mark.asyncio
async def test_digest_sources_and_races(topic):
    curator = MemoryCuratorAgent(None)
    def output(source):
        return json.dumps({"changes": [{"action":"add", "text":"Plant tomatoes", "sources":[source]}]})
    curator.run = AsyncMock(return_value=output(99))
    await bm.consolidate(curator)
    assert topic in bm._pending()
    curator.run.return_value = output(topic)
    await bm.consolidate(curator)
    assert bm.matches(None, "garden")[0]["notes"][0]["sources"] == [topic]
    reply = board.execute(dict(action="create", thread_id=topic, text="Quick question"))["id"]
    assert not bm.matches(None, "garden")[0]["notes"]
    await bm.consolidate(curator)
    board.execute(dict(action="delete", id=reply))
    assert not bm.matches(None, "garden")[0]["notes"]

    async def edit_during_call(*args, **kwargs):
        board.execute(dict(action="edit", id=topic, text="Forget tomatoes"))
        return output(topic)
    curator.run.side_effect = edit_during_call
    await bm.consolidate(curator)
    assert not bm.matches(None, "garden")[0]["notes"]


def test_vector_revision_validation(topic, tmp_path):
    chromadb = pytest.importorskip("chromadb")
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
    from memory.vector_store import VectorMemoryStore
    from unittest.mock import patch
    vectors = VectorMemoryStore(str(tmp_path))
    # Exercise Chroma filtering and distance results without downloading weights.
    with patch.object(DefaultEmbeddingFunction, "__call__", lambda self, input: [[1.,0.] for _ in input]):
        bm.index_batch(vectors)
        assert bm.matches(vectors, "vegetables")[0]["post"] == topic
        vectors.board_collection().delete(where={"post": topic})
        bm.reconcile(vectors)
        bm.index_batch(vectors)
        assert bm.matches(vectors, "vegetables")[0]["post"] == topic
        board.execute(dict(action="edit", id=topic, text="New plan"))
        assert not bm.matches(vectors, "vegetables")
        bm.index_batch(vectors)
        assert "New plan" in bm.matches(vectors, "vegetables")[0]["excerpt"]
        board.execute(dict(action="delete", id=topic))
        assert not bm.matches(vectors, "vegetables")
        bm.index_batch(vectors)
        assert vectors.board_collection().count() == 0


@pytest.mark.asyncio
async def test_board_destination(topic, tmp_path, monkeypatch):
    cfg = persona._legacy_to_registry({"agents": {"iris": {"agent_name": "Iris",
        "initiative": {"board": True, "start":0, "end":24, "daily":3}}}})
    monkeypatch.setattr(initiative, "get_agent_config", lambda: cfg)
    agent = SimpleNamespace(initiate=AsyncMock(), last_interaction={})
    engine = initiative.Initiative(tmp_path / "state", agent, AsyncMock())
    key, comp, row = next(engine.targets())
    assert key == "iris:board"

    async def step():
        row["next"] = 0
        assert engine.due(key, comp["initiative"], row)
        await engine.turn(key, comp, row)

    agent.initiate.return_value = json.dumps(dict(action="post", thread_id=topic, value="Try basil"))
    await step()
    assert board.execute(dict(action="list", thread_id=topic))["items"][0]["actor"] == "agent:iris"
    assert "tomatoes" not in json.dumps(row)
    agent.initiate.return_value = json.dumps(dict(action="post", title="Next year", value="Rotate crops"))
    await step()
    assert len(bm.awareness("iris", "Iris")) == 2

    async def close(*args, **kwargs):
        board.execute(dict(action="resolve", id=topic, resolved=True))
        return json.dumps(dict(action="post", thread_id=topic, value="Cancel me"))
    agent.initiate.side_effect = close
    await step()
    assert row["count"] == 2 and not row["pending"]
    assert not board.execute(dict(action="list", query="Cancel me"))["items"]

    async def revoke(*args, **kwargs):
        comp["tools"]["message_board"] = False
        return json.dumps(dict(action="post", title="Revoked", value="Cancel me"))
    agent.initiate.side_effect = revoke
    await step()
    assert not list(engine.targets())
    assert not board.execute(dict(action="list", query="Cancel me"))["items"]


@pytest.mark.asyncio
async def test_chat_recall_and_scope(topic, tmp_path, monkeypatch):
    from core.agent import AgentCore
    from core.rate_limiter import RateLimiter
    from memory.file_store import FileMemoryStore
    from memory.session_index import SessionIndex

    cfg = persona._legacy_to_registry({"agents": {"iris": {"agent_name": "Iris"}}})
    monkeypatch.setattr(persona, "_agent_config_cache", cfg)
    settings = SimpleNamespace(memory_dir=str(tmp_path), proactive_recall="adaptive")
    tools = ToolRegistry(settings, SessionIndex(tmp_path / "sessions.db"))
    agent = AgentCore(SimpleNamespace(create_simple=AsyncMock(return_value="sufficient")),
                      FileMemoryStore(str(tmp_path), 20), tools, RateLimiter(10, 1), settings)
    loop = AsyncMock(return_value=("OK", [{"role":"assistant", "content":"OK"}]))
    monkeypatch.setattr(agent, "_run_tool_loop", loop)
    monkeypatch.setattr(agent, "_append_stm_entry", AsyncMock())
    for channel, mode, access in [("direct", "adaptive", True), ("quiet", "off", False),
                                  ("command_group_5", "always", False)]:
        settings.proactive_recall = mode
        ctx = persona.MessageContext("command", "user", channel, "Owner", "iris")
        loop.reset_mock()
        await agent.handle_message("What about the garden?", ctx)
        blocks = loop.await_args.args[1]
        assert ("plant tomatoes" in json.dumps(blocks)) == access
        assert (ctx.evidence.get(f"board:{topic}") == "home") == access
        assert ("recent discussions" in json.dumps(blocks)) == (channel != "command_group_5")


def test_private_only(topic, monkeypatch):
    cfg = persona._legacy_to_registry({"agents":{"iris":{}}})
    monkeypatch.setattr(persona, "_agent_config_cache", cfg)
    tools = ToolRegistry(SimpleNamespace())
    for platform, channel, expected in [("command","chat",True), ("command","command_group_1",False),
                                         ("discord","chat",False), ("sl","chat",False)]:
        ctx = persona.MessageContext(platform, "user", channel, "Owner", "iris")
        assert ("message_board" in {s["name"] for s in tools.get_definitions(ctx)}) == expected
