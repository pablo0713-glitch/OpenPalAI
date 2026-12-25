import json
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from core.memory_curator import MemoryCuratorAgent
from memory.consolidator import MemoryConsolidator
from memory.person_map import PersonMap
from memory.session_index import SessionIndex


class EpisodeTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "sessions.db"
        self.index = SessionIndex(self.path)
        self.people = PersonMap({"Alex": ["discord_1", "sl_2"]}, canonical_owner="Alex")
        self.adapter = AsyncMock()
        self.curator = MemoryCuratorAgent(self.adapter)
        self.seq = 0

    async def add(self, text, role="user", **scope):
        self.seq += 1
        fields = dict(agent_id="pal", user_id="discord_1", channel_id="dm", platform="discord",
                      audience="private", history_key="one")
        fields.update(scope)
        row, _, _ = await self.index.record_event(
            event_id=str(self.seq), timestamp="2026", display_name="", role=role, content=text, **fields)
        return row

    async def episode(self, restricted=False):
        return await self.index.scoring_episode("discord_1", agent_id="pal", due=time.time(),
                                                limit=20, user_sources_only=restricted)

    async def test_interview_across_batch_boundary_and_restart(self):
        for _ in range(18):
            await self.add("filler")
        interview = await self.add("The museum job interview went well. Waiting for their decision.")
        guess = await self.add("Maybe they will offer you the job!", "assistant")
        answer = await self.add("I got it!")

        def fake_model(system, messages, **kwargs):
            prompt = messages[0]["content"]
            targets = json.loads(prompt.split("Turns:\n")[1].split("\n\nReply")[0])
            scores = []
            for item in targets:
                evidence = [p["content"] for p in item.get("prior", []) if p["role"] == "user"]
                confirmed = item["content"] == "I got it!" and any("interview" in t for t in evidence)
                scores.append(dict(id=item["id"], score=0.95 if confirmed else 0.1))
            if len(targets) == 1:
                self.assertIn("Assistant guesses", system)
                self.assertEqual([p["role"] for p in targets[0]["prior"]], ["user", "user", "assistant"])
                self.assertEqual(targets[0]["id"], answer)
                # A hallucinated context ID must not overwrite its previous score.
                scores.append(dict(id=guess, score=1))
            return json.dumps({"scores": scores})

        self.adapter.create_simple.side_effect = fake_model
        for _ in range(2):
            self.index = SessionIndex(self.path)
            worker = MemoryConsolidator(None, None, self.people, str(self.root / "notes"),
                                        curator=self.curator, session_index=self.index)
            self.assertTrue(await worker._score_round())
        self.assertEqual(self.adapter.create_simple.await_count, 2)
        self.assertEqual(await self.index.saved_score(interview), 0.1)
        self.assertEqual(await self.index.saved_score(guess), 0.1)
        rows = await self.index.get_unconsolidated_high_importance_turns(["discord_1"], agent_id="pal")
        self.assertEqual([(r["id"], r["role"], r["content"], r["importance"]) for r in rows],
                         [(answer, "user", "I got it!", 0.95)])

    async def test_scope_and_role_boundaries(self):
        for changes in [dict(agent_id="other"), dict(user_id="sl_2"), dict(channel_id="other"),
                        dict(platform="sl"), dict(audience="group:chat"), dict(history_key="old")]:
            row = await self.add("forbidden", **changes)
            await self.index.set_importance(row, 0)
        own = await self.add("interview")
        await self.index.set_importance(own, 0)
        guess = await self.add("forbidden guess", "assistant")
        await self.index.set_importance(guess, 0)
        target = await self.add("I got it!")
        await self.add("forbidden other room", channel_id="room")
        await self.add("forbidden new guess", "assistant")
        rows = await self.episode(restricted=True)
        self.assertEqual([r["id"] for r in rows], [target])
        self.assertEqual(rows[0]["prior"], [{"role": "user", "content": "interview"}])
        self.assertNotIn("forbidden", json.dumps(rows))

    async def test_context_bounded_and_unknown_audience_has_no_neighbors(self):
        for _ in range(8):
            for _ in range(4):
                await self.index.set_importance(await self.add("x" * 1000), 0)
            await self.add("update")
        rows = await self.episode()
        self.assertEqual(len(rows[0]["prior"]), 3)
        self.assertEqual(sum(len(p["content"]) for r in rows for p in r.get("prior", [])), 1200)
        self.assertTrue(all(len(p["content"]) <= 200 for r in rows for p in r.get("prior", [])))
        await self.index.set_importance_batch({r["id"]: 0 for r in rows})
        await self.index.set_importance(await self.add("hidden", audience=""), 0)
        await self.add("unknown", audience="")
        self.assertNotIn("prior", (await self.episode())[0])
