import json
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import discord
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from config.discord_bots import MASK, connections, token_key
from config.settings import load_settings
from core import persona
from core.initiative import Initiative
from core.memory_access import trusted
from interfaces import setup_server
from interfaces.discord_bot.bot import OpenPalAIBot


@pytest.fixture
def registry(tmp_path, monkeypatch):
    path = tmp_path / "agent_config.json"
    monkeypatch.setattr(persona, "_AGENT_CONFIG_PATH", path)
    monkeypatch.setattr(persona, "_agent_config_cache", None)
    for key, filename in [("_CONFIG_PATH", path), ("_ENV_PATH", tmp_path / ".env"),
                          ("_AGENTS_DIR", tmp_path / "agents"), ("_IDENTITY_DIR", tmp_path / "identity"),
                          ("_NOTES_DIR", tmp_path / "notes"), ("_MEMORY_AGENTS_DIR", tmp_path / "memory")]:
        monkeypatch.setattr(setup_server, key, filename)
    monkeypatch.setattr(setup_server, "_migrate_owner_key", lambda name: None)
    monkeypatch.setenv("MODEL_PROVIDER", "ollama")
    monkeypatch.setenv("OWNER_DISCORD_ID", "1")
    setup_server._ENV_PATH.write_text("DISCORD_TOKEN=first.secret\n")
    app = FastAPI()
    app.include_router(setup_server.create_setup_router())
    client = TestClient(app)
    agents = {aid: {"agent_name": aid, "initiative": {"discord": True, "channel": "42"},
                    "platform_bindings": {"discord": {"channels": ["42"]}},
                    "discord_memory": {"enabled": aid == "ivy", "channels": ["42"]}} for aid in ("ivy", "ray")}
    body = {"env": {"OWNER_DISCORD_ID": "1"}, "agent_config": {"agents": agents, "default_agent_id": "ivy"},
            "discord_bots": {aid: dict(enabled=True, active="42", guilds="7", token=token)
                             for aid, token in [("ivy", "first.secret"), ("ray", "second.secret")]}}
    return client, body


def test_token_lifecycle(registry, monkeypatch):
    client, body = registry
    assert client.post("/setup/config", json=body).is_success
    result = client.get("/setup/config")
    for token in ("first.secret", "second.secret"):
        assert token not in result.text and token not in setup_server._CONFIG_PATH.read_text()
    body["discord_bots"] = result.json()["discord_bots"]
    assert all(bot["token"] == MASK for bot in body["discord_bots"].values())
    body["agent_config"]["default_agent_id"] = "ray"
    body["agent_config"]["agents"]["ray"]["agent_name"] = "New name"
    assert client.post("/setup/config", json=body).is_success
    cfg = persona.get_agent_config()
    for k,v in setup_server._read_dotenv().items():
        monkeypatch.setenv(k,v)
    clients = dict(connections(cfg, load_settings()))
    assert clients["ivy"].discord_token == "first.secret"
    assert clients["ray"].discord_token == "second.secret"
    body["discord_bots"]["ray"]["token"] = "first.secret"
    assert client.post("/setup/config", json=body).status_code == 400
    body["discord_bots"]["ray"]["token"] = "x\nY=bad"
    assert client.post("/setup/config", json=body).status_code == 400
    ref = cfg["agents"]["ray"]["platform_bindings"]["discord"]["credential"]
    assert client.delete("/setup/companion/ray").is_success
    assert not setup_server._read_dotenv()[token_key(ref)]


@pytest.mark.asyncio
async def test_two_bots_same_channel_and_dm(registry, monkeypatch):
    client, body = registry
    assert client.post("/setup/config", json=body).is_success
    for k,v in setup_server._read_dotenv().items():
        monkeypatch.setenv(k,v)
    cfg = persona.get_agent_config()
    bots = {}
    calls = []
    async def handle(text, ctx):
        ctx.owner_account = True
        calls.append((ctx.agent_id,ctx.audience,trusted(ctx,load_settings())))
        return SimpleNamespace(text="reply")
    for n,(aid, settings) in enumerate(connections(cfg, load_settings())):
        bot = OpenPalAIBot(SimpleNamespace(handle_message=handle), settings, agent_id=aid)
        bot._connection.user = SimpleNamespace(id=100+n, bot=True, mention=f"<@{100+n}>")
        bots[aid] = bot
        assert Initiative.discord_channel(aid, cfg, {"channel": "42"}) == "discord_42"
    channel = SimpleNamespace(id=42, send=AsyncMock(), typing=nullcontext)
    msg = SimpleNamespace(id=2, author=SimpleNamespace(id=1, display_name="Owner",bot=False),
                          guild=SimpleNamespace(id=7), mentions=[], channel=channel,content="hi")
    for bot in bots.values():
        await bot.on_message(msg)
    assert sorted(calls) == [("ivy","guild:7:discord_42",True),("ray","guild:7:discord_42",False)]
    calls.clear()
    msg.mentions = [bots["ray"].user]
    for bot in bots.values():
        await bot.on_message(msg)
    assert calls == [("ray","guild:7:discord_42",False)]
    msg.author.bot = True
    await bots["ray"].on_message(msg)
    assert len(calls) == 1
    msg.author.bot = False
    msg.guild = None
    msg.mentions = []
    msg.channel = Mock(spec=discord.DMChannel, id=95, typing=nullcontext, send=AsyncMock())
    await bots["ray"].on_message(msg)
    assert calls[-1] == ("ray","private",False)
    for bot in bots.values():
        await bot.close()


def test_migrate_single_token(registry):
    client, body = registry
    setup_server._CONFIG_PATH.write_text(json.dumps(body["agent_config"]))
    setup_server._ENV_PATH.write_text("DISCORD_TOKEN=first.secret\nDISCORD_ACTIVE_CHANNEL_IDS=42  # active\nDISCORD_ALLOWED_GUILD_IDS=  # optional\n")
    bots = client.get("/setup/config").json()["discord_bots"]
    assert bots["ivy"]["token"] == MASK and bots["ivy"]["active"] == "42"
    assert not bots["ray"]["enabled"] and not bots["ray"]["token"]
    body["discord_bots"]["ivy"] = bots["ivy"]
    assert client.post("/setup/config", json=body).is_success
    assert persona.get_agent_config()["agents"]["ivy"]["platform_bindings"]["discord"]["credential"] == "primary"
    assert setup_server._read_dotenv()["DISCORD_TOKEN"] == "first.secret"
