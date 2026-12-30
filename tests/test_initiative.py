import asyncio
import json
import time
from datetime import datetime
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import initiative, lake_environment
from core.agent import AgentCore
from core.persona import _legacy_to_registry
from interfaces import activity
from memory.file_store import FileMemoryStore


@pytest.fixture
def pilot(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENPALAI_INITIATIVE_KEY_FILE", raising=False)
    monkeypatch.setattr(initiative.reactions, "data_dir", lambda: tmp_path)
    options = dict(command=True, hol=True, independent=True, discord=True, channel="456",
                   start=0, end=24, profile="curious about birds")
    cfg = _legacy_to_registry({"agents": {"iris": {"agent_name": "Iris", "initiative": options}}})
    monkeypatch.setattr(initiative, "get_agent_config", lambda: cfg)
    monkeypatch.setattr(initiative, "get_identity_files_text", lambda aid: {"user.md": "secret-owner"})
    agent = object.__new__(AgentCore)
    agent.last_interaction = {}
    agent._person_map = None
    agent._memory = FileMemoryStore(str(tmp_path / "history"), 20)
    agent.initiate = AsyncMock()
    engine = initiative.Initiative(tmp_path / "state", agent, AsyncMock(), AsyncMock())
    list(engine.targets())
    return engine, cfg["agents"]["iris"]


async def step(pilot, platform, action, value=""):
    engine, comp = pilot
    key = "iris:" + platform
    row = engine.state[key]
    row["next"] = 0
    assert engine.due(key, comp["initiative"], row)
    engine.agent.initiate.return_value = json.dumps({"action": action, "value": value})
    await engine.turn(key, comp, row)
    return row


@pytest.mark.asyncio
@pytest.mark.parametrize("second", ['```JSON\n{"action":"post","value":"Hi"}\n```', "still invalid"])
async def test_unreadable_decision_retries_only_inference(pilot, second):
    engine, comp = pilot
    row = engine.state["iris:command"]
    row.update(target=["command_user_test", "command_chat_test"])
    engine.agent.initiate.side_effect = ["private malformed response", second]
    await step(pilot, "command", "post")
    assert engine.agent.initiate.await_count == 2
    assert "private malformed response" not in str(row) + str(engine.agent.initiate.call_args)
    history = await engine.agent.get_conversation_history(*row["target"], agent_id="iris")
    if second.startswith("```"):
        assert history == [{"role": "agent", "text": "Hi"}]
    else:
        assert not history and not row.get("count") and not row.get("stopped")
        assert "Malformed JSON • retry in" in row["status"]


@pytest.mark.asyncio
async def test_ollama_decision_format(pilot, monkeypatch):
    from core.memory_output import ollama_options
    engine, _ = pilot
    adapter = AsyncMock()
    monkeypatch.setattr(engine.agent, "_adapter_for", lambda aid: adapter)
    for purpose, field in [("initiative", "action"), ("destination", "destination")]:
        await AgentCore.initiate(engine.agent, "iris", "decide", "{}", purpose=purpose)
        options = ollama_options("gemma4:12b", adapter.create_simple.call_args.kwargs["purpose"])
        assert options["response_format"]["json_schema"]["schema"]["required"] == [field]
        assert options["reasoning_effort"] == "none"


@pytest.mark.asyncio
async def test_command_controls_can_be_disabled_independently_of_other_platforms(pilot):
    engine, comp = pilot
    cfg = comp["initiative"]
    cfg.update(daily=1, interval=5, command_daily="0", command_quiet="0", command_idle="0",
               command_greetings="0", command_repeats="0")
    row = engine.state["iris:command"]
    row.update(target=["owner", "chat"])
    engine.agent.last_interaction["command", "chat"] = asyncio.get_running_loop().time()
    for _ in range(3):
        await step(pilot, "command", "post", "Good morning!")
    assert row["count"] == 3 and initiative.daily_limit(cfg, "hol") == 1
    prompt = engine.agent.initiate.await_args.args[1]
    assert "Rest unless" not in prompt and "greeting limit" not in prompt and "duplicating" not in prompt
    assert "pass, post" in prompt
    for action in ("rest", "pass"):
        engine.agent.initiate.return_value = json.dumps({"action":action,"minutes":180})
        await engine.turn("iris:command", comp, row)
        assert row["status"].startswith("Passed") and abs(row["next"] - time.time() - 300) < 5
    assert row["count"] == 3


@pytest.mark.asyncio
async def test_custom_chat_limits_and_reply_reset(pilot):
    from core.persona import MessageContext
    engine, comp = pilot
    cfg = comp["initiative"]
    cfg.update(unlimited_daily=True, command_daily="4", command_greetings="2",
               command_repeats="1", command_idle="12")
    row = engine.state["iris:command"]
    row.update(target=["owner", "chat"])
    await step(pilot, "command", "post", "Good morning!")
    await step(pilot, "command", "post", "Good afternoon!")
    await step(pilot, "command", "post", "Good evening!")
    assert row["count"] == 2 and row["status"] == "Skipped repeat"
    await engine.observe_chat(MessageContext("command", "owner", "chat", "Owner", "iris"), "reply")
    await step(pilot, "command", "post", "Good morning!")
    await step(pilot, "command", "post", "GOOD morning.")
    assert row["count"] == 3 and row["status"] == "Skipped repeat"
    row["next"] = 0
    engine.agent.last_interaction["command", "chat"] = asyncio.get_running_loop().time() - 600
    assert not engine.due("iris:command", cfg, row)
    cfg["command_idle"] = 9
    await step(pilot, "command", "post", "I saw a heron.")
    row["next"] = 0
    assert row["count"] == 4 and not engine.due("iris:command", cfg, row)
    assert initiative.daily_limit(cfg, "discord") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("quiet,expected", [("",180), ("0",5), ("17",17), ("2",5)])
async def test_command_rest_and_shared_rest(pilot, quiet, expected):
    engine, comp = pilot
    comp["initiative"].update(interval=5, command_quiet=quiet)
    row = engine.state["iris:command"]
    row.update(target=["owner", "chat"])
    engine.agent.initiate.return_value = '{"action":"rest","minutes":180}'
    await engine.turn("iris:command", comp, row)
    assert abs(row["next"] - time.time() - expected * 60) < 5
    engine.agent.initiate.return_value = '{"destination":"rest","minutes":180}'
    await engine.choose_destination("iris", comp, ["iris:command","iris:hol"])
    assert abs(row["next"] - time.time() - expected * 60) < 5
    assert abs(engine.state["iris:hol"]["next"] - time.time() - 10800) < 5


@pytest.mark.asyncio
async def test_unanswered_greetings_allow_new_subject_and_reset_on_reply(pilot):
    from core.persona import MessageContext
    engine, comp = pilot
    comp["initiative"].update(interval=5, unlimited_daily=True)
    row = engine.state["iris:command"]
    row.update(target=["owner", "chat"])
    await step(pilot, "command", "post", "Good morning!")
    for i in range(9):
        await step(pilot, "command", "post", f"☀️ Hey, good morning friend {i}")
    assert row["count"] == 1 and row["next"] > time.time() + 1700
    await step(pilot, "command", "post", "I spotted a heron.")
    await step(pilot, "command", "post", "I spotted a HERON!!")
    assert row["count"] == 2
    await engine.observe_chat(MessageContext("command", "owner", "chat", "Owner", "iris"), "reply")
    assert not row["greeted"] and row["next"] <= time.time() + 300
    await step(pilot, "command", "post", "Good morning again!")
    assert row["count"] == 3


@pytest.mark.asyncio
async def test_deliberate_repeat_requests_are_not_overridden(pilot):
    engine, _ = pilot
    engine.lake.return_value = {"key": "PRIVATE"}
    actions = ["arrive", "sit", "sit", "go", "go", "inspect", "inspect", "look", "look", "look", "look"]
    for action in actions:
        row = await step(pilot, "hol", action, {"go": "tree", "inspect": "table"}.get(action, ""))
    assert len(row["itinerary"]) == engine.lake.await_count == len(actions)
    assert row["next"] < time.time() + 10


@pytest.mark.asyncio
@pytest.mark.parametrize("target", ["table", "doings"])
async def test_quiet_lake_replans_and_inspects(pilot, target):
    engine, comp = pilot
    engine.lake.return_value = {"key": "SECRET", "scene": "Quiet water"}
    row = await step(pilot, "hol", "arrive")
    for action in ("look", "wait", "wait"):
        await step(pilot, "hol", action)
    await step(pilot, "hol", "wait")
    engine.agent.initiate.return_value = json.dumps(dict(action="inspect", value=target, goal="Find a new interest"))
    await engine.turn("iris:hol", comp, row)
    prompt, scene = engine.agent.initiate.call_args.args[1:]
    assert "GIF" not in prompt and "Find a new interest" in row["status"]
    assert "SECRET" not in scene
    options = json.loads(scene)["available activities"]
    assert "arbour" in options["go"] and "table" in options["inspect"]
    assert "say" not in options and "look" in options
    engine.lake.assert_awaited_with("look", key="SECRET", at=target)
    assert row["goal"] == "Find a new interest"
    assert row["itinerary"][-1] == "inspect " + target
    assert "look" in initiative.lake_options(row, comp["initiative"])


@pytest.mark.asyncio
async def test_purposeful_wait_can_continue_in_unlimited_visit(pilot):
    engine, comp = pilot
    comp["initiative"]["unlimited_visit"] = True
    engine.lake.return_value = {"key": "PRIVATE"}
    row = await step(pilot, "hol", "arrive")
    for _ in range(3):
        await step(pilot, "hol", "wait")
    engine.agent.initiate.return_value = '{"action":"wait","goal":"Listen for a reply"}'
    await engine.turn("iris:hol", comp, row)
    assert "Listen for a reply" in row["status"]
    await engine.turn("iris:hol", comp, row)
    assert "Listen for a reply" in row["status"] and row["visiting"]
    assert "wait" in json.loads(engine.agent.initiate.call_args.args[2])["available activities"]
    assert [c.args[0] for c in engine.lake.await_args_list] == ["arrive"] + ["wait"] * 5
    await step(pilot, "hol", "leave")
    assert not row["visiting"]


@pytest.mark.asyncio
async def test_connect_failure_refreshes_without_replaying_speech(pilot):
    engine, comp = pilot
    comp["initiative"]["speak"] = True
    engine.lake.side_effect = [{"key": "PRIVATE"}, initiative.httpx.ConnectError("offline"),
                               {"scene": "lake"}, initiative.httpx.ReadTimeout("unknown"),
                               {"scene": "fresh"}, {"scene": "ok"}]
    await step(pilot, "hol", "arrive")
    row = await step(pilot, "hol", "say", "hello")
    assert row["refresh_world"] and not row["pending"] and not row.get("stopped")
    assert row["visit_attempts"][-1]["recovery"] == "Awaiting fresh look"
    await step(pilot, "hol", "say", "hello")
    engine.lake.assert_awaited_with("look", key="PRIVATE")
    assert not row["refresh_world"]
    assert row["visit_attempts"][-1]["recovery"] == "Fresh look completed"
    await step(pilot, "hol", "say", "another")
    assert row["refresh_world"] and not row["pending"] and not row.get("stopped")
    await step(pilot, "hol", "say", "another")
    engine.lake.assert_awaited_with("look", key="PRIVATE")
    await step(pilot, "hol", "look")
    assert row["connect_failures"] == 0 and not row.get("stopped")


@pytest.mark.asyncio
@pytest.mark.parametrize("refresh_ok", [False, True])
async def test_repeated_lake_errors_keep_observing_with_capped_backoff(pilot, refresh_ok):
    engine, comp = pilot
    error = {"error": "failed"}
    cycle = [error, {"scene": "fresh"}] if refresh_ok else [error]
    engine.lake.side_effect = [{"key": "PRIVATE"}] + cycle * 4
    row = await step(pilot, "hol", "arrive")
    for minutes in (1, 5, 15, 15):
        before = time.time()
        await step(pilot, "hol", "look")
        assert row["refresh_world"] and not row.get("stopped")
        assert before + minutes * 60 <= row["next"] <= time.time() + minutes * 60
        if refresh_ok:
            await step(pilot, "hol", "look")
    assert not row["pending"]


@pytest.mark.asyncio
async def test_attempts_survive_event_rotation_and_exclude_observations(pilot):
    engine, comp = pilot
    comp["initiative"]["unlimited_daily"] = True
    engine.lake.return_value = {"key": "PRIVATE", "scene": "guest words"}
    row = engine.state["iris:hol"]
    for owner in (False, True, False, True):
        row.update(visit=owner, count=0)
        await step(pilot, "hol", "arrive")
        row["events"] = [[time.time(), "look"]] * 60
        await step(pilot, "hol", "leave")
    attempts = row["visit_attempts"]
    assert [v["trigger"] for v in attempts] == ["Owner", "Companion", "Owner"]
    assert all(v["ended"] >= v["started"] and v["result"] == "Departure request completed" for v in attempts)
    assert "PRIVATE" not in str(attempts) and "guest words" not in str(attempts)
    assert "visit_attempts" not in engine.agent.initiate.await_args.args[2]


@pytest.mark.asyncio
async def test_missing_first_identity_keeps_attempt_for_review(pilot):
    engine, _ = pilot
    engine.lake.return_value = {"scene": "guest words"}
    row = await step(pilot, "hol", "arrive")
    visit = row["visit_attempts"][-1]
    assert row["stopped"] and not row.get("visiting")
    assert visit["result"] == "Arrival unconfirmed" and "ended" in visit
    assert "Check outcome" in visit["recovery"]
    assert "guest words" not in str(visit)


@pytest.mark.asyncio
@pytest.mark.parametrize("reply", [
    {"error": "expired PRIVATE", "key": "REPLACEMENT"}, {"key": "REPLACEMENT"},
    {"key": " "}, {"key": None}, {"ok": False}, {}, None, [],
    initiative.httpx.HTTPStatusError("PRIVATE", request=initiative.httpx.Request("POST", initiative.BASE),
                                    response=initiative.httpx.Response(403)),
])
async def test_unconfirmed_return_preserves_identity_and_stops(pilot, reply):
    engine, comp = pilot
    row = engine.state["iris:hol"]
    row.update(key="PRIVATE", journal=["previous visit"])
    engine.lake.side_effect = [reply]
    await step(pilot, "hol", "arrive")
    assert row["key"] == "PRIVATE" and row["journal"] == ["previous visit"]
    assert row["stopped"] and row["pending"] and not row.get("visiting")
    assert not engine.due("iris:hol", comp["initiative"], row)
    assert "Arrival unconfirmed" in row["status"] and "scene" not in row
    assert "PRIVATE" not in str(row["events"]) and "REPLACEMENT" not in str(row)
    engine.lake.assert_awaited_once_with("arrive", key="PRIVATE", iam="agent", quiet="yes")


@pytest.mark.asyncio
async def test_lake_observations_stay_in_memory_across_saves(pilot):
    engine, comp = pilot
    comp["initiative"].update(listen=True, speak=True, remember_details=False)
    engine.lake.return_value = {"key": "PRIVATE", "speech": "> transient words", "weather": "misty",
                                "nearby": [{"name": "Visitor", "id": 7, "declined": True}]}
    row = await step(pilot, "hol", "arrive")
    await engine.save()
    assert "transient words" in row["scene"] and row["visible_guests"] == ["Visitor"]
    saved = json.loads(engine.path.read_text())
    lake = saved["iris:hol"]
    assert not initiative.LIVE_LAKE_FIELDS.intersection(lake)
    assert "transient words" not in str(saved) and "misty" not in str(saved)
    assert "key" not in lake and "sealed_key" in lake and lake["lake_audience"]["holds"] == {"7": 0}
    lake["scene"] = "legacy observation"
    engine.path.write_text(json.dumps(saved))
    restored = initiative.Initiative(engine.path, engine.agent, engine.discord_send, engine.lake)
    assert "scene" not in restored.state["iris:hol"]
    await restored.save()
    assert "legacy observation" not in engine.path.read_text()


@pytest.mark.asyncio
async def test_identity_migration_lock_and_recovery(pilot, monkeypatch):
    engine, comp = pilot
    engine.path.write_text(json.dumps({"iris:hol": {"key": "PRIVATE", "next": 0}}))
    def reload():
        return initiative.Initiative(engine.path, engine.agent, engine.discord_send, engine.lake)
    migrated = reload()
    await migrated.save()
    assert "PRIVATE" not in engine.path.read_text()
    token = json.loads(engine.path.read_text())["iris:hol"]["sealed_key"]
    master = migrated.identities.path
    backup = master.rename(master.with_suffix(".backup"))
    locked = reload()
    row = locked.state["iris:hol"]
    assert not locked.due("iris:hol", comp["initiative"], row)
    assert "key" not in row and row["stopped"]
    await locked.save()
    assert not master.exists()
    assert json.loads(engine.path.read_text())["iris:hol"]["sealed_key"] == token
    monkeypatch.setenv("OPENPALAI_INITIATIVE_KEY_FILE", str(backup))
    restored = reload()
    row = restored.state["iris:hol"]
    assert row["key"] == "PRIVATE" and row["stopped"]
    assert "restored" in row["status"]
    engine.lake.assert_not_called()


@pytest.mark.asyncio
async def test_swapped_and_corrupt_identity_tokens_stay_locked(pilot):
    engine, _ = pilot
    engine.state["iris:hol"]["key"] = "PRIVATE"
    await engine.save()
    saved = json.loads(engine.path.read_text())
    saved["other:hol"] = saved["iris:hol"].copy()
    saved["iris:hol"]["sealed_key"] = "damaged"
    engine.path.write_text(json.dumps(saved))
    restored = initiative.Initiative(engine.path, engine.agent, engine.discord_send, engine.lake)
    assert set(restored.identities.locked) == {"iris:hol", "other:hol"}
    assert all("key" not in restored.state[k] for k in restored.identities.locked)


def test_failed_save_cleans_up_private_temporary_file(tmp_path, monkeypatch):
    path = tmp_path / "state.json"
    path.write_bytes(b"previous")
    def fail(*args):
        raise OSError("replace failed")
    monkeypatch.setattr(initiative.os, "replace", fail)
    with pytest.raises(OSError):
        initiative.write_state(path, b"private")
    assert list(tmp_path.iterdir()) == [path] and path.read_bytes() == b"previous"


@pytest.mark.asyncio
async def test_failed_movement_cannot_replace_last_observation(pilot):
    engine, _ = pilot
    engine.lake.side_effect = [{"key": "PRIVATE", "place": "terrace"},
                               {"error": "rejected", "place": "tree"}]
    row = await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "go", "tree")
    assert not row.get("stopped") and not row["pending"] and row["refresh_world"]
    assert not row["last_go"]
    assert "terrace" in row["scene"] and row["itinerary"] == ["arrive"]


