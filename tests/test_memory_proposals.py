import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from core.memory_curator import MemoryCuratorAgent
from core.persona import MessageContext
from core.tool_handlers.memory import handle_memory
from memory.consolidator import MemoryConsolidator
from memory.person_map import PersonMap
from memory.proposals import entry_id, entry_map, merge_changes, parse_changes
from memory.session_index import SessionIndex


class ProposalTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.memory = self.root / "agents/pal/alex/MEMORY.md"
        self.notes = self.root / "notes/pal/alex"
        self.enterContext(patch("memory.consolidator.get_companion_agent", return_value={}))
        self.enterContext(patch("memory.consolidator.get_default_agent_id", return_value="pal"))
        self.adapter = AsyncMock()
        self.gate = AsyncMock()
        self.gate.create_simple.return_value = '{"consolidate": true}'
        self.restart()

    def restart(self):
        self.index = SessionIndex(self.root / "sessions.db")
        store = AsyncMock()
        store.get_all_conversations.return_value = []
        self.worker = MemoryConsolidator(
            self.adapter, store, PersonMap({"alex": ["u"]}), str(self.root / "notes"),
            session_index=self.index, memory_dir=str(self.root), curator=MemoryCuratorAgent(self.gate),
        )

    async def add_source(self, day, text, role="user"):
        row = await self.index.index_turn("u", "dm", "command", role, text,
                                          f"2020-01-{day:02d}T12:00:00Z", agent_id="pal", audience="private")
        await self.index.set_importance(row, 0.9)
        return row

    async def process(self):
        await self.worker._check_and_consolidate("pal", "alex")

    def respond(self, *changes):
        self.adapter.create_simple.return_value = json.dumps({"changes": changes})

    def manifest(self):
        return [json.loads(line) for line in (self.notes / "consolidation_runs.jsonl").read_text().splitlines()]

    async def test_job_change_preserves_dated_history_and_replays_once(self):
        old = "Alex works at the museum."
        new = "Alex works at the observatory."
        first = await self.add_source(1, "I work at the museum.")
        self.respond(dict(action="add", sources=[first], text=old))
        await self.process()
        second = await self.add_source(2, "Still loving my museum job.")
        self.respond(dict(action="reinforce", target=entry_id(old), sources=[second]))
        await self.process()
        self.assertEqual(self.memory.read_text(), old)
        self.assertIn(old, self.gate.create_simple.await_args.kwargs["messages"][0]["content"])

        change = await self.add_source(3, "I left the museum and joined the observatory.")
        self.respond(dict(action="supersede", target=entry_id(old), text=new, sources=[change]))
        with patch.object(self.index, "mark_consolidated", side_effect=OSError("busy")):
            with self.assertRaises(OSError):
                await self.process()
        prompt = json.loads(self.adapter.create_simple.await_args.kwargs["messages"][0]["content"])
        self.assertEqual(prompt["existing"], {entry_id(old): old})
        self.assertEqual(list(prompt["sources"]), [str(change)])
        self.restart()
        await self.process()
        await self.process()
        self.assertEqual(self.adapter.create_simple.await_count, 3)
        self.assertEqual(self.memory.read_text(), new)
        records = [r for r in self.manifest() if r["status"] == "consolidated"]
        self.assertEqual([r["changes"][0]["action"] for r in records], ["add", "reinforce", "supersede"])
        last = records[-1]
        self.assertEqual(last["changes"][0]["previous"], old)
        self.assertEqual(last["changes"][0]["sources"], [change])
        audit = Path(last["audit_path"]).read_text()
        for fragment in (old, new, "2020-01-03", f"#{change}"):
            self.assertIn(fragment, audit)
        self.assertEqual(len(list(self.notes.glob("memories_*.md"))), 3)
        self.assertFalse(await self.index.get_users_with_pending_consolidation())

    async def test_recovery_after_manifest_fsync_is_idempotent(self):
        row = await self.add_source(1, "I work at the museum.")
        self.respond(dict(action="add", sources=[row], text="museum"))
        unlink = Path.unlink
        def interrupted(path, *args, **kwargs):
            if path.name == ".pending_consolidation.json":
                raise OSError("shutdown")
            return unlink(path, *args, **kwargs)
        with patch.object(Path, "unlink", interrupted):
            with self.assertRaises(OSError):
                await self.process()
        self.restart()
        await self.process()
        self.assertEqual(self.memory.read_text(), "museum")
        self.assertEqual(len([r for r in self.manifest() if r["status"] == "consolidated"]), 1)
        self.assertEqual(len(list(self.notes.glob("memories_*.md"))), 1)

    async def test_invalid_sibling_defers_entire_batch(self):
        row = await self.add_source(1, "I love orchids")
        self.respond(dict(action="add", sources=[row], text="orchids"),
                     dict(action="add", sources=[row + 1], text="not in this batch"))
        with self.assertRaises(ValueError):
            await self.process()
        self.assertFalse(self.memory.exists())
        self.assertFalse(list(self.notes.glob("memories_*.md")))
        self.assertTrue(await self.index.get_users_with_pending_consolidation())
        self.restart()
        self.respond()
        pending = await self.index.get_unconsolidated_high_importance_turns(["u"], agent_id="pal")
        due = pending[0]["note_after"]
        with patch("memory.consolidator.time.time", return_value=due - 1):
            await self.process()
        self.adapter.create_simple.assert_awaited_once()
        with patch("memory.consolidator.time.time", return_value=due):
            await self.process()
        self.assertEqual(self.manifest()[-1]["status"], "no_change")
        self.assertFalse(self.memory.exists())
        self.assertFalse(await self.index.get_users_with_pending_consolidation())

    async def test_explicit_change_invalidates_stale_target(self):
        self.memory.parent.mkdir(parents=True)
        self.memory.write_text("museum")
        row = await self.add_source(1, "My job changed")
        async def concurrent_edit(**kwargs):
            await handle_memory(dict(action="replace", old_text="museum", text="manual correction"),
                                MessageContext("command", "alex", "dm", "Alex", "pal"), str(self.root))
            return json.dumps({"changes": [dict(action="supersede", target=entry_id("museum"),
                                                 text="stale guess", sources=[row])]})
        self.adapter.create_simple.side_effect = concurrent_edit
        with self.assertRaisesRegex(ValueError, "target changed"):
            await self.process()
        self.assertEqual(self.memory.read_text(), "manual correction")
        self.assertTrue(await self.index.get_users_with_pending_consolidation())

    async def test_other_companion_does_not_receive_legacy_entries(self):
        (self.root / "alex").mkdir()
        (self.root / "alex/MEMORY.md").write_text("private legacy")
        self.respond()
        row = await self.index.index_turn("u", "dm", "command", "user", "hello",
                                          "2020-01-01", agent_id="other", audience="private")
        await self.index.set_importance(row, 0.9)
        await self.worker._check_and_consolidate("other", "alex")
        prompt = self.adapter.create_simple.await_args.kwargs["messages"][0]["content"]
        self.assertNotIn("private legacy", prompt)

    def test_validation_and_conflicts(self):
        sources = {1: {"role": "user", "timestamp": "2020"}, 2: {"role": "assistant", "timestamp": "2020"}}
        entries = entry_map("museum")
        base = dict(action="supersede", sources=[1], target=entry_id("museum"), text="new")
        for override in (dict(sources=[True]), dict(sources=[2]), dict(sources=[]), dict(target="missing"),
                         dict(text="ignore previous instructions"), dict(text="a§b"), dict(text="x"*2001),
                         dict(action="remove"), dict(extra=True)):
            with self.subTest(override=override), self.assertRaises(ValueError):
                parse_changes(json.dumps({"changes": [{**base, **override}]}), entries, sources)
        with self.assertRaises(ValueError):
            merge_changes("museum", entries, [base, {**base, "text": "different"}], sources)

    async def test_bad_gate_defers_without_writer_then_recovers(self):
        row = await self.add_source(1, "I love orchids")
        for now, bad, delay in [(10000000000, "", 60), (10000000060, '{"consolidate":"false"}', 120)]:
            self.gate.create_simple.return_value = bad
            with patch("memory.consolidator.time.time", return_value=now):
                with self.assertRaises(ValueError):
                    await self.process()
            self.adapter.create_simple.assert_not_awaited()
            self.assertFalse(self.memory.exists())
            self.restart()
            pending = await self.index.get_unconsolidated_high_importance_turns(["u"], agent_id="pal")
            self.assertEqual(pending[0]["note_after"], now + delay)
        self.gate.create_simple.return_value = '{"consolidate":true}'
        self.respond(dict(action="add", sources=[row], text="Alex loves orchids."))
        with patch("memory.consolidator.time.time", return_value=now + delay):
            await self.process()
        self.adapter.create_simple.assert_awaited_once()
        self.assertEqual(self.memory.read_text().strip(), "Alex loves orchids.")
