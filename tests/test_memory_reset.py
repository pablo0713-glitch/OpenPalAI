import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from interfaces.debug_server import create_debug_router
from memory.reset import MAP_FILES, MARKER, apply_pending_reset, queue_reset
from memory.session_index import SessionIndex


class ResetTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, OPENPALAI_DATA_DIR=str(self.root),
                                     DEBUG_OWNER_TOKEN="owner"))
        self.mem = self.root / "memory"
        self.notes = self.root / "notes"
        self.settings = SimpleNamespace(memory_dir=self.mem, notes_dir=self.notes,
                                        library_dir=self.root / "library")
        self.db = SessionIndex(self.mem / "sessions.db")
        self.shutdown = AsyncMock()
        app = FastAPI()
        app.include_router(create_debug_router(None, SimpleNamespace(_settings=self.settings),
                                               self.db, self.shutdown))
        self.client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"))
        self.url = "/debug/reset-memory"
        self.headers = {"Authorization": "Bearer owner", "X-Confirm-Reset": "RESET MEMORY"}

    async def test_requires_owner_and_explicit_confirmation(self):
        for headers, code in (({}, 403), ({"X-Confirm-Reset": "RESET MEMORY"}, 403),
                              ({"Authorization": "Bearer owner"}, 400)):
            self.assertEqual((await self.client.delete(self.url, headers=headers)).status_code, code)
        with patch.dict(os.environ, DEBUG_OWNER_TOKEN=""):
            self.assertEqual((await self.client.delete(self.url, headers=self.headers)).status_code, 403)
        self.shutdown.assert_not_awaited()
        self.assertFalse((self.root / MARKER).exists())

    async def test_restart_erases_late_writes_and_preserves_configuration(self):
        await self.db.index_turn("u", "dm", "command", "user", "orchid", "2026")
        from core.persona import MessageContext
        from memory.followups import manage
        ctx = MessageContext("command", "u", "dm", "Alex", "pal")
        await manage(self.db, ctx, dict(action="add", topic="exhibition", due="2099-01-01"))
        self.assertIn("exhibition", await manage(self.db, ctx, dict(action="list")))
        keep = [".env", "agent_config.json", "agents/pal/identity/profile.md", "library/book.md"]
        for name in [*keep, *MAP_FILES, "memory/chroma/vectors", "memory/groups/group.json",
                     "memory/known_avatars.json", "memory/agents/pal/u/.pending_consolidation.json",
                     "memory/u/locations.json", "notes/pal/u/consolidation_runs.jsonl"]:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture")
        response = await self.client.delete(self.url, headers=self.headers)
        self.assertEqual(response.status_code, 202)
        self.shutdown.assert_awaited_once()
        self.assertEqual((await self.client.delete(self.url, headers=self.headers)).status_code, 409)
        (self.mem / "stm.private.json").write_text("late")
        self.assertEqual(apply_pending_reset(self.settings), response.json()["ticket"])
        self.assertFalse(list(self.mem.iterdir()) or list(self.notes.iterdir()))
        for name in MAP_FILES:
            self.assertFalse((self.root / name).exists())
        for name in keep:
            self.assertEqual((self.root / name).read_text(), "fixture")
        fresh = SessionIndex(self.mem / "sessions.db")
        self.assertEqual(await fresh.search("orchid"), [])
        self.assertEqual(await manage(fresh, ctx, dict(action="list")), "[]")
        self.assertEqual(await fresh.scoring_targets(1), [])
        await fresh.index_turn("u", "dm", "command", "user", "rose", "2026")
        self.assertIsNone(apply_pending_reset(self.settings))
        self.assertEqual(len(await fresh.search("rose")), 1)

    async def test_partial_failure_retries_and_changed_paths_fail_closed(self):
        self.mem.mkdir()
        self.notes.mkdir()
        ticket = queue_reset(self.settings)
        self.settings.notes_dir = self.root / "other"
        with self.assertRaises(ValueError):
            apply_pending_reset(self.settings)
        self.settings.notes_dir = self.notes
        with patch("memory.reset.shutil.rmtree", side_effect=OSError("locked")):
            with self.assertRaises(OSError):
                apply_pending_reset(self.settings)
        self.assertTrue((self.root / MARKER).exists())
        self.assertEqual(apply_pending_reset(self.settings), ticket)

    async def test_reject_overlap_and_symlink(self):
        self.mem.mkdir()
        link = self.root / "link"
        link.symlink_to(self.mem, target_is_directory=True)
        for unsafe in (self.root, self.mem, self.mem / "nested", self.root / "library", link):
            self.settings.notes_dir = unsafe
            with self.assertRaises(ValueError):
                queue_reset(self.settings)
        self.assertFalse((self.root / MARKER).exists())