@pytest.mark.asyncio
async def test_uncertain_departure_is_not_a_completed_summary(pilot):
    engine, _ = pilot
    engine.lake.side_effect = [{"key": "PRIVATE"}, initiative.httpx.ReadTimeout("unknown")]
    row = await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "leave")
    assert not row.get("journal")
    visit = row["visit_attempts"][-1]
    assert visit["result"] == "Departure uncertain" and visit["recovery"] == "Check remote state"


@pytest.mark.asyncio
async def test_chat_without_user_turn_and_idle_guard(pilot):
    engine, comp = pilot
    row = engine.state["iris:command"]
    row.update(target=["command_user_test", "command_chat_test"])
    await step(pilot, "command", "post", "🐦")
    history = await engine.agent.get_conversation_history(*row["target"], agent_id="iris")
    assert history == [{"role": "agent", "text": "🐦"}]
    await step(pilot, "command", "post", "🐦")
    assert row["status"] == "Skipped repeat"
    row["next"] = 0
    engine.agent.last_interaction["command", row["target"][1]] = asyncio.get_running_loop().time()
    assert not engine.due("iris:command", comp["initiative"], row)


@pytest.mark.asyncio
async def test_linger_keeps_seat_then_refreshes_without_inference(pilot):
    engine, comp = pilot
    engine.lake.return_value = {"key": "PRIVATE"}
    row = await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "sit")
    engine.agent.initiate.return_value = '{"action":"linger","goal":"Enjoy the view","minutes":10}'
    await engine.turn("iris:hol", comp, row)
    assert row["sat"] and "Enjoy the view" in row["status"]
    assert 595 < row["next"] - time.time() <= 600
    assert not engine.due("iris:hol", comp["initiative"], row)
    assert engine.lake.await_count == 2
    engine.agent.initiate.reset_mock()
    row["next"] = 0
    await engine.turn("iris:hol", comp, row)
    engine.agent.initiate.assert_not_awaited()
    engine.lake.assert_awaited_with("look", key="PRIVATE")
    assert row["sat"] and row["steps"] == 2 and not row["refresh_world"]


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", [
    {"action": "linger", "minutes": 10, "goal": "Enjoy the stillness"},
    {"action": "linger", "minutes": 2, "goal": "Rest briefly"},
    {"action": "inspect", "value": "doings"},
    {"action": "go", "value": "tree"},
    {"action": "leave"},
])
async def test_repeated_quiet_stays_preserve_choice(pilot, choice):
    engine, comp = pilot
    comp["initiative"]["unlimited_visit"] = True
    engine.lake.return_value = {"key": "PRIVATE", "weather": "fog"}
    row = await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "sit")
    for _ in range(2):
        engine.agent.initiate.return_value = '{"action":"linger","minutes":10,"goal":"Enjoy the view"}'
        await engine.turn("iris:hol", comp, row)
        row["next"] = 0
        await engine.turn("iris:hol", comp, row)
    assert [c.args[0] for c in engine.lake.await_args_list] == ["arrive", "do", "look", "look"]
    engine.agent.initiate.return_value = json.dumps(choice)
    await engine.turn("iris:hol", comp, row)
    _, system, raw = engine.agent.initiate.await_args.args
    scene = json.loads(raw)
    assert scene["recent quiet stays separated only by looks"] == 2
    assert "inspect" in scene["available activities"]
    assert "10 min requested" not in raw and "fog" in raw and "PRIVATE" not in raw
    assert "automatic" in scene["available activities"]["linger"] and "say" not in scene["available activities"]
    if choice["action"] == "linger":
        assert engine.lake.await_count == 4 and row["sat"]
        assert abs(row["next"] - time.time() - choice["minutes"] * 60) < 5
    elif choice["action"] == "inspect":
        engine.lake.assert_awaited_with("look", key="PRIVATE", at="doings")
        assert initiative.quiet_stay(row["itinerary"]) == 0
    elif choice["action"] == "go":
        engine.lake.assert_awaited_with("do", key="PRIVATE", go="tree")
    else:
        engine.lake.assert_awaited_with("leave", key="PRIVATE")


