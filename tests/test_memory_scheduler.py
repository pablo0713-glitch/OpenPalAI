import asyncio
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from core.memory_curator import MemoryCuratorAgent
from core.model_adapter import ScheduledAdapter, make_adapter
from core.model_scheduler import ModelCooldown, retry_delay
from core.recall_agent import SemanticRecallAgent
from core.supporting_agent import make_supporting_adapter
from memory.consolidator import MemoryConsolidator
from memory.person_map import PersonMap
from memory.session_index import SessionIndex


class Limited(Exception):
    status_code = 429
    response = SimpleNamespace(headers={"Retry-After": "125"})


class SchedulerTests(IsolatedAsyncioTestCase):
    async def test_local_chat_interrupts_slow_curator_across_model_names(self):
        settings = SimpleNamespace(model_provider="ollama", ollama_base_url="http://localhost:11434/v1/",
                                   ollama_model="chat")
        config = {"supporting_agents": {"memory_curator": {"model_name": "small"}}}
        with patch("core.model_adapter.OpenAICompatibleAdapter", side_effect=[AsyncMock(), AsyncMock()]):
            chat = make_adapter(settings)
            scorer = make_supporting_adapter(settings, config, "memory_curator")
        entered = asyncio.Event()
        stopped = asyncio.Event()

        async def slow(**kwargs):
            entered.set()
            try:
                await asyncio.sleep(30)
            finally:
                stopped.set()

        scorer.adapter.create_simple.side_effect = slow
        chat.adapter.create.return_value = "answer"
        curator = MemoryCuratorAgent(scorer)
        with self.assertLogs("core.model_scheduler", "INFO") as logs:
            scoring = asyncio.create_task(curator.score_turns([{"id": 1, "role": "user", "content": "secret"}]))
            await asyncio.wait_for(entered.wait(), 1)
            self.assertEqual(await asyncio.wait_for(chat.create(messages=["secret"]), 1), "answer")
            self.assertTrue(stopped.is_set())
            self.assertEqual(await scoring, {})
        self.assertEqual(len(logs.output), 2)
        self.assertIn("provider=ollama model=small calls=1", logs.output[0])
        self.assertIn("task=chat", logs.output[1])
        self.assertNotIn("secret", str(logs.output))

    async def test_hosted_limit_reserves_capacity_and_prioritizes_chat(self):
        raw = AsyncMock()
        adapter = ScheduledAdapter(raw, "openai", "test", "test-host", False)
        starts = asyncio.Queue()
        releases = [asyncio.Event() for _ in range(5)]

        async def run(i):
            starts.put_nowait(i)
            await releases[i].wait()

        raw.create.side_effect = raw.create_simple.side_effect = run
        tasks = []
        for i in range(5):
            call = adapter.create_simple(purpose="stm", i=i) if i in (0, 3) else adapter.create(i=i)
            tasks.append(asyncio.create_task(call))
        for i in range(3):
            self.assertEqual(await asyncio.wait_for(starts.get(), 1), i)
        self.assertTrue(starts.empty())
        releases[0].set()
        self.assertEqual(await asyncio.wait_for(starts.get(), 1), 4)
        releases[1].set()
        self.assertEqual(await asyncio.wait_for(starts.get(), 1), 3)
        for event in releases:
            event.set()
        await asyncio.gather(*tasks)

    async def test_hosted_background_cannot_take_second_slot(self):
        raw = AsyncMock()
        adapter = ScheduledAdapter(raw, "openai", "test", "single-background", False)
        started = asyncio.Event()
        release = asyncio.Event()

        async def slow():
            started.set()
            await release.wait()

        raw.create_simple.side_effect = slow
        first = asyncio.create_task(adapter.create_simple(purpose="consolidation"))
        await asyncio.wait_for(started.wait(), 1)
        second = asyncio.create_task(adapter.create_simple(purpose="stm"))
        await asyncio.wait_for(adapter.create(), 1)
        self.assertEqual(raw.create_simple.await_count, 1)
        release.set()
        await asyncio.wait_for(asyncio.gather(first, second), 1)
        self.assertEqual(raw.create_simple.await_count, 2)

    async def test_cooldown_is_shared_and_persisted_with_unscored_turn(self):
        raw = AsyncMock()
        raw.create_simple.side_effect = Limited()
        scorer = ScheduledAdapter(raw, "openai", "a", "limited", False)
        chat = ScheduledAdapter(raw, "openai", "b", "limited", False)
        folder = self.enterContext(TemporaryDirectory())
        path = Path(folder) / "sessions.db"
        index = SessionIndex(path)
        await index.index_turn("a", "chat", "command", "user", "hello", "2026", agent_id="pal")
        worker = MemoryConsolidator(chat, None, PersonMap({}), folder,
                                    curator=MemoryCuratorAgent(scorer), session_index=index)
        before = time.time()
        await worker._score_round()
        restarted = SessionIndex(path)
        self.assertFalse(await restarted.scoring_targets(before + 120))
        self.assertTrue(await restarted.scoring_targets(time.time() + 126))
        with self.assertRaises(ModelCooldown):
            await chat.create()
        raw.create.assert_not_awaited()
        scorer.scheduler.resume = 0
        await chat.create()
        raw.create.assert_awaited_once()

    async def test_retry_headers(self):
        error = Limited()
        error.response = SimpleNamespace(headers={"retry-after-ms": "1500"})
        self.assertEqual(retry_delay(error), 1.5)
        error.response.headers = {"Retry-After": "Thu, 01 Jan 1970 00:02:00 GMT"}
        with patch("core.model_scheduler.time.time", return_value=100):
            self.assertEqual(retry_delay(error), 20)
        error.response.headers = {"Retry-After": "bad"}
        self.assertEqual(retry_delay(error), 60)

    async def test_rate_limited_recall_keeps_authorized_raw_candidates(self):
        vectors = AsyncMock()
        vectors.semantic_search.return_value = [{"id": 1, "content": "orchid", "distance": 0.2}]
        raw = AsyncMock()
        raw.create_simple.side_effect = Limited()
        agent = SemanticRecallAgent(ScheduledAdapter(raw, "openai", "a", "recall-test", False), vectors)
        result = await agent.recall("pal::alex", "plant", user_ids=("u",), audience="private", agent_id="pal")
        self.assertIn("orchid", result)
        self.assertEqual(vectors.semantic_search.await_count, 1)
        scope = vectors.semantic_search.await_args.kwargs
        self.assertEqual((scope["user_ids"], scope["audience"], scope["agent_id"]), (("u",), "private", "pal"))

    async def test_cancel_parent_releases_slot(self):
        raw = AsyncMock()
        adapter = ScheduledAdapter(raw, "ollama", "a", "cancel-test", True)
        entered = asyncio.Event()

        async def stall():
            entered.set()
            await asyncio.Event().wait()

        raw.create_simple.side_effect = stall
        task = asyncio.create_task(adapter.create_simple(purpose="stm"))
        await asyncio.wait_for(entered.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        await asyncio.wait_for(adapter.create(), 1)
        self.assertEqual(adapter.scheduler.active, 0)
