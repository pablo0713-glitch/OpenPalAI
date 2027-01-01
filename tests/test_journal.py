import json
import os
import sqlite3
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from core.agent import AgentCore
from core.persona import MessageContext
from core.tools import ToolRegistry


class JournalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, OPENPALAI_DATA_DIR=folder.name)
        env.start()
        self.addCleanup(env.stop)
        config = patch("core.persona.get_agent_config", return_value={
            "default_agent_id": "a",
            "agents": {"a": {}, "b": {}, "off": {"tools": {"journal": False}}},
        })
        config.start()
        self.addCleanup(config.stop)
        self.tools = ToolRegistry(SimpleNamespace())
        self.ctx = MessageContext("command", "user", "channel", "User", agent_id="a")

    async def call(self, action, **kwargs):
        return json.loads(await self.tools.dispatch(
            "journal", dict(action=action, **kwargs), self.ctx, []
        ))

    async def test_entries_only_review_is_read_only(self):
        from core.tool_handlers.journal import _journal_path, review_growth

        await self.call("create", text="Private entry")
        path = _journal_path("a")
        with patch("core.tool_handlers.journal.sqlite3.connect", wraps=sqlite3.connect) as connect:
            self.assertIsNone(review_growth("a"))
            connect.assert_called_once_with(path.resolve().as_uri() + "?mode=ro", uri=True)

    async def test_isolation(self):
        key = (await self.call("create", text="secret"))["id"]
        self.ctx.agent_id = "b"
        self.assertEqual((await self.call("list"))["entries"], [])
        for action in ("read", "delete", "edit"):
            args = {"text": "changed"} if action == "edit" else {}
            self.assertIn("error", await self.call(action, id=key, **args))
        self.ctx.agent_id = "unknown"
        with self.assertRaises(ValueError):
            self.tools.get_definitions(self.ctx)
        for invalid in ("", "off"):
            self.ctx.agent_id = invalid
            self.assertNotIn("journal", [t["name"] for t in self.tools.get_definitions(self.ctx)])
            self.assertEqual(await self.tools.dispatch("journal", {"action": "list"}, self.ctx, []),
                             "Tool unavailable for this companion and platform.")
        self.ctx.agent_id = "a"
        self.assertEqual((await self.call("read", id=key))["text"], "secret")

    async def test_lifecycle(self):
        first = await self.call("create", text="Café", markers=["Favorite", "special"])
        key = first["id"]
        await self.call("create", text="second")
        page = await self.call("list", sort="oldest", limit=1)
        self.assertEqual(page["entries"][0]["id"], key)
        self.assertEqual((await self.call("list", sort="oldest", offset=page["next_offset"]))
                         ["entries"][0]["preview"], "second")
        day = first["created_at"][:10]
        hits = await self.call("list", query="CAFÉ", markers=["favorite", "special"], since=day)
        self.assertEqual([r["id"] for r in hits["entries"]], [key])
        self.assertEqual((await self.call("list", before=day))["entries"], [])
        edited = await self.call("edit", id=key, text="revised")
        self.assertEqual(edited["created_at"], first["created_at"])
        self.assertGreater(edited["updated_at"], first["updated_at"])
        self.assertEqual(edited["markers"], ["favorite", "special"])
        self.assertEqual((await self.call("list", sort="updated"))["entries"][0]["id"], key)
        await self.call("edit", id=key, markers=[])
        entry = await self.call("read", id=key)
        self.assertEqual((entry["text"], entry["markers"]), ("revised", []))
        self.assertIn("error", await self.call("delete", id=key, agent_id="b"))
        self.assertEqual(await self.call("delete", id=key), {"deleted": key})
        self.assertIn("error", await self.call("read", id=key))

    async def test_private_tool_loop(self):
        agent = SimpleNamespace(_tools=self.tools, _settings=SimpleNamespace(max_tokens=500))
        call = SimpleNamespace(name="journal", input={"action": "create", "text": "secret"}, id="1")
        adapter = SimpleNamespace(create=AsyncMock(side_effect=[
            SimpleNamespace(stop_reason="tool_use", history_content=[vars(call)], tool_calls=[call]),
            SimpleNamespace(stop_reason="end_turn", history_content=[{"type": "text", "text": "Hi"}],
                            text="Hi"),
        ]))
        _, turns = await AgentCore._run_tool_loop(agent, [], [], self.ctx, [], adapter, [])
        self.assertEqual(turns, [{"role": "assistant", "content": [{"type": "text", "text": "Hi"}]}])
        self.assertEqual((await self.call("list"))["entries"][0]["preview"], "secret")