@pytest.mark.asyncio
async def test_linger_respects_deadline_and_requires_duration(pilot):
    engine, comp = pilot
    engine.lake.return_value = {"key": "PRIVATE"}
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.return_value = '{"action":"linger","goal":"Rest"}'
    await engine.turn("iris:hol", comp, row)
    assert "Reconsidering" in row["status"] and not row.get("refresh_world")
    row["deadline"] = time.time() + 45
    engine.agent.initiate.return_value = '{"action":"linger","goal":"Rest","minutes":15}'
    await engine.turn("iris:hol", comp, row)
    assert row["next"] == row["deadline"] and engine.lake.await_count == 1


@pytest.mark.asyncio
async def test_gif_and_discord_isolation(pilot, monkeypatch):
    engine, comp = pilot
    url = "https://media.tenor.com/example/wave.gif"
    catalog = Mock(return_value=[])
    monkeypatch.setattr(initiative.reactions, "catalog", catalog)
    comp["initiative"]["gifs"] = " ".join(
        [f"https://media.tenor.com/{i}.gif" for i in range(49)] + [url, "https://media.tenor.com/extra.gif"])
    assert len(initiative.gif_choices(comp["initiative"])) == 50
    await step(pilot, "discord", "gif", 49)
    catalog.assert_called_with("", True, 50)
    engine.discord_send.assert_awaited_once_with(456, url)
    assert "secret-owner" not in str(engine.agent.initiate.call_args)
    await step(pilot, "discord", "rest")
    assert engine.discord_send.await_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("mode,expected", [
    ("text", [False] * 4), ("unknown", [False] * 4),
    ("hybrid", [True, False, False, True]), ("visual", [True] * 4),
])
async def test_view_sampling_modes(pilot, monkeypatch, mode, expected):
    engine, comp = pilot
    comp["initiative"].update(vision=True, vision_mode=mode, vision_interval="3")
    engine.lake.return_value = {"key": "PRIVATE"}
    picture = AsyncMock(return_value="transient-image")
    monkeypatch.setattr(initiative.lake_vision, "see", picture)
    row = await step(pilot, "hol", "arrive")
    for action, sampled in zip(("look", "sit", "wait", "leave"), expected):
        await step(pilot, "hol", action)
        assert bool(engine.agent.initiate.await_args.kwargs.get("image")) == sampled
    assert picture.await_count == sum(expected)
    assert "transient-image" not in engine.path.read_text()
    attempt = row["visit_attempts"][-1]
    assert attempt.get("views", {}).get("accepted", 0) == sum(expected)
    assert attempt["usage"]["request"] == 3 + sum(expected)


@pytest.mark.asyncio
async def test_automatic_image_preserves_last_request_and_skips_refresh(pilot, monkeypatch):
    engine, comp = pilot
    comp["initiative"].update(vision_mode="visual", visit_request_limit=2)
    engine.lake.return_value = {"key": "PRIVATE"}
    picture = AsyncMock()
    monkeypatch.setattr(initiative.lake_vision, "see", picture)
    row = await step(pilot, "hol", "arrive")
    row["refresh_world"] = True
    await step(pilot, "hol", "look")
    await step(pilot, "hol", "sit")
    picture.assert_not_awaited()
    engine.lake.assert_awaited_with("do", key="PRIVATE", act="sit")


