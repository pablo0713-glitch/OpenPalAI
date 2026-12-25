import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from interfaces.debug_server import create_debug_router
from memory.person_map import PersonMap
from memory.session_index import SessionIndex


class BrowserTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, DEBUG_OWNER_TOKEN="test-only"))
        self.index = SessionIndex(self.root / "sessions.db")
        settings = SimpleNamespace(importance_threshold=0.45, memory_dir=str(self.root),
                                   notes_dir=str(self.root / "notes"))
        core = SimpleNamespace(_settings=settings, _person_map=PersonMap(
            {"Alex": ["discord_1", "sl_2"]}, canonical_owner="Alex"))
        app = FastAPI()
        app.include_router(create_debug_router(None, core, self.index))
        self.client = await self.enterAsyncContext(AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test",
            headers={"Authorization": "Bearer test-only"}))
        self.url = "/debug/sessions/rows"
        self.params = dict(agent_id="pal", person="Alex")
        self.first = await self.insert("discord_1")

    async def insert(self, uid, agent="pal"):
        return await self.index.index_turn(uid, "chat", uid.split("_")[0], "user",
            "Alex's 100% orchid", "2026-01-02T03:04:05Z", "River", agent)

    async def search(self, **filters):
        response = await self.client.get(self.url, params={**self.params, **filters})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def test_rejects_unauthorized_requests_writes_and_unknown_fields(self):
        for token in ("", "Bearer wrong"):
            result = await self.client.get(self.url, headers={"Authorization": token})
            self.assertEqual(result.status_code, 403)
        self.assertEqual((await self.client.post(self.url)).status_code, 405)
        for invalid in ({"sql": "select *"}, {"limit": 101}, {"state": "bad"}):
            response = await self.client.get(self.url, params={**self.params, **invalid})
            self.assertEqual(response.status_code, 422)
        os.environ.pop("DEBUG_OWNER_TOKEN")
        self.assertEqual((await self.client.get(self.url)).status_code, 403)

    async def test_literal_filters_and_snapshot(self):
        await self.insert("discord_other")
        await self.insert("discord_1", "other")
        second = await self.insert("sl_2")
        page = await self.search(q="Alex's 100%", limit=1)
        self.assertEqual(page["total"], 2)
        self.assertEqual(page["rows"][0]["id"], second)
        await self.insert("sl_2")
        tail = await self.search(snapshot=page["snapshot"], before=second, limit=1)
        self.assertEqual(tail["total"], 2)
        self.assertEqual([r["id"] for r in tail["rows"]], [self.first])
        self.assertFalse(tail["more"])
        self.assertEqual((await self.search(platform="sl", end="2026-01-01"))["total"], 0)
        self.assertEqual((await self.search(q="' OR 1=1"))["total"], 0)

    async def test_linked_counter_filters_match_overview(self):
        ids = [await self.insert("sl_2") for _ in range(15)]
        await self.index.set_importance_batch({i: 0.45 for i in ids})
        await self.index.set_importance(self.first, 0.44)
        await self.insert("discord_1")
        overview = (await self.client.get("/debug/sessions", params={
            "user_id": "Alex", "agent_id": "pal"})).json()
        self.assertEqual(overview["unconsolidated_high"], 15)
        self.assertEqual(overview["unscored"], 1)
        pending = await self.search(state="pending")
        self.assertEqual(len(pending["rows"]), 15)
        self.assertEqual((await self.search(state="unscored"))["total"], 1)
        self.assertEqual((await self.search(state="below"))["total"], 1)

    async def test_turn_lifecycle_and_generated_batch_evidence(self):
        async def detail():
            return (await self.search(id=self.first))["history"]

        self.assertEqual((await self.search())["rows"][0]["state"], "unscored")
        await self.index.set_importance(self.first, 0.9)
        self.assertEqual((await detail())["pending"], 1)
        self.assertEqual((await detail())["required"], 15)
        run = "20260102T030405Z"
        await self.index.mark_consolidated([self.first], run, "2026-01-02")
        self.assertEqual((await detail())["outcome"], "unknown")
        folder = self.root / "notes/pal/Alex"
        folder.mkdir(parents=True)
        manifest = folder / "consolidation_runs.jsonl"
        audit = folder / f"memories_{run}.md"
        audit.write_text(f"<!-- source_session_ids: {self.first} -->\n\n- orchid")
        for status in ("skipped_by_curator_gate", "consolidated"):
            manifest.write_text(json.dumps(dict(run_id=run, source_session_ids=[self.first], status=status)))
            info = await detail()
            self.assertEqual(info["outcome"], status)
            self.assertEqual(info.get("notes"), "- orchid" if status == "consolidated" else None)

    async def test_setup_does_not_return_archive_token(self):
        from interfaces.setup_server import create_setup_router

        app = FastAPI()
        app.include_router(create_setup_router())
        with patch("interfaces.setup_server._read_dotenv", return_value={"DEBUG_OWNER_TOKEN": "test-only"}), \
             patch("interfaces.setup_server._CONFIG_PATH", self.root / "absent"), \
             patch("core.persona.get_agent_identity_dir", return_value=self.root):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                result = await client.get("/setup/config")
        self.assertEqual(result.status_code, 200)
        self.assertNotIn("DEBUG_OWNER_TOKEN", result.json()["env"])

    async def test_owner_account_preference_cannot_reassign_or_edit_other_users(self):
        await self.insert("discord_other")
        url = "/debug/sessions/accounts"
        edit = url + "/preference"
        body = {"user_id": "discord_1", "preferred": "Rio"}
        denied = {"Authorization": "Bearer wrong"}
        self.assertEqual((await self.client.get(url, headers=denied)).status_code, 403)
        self.assertEqual((await self.client.put(edit, json=body, headers=denied)).status_code, 403)
        self.assertEqual((await self.client.put(edit, json={**body, "person": "Sam"})).status_code, 422)
        for uid in ("discord_other", "command_user_unknown"):
            self.assertEqual((await self.client.put(edit, json={**body, "user_id": uid})).status_code, 404)
        self.assertEqual((await self.client.put(edit, json=body)).status_code, 200)
        linked = (await self.client.get(url)).json()["accounts"]
        self.assertCountEqual([row["user_id"] for row in linked], ["discord_1", "sl_2"])
        discord = next(row for row in linked if row["platform"] == "discord")
        self.assertEqual(discord["current"], "River")
        await self.insert("command_user_browser")
        legacy = await self.client.put(edit, json={**body, "user_id": "command_user_browser"})
        self.assertEqual(legacy.status_code, 200)
        self.assertEqual((discord["turns"], discord["preferred"]), (1, "Rio"))
        self.assertEqual((await self.search())["rows"][0]["display_name"], "River")
        result = await self.client.put(edit, json={**body, "preferred": ""})
        self.assertEqual(result.json()["preferred"], "")
