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
        self.core = core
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
            "Alex's 100% orchid", "2026-01-02T03:04:05Z", "River", agent, audience="private")

    async def search(self, **filters):
        response = await self.client.get(self.url, params={**self.params, **filters})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def test_follow_up_details_scoped_to_person_and_companion(self):
        from core.persona import MessageContext
        from memory.followups import manage
        ctx = MessageContext("discord", "discord_1", "dm", "River", "pal",
                             memory_key="Alex", direct_message=True)
        await manage(self.index, ctx, dict(action="add", topic="exhibition", due="2099-01-01"))
        self.assertEqual((await self.search())["followups"][0]["topic"], "exhibition")
        self.assertEqual((await self.search(agent_id="other"))["followups"], [])
        self.assertEqual((await self.search(person="Other"))["followups"], [])

    async def test_owner_recall_modes(self):
        from config.settings import load_settings
        from core.agent import _should_probe
        from dotenv import dotenv_values
        env = self.root / "test.env"
        env.write_text("OTHER=keep\nPROACTIVE_RECALL=false\n")
        self.enterContext(patch.dict(os.environ, MODEL_PROVIDER="ollama", OPENPALAI_ENV_FILE=str(env)))
        os.environ.pop("PROACTIVE_RECALL", None)
        self.assertEqual(load_settings().proactive_recall, "adaptive")
        self.assertFalse(_should_probe("adaptive", "Thanks!"))
        self.assertTrue(_should_probe("adaptive", "How did it go last time?"))
        self.assertTrue(_should_probe("adaptive", "We discussed the interview"))
        self.assertTrue(_should_probe("true", "Hello"))
        self.assertFalse(_should_probe("false", "Remember me?"))
        url = "/debug/recall-mode"
        denied = await self.client.put(url+"?mode=always", headers={"Authorization": "Bearer wrong"})
        self.assertEqual(denied.status_code, 403)
        self.assertEqual((await self.client.put(url+"?mode=invalid")).status_code, 422)
        self.assertEqual(dotenv_values(env)["PROACTIVE_RECALL"], "false")
        for mode in ("always", "off", "adaptive"):
            self.assertEqual((await self.client.put(url+"?mode="+mode)).status_code, 200)
            self.assertEqual(self.core._settings.proactive_recall, mode)
            self.assertEqual((await self.client.get(url)).json()["mode"], mode)
            self.assertEqual(dict(dotenv_values(env)), {"OTHER": "keep", "PROACTIVE_RECALL": mode})

    async def test_priority_uses_recorded_user_score(self):
        await self.index.finish_scoring([{"id": self.first}], {self.first: 0.9}, 0)
        self.assertTrue((await self.search(id=self.first))["history"]["priority"])

    async def test_saved_and_selected_memory_counts(self):
        path = self.root / "agents" / "pal" / "Alex" / "MEMORY.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        content = "[pinned] Tea\n§\n" + "x" * 2100
        path.write_text(content, encoding="utf-8")
        response = await self.client.get("/debug/sessions", params={"user_id": "Alex", "agent_id": "pal"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["curated"], dict(
            count=2, pinned=1, characters=len(content), budget=2000))
        self.assertEqual(response.json()["memory_md"], "[pinned] Tea")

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

    async def test_context_scoped_to_one_account_channel_audience_and_revision(self):
        async def insert(n, uid="discord_1", channel="chat", audience="private", key="one"):
            row, _, _ = await self.index.record_event(
                event_id=str(n), agent_id="pal", user_id=uid, channel_id=channel, platform="discord",
                role="assistant", content="ok", timestamp="2026", display_name="", audience=audience,
                history_key=key, chat_usage=[dict(input=n, output=7, model="stub",
                                                  estimated_in=False, estimated_out=True)])
            return row
        first = await insert(10)
        await insert(20, uid="sl_2")
        await insert(30, channel="other")
        await insert(40, audience="guild:1:2")
        await insert(50, key="two")
        await insert(60)
        detail = await self.search(id=first)
        self.assertEqual([p["peak"] for p in detail["conversation"]], [10, 60])
        self.assertEqual(detail["rows"][0]["usage"]["input"], 10)
        self.assertNotIn("chat_usage", detail["rows"][0])
        self.assertNotIn("conversation", await self.search(person="Other", id=first))

    async def test_backlog_and_stage_retries(self):
        turns = [{"id": self.first}]
        await self.index.start_stage([self.first])
        await self.index.finish_scoring(turns, {}, 123456)
        result = await self.search(id=self.first)
        row = result["rows"][0]
        self.assertEqual(result["backlog"]["unscored"], 1)
        self.assertEqual(result["latency"]["scoring_started"]["n"], 1)
        self.assertEqual(result["latency"]["score_saved"]["n"], 0)
        self.assertEqual((row["score_retries"], row["score_after"], row["stage_error"]),
                         (1, 123456, "No valid score"))
        await self.index.finish_scoring(turns, {self.first: 0.9}, 0)
        await self.index.start_stage([self.first], notes=True)
        await self.index.defer_notes([self.first], 123457, "Provider cooldown")
        result = await self.search(id=self.first)
        self.assertEqual(result["backlog"]["pending"], 1)
        self.assertEqual(result["rows"][0]["note_after"], 123457)
        await self.index.mark_consolidated([self.first], "run", "2026", written=True)
        result = await self.search(id=self.first)
        row = result["rows"][0]
        self.assertIsNone(row["stage_error"])
        self.assertEqual(row["note_retries"], 1)
        self.assertEqual(result["latency"]["note_written"]["n"], 1)
        self.assertLessEqual(row["accepted_at"], row["searchable_at"])
        self.assertLessEqual(row["score_saved"], row["note_written"])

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
        self.assertEqual((await detail())["age_due"], "2026-01-02T04:04:05+00:00")
        self.assertEqual((await detail())["check_seconds"], 60)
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

    async def test_link_conflict_stale_preview_and_busy_worker(self):
        url = "/debug/sessions/accounts/link"
        uid = "discord_99"
        await self.insert(uid)
        people = self.core._person_map
        people.link_user_id("Sam", uid)
        body = {"user_id": uid, "action": "link"}

        async def preview():
            result = (await self.client.post(url, json=body)).json()
            self.assertTrue(result["conflict"])
            self.assertEqual(result["current"], "Sam")
            return dict(**body, preview=result["preview"], confirm=True)

        denied = await self.client.post(url, json=body, headers={"Authorization": ""})
        self.assertEqual(denied.status_code, 403)
        self.assertEqual((await self.client.post(url, json=await preview())).status_code, 409)
        stale = dict(await preview(), confirm_conflict=True)
        await self.insert(uid)
        self.assertEqual((await self.client.post(url, json=stale)).status_code, 409)
        people.active = 1
        busy = dict(await preview(), confirm_conflict=True)
        self.assertEqual((await self.client.post(url, json=busy)).status_code, 409)
        people.active = 0
        self.assertEqual(people.get_person_id(uid), "Sam")
        confirmed = dict(await preview(), confirm_conflict=True)
        self.assertEqual((await self.client.post(url, json=confirmed)).status_code, 200)
        self.assertNotEqual(people.memory_key("Sam"), "Sam")
        self.assertEqual(people.get_person_id(uid), "Alex")
        self.assertEqual((await self.client.post(url, json=confirmed)).status_code, 409)

    async def test_unlink_preserves_sources_and_hides_mixed_memory(self):
        import sqlite3
        url = "/debug/sessions/accounts/link"
        uid = "discord_3"
        await self.insert(uid)
        people = self.core._person_map
        self.core._last_prompt = {uid: "old", "discord_1": "old"}
        folder = self.root / "agents/pal/Alex"
        folder.mkdir(parents=True)
        (folder / "MEMORY.md").write_text("mixed summary")

        def snapshot():
            with sqlite3.connect(self.root / "sessions.db") as db:
                return db.execute("SELECT * FROM sessions ORDER BY id").fetchall()

        original = snapshot()
        for action in ("link", "unlink"):
            body = {"user_id": uid, "action": action}
            result = (await self.client.post(url, json=body)).json()
            self.assertEqual(result["history"][0]["turns"], 1)
            self.assertEqual(people.get_person_id(uid), result["current"])
            confirmed = dict(body, preview=result["preview"], confirm=True)
            self.assertEqual((await self.client.post(url, json=confirmed)).status_code, 200)
            self.assertEqual((await self.search())["total"], 2 if action == "link" else 1)
        self.assertEqual(snapshot(), original)
        self.assertEqual(self.core._last_prompt, {})
        assistant = await self.index.index_turn("discord_1", "chat", "discord", "assistant",
                                                 "old summary", "2026", agent_id="pal", audience="private")
        await self.index.set_importance(assistant, 0.9)
        self.assertEqual((await self.search(state="withheld"))["total"], 1)
        self.assertEqual((await self.search(state="pending"))["total"], 0)
        overview = await self.client.get("/debug/sessions", params={"user_id": "Alex", "agent_id": "pal"})
        self.assertEqual(overview.json()["unconsolidated_high"], 0)
        self.assertEqual(overview.json()["memory_md"], "")
        self.assertEqual((folder / "MEMORY.md").read_text(), "mixed summary")


class MemoryNavigationTests(IsolatedAsyncioTestCase):
    async def test_command_shutdown_and_memory_tabs(self):
        from interfaces.community_center import create_community_center_router
        from unittest.mock import AsyncMock

        app = FastAPI()
        shutdown = AsyncMock()
        settings = SimpleNamespace(library_dir=".", memory_dir=".")
        app.include_router(create_community_center_router(None, settings, shutdown_token="test-token"))
        app.include_router(create_debug_router(None, None, shutdown_callback=shutdown,
                                               shutdown_token="test-token"))
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            command = (await client.get("/command")).text
            self.assertIn("Setup/Settings</button>", command)
            self.assertIn('data-token="test-token">Shutdown Server', command)
            self.assertLess(command.index("Active Companion"), command.index("Shutdown Server"))
            memory = (await client.get("/memory")).text
            self.assertEqual(memory, (await client.get("/debug")).text)
            self.assertNotIn("Shutdown Server", memory)
            self.assertNotIn("test-token", memory)
            self.assertIn('class="panel active" id="panel-logs"', memory)
            self.assertLess(memory.index(">Logs</div>"), memory.index(">Memory Pipeline</div>"))
            self.assertLess(memory.index(">Memory Pipeline</div>"), memory.index(">SL - Sensors</div>"))
            self.assertEqual((await client.post("/debug/shutdown")).status_code, 403)
            shutdown.assert_not_awaited()
            for _ in range(2):
                result = await client.post("/debug/shutdown", headers={"X-Shutdown-Token": "test-token"})
                self.assertEqual(result.status_code, 200)
            shutdown.assert_awaited_once()

    async def test_renamed_companion_without_history(self):
        app = FastAPI()
        app.include_router(create_debug_router(None, None))
        cfg = {"default_agent_id": "aria", "agents": {"aria": {"agent_name": "June"}}}
        with patch("interfaces.debug_server.get_agent_config", return_value=cfg):
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                data = (await client.get("/debug/sessions/users")).json()
                self.assertEqual(data["agent_names"], {"aria": "June"})
                self.assertEqual(data["default_agent_id"], "aria")
