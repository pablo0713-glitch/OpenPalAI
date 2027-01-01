import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from core import persona
from core.agent import AgentCore
from core.rate_limiter import RateLimiter
from core.tools import ToolRegistry
from core.tool_handlers import notes
from interfaces import community_center as command, setup_server as setup
from memory.file_store import FileMemoryStore
from memory.session_index import SessionIndex
from memory.vector_store import VectorMemoryStore, _safe_id


@pytest.fixture
def registry(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORY_DIR", str(tmp_path / "memory"))
    for module in (setup, persona):
        for key, path in {
            "_DATA_DIR": ".", "_AGENTS_DIR": "agents", "_IDENTITY_DIR": "identity",
            "_CONFIG_PATH": "agent_config.json", "_AGENT_CONFIG_PATH": "agent_config.json",
            "_MEMORY_AGENTS_DIR": "memory/agents", "_NOTES_DIR": "notes",
            "_ENV_PATH": ".env", "_PERSON_MAP_PATH": "person_map.json",
        }.items():
            if hasattr(module, key):
                monkeypatch.setattr(module, key, tmp_path / path)
    monkeypatch.setattr(persona, "_agent_config_cache", None)
    cfg = {"default_agent_id": "alice", "agents": {
        name: {"agent_name": name} for name in ("alice", "bob", "cara")
    }}
    setup._CONFIG_PATH.write_text(json.dumps(cfg))
    return persona.get_agent_config()


def test_disabled_and_missing(registry):
    for companion in registry["agents"].values():
        companion["platform_bindings"]["command"]["enabled"] = False
    assert not persona.resolve_platform_agent_id("command")
    assert not persona.list_companion_agents("command", selectable_only=True)
    with pytest.raises(ValueError):
        persona.get_companion_agent("missing")


@pytest.mark.asyncio
async def test_notes_and_legacy_owner(tmp_path, registry):
    base = str(tmp_path / "notes")
    contexts = [persona.MessageContext("command", "u", "c", "Owner", aid, person_id="owner")
                for aid in registry["agents"]]
    legacy = tmp_path / "notes/u"
    legacy.mkdir(parents=True)
    (legacy / "original.txt").write_text("old")
    registry["default_agent_id"] = "bob"
    for ctx in contexts:
        await notes.handle_note_write({"title": "todo", "content": ctx.agent_id}, ctx, base)
    for ctx in contexts:
        assert (await notes.handle_note_read({"title": "todo"}, ctx, base)).endswith(ctx.agent_id)
        assert ("original" in await notes.handle_note_list({}, ctx, base)) == (ctx.agent_id == "alice")


@pytest.mark.asyncio
async def test_history_and_archive(tmp_path, registry):
    store = FileMemoryStore(str(tmp_path), 10)
    index = SessionIndex(tmp_path / "sessions.db")
    for aid in registry["agents"]:
        await store.append_turn("u", "c", "command", "user", aid, agent_id=aid)
        await index.index_turn("u", "c", "command", "user", "marker " + aid, "2026-01-01", agent_id=aid)
    for aid in registry["agents"]:
        history = await store.get_history("u", "c", agent_id=aid)
        assert [turn["content"] for turn in history] == [aid]
        assert [r["agent_id"] for r in await index.search("marker", agent_id=aid)] == [aid]


class FakeAgent:
    def __init__(self):
        self.prompts = []

    def allow_request(self, user):
        return True

    async def handle_message(self, text, context, **kwargs):
        self.prompts.append((context.agent_id, text))
        await asyncio.sleep(0.01)
        return SimpleNamespace(text="ok")


@pytest.mark.asyncio
async def test_group_concurrency_and_membership(tmp_path, registry):
    agent = FakeAgent()
    members = list(registry["agents"].values())

    async def send(text, audience):
        return await command._orchestrate_group_chat(
            agent, text, audience, "Owner", "u", "c", groups_dir=tmp_path
        )

    await asyncio.gather(send("one", members[:2]), send("two", members[:2]))
    path = command._group_path("u", "c", tmp_path)
    assert len(command._load_group(path)[0]) == 6
    await send("hello", members)
    await send("private", members[:2])
    await send("welcome back", members)
    prompts = " ".join(text for aid, text in agent.prompts if aid == "cara")
    assert "hello" in prompts and "welcome back" in prompts
    assert all(word not in prompts for word in ("one", "two", "private"))


def test_direct_self_activity_and_stale_setup(tmp_path, registry, monkeypatch):
    from fastapi.testclient import TestClient
    from interfaces import activity

    monkeypatch.setenv("OPENPALAI_DATA_DIR", str(tmp_path))
    cfg = registry["agents"]["alice"]["tools"]
    cfg.update(growth="direct", journal=False)
    tools = ToolRegistry(SimpleNamespace())
    agent = SimpleNamespace(_tools=tools)
    app = FastAPI()
    activity.install_activity(app, agent, None, None)
    app.include_router(setup.create_setup_router())
    ctx = persona.MessageContext("command", "u", "c", "Owner", "alice")
    thought = "I prefer drawing with charcoal."
    with TestClient(app) as client:
        def update(**args):
            return client.portal.call(tools.dispatch, "update_self", args, ctx, [])

        ctx.turn_tools = tools.get_definitions(ctx)
        names = {item["name"] for item in ctx.turn_tools}
        assert "update_self" in names and names.isdisjoint({"journal", "propose_self"})
        for platform, channel in [("command", "command_group_room"), ("discord", "dm")]:
            other = persona.MessageContext(platform, "u", channel, "Owner", "alice", direct_message=True)
            assert "update_self" not in {item["name"] for item in tools.get_definitions(other)}
        assert "unchanged" in update(text="x" * 401)
        assert "Updated" in update(text=thought)
        assert "unchanged" in update(text=thought)
        assert "unchanged" in update(text="Changed", replace="missing")
        assert thought in persona.build_system_prompt_blocks(ctx, {})[0]["text"]
        assert thought not in persona._load_identity_files("bob")
        config = client.get("/setup/config").json()["agent_config"]
        identity = config["agents"]["alice"]["identity"]
        assert identity["self_md"] == thought
        identity.update(self_base="", self_md="")
        assert client.post("/setup/config", json={"env": {}, "agent_config": config}).status_code == 409
        assert "Updated" in update(text="I prefer ink.", replace=thought)
        assert "I prefer ink." in persona._load_identity_files("alice")
        cfg["growth"] = True
        assert "unavailable" in update(text="No longer enabled.")
    with TestClient(app) as client:
        rows = client.get("/command/activity").json()
        row = next(item for item in rows if item["id"] == "alice:self.md")
        assert row["events_only"] and len(row["events"]) == 2
        assert "charcoal" not in str(rows) and "prefer ink" not in str(rows)
        assert "Companion updated self.md" in str(row)


@pytest.mark.asyncio
async def test_setup_unopenable_journal(tmp_path, registry, monkeypatch, caplog):
    from core.tool_handlers.journal import _journal_path

    monkeypatch.setenv("OPENPALAI_DATA_DIR", str(tmp_path))
    # A directory at the database path exists but SQLite cannot open it.
    _journal_path("alice").mkdir(parents=True)
    app = FastAPI()
    app.include_router(setup.create_setup_router())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        result = await client.get("/setup/config")
    assert result.status_code == 200
    config = result.json()["agent_config"]
    assert config["identity"]["proposal"] is None
    assert "self_md" in config["agents"]["alice"]["identity"]
    assert "identity" in config["agents"]["bob"]
    assert "journal proposal for alice" in caplog.text


@pytest.mark.asyncio
async def test_reviewed_self(tmp_path, registry, monkeypatch):
    monkeypatch.setenv("OPENPALAI_DATA_DIR", str(tmp_path))
    tools = ToolRegistry(SimpleNamespace())
    ctx = persona.MessageContext("command", "u", "c", "Owner", "alice")
    config = registry["agents"]["alice"]["tools"]
    assert "propose_self" not in {t["name"] for t in tools.get_definitions(ctx)}
    config["growth"] = True
    ctx.turn_tools = tools.get_definitions(ctx)
    journal = await tools.dispatch("journal", {"action": "create", "text": "PRIVATE ENTRY"}, ctx, [])
    args = {"journal_id": json.loads(journal)["id"], "text": "I enjoy writing ballads."}
    group = persona.MessageContext("command", "u", "command_group_room", "Owner", "alice")
    for other in (group, persona.MessageContext("discord", "u", "dm", "Owner", "alice", direct_message=True)):
        assert "unavailable" in await tools.dispatch("propose_self", args, other, [])
    config["journal"] = False
    assert "unavailable" in await tools.dispatch("propose_self", args, ctx, [])
    config["journal"] = True
    assert "unavailable" in await tools.dispatch("propose_self", dict(args, journal_id="absent"), ctx, [])
    assert "Proposed" in await tools.dispatch("propose_self", args, ctx, [])
    assert "already" in await tools.dispatch("propose_self", dict(args, text="Overwrite"), ctx, [])
    app = FastAPI()
    app.include_router(setup.create_setup_router())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        result = await client.get("/setup/config")
        assert "PRIVATE ENTRY" not in result.text
        agents = result.json()["agent_config"]["agents"]
        assert not agents["bob"]["identity"]["proposal"]
        identity = agents["alice"]["identity"]
        assert identity["proposal"]["text"] == args["text"]
        assert args["text"] not in persona.build_system_prompt_blocks(group, {})[0]["text"]
        identity.update(persona_md="Quiet poet", user_md="PRIVATE OWNER", self_md=args["text"],
                        resolved_id=identity["proposal"]["id"])
        payload = {"env": {}, "agent_config": {"agents": agents, "default_agent_id": "alice"}}
        saved = await client.post("/setup/config", json=payload)
        assert saved.is_success, saved.text
        assert not (await client.get("/setup/config")).json()["agent_config"]["agents"]["alice"]["identity"]["proposal"]
        text = persona.build_system_prompt_blocks(group, {})[0]["text"]
        assert text.count(args["text"]) == 1 and "Quiet poet" in text and "PRIVATE" not in text
        assert persona._FRAMEWORK in text
        assert "PRIVATE OWNER" in persona.build_system_prompt_blocks(ctx, {})[0]["text"]
        assert "ballads" not in persona._load_identity_files("bob")
        identity["self_md"] = ""
        assert (await client.post("/setup/config", json=payload)).is_success
        assert "ballads" not in persona._load_identity_files("alice")


@pytest.mark.asyncio
async def test_routes_and_retirement(tmp_path, registry):
    archive = SessionIndex(tmp_path / "memory/sessions.db")
    await archive.index_turn("u", "c", "command", "user", "old", "2026-01-01", agent_id="past")
    app = FastAPI()
    agent = FakeAgent()
    settings = SimpleNamespace(library_dir=tmp_path, memory_dir=tmp_path)
    app.include_router(command.create_community_center_router(agent, settings))
    app.include_router(setup.create_setup_router())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for route, key, ids in [("chat", "agent_id", "gone"), ("group-chat", "agent_ids", "gone"),
                                ("group-chat", "agent_ids", "bob,gone"), ("group-chat", "agent_ids", "")]:
            response = await client.post("/command/" + route, data={key: ids, "message": "secret"})
            assert response.status_code == 409
        assert not agent.prompts
        assert (await client.delete("/setup/companion/alice")).is_success
        persona.reload_agent_config()
        assert persona.get_legacy_agent_id() == "alice"
        assert persona.get_default_agent_id() != "alice"
        stale = await client.post("/setup/config", json={"env": {}, "agent_config": registry})
        assert stale.status_code == 409
        response = await client.post("/setup/companion", json={"agent_name": "Alice"})
        assert response.json()["id"] == "alice-2"
        assert "alice" in persona.get_agent_config()["retired_agent_ids"]
        assert "past" in persona.get_agent_config()["retired_agent_ids"]


@pytest.mark.asyncio
async def test_dispatch_rechecks_permissions(tmp_path, registry):
    registry["agents"]["bob"]["tools"]["notes"] = False
    tools = ToolRegistry(SimpleNamespace(notes_dir=str(tmp_path)))
    ctx = persona.MessageContext("command", "u", "c", "Owner", "bob")
    result = await tools.dispatch("note_write", {"title": "todo", "content": "text"}, ctx, [])
    assert "unavailable" in result
    assert not list(tmp_path.rglob("*.txt"))


@pytest.mark.asyncio
async def test_guide_discovery_and_retrieval(tmp_path, registry, monkeypatch):
    from core.librarian_agent import LibrarianAgent
    from memory.library_store import LibraryStore

    settings = SimpleNamespace(memory_dir=str(tmp_path), proactive_recall=False)
    library = LibraryStore(str(tmp_path))
    tools = ToolRegistry(settings, librarian_agent=LibrarianAgent(None, library))
    agent = AgentCore(None, FileMemoryStore(str(tmp_path), 20), tools,
                      RateLimiter(10, 1), settings, library_store=library)
    prompts = {}

    async def respond(messages, blocks, ctx, queue, adapter, usage):
        prompts[ctx.agent_id] = blocks
        return "hello", [{"role": "assistant", "content": "hello"}]

    async def skip_summary(*args, **kwargs):
        pass

    monkeypatch.setattr(agent, "_run_tool_loop", respond)
    monkeypatch.setattr(agent, "_append_stm_entry", skip_summary)
    registry["agents"]["bob"]["tools"]["library"] = False
    for name, tags, platforms in [
        ("guide", '["voice","openpalai-guide"]', "[]"),
        ("personal", "[]", "[]"),
        ("elsewhere", '["openpalai-guide"]', '["discord"]'),
    ]:
        (tmp_path / f"{name}.md").write_text(
            f"---\ntitle: SECRET_TITLE\ntags: {tags}\nplatforms: {platforms}\n---\nFULL_BODY")
    for aid in ("alice", "bob"):
        ctx = persona.MessageContext("command", "u", "c", "Owner", aid)
        await agent.handle_message("Hello", ctx)
        text = "\n".join(b["text"] for b in prompts[aid])
        assert ("guide voice" in text) == (aid == "alice")
        assert "guide voice" not in prompts[aid][0]["text"]
        assert all(s not in text for s in ("SECRET_TITLE", "FULL_BODY", "elsewhere"))
        result = await tools.dispatch("library_lookup", {"module_id": "guide"}, ctx, [])
        assert ("FULL_BODY" in result) == (aid == "alice")
    assert not library.guide_directory([], [{"name": "library_lookup"}])


@pytest.mark.asyncio
async def test_direct_turns_and_diagnostics(tmp_path, registry, monkeypatch):
    settings = SimpleNamespace(memory_dir=str(tmp_path), proactive_recall=False)
    store = FileMemoryStore(str(tmp_path), 20)
    agent = AgentCore(None, store, ToolRegistry(settings), RateLimiter(10, 1), settings)

    async def respond(messages, blocks, ctx, queue, adapter, usage):
        await asyncio.sleep(0.01)
        reply = ctx.agent_id + " reply"
        return reply, [{"role": "assistant", "content": reply}]

    async def skip_summary(*args, **kwargs):
        pass

    monkeypatch.setattr(agent, "_run_tool_loop", respond)
    monkeypatch.setattr(agent, "_append_stm_entry", skip_summary)
    await asyncio.gather(*(
        agent.handle_message(text, persona.MessageContext("command", "u", "c", "Owner", aid))
        for aid, text in [("alice", "one"), ("alice", "two"), ("bob", "other")]
    ))
    assert len(agent.all_tracked_users()) == 2
    turns = await store.get_history("u", "c", agent_id="alice")
    assert [t["content"] for t in turns] == ["one", "alice reply", "two", "alice reply"]
    exchange = agent.get_last_exchange("bob / u / c")
    assert exchange["user_message"] == "other"
    assert "Current capabilities in command" in exchange["system_prompt"]
    assert len(exchange["messages"]) == 1


@pytest.mark.asyncio
async def test_vector_namespace(tmp_path, monkeypatch):
    assert _safe_id("éva::owner") != _safe_id("èva::owner")
    assert _safe_id("a" * 80 + "1") != _safe_id("a" * 80 + "2")
    # A forced collection collision tests the metadata filter independently.
    import chromadb
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
    monkeypatch.setattr(DefaultEmbeddingFunction, "__call__", lambda self, input: [[1., 0.] for _ in input])
    store = VectorMemoryStore(str(tmp_path))
    collection = chromadb.EphemeralClient().get_or_create_collection("test_isolation")
    monkeypatch.setattr(store, "_get_collection", lambda namespace: collection)
    for i, aid in enumerate(("alice", "bob")):
        await store.add_turn(aid + "::u", i, aid, {"importance": 0.8})
    hits = await store.semantic_search("alice::u", "question", importance_threshold=0.5)
    assert [hit["content"] for hit in hits] == ["alice"]


@pytest.mark.asyncio
async def test_startup_rebuild_is_repeatable(tmp_path, registry, monkeypatch):
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
    from main import _backfill_vector_store

    monkeypatch.setattr(DefaultEmbeddingFunction, "__call__", lambda self, input: [[1., 0.] for _ in input])
    index = SessionIndex(tmp_path / "sessions.db")
    vectors = VectorMemoryStore(str(tmp_path))
    people = SimpleNamespace(get_person_id=lambda uid: "owner")
    for aid in ("alice", "bob", "retired"):
        await index.index_turn("u", "c", "command", "user", aid, "2026-01-01", agent_id=aid)
    for _ in range(2):
        await _backfill_vector_store(index, vectors, people)
    for aid in ("alice", "bob"):
        hits = await vectors.semantic_search(aid + "::owner", "question")
        assert [hit["content"] for hit in hits] == [aid]
    assert not await vectors.has_document("retired::owner", 3)


@pytest.mark.asyncio
async def test_brain_runtime_and_privacy(tmp_path, registry, monkeypatch):
    from core.initiative import Initiative
    from core.companion_status import snapshot, prompt

    monkeypatch.setenv("OPENPALAI_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VOICE_ENABLED", "true")
    monkeypatch.setenv("VOICE_API_KEY", "never-display-this")
    registry["agents"]["alice"]["initiative"] = {
        "command": True, "hol": True, "listen": True, "speak": True, "start": 0, "end": 24,
        "join_dance": True, "visit_speech_limit": 1, "coordinate": True,
        "command_quiet": 0, "vision_mode": "visual", "visual_navigation": True,
    }
    settings = SimpleNamespace(memory_dir=str(tmp_path), library_dir=str(tmp_path))
    agent = AgentCore(None, None, ToolRegistry(settings), None, settings)
    engine = Initiative(tmp_path / "initiative.json", agent, None)
    agent.initiative_engine = engine
    agent.initiative_task = asyncio.current_task()
    agent.initiative_state = engine.state
    engine.state["alice:hol"] = dict(visiting=True, key="never-display-this",
                                     visit_usage={"speech": 1}, goal="private-goal")
    app = FastAPI()
    app.include_router(command.create_community_center_router(agent, settings))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/command/brain?agent_id=alice&recording=injection&speech=Manual")
        assert response.status_code == 200
        assert all(x not in response.text for x in ("injection", "never-display-this", "private-goal"))
        rows = {row["name"]: row for row in response.json()["rows"]}
        assert rows["Start a private chat"]["state"] == "Waiting for chat"
        assert rows["Public speech"]["state"] == "Unavailable"
        assert rows["Dance"]["state"] == "Allowed"
        assert "say" not in rows["Next decision"]["detail"]
        assert "view_stats" not in engine.state["alice:hol"]
        engine.state["alice:hol"].update(connect_failures=1, refresh_world=True)
        assert "Recovering" in (await client.get("/command/brain?agent_id=alice")).text
        assert rows["Transcription service"]["state"] == "Configured"
        assert rows["Spoken replies"]["state"] == "Manual"
        assert rows["Images, memes and GIFs"]["state"] == "Empty"
        assert rows["Emoji reaction"]["state"] == "Available"
        assert rows["web_search"]["state"] == "Needs setup"
        assert (await client.get("/command/brain?agent_id=missing")).status_code == 409
        assert "Visiting" not in (await client.get("/command/brain?agent_id=bob")).text
        engine.state["alice:hol"]["paused"] = True
        assert "Paused" in (await client.get("/command/brain?agent_id=alice")).text
    ctx = persona.MessageContext("discord", "u", "c", "Guest", "alice", guild_id=1)
    text = prompt(ctx, await snapshot(agent, ctx, agent._tools.get_definitions(ctx)))
    assert "Public speech" not in text and "Transcription" not in text and "Emoji reaction" in text