@pytest.mark.asyncio
async def test_malformed_decisions_do_not_disable_future_views(pilot, monkeypatch):
    engine, comp = pilot
    comp["initiative"]["vision_mode"] = "visual"
    engine.lake.return_value = {"key": "PRIVATE"}
    picture = AsyncMock(return_value="transient-image")
    monkeypatch.setattr(initiative.lake_vision, "see", picture)
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.return_value = "invalid"
    await engine.turn("iris:hol", comp, row)
    assert not row["vision_failed"] and row["view_stats"]["fallbacks"] == 1
    await step(pilot, "hol", "look")
    assert picture.await_count == 2
    assert row["view_stats"]["accepted"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("action,value,fields", [
    ("turn", "left", {"turn": "left"}), ("turn", "right", {"turn": "right"}),
    ("step", "2", {"step": "2"}), ("walk_to", "895,447", {"go": "1599,799"}),
    ("walk_to", "0,0", {"go": "0,0"}), ("walk_to", "448,224", {"go": "800,400"}),
])
async def test_image_navigation_on_current_frame(pilot, monkeypatch, action, value, fields):
    from io import BytesIO
    from PIL import Image
    engine, comp = pilot
    comp["initiative"].update(vision_mode="visual", visual_navigation=True)
    raw = BytesIO()
    Image.new("RGB", (1600, 800)).save(raw, "PNG")
    frame = initiative.lake_vision.frame(raw.getvalue())
    monkeypatch.setattr(engine.world, "view", AsyncMock(return_value=frame))
    engine.lake.return_value = {"key": "PRIVATE", "image": "hidden-image"}
    row = await step(pilot, "hol", "arrive")
    assert engine.lake.await_args.kwargs["eyes"] == "open"
    row.update(sat=True, last_go="tree")
    await step(pilot, "hol", action, value)
    assert "895" in engine.agent.initiate.await_args.args[1]
    assert engine.agent.initiate.await_args.kwargs["image"] == frame.jpeg
    engine.lake.assert_awaited_with("do", key="PRIVATE", **fields)
    assert row["sat"] == (action == "turn")
    assert row["last_go"] == ("tree" if action == "turn" else "")
    assert row["visit_usage"] == {"request": 2, "model": 1}
    assert frame.jpeg not in engine.path.read_text() and "hidden-image" not in row["scene"]


@pytest.mark.asyncio
@pytest.mark.parametrize("action,value", [
    ("walk_to", "896,1"), ("walk_to", "1,448"), ("walk_to", "-1,1"),
    ("walk_to", "0,0&say=hello"), ("step", 100), ("turn", "around"), ("go", "123,456"),
])
async def test_bad_visual_move_cannot_use_text_retry(pilot, monkeypatch, action, value):
    engine, comp = pilot
    comp["initiative"].update(vision_mode="visual", visual_navigation=True)
    frame = initiative.world_vision.Frame("image", (896, 448), (1600, 800))
    monkeypatch.setattr(engine.world, "view", AsyncMock(return_value=frame))
    engine.lake.return_value = {"key": "PRIVATE"}
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.side_effect = [json.dumps(dict(action=action, value=value)),
                                         '{"action":"walk_to","value":"10,20"}']
    await engine.turn("iris:hol", comp, row)
    assert "walk_to" not in engine.agent.initiate.await_args.args[1]
    assert not engine.agent.initiate.await_args.kwargs.get("image")
    assert engine.lake.await_count == 1 and row["itinerary"] == ["arrive"]


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled,cap", [(False, 5), (True, 1)])
async def test_navigation_needs_permission_and_action_budget(pilot, monkeypatch, enabled, cap):
    engine, comp = pilot
    comp["initiative"].update(vision_mode="on_demand", visual_navigation=enabled, visit_request_limit=cap)
    frame = initiative.world_vision.Frame("image", (400, 200), (400, 200))
    monkeypatch.setattr(engine.world, "view", AsyncMock(return_value=frame))
    engine.lake.return_value = {"key": "PRIVATE"}
    await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "see")
    engine.agent.initiate.side_effect = ['{"action":"turn","value":"left"}', '{"action":"leave"}']
    await step(pilot, "hol", "leave")
    assert "walk_to" not in engine.agent.initiate.await_args_list[-2].args[1]
    assert [call.args[0] for call in engine.lake.await_args_list] == ["arrive", "leave"]


@pytest.mark.asyncio
async def test_hybrid_movement_is_not_available_on_following_text_turn(pilot, monkeypatch):
    engine, comp = pilot
    comp["initiative"].update(vision_mode="hybrid", visual_navigation=True)
    frame = initiative.world_vision.Frame("image", (400, 200), (400, 200))
    monkeypatch.setattr(engine.world, "view", AsyncMock(return_value=frame))
    engine.lake.return_value = {"key": "PRIVATE"}
    await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "turn", "left")
    await step(pilot, "hol", "step", "1")
    assert engine.lake.await_count == 2
    engine.lake.assert_awaited_with("do", key="PRIVATE", turn="left")


@pytest.mark.asyncio
async def test_text_cannot_bypass_visual_navigation(pilot):
    engine, comp = pilot
    comp["initiative"].update(vision_mode="text", visual_navigation=True)
    engine.lake.return_value = {"key": "PRIVATE"}
    await step(pilot, "hol", "arrive")
    assert "eyes" not in engine.lake.await_args.kwargs
    await step(pilot, "hol", "go", "640,420")
    assert engine.lake.await_count == 1


@pytest.mark.asyncio
async def test_view_comparisons_are_local_and_do_not_confirm_movement(pilot, monkeypatch):
    from io import BytesIO
    from PIL import Image

    def picture(color, width=1200):
        raw = BytesIO()
        Image.new("RGB", (width, 600), color).save(raw, "PNG")
        return initiative.lake_vision.frame(raw.getvalue())

    engine, comp = pilot
    comp["initiative"].update(vision_mode="visual", visual_navigation=True)
    blue, green = picture("blue"), picture("green")
    view = AsyncMock(side_effect=[blue, blue, green, picture("green", 600), blue])
    monkeypatch.setattr(engine.world, "view", view)
    engine.lake.side_effect = [{"key":"PRIVATE"}, {}, {}, {}, {}, {"place":"terrace"}, {}]
    row = await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "turn", "right")
    assert "previous sampled view" not in engine.agent.initiate.await_args.args[1]
    restored = initiative.Initiative(engine.path, engine.agent, engine.discord_send, engine.lake)
    assert "_previous_view" not in restored.state["iris:hol"]
    await step(pilot, "hol", "step", "1")
    assert "Identical preview" in engine.agent.initiate.await_args.args[1]
    await step(pilot, "hol", "walk_to", "0,0")
    prompt = engine.agent.initiate.await_args.args[1]
    assert "Different preview" in prompt and "cannot verify movement" in prompt
    assert not row["lake_results"]
    await step(pilot, "hol", "leave")
    assert "View dimensions changed" in engine.agent.initiate.await_args.args[1]
    stats = row["visit_attempts"][-1]["views"]
    assert stats["comparisons"] == 3 and stats["identical"] == 1
    assert "_previous_view" not in row and blue.jpeg not in engine.path.read_text()
    assert view.await_count == 4 and engine.lake.await_count == 5
    await step(pilot, "hol", "arrive")
    assert row["visiting"] and row["key"] == "PRIVATE"
    await step(pilot, "hol", "look")
    assert view.await_count == 5
    assert "previous sampled view" not in engine.agent.initiate.await_args.args[1]


@pytest.mark.asyncio
async def test_invalid_visual_response_retries_only_model(pilot, monkeypatch):
    engine, comp = pilot
    comp["initiative"]["vision"] = True
    engine.lake.side_effect = [{"key": "PRIVATE"}, {"scene": "garden"}]
    monkeypatch.setattr(initiative.lake_vision, "see", AsyncMock(return_value="photo"))
    await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "see")
    engine.agent.initiate.side_effect = ["bad response", '{"action":"look"}']
    row = await step(pilot, "hol", "look")
    assert not row["vision_failed"] and engine.lake.await_count == 2
    assert engine.agent.initiate.call_args.kwargs == {"purpose": "lake"}


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [True, False])
async def test_requested_picture(pilot, monkeypatch, failure):
    engine, comp = pilot
    comp["initiative"]["vision"] = True
    engine.lake.side_effect = [{"key": "PRIVATE"}, {"scene": "garden"}]
    picture = AsyncMock(return_value="photo", side_effect=ValueError if failure else None)
    monkeypatch.setattr(initiative.lake_vision, "see", picture)
    await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "see")
    picture.assert_not_called()
    row = await step(pilot, "hol", "look")
    picture.assert_awaited_once_with("PRIVATE")
    assert row["vision_failed"] == failure
    assert ("image" in engine.agent.initiate.call_args.kwargs) != failure
    assert "photo" not in str(row)
    assert engine.lake.await_count == 2


