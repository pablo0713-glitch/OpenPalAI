"""Run a second world through production scheduling, controls and recovery offline."""
import json
import time
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import continuity, initiative
from interfaces.activity import install_activity
from interfaces import setup_server


class Garden:
    label = activity_name = "Garden"
    purpose = "initiative"
    uses_identity = False
    refresh_action = "survey"
    live_fields = frozenset({"flowers"})

    def __init__(self):
        self.calls = []
        self.location = "gate"

    def context(self, scene, cfg, row, view):
        if not row.get("visiting"):
            return {"rest": "", "arrive": ""}
        scene["flowers"] = row["flowers"]
        return {"walk": "", "wait": "", "linger": "", "leave": ""}

    def prompt(self, cfg, persona, guidance, actions, visiting):
        return "Garden choices " + actions

    def validate(self, choice, options, row, cfg, visual, image):
        if choice["action"] == "walk" and choice.get("value") != "roses":
            raise initiative.InvalidDecision("Unknown path")

    def speech(self, action, value):
        return None

    async def perform(self, cfg, row, action, value):
        assert "key" not in row
        self.calls.append(action)
        if action == "walk":
            self.location = value
        return self.location

    def accept(self, cfg, row, action, value, data, returning):
        row["flowers"] = data
        return action

    def close_visit(self, row):
        return row.pop("flowers", None)

    def departure_summary(self, cfg, row, card, previous):
        return " • Last sighting " + previous


def test_world_setup_and_private_recall(tmp_path, monkeypatch):
    engine = initiative.Initiative(tmp_path / "state", AsyncMock(), AsyncMock(), AsyncMock())
    engine.register_world("garden", Garden())
    target = ["owner", "direct"]
    engine.state.update({
        "iris:command": {"target": target},
        "iris:garden": {"journal": ["old", "gate", "roses", "home"], "next": 0, "flowers": "hidden"},
        "iris:hol": {"journal": ["terrace"], "key": "lake secret"},
        "other:garden": {"journal": ["other private"]},
    })
    app = FastAPI()
    app.state.initiative = engine
    app.include_router(setup_server.create_setup_router())
    monkeypatch.setattr(setup_server, "_read_dotenv", lambda: {})
    monkeypatch.setattr(setup_server, "_CONFIG_PATH", tmp_path / "missing")
    with TestClient(app) as client:
        worlds = client.get("/setup/config").json()["worlds"]
    assert worlds == [{"code":"hol", "label":"Heart of the Lake"}, {"code":"garden", "label":"Garden"}]
    garden = {"enabled": True, "independent": False}
    cfg = dict(command=True, hol=True, independent=True, all_hours=True, world_visits={"garden":garden})
    cfg.update(speak=True, listen=True, vision_mode="visual", name="Lake name")
    assert engine.visit_config("hol", cfg)["speak"]
    assert not {"speak","listen","vision_mode","name"}.intersection(engine.visit_config("garden", cfg))
    monkeypatch.setattr(initiative, "get_agent_config", lambda: {"agents":{"iris":{"initiative": cfg}}})
    assert "iris:garden" in {key for key, _, _ in engine.targets()}
    row = engine.state["iris:garden"]
    assert not engine.due("iris:garden", cfg, row)
    garden["independent"] = True
    assert engine.due("iris:garden", cfg, row)
    def recall(chat):
        return continuity.visit_journals(engine.state, "iris", cfg, engine.worlds, chat)
    assert recall(target) == {"hol":{"world":"Heart of the Lake","visits":["terrace"]},
                              "garden":{"world":"Garden","visits":["gate", "roses", "home"]}}
    assert not recall(["owner", "other"])
    garden["enabled"] = False
    assert "garden" not in recall(target)
    assert "iris:garden" not in {key for key, _, _ in engine.targets()}


@pytest.mark.asyncio
async def test_registered_world_visit(tmp_path, monkeypatch):
    options = dict(garden=True, hol=True, all_hours=True, independent=True, unlimited_visit=True)
    comp = {"agent_name": "Iris", "initiative": options}
    monkeypatch.setattr(initiative, "get_agent_config", lambda: {"agents": {"iris": comp}})
    agent, lake, garden = AsyncMock(), AsyncMock(), Garden()
    agent.last_interaction = {}
    key = "iris:garden"
    path = tmp_path / "state"

    def start():
        engine = initiative.Initiative(path, agent, AsyncMock(), lake)
        engine.register_world("garden", garden)
        with pytest.raises(ValueError):
            engine.register_world("discord", garden)
        list(engine.targets())
        return engine, engine.state[key]

    engine, row = start()
    row["next"] = 0
    agent.initiate.side_effect = iter(['{"destination":"garden"}', '{"action":"arrive"}',
                                      '{"action":"walk","value":"roses"}', '{"action":"wait"}',
                                      '{"action":"linger","minutes":180}', '{"action":"leave"}'])
    await engine.choose_destination("iris", comp, [key, "iris:hol"])
    selector = json.loads(agent.initiate.await_args_list[0].args[2])
    assert selector["destinations"]["garden"] == "Garden"
    assert selector["activities"]["garden"] == "visit a world"
    assert row["visiting"] and row["flowers"] == "gate"
    for _ in range(3):
        await engine.turn(key, comp, row)
    assert garden.calls == ["arrive", "walk", "wait"]
    assert abs(row["next"] - time.time() - 10800) < 5 and not engine.due(key, options, row)
    assert "flowers" not in json.loads(path.read_text())[key]
    assert not engine.identities.path.exists()
    row["next"] = 0
    await engine.turn(key, comp, row)
    assert garden.calls[-1] == "survey" and agent.initiate.await_count == 5
    engine, row = start()
    assert row["stopped"] and not engine.due(key, options, row)
    app = FastAPI()
    install_activity(app, agent, None, None)
    app.state.initiative = engine
    endpoints = {r.name: r.endpoint for r in app.routes if r.path == "/command/activity"}
    activity = next(item for item in await endpoints["activity"]() if item["id"] == key)
    assert activity["is_world"] and activity["platform_label"] == "Garden"
    await endpoints["control"]({"id": key, "action": "resume"})
    await engine.turn(key, comp, row)
    await engine.turn(key, comp, row)
    assert garden.calls == ["arrive", "walk", "wait", "survey", "survey", "leave"]
    assert not row["visiting"] and "Last sighting roses" in row["journal"][-1]
    assert row["visit_attempts"][-1]["usage"] == {"model": 4, "request": 4}
    assert "lake" not in str(row["journal"]).lower()
    await endpoints["control"]({"id": key, "action": "visit"})
    assert engine.due(key, options, row)
    await engine.turn(key, comp, row)
    assert row["visiting"] and row["visit_attempts"][-1]["trigger"] == "Owner"
    await endpoints["control"]({"id": key, "action": "home"})
    assert garden.calls[-2:] == ["arrive", "leave"] and row["stopped"]
    assert not row["visiting"] and agent.initiate.await_count == 6
    lake.assert_not_called()


