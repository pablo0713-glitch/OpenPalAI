from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from core.memory_curator import MemoryCuratorAgent
from memory.consolidator import MemoryConsolidator, TRANSCRIPT_LIMIT
from memory.person_map import PersonMap


class ConsolidationTests(IsolatedAsyncioTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.directory = self.root / "agents/pal/alex"
        self.directory.mkdir(parents=True)
        self.memory = self.directory / "MEMORY.md"
        self.enterContext(patch("memory.consolidator.get_companion_agent", return_value={}))
        self.index = AsyncMock()
        self.curator = MemoryCuratorAgent(AsyncMock())
        self.worker = self.make_worker()

    def make_worker(self):
        return MemoryConsolidator(
            AsyncMock(), AsyncMock(), PersonMap({}), str(self.root / "notes"),
            curator=self.curator, session_index=self.index, memory_dir=str(self.root),
        )

    async def test_last_fact_survives_rejected_prefix(self):
        import time
        (self.directory / ".last_consolidation").write_text(str(time.time()))
        self.curator.run = AsyncMock(side_effect=lambda prompt, **kw:
            '{"consolidate": true}' if "orchid" in prompt else '{"consolidate": false}')
        self.worker._ask_model = AsyncMock(return_value="- orchid")
        rows = [{"id": i, "content": "x" * 100} for i in range(1, 300)]
        rows.append({"id": 300, "content": "z" * 3800 + "orchid"})
        await self.worker._consolidate("pal", "alex", rows)
        self.worker._ask_model.assert_awaited_once()
        self.assertIn("orchid", self.worker._ask_model.await_args.args[2])
        calls = self.index.mark_consolidated.await_args_list
        self.assertGreater(len(calls), 1)
        self.assertEqual([i for call in calls for i in call.args[0]], list(range(1, 301)))
        self.assertIn(300, calls[-1].args[0])
        self.assertIn("orchid", self.memory.read_text())

    async def test_incomplete_fragment_keeps_whole_row_pending(self):
        self.curator.run = AsyncMock(return_value='{"consolidate": true}')
        self.worker._ask_model = AsyncMock(side_effect=["- first", ""])
        with self.assertRaises(ValueError):
            await self.worker._consolidate("pal", "alex", [{"id": 5, "content": "a" * 7000}])
        parts = [call.args[2] for call in self.worker._ask_model.await_args_list]
        self.assertTrue(all(len(p) <= TRANSCRIPT_LIMIT for p in parts))
        self.assertIn("[part 2/2]", parts[-1])
        self.index.mark_consolidated.assert_not_awaited()
        self.assertFalse(self.memory.exists())
