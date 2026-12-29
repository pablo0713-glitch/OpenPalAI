import asyncio
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from core.persona import MessageContext
from core.tool_handlers.memory import handle_memory, _entries
from memory.consolidator import MemoryConsolidator, NOTE_MAX_WAIT_SECONDS
from memory.person_map import PersonMap
from memory.session_index import SessionIndex


class RealtimeTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.index = SessionIndex(self.root / "sessions.db")
        self.memory = self.root / "agents/pal/alex/MEMORY.md"
        self.enterContext(patch("memory.consolidator.get_companion_agent", return_value={}))
        self.enterContext(patch("memory.consolidator.list_companion_agents", return_value=[{"id": "pal"}, {"id": "second"}]))
        self.now = time.time()
        self.stamp = datetime.fromtimestamp(self.now, timezone.utc).isoformat()
        self.curator = AsyncMock()
        self.curator.score_turns.side_effect = lambda rows: {row["id"]: 0.8 for row in rows}
        self.curator.should_consolidate.return_value = True

    def worker(self, delay=0, size=20):
        store = AsyncMock()
        store.get_all_conversations.return_value = []
        worker = MemoryConsolidator(
            AsyncMock(), store, PersonMap({"alex": ["discord_1", "sl_2"]}),
            str(self.root / "notes"), memory_dir=str(self.root), session_index=self.index,
            curator=self.curator, scoring_delay_seconds=delay, scoring_batch_size=size,
        )
        worker._ask_model = AsyncMock(side_effect=lambda *args: json.dumps({"changes": [
            {"action": "add", "sources": [min(args[4])], "text": "orchid"}
        ]}))
        return worker

    async def add(self, uid="discord_1", audience="private"):
        return await self.index.index_turn(uid, "dm", uid.split("_")[0], "user", "orchid",
                                           self.stamp, agent_id="pal", audience=audience)

    async def start(self, worker):
        task = asyncio.create_task(worker.consolidation_loop())
        async def stop():
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.addAsyncCleanup(stop)

    async def wait_written(self):
        async def wait():
            while not self.memory.exists() or await self.index.get_users_with_pending_consolidation():
                await asyncio.sleep(0.01)
        await asyncio.wait_for(wait(), 3)
        self.assertEqual(self.memory.read_text(), "orchid")

    async def test_configured_delay_and_batch_size(self):
        worker = self.worker(delay=0.25, size=2)
        for _ in range(3):
            await self.add()
        await worker._score_round()
        self.assertEqual(len(self.curator.score_turns.await_args.args[0]), 2)
        # Exercise the idle wake path without depending on wall-clock timing.
        async def notify():
            self.index.scoring_ready.set()
            return False
        worker._score_round = notify
        with patch("memory.consolidator.asyncio.sleep", side_effect=asyncio.CancelledError) as sleep:
            with self.assertRaises(asyncio.CancelledError):
                await worker.scoring_loop()
            sleep.assert_awaited_once_with(0.25)

    async def test_linked_threshold_wakes_idle_consumer(self):
        worker = self.worker()
        for _ in range(14):
            await self.add()
        await worker._score_round()
        await self.add("sl_2", "guild:1:2")
        await worker._score_round()
        checked = asyncio.Event()
        original = worker.run_all

        async def observe(**kwargs):
            await original(**kwargs)
            checked.set()

        worker.run_all = observe
        await self.start(worker)
        await asyncio.wait_for(checked.wait(), 2)
        worker._ask_model.assert_not_awaited()
        await self.add("sl_2")
        await worker._score_round()
        await self.wait_written()
        worker._ask_model.assert_awaited_once()
        self.assertEqual(worker._ask_model.await_args.args[2].count("[session:"), 15)

    async def test_single_priority_turn_creates_first_memory_after_restart(self):
        row = await self.add()
        self.curator.score_turns.side_effect = lambda rows: {row: 0.91}
        await self.worker()._score_round()
        self.index = SessionIndex(self.root / "sessions.db")
        with patch("memory.consolidator.time.time", return_value=self.now + 1):
            await self.worker().run_all(sweep=False)
        self.assertEqual(self.memory.read_text(), "orchid")
        self.assertFalse(await self.index.get_users_with_pending_consolidation())

    async def test_priority_survives_restart_and_explicit_save(self):
        row = await self.add("sl_2")
        self.curator.score_turns.side_effect = lambda rows: {row: 0.90}
        await self.worker()._score_round()
        context = MessageContext("command", "alex", "dm", "Alex", agent_id="pal")
        await handle_memory({"action": "add", "text": "Orchid"}, context, str(self.root))
        self.index = SessionIndex(self.root / "sessions.db")
        restarted = self.worker()
        with patch("memory.consolidator.time.time", return_value=self.now + 1):
            await restarted.run_all(sweep=False)
            await restarted.run_all(sweep=False)
        restarted._ask_model.assert_awaited_once()
        self.assertEqual(_entries(self.memory.read_text()), ["Orchid"])
        self.assertFalse(await self.index.get_users_with_pending_consolidation())

    async def test_only_verified_private_user_turns_trigger_priority(self):
        await self.index.set_importance(await self.add(), 0.98)
        await self.add(audience="guild:1:2")
        await self.index.index_turn("discord_1", "dm", "discord", "assistant", "orchid",
                                    self.stamp, agent_id="pal", audience="private")
        worker = self.worker()
        self.curator.score_turns.side_effect = lambda rows: {r["id"]: 1.0 for r in rows}
        await worker._score_round()
        await worker.run_all(sweep=False)
        worker._ask_model.assert_not_awaited()

    async def test_cycle_budget_shared_across_companions(self):
        worker = self.worker()
        for agent in ("pal", "second"):
            row = await self.index.index_turn("discord_1", "dm", "discord", "user", "orchid",
                                              self.stamp, agent_id=agent, audience="private")
            await self.index.finish_scoring([{"id": row}], {row: 0.95}, 0)
        with patch("memory.consolidator.MAX_NOTE_CALLS", 2):
            await worker.run_all(sweep=False)
            worker._ask_model.assert_awaited_once()
            self.curator.should_consolidate.assert_awaited_once()
            self.assertEqual(len(await self.index.get_users_with_pending_consolidation()), 1)
            await worker.run_all(sweep=False)
        self.assertEqual(worker._ask_model.await_count, 2)
        self.assertFalse(await self.index.get_users_with_pending_consolidation())

    async def test_fragment_budget_keeps_whole_turn_pending(self):
        row = await self.index.index_turn("discord_1", "dm", "discord", "user", "a" * 7000,
                                         self.stamp, agent_id="pal", audience="private")
        worker = self.worker()
        await self.index.finish_scoring([{"id": row}], {row: 0.95}, 0)
        with patch("memory.consolidator.MAX_NOTE_CALLS", 3):
            await worker.run_all(sweep=False)
            self.assertEqual(self.curator.should_consolidate.await_count, 2)
            worker._ask_model.assert_awaited_once()
            self.assertFalse(self.memory.exists())
            self.assertTrue(await self.index.get_users_with_pending_consolidation())
            await worker.run_all(sweep=False)
        self.assertEqual(worker._ask_model.await_count, 2)
        self.assertEqual(self.curator.should_consolidate.await_count, 2)
        self.assertEqual(self.memory.read_text(), "orchid")
        self.assertFalse(await self.index.get_users_with_pending_consolidation())

    async def test_quiet_timer_after_restart_without_new_message(self):
        await self.add()
        await self.worker()._score_round()
        self.index = SessionIndex(self.root / "sessions.db")
        worker = self.worker()
        checked = asyncio.Event()
        original = worker.run_all

        async def observe(**kwargs):
            await original(**kwargs)
            checked.set()

        worker.run_all = observe
        clock = self.enterContext(patch("memory.consolidator.time"))
        clock.time.return_value = self.now + NOTE_MAX_WAIT_SECONDS - 1
        clock.monotonic.side_effect = time.monotonic
        self.enterContext(patch("memory.consolidator.NOTE_CHECK_SECONDS", 0.03))
        await self.start(worker)
        await asyncio.wait_for(checked.wait(), 2)
        worker._ask_model.assert_not_awaited()
        clock.time.return_value += 2
        await self.wait_written()
        worker._ask_model.assert_awaited_once()

    async def test_explicit_saves_during_generation_and_replay(self):
        row = await self.add()
        await self.index.set_importance(row, 0.9)
        worker = self.worker()
        context = MessageContext("command", "alex", "dm", "Alex", agent_id="pal")
        async def save(text):
            return await handle_memory({"action": "add", "text": text}, context, str(self.root))

        async def generate(*args):
            await asyncio.wait_for(asyncio.gather(save("orchid"), save("rose"), save("orchid")), 2)
            return json.dumps({"changes": [
                {"action": "add", "sources": [row], "text": text}
                for text in ("orchid", "tulip", "tulip")
            ]})

        worker._ask_model.side_effect = generate
        with patch.object(self.index, "mark_consolidated", side_effect=OSError("busy")):
            with self.assertRaises(OSError):
                await worker._consolidate("pal", "alex", [{"id": row, "content": "orchid"}])
        restarted = self.worker()
        await restarted.run_all()
        await restarted.run_all()
        restarted._ask_model.assert_not_awaited()
        await save("tulip")
        self.assertCountEqual(_entries(self.memory.read_text()), ["orchid", "rose", "tulip"])
        self.assertEqual(len(list(self.root.rglob("memories_*.md"))), 1)
        self.assertFalse(await self.index.get_users_with_pending_consolidation())
