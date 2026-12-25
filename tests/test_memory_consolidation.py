import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from core.memory_curator import MemoryCuratorAgent
from memory.consolidator import MemoryConsolidator, TRANSCRIPT_LIMIT, _atomic_write
from memory.person_map import PersonMap


def addition(text):
    def respond(agent, person, transcript, snapshot, sources):
        return json.dumps({"changes": [{"action": "add", "text": text, "sources": [max(sources)]}]})
    return respond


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
        (self.directory / ".last_consolidation").write_text(str(time.time()))
        self.curator.run = AsyncMock(side_effect=lambda prompt, **kw:
            '{"consolidate": true}' if "orchid" in prompt else '{"consolidate": false}')
        self.worker._ask_model = AsyncMock(side_effect=addition("orchid"))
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
        self.worker._ask_model = AsyncMock(side_effect=['{"changes":[{"action":"add","text":"first","sources":[5]}]}', ""])
        with self.assertRaises(ValueError):
            await self.worker._consolidate("pal", "alex", [{"id": 5, "content": "a" * 7000}])
        parts = [call.args[2] for call in self.worker._ask_model.await_args_list]
        self.assertTrue(all(len(p) <= TRANSCRIPT_LIMIT for p in parts))
        self.assertIn("[part 2/2]", parts[-1])
        self.index.mark_consolidated.assert_not_awaited()
        self.assertFalse(self.memory.exists())

    def statuses(self):
        path = self.root / "notes/pal/alex/consolidation_runs.jsonl"
        return [json.loads(line)["status"] for line in path.read_text().splitlines()]

    async def test_skips_do_not_postpone_bypass(self):
        stamp = self.directory / ".last_consolidation"
        stamp.write_text("100")
        self.curator.run = AsyncMock(return_value='{"consolidate": false}')
        self.worker._ask_model = AsyncMock(side_effect=addition("rose"))
        for i, hours in enumerate((71, 72), 1):
            with patch("memory.consolidator.time") as clock:
                clock.time.return_value = 100 + hours * 3600
                await self.worker._consolidate("pal", "alex", [{"id": i, "content": "rose"}])
            self.assertEqual(float((self.directory / ".last_attempt").read_text()), 100 + hours * 3600)
            if hours == 71:
                self.assertEqual(stamp.read_text(), "100")
        self.assertEqual(self.statuses(), ["skipped_by_curator_gate", "consolidated"])
        self.worker._ask_model.assert_awaited_once()

    async def recover(self):
        self.index.get_unconsolidated_high_importance_turns.return_value = []
        self.index.get_unscored_turns.return_value = []
        restarted = self.make_worker()
        restarted._ask_model = AsyncMock()
        await restarted._check_and_consolidate("pal", "alex", extra_user_ids={"alex"})
        restarted._ask_model.assert_not_awaited()
        self.assertEqual(self.memory.read_text().count("orchid"), 1)
        self.assertFalse((self.directory / ".pending_consolidation.json").exists())
        self.assertEqual(self.statuses(), ["failed", "consolidated"])

    async def test_failed_memory_write_recovers_before_threshold(self):
        self.curator.run = AsyncMock(return_value='{"consolidate": true}')
        self.worker._ask_model = AsyncMock(side_effect=addition("orchid"))

        def fail_memory(path, text):
            if path == self.memory:
                raise OSError("write failed")
            _atomic_write(path, text)

        with patch("memory.consolidator._atomic_write", side_effect=fail_memory):
            with self.assertRaises(OSError):
                await self.worker._consolidate("pal", "alex", [{"id": 7, "content": "orchid"}])
        self.index.mark_consolidated.assert_not_awaited()
        self.assertFalse((self.directory / ".last_consolidation").exists())
        await self.recover()
        self.assertEqual(self.index.mark_consolidated.await_args.args[0], [7])

    async def test_database_failure_after_write_does_not_duplicate_note(self):
        self.curator.run = AsyncMock(return_value='{"consolidate": true}')
        self.worker._ask_model = AsyncMock(side_effect=addition("orchid"))
        self.index.mark_consolidated.side_effect = [OSError("db busy"), None]
        with self.assertRaises(OSError):
            await self.worker._consolidate("pal", "alex", [{"id": 9, "content": "orchid"}])
        self.assertIn("orchid", self.memory.read_text())
        await self.recover()
        first, retry = self.index.mark_consolidated.await_args_list
        self.assertEqual(first, retry)

    async def test_manual_change_during_interruption_is_preserved(self):
        self.curator.run = AsyncMock(return_value='{"consolidate": true}')
        self.worker._ask_model = AsyncMock(side_effect=addition("orchid"))
        self.index.mark_consolidated.side_effect = OSError("db busy")
        with self.assertRaises(OSError):
            await self.worker._consolidate("pal", "alex", [{"id": 9, "content": "orchid"}])
        self.memory.write_text("manual edit")
        with self.assertRaisesRegex(RuntimeError, "pending review"):
            await self.make_worker()._check_and_consolidate("pal", "alex")
        self.assertEqual(self.memory.read_text(), "manual edit")
        self.assertTrue((self.directory / ".pending_consolidation.json").exists())
        self.assertEqual(self.index.mark_consolidated.await_count, 1)
