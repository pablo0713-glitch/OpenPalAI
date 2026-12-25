import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from core.agent import AgentCore
from core.persona import MessageContext
from core.tool_handlers.memory import handle_memory
from memory.consolidator import MemoryConsolidator
from memory.curated import MEMORY_CAP, USER_CAP, PIN, entries, join_entries, ledger, select_entries
from memory.person_map import PersonMap
from memory.proposals import entry_id
from memory.session_index import SessionIndex


class BudgetTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.folder = self.root / "agents/pal/alex"
        self.folder.mkdir(parents=True)
        self.memory = self.folder / "MEMORY.md"
        self.user = self.folder / "USER.md"
        self.ctx = MessageContext("command", "alex", "chat", "Alex", "pal")
        self.adapter = AsyncMock()
        self.enterContext(patch("memory.consolidator.get_companion_agent", return_value={}))
        self.restart()

    def restart(self):
        self.agent = AgentCore(None, None, None, None, SimpleNamespace(memory_dir=str(self.root)))
        self.index = SessionIndex(self.root / "sessions.db")
        store = AsyncMock()
        store.get_all_conversations.return_value = []
        self.worker = MemoryConsolidator(self.adapter, store, PersonMap({"alex": ["u"]}),
                                         str(self.root / "notes"), session_index=self.index,
                                         memory_dir=str(self.root))

    async def edit(self, action, store="memory", **kwargs):
        return await handle_memory(dict(action=action, store=store, **kwargs), self.ctx, str(self.root))

    async def write(self, changes, transcript="orchids"):
        row = await self.index.index_turn("u", "dm", "command", "user", transcript,
                                          "2020-01-01", agent_id="pal", audience="private")
        await self.index.set_importance(row, 0.95)
        self.adapter.create_simple.return_value = json.dumps({
            "changes": [dict(change, sources=[row]) for change in changes]})
        await self.worker._check_and_consolidate("pal", "alex")
        return json.loads(self.adapter.create_simple.await_args.kwargs["messages"][0]["content"])

    async def test_both_stores_preserve_pins_and_old_entries_across_restart(self):
        for store, path, cap in (("user", self.user, USER_CAP), ("memory", self.memory, MEMORY_CAP)):
            await self.edit("add", store, text="Prefers quiet mornings", pinned=True)
            await self.edit("add", store, text="Orchids bloom in June " + "p"*300)
            for i in range(8):
                await self.edit("add", store, text=f"{i} " + "x" * 480)
            saved = path.read_text()
            self.assertGreater(len(saved), cap)
            self.assertEqual(len(entries(saved)), 10)
            default = select_entries(saved, cap)
            self.assertIn("quiet mornings", default)
            self.assertNotIn("Orchids", default)
            self.assertLessEqual(len(default), cap)
        self.restart()
        prompt = await self.agent._load_memory_files("alex", "pal", query="When do orchids bloom?")
        self.assertEqual(prompt.count("Orchids bloom in June"), 2)
        self.assertEqual(prompt.count("quiet mornings"), 2)
        for section, cap in zip(prompt.split("\n\n"), (MEMORY_CAP, USER_CAP)):
            self.assertLessEqual(len(section.split("\n", 1)[1]), cap)

    async def test_pin_controls_oversize_and_ambiguous_edits(self):
        await self.edit("add", text="quiet mornings")
        await self.edit("pin", old_text="mornings")
        await self.edit("replace", old_text="quiet", text="calm")
        self.assertEqual(self.memory.read_text(), PIN + "calm mornings")
        await self.edit("unpin", old_text="mornings")
        await self.edit("add", text="late mornings")
        self.assertIn("Multiple", await self.edit("remove", old_text="mornings"))
        huge = "a" * (MEMORY_CAP + 1)
        await self.edit("add", text=huge)
        self.assertIn(huge, self.memory.read_text())
        before = self.memory.read_text()
        await self.edit("pin", old_text=huge)
        await self.edit("replace", old_text="calm", text=huge)
        self.assertEqual(self.memory.read_text(), before)
        prompt = await self.agent._load_memory_files("alex", "pal")
        self.assertIn("calm mornings", prompt)
        self.assertIn("late mornings", prompt)
        self.assertNotIn(huge, prompt)

    async def test_writer_sees_bounded_subset_and_merges_full_file(self):
        hidden = [str(i) + "y"*480 for i in range(9)]
        self.memory.write_text(join_entries([PIN + "museum", "orchids", *hidden]))
        prompt = await self.write([
            dict(action="supersede", target=entry_id("museum"), text="observatory"),
            dict(action="add", text="greenhouse"),
        ], "I started working at the observatory with orchids")
        self.assertLessEqual(len(join_entries(list(prompt["existing"].values()))), MEMORY_CAP)
        self.assertIn("orchids", prompt["existing"].values())
        self.assertNotIn(hidden[0], prompt["existing"].values())
        saved = entries(self.memory.read_text())
        self.assertCountEqual(saved, [*hidden, "orchids", PIN + "observatory", "greenhouse"])
        self.assertIn("observatory", select_entries(self.memory.read_text(), MEMORY_CAP))

    async def test_removed_and_replaced_facts_cannot_be_republished(self):
        await self.edit("add", text="old job")
        await self.edit("replace", old_text="old job", text="current job")
        await self.edit("add", text="secret preference")
        await self.edit("remove", old_text="secret preference")
        await self.edit("add", "user", text="former address")
        await self.edit("remove", "user", old_text="former address")
        self.restart()
        await self.write([dict(action="add", text=text) for text in
                          ("OLD   JOB", "secret preference", "former address", "new fact")])
        self.assertEqual(entries(self.memory.read_text()), ["current job", "new fact"])
        self.assertNotIn("secret preference", ledger(self.memory).read_text())
        await self.edit("add", text="secret preference")
        self.assertIn("secret preference", self.memory.read_text())

    async def test_manual_edit_and_replayed_automatic_add(self):
        self.memory.write_text("hand-edited note")
        await self.agent._load_memory_files("alex", "pal")
        self.memory.write_text("new manual note")
        self.restart()
        await self.write([dict(action="add", text="hand-edited note")])
        self.assertEqual(self.memory.read_text(), "new manual note")
        self.assertFalse(await self.index.get_users_with_pending_consolidation())

    async def test_default_companion_edit_retains_legacy_profile(self):
        legacy = self.root / "alex"
        legacy.mkdir()
        (legacy / "MEMORY.md").write_text("old")
        (legacy / "USER.md").write_text("profile")
        with patch("core.tool_handlers.memory.get_default_agent_id", return_value="pal"), \
             patch("core.agent.get_default_agent_id", return_value="pal"):
            await self.edit("add", text="new")
            self.assertEqual(entries(self.memory.read_text()), ["old", "new"])
            self.assertIn("profile", await self.agent._load_memory_files("alex", "pal"))
            self.assertFalse(await self.agent._load_memory_files("alex", "other"))
            self.memory.unlink()
            self.assertNotIn("old", await self.agent._load_memory_files("alex", "pal"))
