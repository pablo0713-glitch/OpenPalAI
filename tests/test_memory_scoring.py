import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from core.memory_curator import MemoryCuratorAgent
from memory.session_index import SessionIndex


class ScoringTests(IsolatedAsyncioTestCase):
    async def test_failed_and_partial_batches_remain_retryable(self):
        with TemporaryDirectory() as directory:
            index = SessionIndex(Path(directory) / "sessions.db")
            first, second = [
                await index.index_turn("alex", "chat", "command", "user", text, "2026")
                for text in ("orchid", "rose")
            ]
            curator = MemoryCuratorAgent(AsyncMock())
            curator.run = AsyncMock(side_effect=[
                "invalid", TimeoutError(),
                json.dumps({"scores": [{"id": first, "score": 0.8}]}),
                json.dumps({"scores": [{"id": second, "score": 0}]}),
            ])
            for expected in ([first, second], [first, second], [first, second], [second]):
                rows = await index.get_unscored_turns("alex")
                self.assertEqual([r["id"] for r in rows], expected)
                await index.set_importance_batch(await curator.score_turns(rows))
            self.assertEqual(await index.get_unscored_turns("alex"), [])

    async def test_reject_invalid_duplicate_and_foreign_scores(self):
        curator = MemoryCuratorAgent(AsyncMock())
        values = [1, True, "0.6", -1, 2, float("nan"), float("inf"), 0.8]
        entries = [{"id": i, "score": value} for i, value in enumerate(values, 1)]
        entries.extend([None, {"id": 8, "score": 0.5}, {"id": 99, "score": 1}])
        curator.run = AsyncMock(return_value=json.dumps({"scores": entries}))
        turns = [{"id": i, "role": "user"} for i in range(1, 9)]
        self.assertEqual(await curator.score_turns(turns), {1: 1.0})