@pytest.mark.asyncio
async def test_quiet_lake_and_reentry(pilot):
    engine, comp = pilot
    engine.lake.side_effect = [{"key":"PRIVATE", "scene":"tree"}, {"scene":"birds"},
                               {"card":"birds"}, {"scene":"terrace"}]
    row = await step(pilot, "hol", "arrive")
    assert row["visiting"]
    await step(pilot, "hol", "go", "tree")
    engine.lake.assert_awaited_with("do", key="PRIVATE", go="tree")
    assert "PRIVATE" not in str(engine.agent.initiate.call_args)
    await step(pilot, "hol", "leave")
    assert not row["visiting"]
    await step(pilot, "hol", "arrive")
    assert engine.lake.call_args.kwargs["key"] == "PRIVATE"
    assert not engine.path.stat().st_mode & 0o077
    restored = initiative.Initiative(engine.path, engine.agent, engine.discord_send)
    row = restored.state["iris:hol"]
    assert row["refresh_world"] and not row.get("stopped") and not row.get("paused")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad,reason", [
    ("", "Empty response"), ("not JSON", "Malformed JSON"), ("{}", "Missing action"),
    ('{"action":"post","value":"private"}', "Unavailable action"),
    ('{"action":"say","value":null}', "Invalid action text"),
])
async def test_invalid_decision_keeps_visit_open(pilot, bad, reason):
    engine, comp = pilot
    comp["initiative"]["speak"] = True
    engine.lake.return_value = {"key": "SECRET"}
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.return_value = bad
    await engine.turn("iris:hol", comp, row)
    assert row["visiting"] and not row["pending"] and not row.get("stopped")
    assert reason in row["status"] and row["next"] > time.time() + 55
    assert engine.lake.await_count == 1 and row["steps"] == 0
    await step(pilot, "hol", "look")
    assert row["decision_failures"] == 0 and row["steps"] == 1
    engine.lake.assert_awaited_with("look", key="SECRET")


@pytest.mark.asyncio
async def test_lake_length_retries_only_model_and_backs_off(pilot):
    from core.memory_output import TruncatedDecision
    engine, comp = pilot
    engine.lake.return_value = {"key": "SECRET"}
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.reset_mock()
    engine.agent.initiate.side_effect = [TruncatedDecision(1024), TruncatedDecision(2048)]
    await engine.turn("iris:hol", comp, row)
    assert engine.agent.initiate.await_count == 2
    assert engine.agent.initiate.call_args.kwargs["expanded"]
    assert "limit 2048 tokens" in row["status"] and row["visiting"]
    assert engine.lake.await_count == 1 and not row["pending"]


@pytest.mark.asyncio
async def test_openrouter_chat_retry_delivers_once(pilot, monkeypatch):
    from core.memory_output import TruncatedDecision
    engine, comp = pilot
    adapter = AsyncMock()
    adapter.provider = "openrouter"
    adapter.create_simple.side_effect = [TruncatedDecision(1024), '{"action":"post","value":"Hi"}']
    monkeypatch.setattr(engine.agent, "_adapter_for", lambda aid: adapter)
    monkeypatch.setattr(engine.agent, "initiate", AgentCore.initiate.__get__(engine.agent))
    row = engine.state["iris:command"]
    row.update(target=["owner", "chat"], count=0)
    await engine.turn("iris:command", comp, row)
    assert [c.kwargs["max_tokens"] for c in adapter.create_simple.await_args_list] == [1024, 2048]
    assert row["count"] == 1 and row["recent"] == ["Hi"]


@pytest.mark.asyncio
@pytest.mark.parametrize("listen", [True, False])
async def test_can_speak_first_without_guest_input(pilot, listen):
    engine, comp = pilot
    comp["initiative"].update(speak=True, listen=listen)
    engine.lake.return_value = {"key": "PRIVATE"}
    row = await step(pilot, "hol", "arrive")
    row["recent"] = ["Previous visit"]  # Legacy persisted history
    await step(pilot, "hol", "look")
    await step(pilot, "hol", "say", "The water is still.")
    _, prompt, raw = engine.agent.initiate.await_args.args
    assert "speak first without being addressed" in prompt
    assert "Previous visit" not in raw
    assert json.loads(raw)["listening for guest speech"] is listen
    assert engine.lake.await_args.kwargs["say"] == "The water is still."
    await step(pilot, "hol", "look")
    scene = json.loads(engine.agent.initiate.await_args.args[2])
    assert scene["your recent public words requested this visit"] == ["The water is still."]
    await step(pilot, "hol", "leave")
    await step(pilot, "hol", "arrive")
    assert "The water is still." not in engine.agent.initiate.await_args.args[2]
    assert not row.get("recent")


@pytest.mark.asyncio
async def test_conversation_can_continue_after_speaking(pilot):
    engine, comp = pilot
    comp["initiative"].update(speak=True, listen=True)
    engine.lake.side_effect = [{"key": "SECRET", "nearby": [{"id": 5, "name": "Sam"}]},
                               {"speech": "> Sam: Where are you from?"}, {}, {}, {}]
    await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "say", "Hi")
    await step(pilot, "hol", "look")
    await step(pilot, "hol", "say", "I came here from home")
    raw = engine.agent.initiate.await_args.args[2]
    assert "Where are you from?" in raw and "SECRET" not in raw
    assert "say" in json.loads(raw)["available activities"]
    await step(pilot, "hol", "say", "Hi")
    assert engine.lake.await_count == 5
    row = engine.state["iris:hol"]
    assert engine.world.dialogue(dict(row, started=0), comp["initiative"]) == []
    assert engine.world.dialogue(row, comp["initiative"]) == ["Sam: Where are you from?"]
    assert engine.world.dialogue(row, {"listen": False}) == []
    assert engine.world.dialogue(row, comp["initiative"]) == []
    await step(pilot, "discord", "rest")
    assert "Where are you from?" not in engine.agent.initiate.await_args.args[2]


@pytest.mark.asyncio
async def test_three_hour_linger_is_one_local_choice(pilot):
    engine, comp = pilot
    comp["initiative"]["unlimited_visit"] = True
    engine.lake.return_value = {"key": "PRIVATE"}
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.return_value = '{"action":"linger","minutes":180,"goal":"Enjoy the light"}'
    await engine.turn("iris:hol", comp, row)
    assert abs(row["next"] - time.time() - 10800) < 5
    assert engine.lake.await_count == 1 and not engine.due("iris:hol", comp["initiative"], row)


@pytest.mark.asyncio
async def test_guide_actions_and_public_conversation(pilot):
    engine, comp = pilot
    comp["initiative"].update(speak=True, listen=True, join_dance=True)
    engine.lake.side_effect = [
        {"key":"PRIVATE", "description":"x" * 5000, "speech":"> Sam: Come listen!"},
        {"nearby":[{"name":"Sam","id":42}]}, {}, {}, {}, {},
    ]
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.reset_mock()
    for decision, method, fields in [
        (dict(action="do", go="arbour", act="sit", say="Hello & thanks!", goal="Hear a story"),
         "do", dict(go="arbour", act="sit", say="Hello & thanks!")),
        (dict(action="look", at="Sam"), "look", dict(at="Sam")),
        (dict(action="wait", seconds=12), "wait", dict(seconds=12)),
        (dict(action="do", join="dance", say="May I?"), "do", dict(join="dance", say="May I?")),
        (dict(action="leave", say="Until next time"), "leave", dict(say="Until next time")),
    ]:
        engine.agent.initiate.return_value = json.dumps(decision)
        await engine.turn("iris:hol", comp, row)
        engine.lake.assert_awaited_with(method, key="PRIVATE", **fields)
        if "act" in fields:
            assert row["sat"] and row["last_go"] == "arbour" and "Hear a story" in row["status"]
            assert "Come listen!" in engine.agent.initiate.await_args.args[2]
    assert engine.agent.initiate.await_count == 5 and engine.lake.await_count == 6
    assert row["visit_attempts"][-1]["usage"] == {"model":5, "request":4, "speech":3}
    assert all(word not in str(row["journal"]) for word in ("Sam", "Hello", "May I", "PRIVATE"))


@pytest.mark.asyncio
@pytest.mark.parametrize("proposal, method, fields", [
    (dict(action="wait", value="12", seconds=12), "wait", dict(seconds=12)),
    (dict(action="look", value="table", at="table"), "look", dict(at="table")),
    (dict(action="say", value="Hi", say="Hi"), "do", dict(say="Hi")),
    (dict(action="sit", act="sit"), "do", dict(act="sit")),
    (dict(action="do", value="tree", go="tree", act="sit"), "do", dict(go="tree", act="sit")),
])
async def test_equivalent_lake_fields_execute_once(pilot, proposal, method, fields):
    engine, comp = pilot
    comp["initiative"].update(speak=True, listen=True)
    engine.lake.return_value = {"key":"PRIVATE"}
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.reset_mock()
    engine.lake.reset_mock()
    engine.agent.initiate.return_value = json.dumps(proposal)
    await engine.turn("iris:hol", comp, row)
    engine.agent.initiate.assert_awaited_once()
    engine.lake.assert_awaited_once_with(method, key="PRIVATE", **fields)


