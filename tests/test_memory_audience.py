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
