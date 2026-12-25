import asyncio
import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from core.memory_curator import MemoryCuratorAgent
from memory.consolidator import MemoryConsolidator
from memory.person_map import PersonMap
from memory.session_index import SessionIndex
from memory.vector_store import VectorMemoryStore


class ScoringTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.index = SessionIndex(self.root / "sessions.db")
        self.curator = AsyncMock(spec=MemoryCuratorAgent)
        self.curator.score_turns.side_effect = lambda rows: {r["id"]: 0.9 for r in rows}
        self.vectors = AsyncMock()

    def worker(self, index):
        return MemoryConsolidator(
            AsyncMock(), AsyncMock(), PersonMap({"alex": ["discord_12", "sl_12"]}),
            str(self.root), curator=self.curator, session_index=index, vector_store=self.vectors,
        )

    async def add(self, uid="discord_12"):
        return await self.index.index_turn(uid, "chat", "discord", "user", "rose", "2026", agent_id="pal")

    async def test_burst_rounds_share_one_slot_across_linked_accounts(self):
        for _ in range(21):
            await self.add()
        await self.add("sl_12")
        await self.add("other")
        worker = self.worker(self.index)
        await worker._score_round()
        calls = self.curator.score_turns.await_args_list
        self.assertEqual([(c.args[0][0]["user_id"], len(c.args[0])) for c in calls],
                         [("discord_12", 20), ("other", 1)])
        self.assertEqual(self.vectors.set_importance_batch.await_args_list[0].args[0], "pal::alex")
        await worker._score_round()
        await worker._score_round()
        self.assertFalse(await worker._score_round())
        self.assertEqual(await self.index.get_users_with_unscored_turns(), [])

    async def test_failed_page_does_not_repeat_or_block_next_page(self):
        ids = [await self.add() for _ in range(22)]
        self.curator.score_turns.side_effect = [TimeoutError(), {ids[-1]: 0.9}]
        worker = self.worker(self.index)
        with patch("memory.consolidator.time") as clock:
            clock.time.return_value = time.time()
            await worker._score_round()
            await worker._score_round()
            self.assertFalse(await worker._score_round())
            restarted = SessionIndex(self.root / "sessions.db")
            self.assertFalse(await self.worker(restarted)._score_round())
            clock.time.return_value += 61
            self.curator.score_turns.side_effect = lambda rows: {r["id"]: 0 for r in rows}
            await self.worker(restarted)._score_round()
            await self.worker(restarted)._score_round()
        self.assertEqual(await restarted.get_users_with_unscored_turns(), [])
        self.assertEqual(await restarted.saved_score(ids[-1]), 0.9)

    async def test_shutdown_during_call_and_restart_without_notification(self):
        await self.add()
        self.assertTrue(self.index.scoring_ready.is_set())
        entered = asyncio.Event()

        async def stall(rows):
            entered.set()
            await asyncio.Event().wait()

        self.curator.score_turns.side_effect = stall
        task = asyncio.create_task(self.worker(self.index).scoring_loop())
        await asyncio.wait_for(entered.wait(), 2)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        restarted = SessionIndex(self.root / "sessions.db")
        self.assertFalse(restarted.scoring_ready.is_set())
        await self.run_until_saved(restarted)

    async def run_until_saved(self, index):
        saved = asyncio.Event()
        self.curator.score_turns.side_effect = lambda rows: {r["id"]: 0.9 for r in rows}
        self.vectors.set_importance_batch.side_effect = lambda *args: saved.set()
        task = asyncio.create_task(self.worker(index).scoring_loop())
        try:
            await asyncio.wait_for(saved.wait(), 4)
            self.assertEqual(await index.get_users_with_unscored_turns(), [])
        finally:
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task

    async def test_commit_wakes_idle_worker_before_poll(self):
        idle = asyncio.Event()
        original = self.index.scoring_targets

        async def observe(now):
            targets = await original(now)
            idle.set()
            return targets

        self.index.scoring_targets = observe
        with patch("memory.consolidator.SCORE_POLL_SECONDS", 60):
            running = asyncio.create_task(self.run_until_saved(self.index))
            await asyncio.wait_for(idle.wait(), 2)
            await self.add()
            await running

    async def test_poll_recovers_dropped_notification(self):
        original = self.index.scoring_targets

        async def missed(now):
            targets = await original(now)
            if not targets:
                self.index.scoring_targets = original
                await self.add()
                self.index.scoring_ready.clear()
            return targets

        self.index.scoring_targets = missed
        with patch("memory.consolidator.SCORE_POLL_SECONDS", 0.02):
            await self.run_until_saved(self.index)

    async def test_vector_finishing_after_score_refreshes_metadata(self):
        row = await self.add()
        await self.worker(self.index)._score_round()
        vectors = VectorMemoryStore(str(self.root), self.index)
        vectors._get_collection = Mock()
        vectors.set_importance_batch = AsyncMock()
        await vectors.add_turn("pal::alex", row, "rose", {"importance": -1})
        vectors.set_importance_batch.assert_awaited_once_with("pal::alex", {row: 0.9})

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
