from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase

from memory.session_index import SessionIndex


class ArchiveTests(IsolatedAsyncioTestCase):
    async def test_exact_search_survives_reopen_and_isolates_companions(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "sessions.db"
            index = SessionIndex(path)
            for agent, user in (("a", "alex"), ("a", "sam"), ("b", "alex")):
                row = await index.index_turn(
                    user, "room", "command", "user", "blue orchid",
                    "2026-01-01T00:00:00Z", agent_id=agent,
                )
                self.assertIsNotNone(row)

            reopened = SessionIndex(path)
            hits = await reopened.search('"blue orchid"', agent_id="a")
            self.assertCountEqual(
                [(r["agent_id"], r["user_id"]) for r in hits],
                [("a", "alex"), ("a", "sam")],
            )
            self.assertFalse(list(path.parent.glob("*.json")))
