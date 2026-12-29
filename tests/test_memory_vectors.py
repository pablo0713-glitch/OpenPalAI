from importlib.util import find_spec
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, skipUnless
from unittest.mock import AsyncMock

from core.persona import MessageContext
from core.recall_agent import SemanticRecallAgent
from core.tool_handlers.semantic_recall import handle_semantic_recall
from memory.vector_store import VectorMemoryStore, _safe_id


@skipUnless(find_spec("chromadb"), "Install the project's chromadb dependency")
class VectorTests(IsolatedAsyncioTestCase):
    def setUp(self):
        from unittest.mock import patch
        self.enterContext(patch("core.persona.get_companion_agent", return_value={"id": "pal"}))
        import chromadb
        import numpy as np

        class Fixed(chromadb.EmbeddingFunction):
            def __init__(self):
                pass

            @staticmethod
            def name():
                return "test_fixed"

            @staticmethod
            def build_from_config(config):
                return Fixed()

            def get_config(self):
                return {}

            def __call__(self, input):
                return [np.array([1.0, 0.0], dtype=np.float32) for _ in input]

        self.store = VectorMemoryStore(self.enterContext(TemporaryDirectory()))
        self.embedding = Fixed()
        self.recall = SemanticRecallAgent(AsyncMock(), self.store)
        self.recall.run = AsyncMock(side_effect=lambda prompt, **kwargs: prompt)

    def collection(self, namespace):
        key = _safe_id(namespace)
        self.store._collections[key] = self.store._get_client().get_or_create_collection(
            name="mem_" + key, embedding_function=self.embedding)

    async def test_hybrid_session_tool_reads_authorized_sqlite_text(self):
        from pathlib import Path
        from types import SimpleNamespace
        from core.tools import ToolRegistry
        from memory.session_index import SessionIndex

        self.collection("pal::Alex")
        index = SessionIndex(Path(self.enterContext(TemporaryDirectory())) / "sessions.db")
        ctx = MessageContext("command", "u", "dm", "River", "pal", person_id="Alex")
        key = await index.index_turn("u", "dm", "command", "user", "orchids bloomed",
                                     "2026-02-01", "River", "pal", audience="private")
        await self.store.add_turn("pal::Alex", key, "old cached text", dict(
            user_id="u", role="user", agent_id="pal", audience="private"))
        tools = ToolRegistry(SimpleNamespace(), index, recall_agent=self.recall)
        result = await tools.dispatch("session_search", {"query": "flowers"}, ctx, [])
        self.assertIn("orchids bloomed", result)
        self.assertNotIn("cached", result)
        self.recall.run.assert_not_awaited()

    async def test_scope_before_limit_and_legacy_metadata(self):
        self.collection("pal::Alex")
        ctx = MessageContext("discord", "discord_1", "room", "River", "pal", guild_id=4,
                             person_id="Alex", recall_ids=("discord_1", "command_user_a"))
        for i, (uid, agent, audience) in enumerate([
            ("discord_1", "pal", "private"), ("discord_1", "pal", ""),
            ("discord_1", "different", ctx.audience), ("command_user_a", "pal", ctx.audience),
            ("discord_1", "pal", ctx.audience),
        ], 1):
            await self.store.add_turn("pal::Alex", i, f"record-{i}", dict(
                user_id=uid, role="user", agent_id=agent, audience=audience))
        result = await handle_semantic_recall({"query":"orchid", "limit":1}, ctx, self.recall)
        self.assertIn("record-5", result)
        self.assertNotIn("record-1", result)
        self.assertTrue(await self.store.has_document("pal::Alex", 2, audience="private"))
        private = await self.store.semantic_search("pal::Alex", "orchid", agent_id="pal",
                                                    user_ids=("discord_1",), audience="private")
        self.assertEqual({row["id"] for row in private}, {"1", "2"})

    async def test_prelink_collections_follow_live_permissions_and_deduplicate(self):
        from memory.person_map import PersonMap

        people = PersonMap({"Alex": ["command_user_a"]}, "Alex")
        owner = "pal::Alex"
        source = "pal::discord_1"
        self.collection(owner)
        self.collection(source)
        meta = dict(user_id="discord_1", agent_id="pal", role="user", audience="private",
                    display_name="Discord alias")
        await self.store.add_turn(source, 10, "violets", meta)
        await self.store.add_turn(owner, 11, "orchids", {**meta, "user_id": "command_user_a"})

        async def lookup():
            uid = "command_user_a"
            ids = (uid, *people.get_linked_ids(uid))
            ctx = MessageContext("command", uid, "command_chat_a", "Alex", "pal",
                                 person_id="Alex", address_name="Alex", recall_ids=ids,
                                 vector_sources=people.vector_sources(ids))
            return await handle_semantic_recall({"query": "flowers"}, ctx, self.recall)

        self.assertNotIn("violets", await lookup())
        people.change_owner_link("discord_1", True)
        linked = await lookup()
        self.assertIn("violets", linked)
        self.assertNotIn("Discord alias", linked)
        await self.store.add_turn(owner, 10, "violets", meta)
        self.assertEqual((await lookup()).count("violets"), 1)
        people.change_owner_link("discord_1", False)
        unlinked = await lookup()
        self.assertIn("orchids", unlinked)
        self.assertNotIn("violets", unlinked)

    async def test_cleared_world_cannot_return_from_a_stale_vector(self):
        from pathlib import Path
        from types import SimpleNamespace
        from core.memory_access import Scope
        from memory import experiences
        from memory.session_index import SessionIndex

        self.collection("pal::world_hol")
        index = SessionIndex(Path(self.enterContext(TemporaryDirectory())) / "sessions.db")
        self.store._session_index = index
        row = {"started": 123}
        # Retain a deliberately stale vector to test archive reauthorization.
        store = SimpleNamespace(_session_index=index, _vector_store=self.store)
        agent = SimpleNamespace(_memory=store)
        engine = SimpleNamespace(state={"pal:hol": row}, agent=agent,
                                 worlds={"hol": SimpleNamespace(label="Lake")})
        await experiences.archive(engine, row, {"continuity": True}, "reflection", "tranquil")
        self.collection("pal::Pat")
        ctx = MessageContext("command", "owner", "home", "Pat", "pal", person_id="Pat",
                             extra_scopes=(Scope("world:hol", ("world_hol",), ("world_hol",)),))
        result = await handle_semantic_recall({"query": "feelings"}, ctx, self.recall)
        self.assertIn("tranquil", result)
        self.assertTrue(ctx.home_only)
        store._vector_store = None
        await experiences.forget(agent, "pal", "hol")
        result = await handle_semantic_recall({"query": "feelings"}, ctx, self.recall)
        self.assertNotIn("tranquil", result)
