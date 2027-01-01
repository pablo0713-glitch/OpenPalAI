import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase

from core.persona import MessageContext
from memory.file_store import FileMemoryStore
from memory.session_index import SessionIndex


class AudienceTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "sessions.db"
        self.index = SessionIndex(self.path)

    async def test_hybrid_ranking_scope_and_fallback(self):
        from unittest.mock import AsyncMock
        from core.tool_handlers.session_search import search_context

        ctx = MessageContext("command", "u", "chat", "River", "pal", vector_sources=("old",))
        async def add(text, user="u"):
            return await self.index.index_turn(user, "chat", "command", "user", text,
                                               "2026-01-02", "River", "pal", audience="private")

        first = await add("Marlowe won")
        second = await add("Marlowe played chess in the park")
        hidden = await add("unrelated secret", "other")
        vectors = AsyncMock()
        vectors.semantic_search.return_value = [
            dict(id=str(hidden), distance=0.01, content="secret"),
            dict(id=str(second), distance=0.19, content="stale"),
            dict(id="999999", distance=0.20, content="deleted"),
        ]
        fused = await search_context("Marlowe", 2, ctx, self.index, vectors=vectors)
        self.assertLess(fused.index(f"#{second} "), fused.index(f"#{first} "))
        self.assertEqual(fused.count(f"#{second} "), 1)
        self.assertIn("River · user", fused)
        self.assertIn("2026-01-02", fused)
        for forbidden in ("secret", "stale", "deleted"):
            self.assertNotIn(forbidden, fused)
        self.assertIn("chess", await search_context("board game", 2, ctx, self.index, vectors=vectors))
        vectors.semantic_search.return_value = [dict(id=str(first), distance=0.93)]
        self.assertEqual(await search_context("volcano", 2, ctx, self.index, vectors=vectors), "")
        vectors.semantic_search.side_effect = TimeoutError()
        for store in (vectors, None):
            self.assertIn("won", await search_context("Marlowe", 2, ctx, self.index, vectors=store))
            self.assertEqual(await search_context("volcano", 2, ctx, self.index, vectors=store), "")

    async def test_dated_correction_neighbors_and_prompt_budget(self):
        from core.tool_handlers.session_search import search_context
        ctx = MessageContext("command", "u", "chat", "River", "pal")
        async def add(key, text, revision="u", role="user", stamp="2026-01-01T00:01:00Z"):
            await self.index.record_event(event_id=key, user_id="u", channel_id="chat",
                platform="command", role=role, content=text, timestamp=stamp, display_name="River",
                agent_id="pal", audience="private", history_key=revision)
        await add("past", "My address was Oak", stamp="2025-01-01T00:00:00Z")
        await add("change", "My address changed to Pine")
        await add("hidden", "old revision", revision="prior")
        await add("ack", "I updated it", role="assistant")
        await add("current", "current question")
        result = await search_context("address", 5, ctx, self.index, exclude_event="current")
        for term in ("2025-01-01", "2026-01-01", "Oak", "Pine", "assistant", "updated"):
            self.assertIn(term, result)
        self.assertNotIn("old revision", result)
        ctx.user_sources_only = True
        restricted = await search_context("address", 5, ctx, self.index, exclude_event="current")
        self.assertNotIn("updated", restricted)
        self.assertNotIn("current question", restricted)
        for i in range(12):
            await add(str(i), "garden " + "a"*900)
        result = await search_context("garden", 10, ctx, self.index)
        self.assertIn("garden", result)
        self.assertLessEqual(len(result), 2000)

    def test_interface_matrix(self):
        for platform, channel, kwargs, audience in [
            ("command", "command_chat_x", {}, "private"),
            ("command", "command_group_y", {}, "group:command_group_y"),
            ("discord", "dm", {"direct_message": True}, "private"),
            ("discord", "room", {"guild_id": 4, "direct_message": True}, "guild:4:room"),
            ("discord", "unknown", {}, ""),
            ("sl", "sl_im_x", {"direct_message": True}, "private"),
            ("sl", "sl_0", {}, ""),
        ]:
            ctx = MessageContext(platform, "uid", channel, "River", "pal", **kwargs)
            self.assertEqual(ctx.audience, audience)

    async def test_legacy_migration_preserves_ambiguous_rows_as_unknown(self):
        for platform, channel in [("command", "command_chat_a"), ("command", "command_group_a"),
                                  ("discord", "discord_1"), ("sl", "sl_0")]:
            await self.index.index_turn("u", channel, platform, "user", "old", "2026")
        with sqlite3.connect(self.path) as db:
            db.execute("ALTER TABLE sessions DROP COLUMN audience")
        for _ in range(2):
            await SessionIndex(self.path)._ensure_ready()
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT audience FROM sessions ORDER BY id").fetchall(),
                             [("private",), ("",), ("",), ("",)])

    async def test_durable_index_records_direct_message_scope(self):
        store = FileMemoryStore(str(self.root), 10, self.index)
        await store.append_turn("discord_1", "dm", "discord", "user", "orchid", "River",
                                         agent_id="pal", person_id="Alex", audience="private")
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT audience FROM sessions").fetchone(), ("private",))

    async def test_filters_precede_ranking_and_tool_inputs_cannot_widen_scope(self):
        from core.tool_handlers.session_query import handle_session_query
        from core.tool_handlers.session_search import handle_session_search

        ctx = MessageContext("discord", "discord_1", "room", "River", "pal", guild_id=4,
                             recall_ids=("discord_1", "command_user_a"))
        for uid, scope, agent in ([("discord_1", "private", "pal")] * 12 + [
            ("discord_2", ctx.audience, "pal"), ("command_user_a", ctx.audience, "pal"),
            ("discord_1", "guild:4:other", "pal"), ("discord_1", "", "pal"),
            ("discord_1", ctx.audience, "different")]):
            await self.index.index_turn(uid, "room", "discord", "user", "orchid hidden", "2026",
                                        "River", agent, audience=scope)
        await self.index.index_turn("discord_1", "room", "discord", "user", "orchid visible", "2026",
                                    "River", "pal", audience=ctx.audience)
        args = dict(query="orchid", mode="turns", limit=1, include_names=["River"],
                    audience="private", user_ids=["discord_2"])
        for handler in (handle_session_query, handle_session_search):
            result = await handler(args, ctx, self.index)
            self.assertIn("visible", result)
            self.assertNotIn("hidden", result)
            unknown = MessageContext("sl", "discord_1", "room", "River", "pal")
            self.assertNotIn("orchid", await handler(args, unknown, self.index))

    async def test_private_command_fact_in_linked_dm(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, Mock, patch
        from core.agent import AgentCore
        from core.model_adapter import ModelResponse, ToolCall
        from core.tools import ToolRegistry
        from memory.person_map import PersonMap

        people = PersonMap({"Alex": ["command_user_a"]}, "Alex")
        await self.index.index_turn("command_user_a", "command_chat_a", "command", "user",
                                    "orchid secret", "2026", "Alex", "pal", audience="private")
        people.change_owner_link("discord_12", True)
        await people.update_names("discord_12", preferred="River")
        settings = SimpleNamespace(memory_dir=str(self.root), proactive_recall=False, max_tokens=200)
        adapter = AsyncMock()
        registry = ToolRegistry(settings, self.index)
        memory = AsyncMock()
        memory.get_history.return_value = []
        memory.get_facts.return_value = {}
        agent = AgentCore(adapter, memory, registry, Mock(), settings, people)
        agent._append_stm_entry = AsyncMock()
        with patch("core.persona.get_agent_config", return_value={}), \
             patch("core.persona.resolve_platform_agent_id", return_value="pal"), \
             patch("core.persona.get_companion_agent", return_value={}), \
             patch("core.persona._load_identity_files", return_value="identity"), \
             patch("core.agent.get_companion_agent", return_value={}), \
             patch("core.agent.get_legacy_agent_id", return_value="pal"), \
             patch("core.agent.get_identity_files_meta", return_value={}), \
             patch("core.agent.get_identity_files_text", return_value={}):
            for linked in (True, False):
                if not linked:
                    people.change_owner_link("discord_12", False)
                ctx = MessageContext("discord", "discord_12", "dm", "R", "pal", direct_message=True)
                adapter.create.side_effect = [
                    ModelResponse("tool_use", "", [ToolCall("1", "session_search", {"query":"orchid"})]),
                    ModelResponse("end_turn", "yes", history_content=[{"type":"text","text":"yes"}]),
                ]
                response = await agent.handle_message("Remember?", ctx)
                self.assertEqual(response.text, "yes")
                last = adapter.create.await_args.kwargs
                self.assertIn("River", str(last["system"]))
                self.assertEqual("orchid secret" in str(last["messages"]).replace("[orchid]", "orchid"), linked)
                self.assertNotIn("Alex", str(last["messages"]))

    async def test_shared_prompts_and_tools_cannot_read_private_material(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, Mock, patch
        from core.agent import AgentCore
        from core.model_adapter import ModelResponse
        from core.tools import ToolRegistry
        from memory.person_map import PersonMap

        secret = "private-crocus-729"
        people = PersonMap({"Alex": ["discord_1", "command_user_a", "sl_1"]}, "Alex")
        settings = SimpleNamespace(memory_dir=str(self.root), notes_dir=str(self.root / "notes"),
                                   proactive_recall=True, max_tokens=200)
        registry = ToolRegistry(settings, self.index)
        adapter = AsyncMock()
        adapter.create.return_value = ModelResponse("end_turn", "ok")
        adapter.create_simple.return_value = "search: crocus"
        store = FileMemoryStore(str(self.root), 10)
        agent = AgentCore(adapter, store, registry, Mock(), settings, people)
        agent._append_stm_entry = AsyncMock()
        owner = self.root / "agents/pal/Alex"
        owner.mkdir(parents=True)
        (owner / "MEMORY.md").write_text(secret)
        (self.root / "user.md").write_text(secret)
        (self.root / "persona.md").write_text("Public companion profile")
        await self.index.index_turn("discord_1", "dm", "discord", "user", secret, "2026",
                                    "River", "pal", audience="private")
        private = MessageContext("discord", "discord_1", "dm", "R", "pal", direct_message=True)
        with patch("core.persona.get_agent_config", return_value={}), \
             patch("core.persona.resolve_platform_agent_id", return_value="pal"), \
             patch("core.persona.get_companion_agent", return_value={"id":"pal"}), \
             patch("core.persona.get_agent_identity_dir", return_value=self.root), \
             patch("core.agent.get_companion_agent", return_value={}), \
             patch("core.agent.get_legacy_agent_id", return_value="pal"):
            await registry.dispatch("note_write", {"title":"garden", "content":secret}, private, [])
            for ctx in (
                MessageContext("discord", "discord_1", "room", "R", "pal", guild_id=7),
                MessageContext("command", "command_user_a", "command_group_g", "A", "pal"),
                MessageContext("sl", "sl_1", "sl_0", "N", "pal"),
            ):
                await store.append_turn(ctx.user_id, ctx.channel_id, ctx.platform, "user",
                                        secret, agent_id="pal")
                await store.upsert_fact(ctx.user_id, "flower", secret, agent_id="pal")
                await agent.handle_message("crocus?", ctx)
                prompt = str(adapter.create.await_args.kwargs)
                self.assertNotIn(secret, prompt)
                self.assertIn("Public companion profile", prompt)
                exchange = agent.get_last_exchange(f"{ctx.agent_id} / {ctx.user_id} / {ctx.channel_id}")
                self.assertIsNotNone(exchange)
                self.assertNotIn(secret, str(exchange))
                for tool, args in (("note_read", {"title":"garden"}),
                                   ("session_query", {"mode":"turns"}),
                                   ("session_search", {"query":"crocus"})):
                    self.assertNotIn(secret, await registry.dispatch(tool, args, ctx, []))
                await registry.dispatch("memory", {"action":"add", "text":"room-only"}, ctx, [])
                self.assertEqual((owner / "MEMORY.md").read_text(), secret)
            agent._append_stm_entry.assert_not_called()
            await agent.handle_message("crocus?", private)
            self.assertIn(secret, str(adapter.create.await_args.kwargs))
            self.assertNotIn("room-only", str(adapter.create.await_args.kwargs))

    async def test_only_private_rows_feed_private_consolidation(self):
        for audience in ("guild:7:room", "", "group:group1", "private"):
            row = await self.index.index_turn("uid", "room", "command", "user", audience or "unknown",
                                              "2026", agent_id="pal", audience=audience)
            await self.index.set_importance(row, 0.9)
        rows = await self.index.get_unconsolidated_high_importance_turns(["uid"], agent_id="pal")
        self.assertEqual([r["content"] for r in rows], ["private"])
        backlog = await self.index.get_users_with_pending_consolidation()
        self.assertEqual(backlog[0]["pending"], 1)

    async def test_bridge_preserves_authenticated_im_and_excludes_public_chat(self):
        from types import SimpleNamespace
        from unittest.mock import AsyncMock, Mock, patch
        from httpx import ASGITransport, AsyncClient
        from interfaces.sl_bridge.server import create_sl_app

        settings = SimpleNamespace(sl_bridge_secret="test-bridge")
        agent = Mock(handle_message=AsyncMock(return_value=SimpleNamespace(text="ok", sl_actions=[])))
        app = create_sl_app(agent, settings, Mock(get_changes=Mock(return_value={})))
        with patch("interfaces.sl_bridge.server.resolve_platform_agent_id", return_value="pal"):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                for kind, channel, secret, expected in [
                    ("lsl", 42, "test-bridge", "private"), ("lua", 42, "test-bridge", "private"),
                    ("lua", 0, "test-bridge", ""), ("lsl", 0, "test-bridge", ""),
                    ("lsl", 42, "", ""),
                ]:
                    settings.sl_bridge_secret = secret
                    response = await client.post("/sl/message", json=dict(
                        user_id="avatar", message="hello", region="Garden", display_name="Night",
                        client=kind, channel=channel, secret=secret))
                    self.assertEqual(response.json()["reply"], "ok")
                    self.assertEqual(agent.handle_message.await_args.args[1].audience, expected)