@pytest.mark.asyncio
async def test_credentials_are_bound_to_world_even_for_same_companion(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENPALAI_INITIATIVE_KEY_FILE", raising=False)
    path = tmp_path / "state"

    def start():
        engine = initiative.Initiative(path, AsyncMock(), AsyncMock(), AsyncMock())
        garden = Garden()
        garden.uses_identity = True
        engine.register_world("garden", garden)
        return engine

    engine = start()
    engine.state["iris:hol"] = {"key": "lake return secret"}
    engine.state["iris:garden"] = {"key": "garden return secret"}
    await engine.save()
    assert "return secret" not in path.read_text()
    assert start().state == engine.state
    saved = json.loads(path.read_text())
    lake, garden = saved["iris:hol"], saved["iris:garden"]
    lake["sealed_key"], garden["sealed_key"] = garden["sealed_key"], lake["sealed_key"]
    path.write_text(json.dumps(saved))
    restored = start()
    assert set(restored.identities.locked) == {"iris:hol", "iris:garden"}
    assert all(row["stopped"] and "key" not in row for row in restored.state.values())


@pytest.mark.asyncio
async def test_restore_and_return_across_companions_and_worlds(tmp_path, monkeypatch):
    """Rehearse private backup restoration with two independent identity issuers."""
    import shutil

    monkeypatch.delenv("OPENPALAI_INITIATIVE_KEY_FILE", raising=False)
    companions = {
        name: dict(agent_name=name, initiative=dict(
            all_hours=True, hol=True, independent=True, speak=True, listen=True,
            visit_speech_limit=1, visit_request_limit=3,
            world_visits={"garden": {"enabled": True, "independent": True}}))
        for name in ("iris", "rose")
    }
    monkeypatch.setattr(initiative, "get_agent_config", lambda: {"agents": companions})
    issued, returned = [], []

    def identify(world, token):
        if token:
            returned.append((world, token))
            return token
        token = f"credential-{world}-{len(issued)}"
        issued.append((world, token))
        return token

    class ReturningGarden(Garden):
        uses_identity = True

        async def perform(self, cfg, row, action, value):
            assert "speak" not in cfg and "listen" not in cfg
            if action == "arrive":
                row["key"] = identify("garden", row.get("key"))
            return "gate"

    async def lake(action, **fields):
        if action == "arrive":
            return {"key": identify("hol", fields.get("key")), "nearby": [{"id": 12, "name": "Sam"}]}
        return {}

    agent = AsyncMock()
    agent.last_interaction = {}

    def start(folder):
        engine = initiative.Initiative(folder / "initiative.json", agent, AsyncMock(), lake)
        engine.register_world("garden", ReturningGarden())
        list(engine.targets())
        return engine

    async def visit(engine, name, world):
        destination = name + ":" + world
        row = engine.state[destination]
        decisions = [{"action": "arrive"}]
        if world == "hol":
            decisions.append({"action": "do", "say": "Hello", "act": "sit"})
        decisions.extend([{"action": "wait"}, {"action": "leave"}])
        for decision in decisions:
            row["next"] = 0
            assert engine.due(destination, companions[name]["initiative"], row)
            agent.initiate.return_value = json.dumps(decision)
            await engine.turn(destination, companions[name], row)
            assert decision["action"] == "leave" or row.get("visiting"), row.get("status")
            prompt, situation = agent.initiate.await_args.args[1:3]
            assert "credential-" not in prompt + situation
            if world == "garden":
                assert "Sam" not in situation and "Hello" not in situation
            elif decision["action"] == "wait":
                assert "say" not in json.loads(situation)["available activities"]
        assert not row["visiting"]
        usage = row["visit_attempts"][-1]["usage"]
        assert usage == ({"request": 2, "speech": 1, "model": 3} if world == "hol"
                         else {"request": 1, "model": 2})

    original = tmp_path / "original"
    engine = start(original)
    order = [(name, world) for name in companions for world in ("hol", "garden")]
    for name, world in order:
        await visit(engine, name, world)
    assert len(issued) == 4 and not returned
    before = engine.path.read_bytes()
    assert b"credential-" not in before
    copy = tmp_path / "restored"
    shutil.copytree(original, copy)
    restored = start(copy)
    for name, world in reversed(order):
        await visit(restored, name, world)
    assert returned == issued[::-1] and len(issued) == 4
    assert engine.path.read_bytes() == before