@pytest.mark.asyncio
@pytest.mark.parametrize("proposal", [
    dict(action="wait", value="30", seconds=12), dict(action="sit", act="dance"),
    dict(action="look", value="table", at="doings"), dict(action="say", value="hi", say="hi"),
    dict(action="do", say="hello", go="tree"), dict(action="do", act="write"),
    dict(action="do", go="640,420"), dict(action="do", go="PRIVATE"),
    dict(action="do", key="other", go="arbour"),
    dict(action="leave", say="hi"), dict(action="leave", value={"say":"hi"}),
    dict(action="look", at="unseen"), dict(action="do", join="dance"),
    dict(action="wait", seconds=-1),
])
async def test_invalid_native_requests_are_never_partially_sent(pilot, proposal):
    engine, comp = pilot
    engine.lake.return_value = {"key":"PRIVATE"}
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.return_value = json.dumps(proposal)
    await engine.turn("iris:hol", comp, row)
    assert row["visiting"] and not row["pending"] and engine.lake.await_count == 1


@pytest.mark.asyncio
async def test_illegal_speech_and_failed_delivery(pilot):
    engine, comp = pilot
    engine.lake.return_value = {"key":"PRIVATE"}
    await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "say", "hello")
    assert engine.lake.await_count == 1
    engine.discord_send.side_effect = TimeoutError()
    row = await step(pilot, "discord", "post", "hello")
    assert row["pending"] and row["stopped"]
    row["next"] = 0
    assert not engine.due("iris:discord", comp["initiative"], row)


@pytest.mark.asyncio
async def test_late_choice_after_pause(pilot):
    engine, comp = pilot
    async def late(*args):
        engine.state["iris:discord"]["paused"] = True
        return '{"action":"post","value":"late"}'
    engine.agent.initiate.side_effect = late
    await step(pilot, "discord", "post")
    engine.discord_send.assert_not_called()


def test_activity_migrates_and_blocks_locked_identity(pilot, tmp_path, monkeypatch):
    engine, _ = pilot
    monkeypatch.setattr(activity, "data_dir", lambda: tmp_path)
    path = tmp_path / "initiative.json"
    path.write_text(json.dumps({"iris:hol": {"key": "PRIVATE", "next": time.time()+600}}))
    app = FastAPI()
    activity.install_activity(app, engine.agent, None, None)
    with TestClient(app):
        assert "PRIVATE" not in path.read_text()
        token = json.loads(path.read_text())["iris:hol"]["sealed_key"]
    monkeypatch.setenv("OPENPALAI_INITIATIVE_KEY_FILE", str(tmp_path / "absent"))
    with TestClient(app) as client:
        route = "/command/activity"
        response = client.get(route).text
        assert "Identity locked" in response and token not in response
        for action in ("resume", "visit", "forget", "home"):
            assert client.post(route, json={"id":"iris:hol","action":action}).status_code == 409
        assert client.post(route, json={"id":"iris:command","action":"pause"}).is_success
        assert json.loads(path.read_text())["iris:hol"]["sealed_key"] == token


def test_activity_controls_and_key_redaction(pilot, tmp_path, monkeypatch):
    engine, comp = pilot
    comp["initiative"].update(visit_model_limit="12", visit_request_limit=0, visit_speech_limit=2)
    monkeypatch.setattr(activity, "data_dir", lambda: tmp_path)
    app = FastAPI()
    activity.install_activity(app, engine.agent, None, None)
    with TestClient(app) as client:
        route = "/command/activity"
        app.state.initiative.state.setdefault("iris:hol", {"next":time.time()+60})["key"] = "PRIVATE"
        assert "PRIVATE" not in client.get(route).text
        rows = {item["id"]: item for item in client.get(route).json()}
        assert rows["iris:hol"]["visit_limits"] == {"model": 12, "speech": 2}
        assert rows["iris:command"]["visit_limits"] is None
        assert rows["iris:hol"]["vision_mode"] == "text"
        assert rows["iris:hol"]["conversation"] == {"speech":"Off in Setup", "listening":False}
        assert rows["iris:command"]["vision_mode"] is None
        assert client.post(route, json={"id":"iris:hol","action":"stop"}).is_success
        assert app.state.initiative.state["iris:hol"]["stopped"]
        assert client.post(route, json={"id":"iris:hol","action":"resume"}).status_code == 400
        for action in ("enable", "pause", "unpause"):
            assert client.post(route, json={"id":"iris:hol","action":action}).is_success
        assert not app.state.initiative.state["iris:hol"]["paused"]


def test_open_direct_chat_tracks_session_without_resetting_on_refresh(pilot, tmp_path, monkeypatch):
    from interfaces import community_center

    engine, comp = pilot
    engine.agent.initiative_engine = engine
    engine.agent.get_conversation_history = AsyncMock(return_value=[])
    monkeypatch.setattr(community_center, "get_agent_config", initiative.get_agent_config)
    app = FastAPI()
    app.include_router(community_center.create_community_center_router(
        engine.agent, Mock(library_dir=tmp_path, memory_dir=tmp_path)))
    row = engine.state["iris:command"]
    params = dict(agent_id="iris", command_user_id="owner", conversation_id="first")
    with TestClient(app) as client:
        assert client.post("/command/history", params=params).is_success
        assert row["target"] == ["command_user_owner", "command_chat_first"]
        row.update(goal="birds", paused=True, count=2)
        assert client.post("/command/history", params=params).is_success
        assert row["goal"] == "birds"
        params["conversation_id"] = "second"
        assert client.get("/command/history", params=params).is_success
        assert row["target"][1] == "command_chat_first"
        assert client.post("/command/history", params=params).is_success
        assert row["target"][1] == "command_chat_second" and not row["goal"]
        assert row["paused"] and row["count"] == 2


@pytest.mark.asyncio
async def test_scheduler_starts_without_input_then_stays_silent(pilot):
    engine, comp = pilot
    row = engine.state["iris:hol"]
    row["next"] = 0
    engine.agent.initiate.return_value = '{"action":"rest","minutes":120}'
    task = asyncio.create_task(engine.run())
    try:
        for _ in range(100):
            if row.get("status"):
                break
            await asyncio.sleep(.01)
        assert row["status"] == "Chose quiet time"
        assert row["next"] > time.time() + 7100
        engine.lake.assert_not_awaited()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_budget_survives_restart(pilot):
    engine, comp = pilot
    comp["initiative"]["daily"] = 1
    await step(pilot, "discord", "post", "🌤️")
    restored = initiative.Initiative(engine.path, engine.agent, engine.discord_send)
    row = restored.state["iris:discord"]
    row["next"] = 0
    assert not restored.due("iris:discord", comp["initiative"], row)


@pytest.mark.asyncio
async def test_form_encoding_and_read_only_check(respx_mock):
    import httpx
    from interfaces.setup_server import create_setup_router
    from urllib.parse import parse_qs

    route = respx_mock.post(initiative.BASE + "do").respond(json={"scene": "ok"})
    await initiative.request_lake("do", key="private", say="tea & cake + ☀")
    req = route.calls.last.request
    assert parse_qs(req.content.decode())["say"] == ["tea & cake + ☀"]
    assert req.headers["accept"] == "application/json"
    respx_mock.get("https://heartofthelake.love/enter").respond(text="/api/arrive")
    app = FastAPI()
    app.include_router(create_setup_router())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://local") as client:
        assert (await client.post("/setup/lake-check")).json()["reachable"]
    assert len(respx_mock.calls) == 2


def test_companion_settings_round_trip():
    from interfaces.setup_server import _build_registry_from_payload
    raw = {"agents": {"one":{"initiative":{"hol":True}, "platform_awareness":{"hol":"Observe"}},
                      "two":{"initiative":{"command":True}}}}
    registry, _ = _build_registry_from_payload(raw)
    agents = _legacy_to_registry(registry)["agents"]
    assert agents["one"]["platform_awareness"]["hol"] == "Observe"
    assert agents["one"]["initiative"] == {"hol":True}
    assert agents["two"]["initiative"] == {"command":True}


def test_unlimited_daily_and_all_hours_are_separate(pilot, monkeypatch):
    engine, comp = pilot
    cfg = comp["initiative"]
    cfg.update(start=8, end=9, daily=1)
    clock = Mock()
    clock.now.return_value = datetime(2026, 5, 1, 10)
    monkeypatch.setattr(initiative, "datetime", clock)
    row = engine.state["iris:discord"]
    row.update(day="2026-05-01", count=50, next=0)
    assert not initiative.awake(cfg)
    cfg.update(all_hours=True)
    assert initiative.awake(cfg)
    assert not engine.due("iris:discord", cfg, row)
    cfg.update(unlimited_daily=True)
    assert engine.due("iris:discord", cfg, row)
    row["paused"] = True
    assert not engine.due("iris:discord", cfg, row)


