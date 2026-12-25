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
