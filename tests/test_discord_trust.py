import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from core import persona
from core.memory_access import trusted
from interfaces import setup_server


def test_setup_trust_roundtrip(tmp_path, monkeypatch):
    path = tmp_path / "agent_config.json"
    monkeypatch.setattr(persona, "_AGENT_CONFIG_PATH", path)
    monkeypatch.setattr(persona, "_agent_config_cache", None)
    for key, filename in [("_CONFIG_PATH", path), ("_ENV_PATH", tmp_path / ".env"),
                          ("_AGENTS_DIR", tmp_path / "agents"), ("_IDENTITY_DIR", tmp_path / "identity"),
                          ("_NOTES_DIR", tmp_path / "notes"), ("_MEMORY_AGENTS_DIR", tmp_path / "memory")]:
        monkeypatch.setattr(setup_server, key, filename)
    monkeypatch.setattr(setup_server, "_migrate_owner_key", lambda name: None)
    app = FastAPI()
    app.include_router(setup_server.create_setup_router())
    client = TestClient(app)
    cid = "1234567890123456789"
    legacy = "ivy@guild:4:discord_" + cid
    monkeypatch.setenv("TRUSTED_MEMORY_ROOMS", legacy)
    settings = SimpleNamespace(owner_discord_id="1", trusted_rooms=(legacy,))
    ctx = persona.MessageContext("discord", "discord_1", "discord_" + cid, "Pat", "ivy",
                                 guild_id=4, owner_account=True)
    path.write_text(json.dumps({"agents": {"ivy": {"agent_name": "Ivy"}, "ray": {"agent_name": "Ray"}},
                                "default_agent_id": "ray"}))

    def read():
        return client.get("/setup/config").json()["agent_config"]["agents"]

    def save(owner="1"):
        return client.post("/setup/config", json={"env": {"OWNER_DISCORD_ID": owner},
                           "agent_config": {"agents": agents, "default_agent_id": "ray"}})

    agents = read()
    assert agents["ivy"]["discord_memory"] == {"enabled": True, "channels": [cid]}
    agents["ivy"]["agent_name"] = "Renamed"
    assert save("").status_code == 400
    assert save().is_success
    assert trusted(ctx, settings)
    ctx.user_id = "discord_2"
    assert not trusted(ctx, settings)
    ctx.user_id = "discord_1"
    ctx.agent_id = "ray"
    assert not trusted(ctx, settings)
    ctx.agent_id = "ivy"
    for ids in [[], [cid, cid], [int(cid)], ["-2"], ["1e12"]]:
        agents["ivy"]["discord_memory"]["channels"] = ids
        assert save().status_code == 400
    agents["ivy"]["discord_memory"] = {"enabled": True, "channels": ["42"]}
    assert save().is_success
    assert not trusted(ctx, settings)
    ctx.channel_id = "discord_42"
    assert trusted(ctx, settings)
    agents["ivy"]["discord_memory"] = {"enabled": False, "channels": []}
    assert save().is_success
    assert not trusted(ctx, settings)
    ctx.channel_id = "discord_" + cid
    assert not trusted(ctx, settings)
    assert client.delete("/setup/companion/ivy").is_success
    assert not trusted(ctx, settings)
    assert client.post("/setup/companion", json={"agent_name": "Ivy"}).json()["id"] == "ivy-2"
    assert not read()["ivy-2"]["discord_memory"]["enabled"]
    assert not trusted(ctx, settings)


def test_duplicate_routing_rejected_before_save(tmp_path, monkeypatch):
    monkeypatch.setattr(setup_server, "_CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(setup_server, "_ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(setup_server, "_AGENTS_DIR", tmp_path / "agents")
    monkeypatch.setattr(setup_server, "_IDENTITY_DIR", tmp_path / "identity")
    monkeypatch.setattr(setup_server, "_migrate_owner_key", lambda name: None)
    monkeypatch.setattr(persona, "_AGENT_CONFIG_PATH", tmp_path / "config.json")
    monkeypatch.setattr(persona, "_agent_config_cache", None)
    app = FastAPI()
    app.include_router(setup_server.create_setup_router())
    client = TestClient(app)
    agents = {aid: {"platform_bindings": {"discord": {"channels": ["42"]}}} for aid in ("a", "b")}
    body = {"agent_config": {"agents": agents, "default_agent_id": "a"},
            "env": {"DISCORD_ENABLED": "true", "DISCORD_ACTIVE_CHANNEL_IDS": "42,43"}}
    assert client.post("/setup/config", json=body).status_code == 400
    agents["b"]["platform_bindings"]["discord"]["channels"] = ["43"]
    agents["b"]["initiative"] = {"discord": True, "channel": "42"}
    assert client.post("/setup/config", json=body).status_code == 400
    agents["b"]["initiative"]["channel"] = "43"
    assert client.post("/setup/config", json=body).is_success
    assert persona.discord_agent(43) == "b"