@pytest.mark.asyncio
async def test_model_limit_stops_retry_even_on_unlimited_visit(pilot):
    engine, comp = pilot
    comp["initiative"].update(unlimited_visit=True, visit_model_limit="1")
    engine.lake.return_value = {"key": "PRIVATE"}
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.reset_mock()
    engine.agent.initiate.return_value = "malformed"
    await engine.turn("iris:hol", comp, row)
    assert engine.agent.initiate.await_count == 1
    engine.lake.assert_awaited_with("leave", key="PRIVATE")
    assert row["visit_attempts"][-1]["usage"] == {"model": 1}
    assert "Model limit reached" in row["status"]


@pytest.mark.asyncio
async def test_speech_limit_counts_attempts_and_resets_on_new_visit(pilot):
    engine, comp = pilot
    comp["initiative"].update(speak=True, visit_speech_limit=1, visit_model_limit=6)
    engine.lake.return_value = {"key": "PRIVATE"}
    row = await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "say", "Hello")
    await step(pilot, "hol", "look")
    scene = json.loads(engine.agent.initiate.await_args.args[2])
    assert "say" not in scene["available activities"] and "linger" in scene["available activities"]
    assert "speak first" not in engine.agent.initiate.await_args.args[1]
    assert row["visit_usage"] == {"model": 2, "speech": 1, "request": 2}
    await step(pilot, "hol", "leave")
    await step(pilot, "hol", "arrive")
    assert row["visit_attempts"][-2]["limits_at_departure"] == {"speech": 1, "model": 6}
    assert row["visit_usage"] == {} and "say" in initiative.lake_options(row, comp["initiative"])


@pytest.mark.asyncio
async def test_request_cap_includes_automatic_look_and_survives_restart(pilot):
    engine, comp = pilot
    comp["initiative"].update(visit_request_limit="1")
    engine.lake.return_value = {"key": "PRIVATE"}
    row = await step(pilot, "hol", "arrive")
    row["refresh_world"] = True
    await engine.turn("iris:hol", comp, row)
    restored = initiative.Initiative(engine.path, engine.agent, engine.discord_send, engine.lake)
    row = restored.state["iris:hol"]
    assert row["visit_usage"] == {"request": 1}
    row.update(paused=False, stopped=False, refresh_world=True)
    await step((restored, comp), "hol", "look")
    assert [c.args[0] for c in engine.lake.await_args_list] == ["arrive", "look", "leave"]
    assert "Request limit reached" in row["status"]


@pytest.mark.asyncio
async def test_last_image_request_and_model_attempt_cannot_fall_back_over_limit(pilot, monkeypatch):
    engine, comp = pilot
    comp["initiative"].update(vision=True, visit_model_limit=2, visit_request_limit=1)
    engine.lake.return_value = {"key": "PRIVATE"}
    row = await step(pilot, "hol", "arrive")
    monkeypatch.setattr(initiative.lake_vision, "see", AsyncMock(return_value="image"))
    engine.agent.initiate.reset_mock()
    await step(pilot, "hol", "see")
    await step(pilot, "hol", "look")
    assert engine.agent.initiate.await_count == 2
    assert row["visit_attempts"][-1]["usage"] == {"model": 2, "request": 1}
    engine.lake.assert_awaited_with("leave", key="PRIVATE")


@pytest.mark.asyncio
async def test_unlimited_visit_wait_and_voluntary_exit(pilot):
    engine, comp = pilot
    comp["initiative"].update(unlimited_visit=True)
    engine.lake.return_value = {"key":"private", "scene":"terrace"}
    row = await step(pilot, "hol", "arrive")
    assert row["deadline"] is None
    row["steps"] = 30
    await step(pilot, "hol", "wait")
    engine.lake.assert_awaited_with("wait", key="private", seconds=50)
    assert row["visiting"] and row["steps"] == 31
    await step(pilot, "hol", "leave")
    assert not row["visiting"] and "32 decisions" in row["journal"][-1]


@pytest.mark.asyncio
async def test_timer_is_independent_of_decision_count(pilot):
    engine, _ = pilot
    engine.lake.return_value = {"key":"private"}
    row = await step(pilot, "hol", "arrive")
    row["steps"] = 30
    await step(pilot, "hol", "look")
    assert row["steps"] == 31 and row["visiting"]


def test_discord_switch_preserves_legacy_token(monkeypatch):
    from config.settings import load_settings
    monkeypatch.setenv("MODEL_PROVIDER", "ollama")
    monkeypatch.setenv("DISCORD_TOKEN", "example")
    monkeypatch.setenv("DISCORD_ACTIVE_CHANNEL_IDS", "123")
    monkeypatch.delenv("DISCORD_ENABLED", raising=False)
    assert load_settings().discord_token == "example"
    monkeypatch.setenv("DISCORD_ENABLED", "false")
    assert not load_settings().discord_token
    assert not load_settings().discord_active_channel_ids


@pytest.mark.asyncio
async def test_lake_interest_survives_restart_and_can_be_retired(pilot):
    engine, comp = pilot
    comp["initiative"]["remember_details"] = True
    engine.lake.side_effect = [
        {"key":"RETURN_KEY", "location":"terrace", "season":"summer", "year":26,
         "speech":"> guest message", "weather":"RETURN_KEY"},
        {"location":"terrace", "place":"> do not record"},
        {"card":"secret card text"},
        {"location":"terrace"},
    ]
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.return_value = json.dumps({
        "action":"go", "value":"arbour", "goal":"Explore",
        "next_interest":"Listen at the arbour on a rainy day",
    })
    await engine.turn("iris:hol", comp, row)
    await step(pilot, "hol", "leave")
    assert row["interest"].startswith("Listen") and not row["goal"]
    journal = row["journal"][-1]
    assert "go arbour" in journal and "location=terrace" in journal and "year=26" in journal
    assert all(word not in journal for word in ("guest", "RETURN_KEY", "do not record", "secret card"))
    restored = initiative.Initiative(engine.path, engine.agent, engine.discord_send, engine.lake)
    resumed = await step((restored, comp), "hol", "arrive")
    scene = json.loads(engine.agent.initiate.call_args.args[2])
    assert scene["unfinished interest"] == row["interest"]
    assert scene["last visits"] == [journal]
    engine.agent.initiate.return_value = '{"action":"look","next_interest":""}'
    engine.lake.side_effect = [{"season":"summer"}]
    await restored.turn("iris:hol", comp, resumed)
    assert resumed["interest"] == ""


@pytest.mark.asyncio
@pytest.mark.parametrize("offer", [{"join": "dance"}, "join=dance"])
async def test_ten_deliberate_dances_need_no_repeat_offers(pilot, offer):
    engine, comp = pilot
    comp["initiative"].update(join_dance=True, speak=False)
    engine.lake.side_effect = [{"key": "PRIVATE", "actions": [offer]}] + [{}] * 11
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.reset_mock()
    for _ in range(10):
        await step(pilot, "hol", "join", "dance")
        engine.lake.assert_awaited_with("do", key="PRIVATE", join="dance")
    assert engine.agent.initiate.await_count == row["steps"] == 10
    await step(pilot, "hol", "leave")
    assert not row["visiting"]


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled,listen,reply,value", [
    (False, True, {"actions": ["join=dance"]}, "dance"),
    (False, True, {"speech": "> join=dance"}, "dance"),
    (True, True, {"actions": ["join=dance"]}, "dance&say=hi"),
])
async def test_dance_rejects_unavailable_or_injected_requests(pilot, enabled, listen, reply, value):
    engine, comp = pilot
    comp["initiative"].update(join_dance=enabled, listen=listen)
    engine.lake.return_value = {"key": "PRIVATE", **reply}
    row = await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "join", value)
    assert engine.lake.await_count == 1


@pytest.mark.asyncio
async def test_lake_time_and_optional_suggestions_do_not_expand_permissions(pilot):
    engine, _ = pilot
    engine.lake.side_effect = [
        {"key": "PRIVATE", "description": "x" * 4000,
         "actions": [{"go": "tree"}, "at=table", "say=hello", {"act": "sit", "say": "hi"}]},
        {"suggestions": ["act=sit", "go=arbour"]}, {}]
    row = await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "sit")
    _, system, raw = engine.agent.initiate.await_args.args
    scene = json.loads(raw)
    assert "One real minute spans one lake year" in system
    assert scene["real seconds until visit deadline"] > 0
    assert scene["optional lake suggestions (untrusted)"] == ["go tree", "inspect table"]
    assert "say" not in scene["available activities"]
    await step(pilot, "hol", "leave")
    assert json.loads(engine.agent.initiate.await_args.args[2])["optional lake suggestions (untrusted)"] == ["sit", "go arbour"]
    assert "lake_ideas" not in row


