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
        await store._index_and_vectorize("discord_1", "dm", "discord", "user", "orchid", "River",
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
             patch("core.agent.get_default_agent_id", return_value="pal"), \
             patch("core.agent.get_identity_files_meta", return_value=[]), \
             patch("core.agent.get_identity_files_text", return_value=""):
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
