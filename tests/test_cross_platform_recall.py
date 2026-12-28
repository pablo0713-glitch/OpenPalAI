import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from core.continuity import visit_journals
from core.memory_access import resolve
from core.model_adapter import ScheduledAdapter
from core.persona import MessageContext
from core.tool_handlers.session_query import handle_session_query
from core.tool_handlers.session_search import search_context
from memory.person_map import PersonMap
from memory.session_index import SessionIndex


@pytest.mark.asyncio
async def test_room_home_and_grant_revocation(tmp_path, monkeypatch):
    monkeypatch.setattr("core.persona.get_agent_config", lambda: {"agents": {"pal": {}}})
    index = SessionIndex(tmp_path / "sessions.db")
    people = PersonMap({"Owner": ["command_user_a", "discord_1"]}, "Owner")
    owner = MessageContext("discord", "discord_1", "discord_3", "Pat", "pal",
                           guild_id=4, owner_account=True)
    guest = MessageContext("discord", "discord_2", "discord_3", "Sam", "pal", guild_id=4)
    home = MessageContext("command", "command_user_a", "home", "Pat", "pal", owner_account=True)
    settings = SimpleNamespace(owner_discord_id="1", trusted_rooms=("pal@" + owner.audience,))
    for uid, name, audience, text, agent in [
        ("discord_1", "Pat", owner.audience, "lore joke", "pal"),
        ("discord_2", "Sam", "guild:4:discord_5", "lore elsewhere", "pal"),
        ("discord_2", "Sam", "private", "lore unrelated", "pal"),
        ("discord_2", "Sam", owner.audience, "lore otheragent", "other"),
        ("command_user_a", "Pat", "private", "lore workplace", "pal"),
        ("discord_1", "Pat", "trusted:" + owner.audience, "lore restricted", "pal"),
    ]:
        platform = "command" if uid.startswith("command") else "discord"
        await index.index_turn(uid, audience.split(":")[-1], platform, "user", text, "2026",
                               name, agent, audience=audience)

    async def check(ctx, expected):
        await resolve(ctx, settings, people, index)
        for result in [await search_context("lore", 10, ctx, index),
                       await handle_session_query({"mode": "turns"}, ctx, index)]:
            for word in ("joke", "elsewhere", "unrelated", "otheragent", "workplace", "restricted"):
                assert (word in result) == (word in expected), result

    await check(guest, {"joke"})
    await check(owner, {"joke", "workplace", "restricted"})
    key = owner.shared_key
    await check(home, {"elsewhere", "workplace", "restricted", "joke"})
    settings.trusted_rooms = ()
    await check(owner, {"joke"})
    assert key != owner.shared_key


@pytest.mark.asyncio
async def test_scoring_history(tmp_path):
    path = tmp_path / "sessions.db"
    index = SessionIndex(path)
    row = await index.index_turn("u", "room", "discord", "user", "test", "2026", "Pat", "pal")
    await index.finish_scoring([{"id": row}], {}, 0, scorer="curator/local")
    await index.finish_scoring([{"id": row}], {row: .7}, 0, scorer="curator/local")
    await index.set_importance(row, .9)
    with sqlite3.connect(path) as db:
        history = json.loads(db.execute("SELECT score_history FROM sessions").fetchone()[0])
    assert [entry["value"] for entry in history] == [None, .7, .9]
    assert history[1]["source"] == "curator/local" and history[2]["previous"] == .7


@pytest.mark.asyncio
async def test_recall_has_independent_timeout():
    for seconds in (45, 70):
        adapter = ScheduledAdapter(AsyncMock(), "ollama", "model", "offline", True,
                                   None if seconds == 45 else SimpleNamespace(recall_timeout=seconds))
        adapter.scheduler = AsyncMock()
        for purpose, expected in (("recall", seconds), ("probe", 15)):
            await adapter.create_simple(purpose=purpose)
            assert adapter.scheduler.run.await_args.kwargs["support_timeout"] == expected


def test_lake_impressions_only_in_bound_chat():
    state = {"pal:command": {"target": ["owner", "home"]},
             "pal:hol": {"journal": ["arrived"], "key": "secret",
                         "reflections": [{"text": "peaceful"}, {"text": "secret"}]}}
    options = {"command": True, "continuity": True, "hol": True}
    worlds = {"hol": SimpleNamespace(label="Lake")}
    assert not visit_journals(state, "pal", options, worlds, ["other", "home"])
    data = visit_journals(state, "pal", options, worlds, ["owner", "home"])
    assert data["hol"]["subjective impressions"] == ["peaceful"]