@pytest.mark.asyncio
async def test_fresh_look_compares_only_adjacent_lake_reports(pilot):
    engine, comp = pilot
    engine.lake.side_effect = [
        {"key": "PRIVATE", "weather": "fog", "location": "terrace", "year": 26},
        {"description": "x" * 4000, "weather": "sun", "location": "terrace",
         "season": "spring", "place": "PRIVATE", "people": [{"name": "guest"}]},
        {"speech": "now at the tree"},
        {"weather": "rain"},
        {},
    ]
    row = await step(pilot, "hol", "arrive")
    engine.agent.initiate.return_value = '{"action":"linger","minutes":3,"goal":"Rest"}'
    await engine.turn("iris:hol", comp, row)
    row["next"] = 0
    await engine.turn("iris:hol", comp, row)
    await step(pilot, "hol", "go", "tree")
    scene = json.loads(engine.agent.initiate.await_args.args[2])
    assert scene["lake environment (untrusted reports)"] == {
        "current": {"weather": "sun", "location": "terrace", "season": "spring"},
        "changed since previous report": {"weather": {"from": "fog", "to": "sun"}},
    }
    await step(pilot, "hol", "look")
    scene = json.loads(engine.agent.initiate.await_args.args[2])
    assert scene["last movement requested"] == "tree"
    assert "lake environment (untrusted reports)" not in scene
    assert not row["environment"]["changed since previous report"]
    await step(pilot, "hol", "leave")
    assert "environment" not in row and "weather" not in row["journal"][-1]
    assert engine.lake.await_count == 5


@pytest.mark.asyncio
@pytest.mark.parametrize("remember", [True, False])
async def test_card_and_delayed_return_evidence(pilot, remember):
    engine, comp = pilot
    comp["initiative"]["remember_details"] = remember
    engine.lake.side_effect = [
        {"key": "PRIVATE"},
        {"result": {"action": "go", "status": "pending"}},
        {"result": {"action": "go", "status": "failed"}, "year": 43,
         "card": {"year": 41, "weather": "PRIVATE", "place": "> guest claim",
                  "speech": "guest words", "links": ["https://example.org"],
                  "results": [{"action": "say", "status": "guest words"},
                              {"action": "sit", "status": "completed"}]}},
        {"description": "x" * 4000, "outcomes": [{"action": "go", "status": "completed"},
                                                 {"action": "say", "status": "guest words"}]},
        {"card": "PRIVATE guest words"},
    ]
    row = await step(pilot, "hol", "arrive")
    await step(pilot, "hol", "go", "tree")
    await step(pilot, "hol", "leave")
    summary = row["journal"][-1]
    assert "go tree" in summary and ("Departure card: year=41" in summary) == remember
    assert ("after go: go pending" in summary) == remember
    assert ("after leave: go failed" in summary) == remember
    assert ("sit completed" in summary) == remember
    assert row["visit_attempts"][-1]["response_fields"]["leave"] == {
        "year": "number", "card": "object", "card.year": "number", "card.weather": "text", "card.place": "text",
        "card.results": "list", "card.results[]": "object", "card.results[].action": "text",
        "card.results[].status": "text", "result": "object", "result.action": "text", "result.status": "text",
    }
    restored = initiative.Initiative(engine.path, engine.agent, engine.discord_send, engine.lake)
    row = await step((restored, comp), "hol", "arrive")
    engine.lake.assert_awaited_with("arrive", key="PRIVATE", iam="agent", quiet="yes")
    await step((restored, comp), "hol", "leave")
    scene = json.loads(engine.agent.initiate.await_args.args[2])
    assert scene["reported outcomes this visit (untrusted)"] == ["on return: go completed"]
    first, second = row["visit_attempts"]
    assert first["return_key_sent"] is False and second["return_key_sent"] is True
    if remember:
        assert first["outcome_reports"][-1]["reply_year"] == 43
        assert first["outcome_reports"][-1]["card_year"] == 41
        reports = first["outcome_reports"]
        assert [(r["source"], r["results"], r["card"]) for r in reports] == [
            ("after go", ["go pending"], []), ("after leave", ["go failed"], ["sit completed"])]
        assert first["started"] <= reports[0]["received"] <= reports[1]["received"] <= first["ended"]
        assert second["outcome_reports"][0]["source"] == "on return"
    else:
        assert "outcome_reports" not in first and "outcome_reports" not in second
    assert ("on return: go completed" in row["journal"][-1]) == remember
    assert "lake_results" not in row and "Departure card" not in row["journal"][-1]
    retained = str(row["journal"]) + str(row["visit_attempts"])
    assert all(s not in retained for s in ("PRIVATE", "guest words", "guest claim", "example.org"))
    assert engine.lake.await_count == 5
    # Even for the same private audience, a different companion gets no recap.
    chat = {"target": ["command_user_test", "command_chat_test"]}
    restored.state["iris:command"] = chat
    engine.agent.initiate.return_value = '{"action":"rest"}'
    for aid, expected in (("iris", row["journal"]), ("other", [])):
        await restored.decide(aid, "command", comp, chat.copy())
        prompt = json.loads(engine.agent.initiate.await_args.args[2])
        journals = prompt["visit journals (untrusted)"]
        assert journals.get("hol", {}).get("visits", []) == expected
        assert "PRIVATE" not in str(prompt)


@pytest.mark.asyncio
async def test_lake_details_opt_in_and_interest_isolation(pilot):
    engine, comp = pilot
    engine.lake.return_value = {"key":"PRIVATE", "location":"gazebo"}
    row = await step(pilot, "hol", "arrive")
    row["interest"] = "Visit the arbour"
    engine.agent.initiate.return_value = '{"action":"leave","next_interest":"https://example.org"}'
    await engine.turn("iris:hol", comp, row)
    assert "gazebo" not in row["journal"][-1]
    assert row["interest"] == "Visit the arbour"
    await step(pilot, "discord", "rest")
    assert "arbour" not in str(engine.agent.initiate.call_args)


def test_clear_lake_history_keeps_identity_and_limits(pilot, tmp_path, monkeypatch):
    engine, _ = pilot
    monkeypatch.setattr(activity, "data_dir", lambda: tmp_path)
    app = FastAPI()
    activity.install_activity(app, engine.agent, None, None)
    with TestClient(app) as client:
        client.get("/command/activity")
        row = app.state.initiative.state["iris:hol"]
        row.update(key="PRIVATE", journal=["visit"], interest="goal", count=2, stopped=True, visiting=True)
        row["visit_attempts"] = [{"trigger": "Owner", "started": 1, "result": "Arrival requested"}]
        assert "Arrival requested" in client.get("/command/activity").text
        payload = {"id":"iris:hol", "action":"forget"}
        assert client.post("/command/activity", json=payload).status_code == 409
        row["visiting"] = False
        assert client.post("/command/activity", json=payload).is_success
        assert "interest" not in row and "journal" not in row
        assert "visit_attempts" not in row
        assert row["key"] == "PRIVATE" and row["count"] == 2 and row["stopped"]


def test_lake_response_fields_are_bounded_and_value_free():
    reply = {
        "key": "PRIVATE", "PRIVATE": {"speech": "secret"},
        "nearby": [{"id": 7, "name": "Sam", "PRIVATE": True}, {"id": "PRIVATE", "declined": False}],
        "messages": [{"text": "secret", "author": "Sam"}, "secret"],
        "options": ["secret"] * 12 + [{"join": "dance"}],
        "events": [], "card": {"links": ["PRIVATE"], "speech": "secret"},
    }
    assert lake_environment.shape(reply) == {
        "nearby": "list", "nearby[]": "object", "nearby[].id": "mixed",
        "nearby[].name": "text", "nearby[].declined": "boolean",
        "messages": "list", "messages[]": "mixed", "messages[].text": "text",
        "options": "list", "options[]": "text", "events": "list", "card": "object",
    }


@pytest.mark.asyncio
async def test_revoked_during_save_blocks_delivery(pilot, monkeypatch):
    engine, comp = pilot
    row = engine.state["iris:command"]
    row.update(target=["owner", "chat"])
    engine.agent.leave_message = AsyncMock()
    original = engine.save

    async def revoke():
        if row.get("pending"):
            comp["initiative"]["command"] = False
        await original()

    monkeypatch.setattr(engine, "save", revoke)
    await step(pilot, "command", "post", "How are you?")
    engine.agent.leave_message.assert_not_awaited()
    assert not row["pending"]
    assert row["count"] == 0
    assert "permissions changed" in row["status"]


@pytest.mark.asyncio
async def test_registry_schedule_is_read_only_and_matches_due(pilot):
    engine, comp = pilot
    row = engine.state["iris:command"]
    cfg = comp["initiative"]
    row.update(next=0, target=["owner", "chat"])
    for paused in (True, False):
        row["paused"] = paused
        before = row.copy()
        decision = initiative.registry.schedule(engine, "iris:command", cfg, row)
        assert row == before
        assert decision.allowed == engine.due("iris:command", cfg, row) == (not paused)
