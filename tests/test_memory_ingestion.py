import asyncio
import json
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from core.agent import AgentCore, _probe_input
from core.model_adapter import ModelResponse
from core.persona import MessageContext
from memory.file_store import FileMemoryStore
from memory.session_index import SessionIndex


class IngestionTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "sessions.db"
        self.restart()
        self.enterContext(patch("memory.file_store.get_default_agent_id", return_value="pal"))

    def restart(self):
        self.index = SessionIndex(self.path)
        self.store = FileMemoryStore(str(self.root), 10, self.index)

    async def send(self, key, text="orchid"):
        return await self.store.append_turn(
            "u", "chat", "command", "user", text, agent_id="pal",
            history_key="u", audience="private", request_id=key,
        )

    async def history(self):
        return await self.store.get_history("u", "chat", agent_id="pal")

    async def test_process_exit_after_commit_then_restart(self):
        # Exit without unwinding the event loop or running any cleanup handlers.
        child = """
import asyncio, os, sys
from pathlib import Path
from memory.file_store import FileMemoryStore
from memory.session_index import SessionIndex
async def stop(*args):
    os._exit(73)
store = FileMemoryStore(sys.argv[1], 10, SessionIndex(Path(sys.argv[1]) / 'sessions.db'))
store._flush_history = stop
asyncio.run(store.append_turn('u', 'chat', 'command', 'user', 'orchid',
                              agent_id='pal', audience='private', request_id='once'))
"""
        process = await asyncio.create_subprocess_exec(sys.executable, "-c", child, str(self.root))
        self.assertEqual(await asyncio.wait_for(process.wait(), 15), 73)
        self.restart()
        self.assertEqual(len(await self.index.search("orchid", agent_id="pal")), 1)
        await self.store.recover_history()
        await self.send("once")
        self.assertEqual(await self.history(), [{"role": "user", "content": "orchid"}])
        self.assertEqual(await self.index.pending_channels(), [])

    async def test_cancel_after_archive_before_file_replays_once(self):
        await self.send("first")
        with patch("memory.file_store._write_json", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.send("second")
        self.assertEqual(len(await self.index.search("orchid", agent_id="pal")), 2)
        self.assertEqual(len(await self.index.get_unscored_turns("u", agent_id="pal")), 2)
        self.assertEqual(len(await self.history()), 1)
        self.restart()
        await self.store.recover_history()
        await self.send("second")
        self.assertEqual(await self.history(), [{"role": "user", "content": "orchid"}] * 2)
        self.assertEqual(await self.index.pending_channels(), [])
        self.assertEqual(len(await self.index.search("orchid", agent_id="pal")), 2)

    async def test_cancel_after_replace_before_ack_preserves_blocks(self):
        message = [{"type": "text", "text": "orchid"}, {"type": "image", "source": {"data": "AA=="}}]
        with patch.object(self.index, "finish_history", side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await self.send("attachment", message)
        self.restart()
        await self.store.recover_history()
        await self.store.recover_history()
        self.assertEqual(await self.history(), [{"role": "user", "content": message}])
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT content, pending_history FROM sessions").fetchall(),
                             [("orchid", None)])

    async def test_sql_failure_does_not_acknowledge_or_write_json(self):
        with patch.object(self.index, "record_event", side_effect=sqlite3.OperationalError("disk full")):
            with self.assertRaises(sqlite3.OperationalError):
                await self.send("failed")
        self.assertEqual(await self.history(), [])

    async def test_replay_after_trim_and_conflicting_payload(self):
        self.store._max_history = 1
        await self.send("one", "first")
        await self.send("two", "second")
        await self.send("one", "first")
        with self.assertRaises(ValueError):
            await self.send("one", "different")
        self.assertEqual(await self.history(), [{"role":"user", "content":"second"}])

    def test_probe_bounds_and_text_only(self):
        history = [{"role": "user", "content": "expired"}] + [
            {"role": "user", "content": "x" * 800},
            {"role": "assistant", "content": [{"type": "text", "text": "reply"},
                                               {"type": "image", "source": "hidden"}]},
            {"role": "user", "content": [{"type": "tool_result", "content": "hidden"}]},
            {"role": "assistant", "content": "end"},
        ]
        data = json.loads(_probe_input(history, "y" * 900))
        self.assertEqual(data["current"], "y" * 400)
        self.assertEqual([r["text"] for r in data["recent"]], ["x" * 300, "reply", "end"])

    async def test_proactive_followup_uses_recent_topic_without_archiving_hits(self):
        settings = SimpleNamespace(memory_dir=str(self.root), proactive_recall=True, max_tokens=128)
        adapter, tools = AsyncMock(), Mock()
        tools.get_definitions.return_value = []
        tools._session_index = self.index
        agent = AgentCore(adapter, self.store, tools, Mock(), settings)
        agent._append_stm_entry = AsyncMock()
        adapter.create.return_value = ModelResponse("end_turn", "okay")
        for name, value in (("get_companion_agent", {}), ("get_identity_files_meta", {}),
                            ("get_identity_files_text", {}), ("build_system_prompt_blocks", [{"text":"test"}])):
            self.enterContext(patch("core.agent." + name, return_value=value))
        for text in ("orchids bloomed", "marathon cancelled"):
            await self.index.index_turn("u", "old", "command", "user", text, "2025",
                                        "Alex", "pal", audience="private")

        question = "How did it go last time?"
        def probe(**kwargs):
            data = json.loads(kwargs["messages"][0]["content"])
            if data["current"] == question:
                topics = [r["text"] for r in data["recent"] if r["role"] == "user"]
                return "search: " + topics[-1]
            return "search: selfmatch" if data["current"] == "selfmatch" else "sufficient"

        adapter.create_simple.side_effect = probe
        async def ask(text):
            await agent.handle_message(text, MessageContext("command", "u", "chat", "Alex", "pal"))
            return adapter.create.await_args.kwargs["messages"][-1]["content"]

        await ask("marathon")
        await ask("orchids")
        prompt = await ask(question)
        self.assertIn("bloomed", prompt)
        self.assertNotIn("cancelled", prompt)
        self.assertEqual((await self.history())[-2]["content"], question)
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute(
                "SELECT content FROM sessions WHERE channel_id='chat' AND role='user' ORDER BY id"
            ).fetchall(), [("marathon",), ("orchids",), (question,)])
        self.assertEqual(await ask("selfmatch"), "selfmatch")
        self.assertNotIn("bloomed", str(adapter.create_simple.await_args))
        await ask("orchids")
        await ask("marathon")
        prompt = await ask(question)
        self.assertIn("cancelled", prompt)
        self.assertNotIn("bloomed", prompt)
        settings.proactive_recall = False
        await ask("disabled")
        self.assertEqual(adapter.create_simple.await_count, 7)

    async def test_model_failure_retry_and_intentional_resend(self):
        settings = SimpleNamespace(memory_dir=str(self.root), proactive_recall=False, max_tokens=128)
        adapter = AsyncMock()
        tools = Mock()
        tools.get_definitions.return_value = []
        agent = AgentCore(adapter, self.store, tools, Mock(), settings)
        agent._append_stm_entry = AsyncMock()
        for name, value in (("get_companion_agent", {}), ("get_identity_files_meta", {}),
                            ("get_identity_files_text", {}), ("build_system_prompt_blocks", [{"text":"test"}])):
            self.enterContext(patch("core.agent." + name, return_value=value))

        def context(key):
            return MessageContext("command", "u", "chat", "Alex", "pal", request_id=key)

        async def fail(**kwargs):
            hits = await self.index.search("orchid", agent_id="pal")
            self.assertEqual(len(hits), 1)
            raise TimeoutError("offline")

        adapter.create.side_effect = fail
        with self.assertLogs("core.agent", level="ERROR") as logs:
            await agent.handle_message("orchid", context("one"))
        self.assertIn("TimeoutError", str(logs.output))
        self.assertEqual(len(await self.history()), 1)
        adapter.create.side_effect = None
        adapter.create.return_value = ModelResponse("end_turn", "bloom")
        with self.assertLogs("core.agent", level="WARNING"):
            replies = await asyncio.gather(*(agent.handle_message("orchid", context("one")) for _ in range(2)))
        self.assertEqual([r.text for r in replies], ["bloom", "bloom"])
        self.assertEqual(adapter.create.await_count, 2)
        await agent.handle_message("orchid", context("two"))
        self.assertEqual(adapter.create.await_count, 3)
        with sqlite3.connect(self.path) as db:
            rows = db.execute("SELECT event_id, role, importance FROM sessions ORDER BY id").fetchall()
            usage = db.execute("SELECT chat_usage FROM sessions WHERE chat_usage IS NOT NULL ORDER BY id").fetchall()
            self.assertEqual(len(usage), 2)
            calls = [json.loads(r[0])[0] for r in usage]
            self.assertTrue(calls[0]["estimated_in"])
            self.assertGreater(calls[1]["input"], calls[0]["input"])
        self.assertEqual([r[1] for r in rows], ["user", "assistant"] * 2)
        self.assertEqual(len({r[0] for r in rows}), 4)
        self.assertTrue(all(r[2] == -1 for r in rows))
        self.assertEqual(len(await self.history()), 4)
