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
        import chromadb
        import numpy as np

        class Fixed(chromadb.EmbeddingFunction):
            def __init__(self):
                pass

            @staticmethod
            def name():
                return "test_fixed"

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
