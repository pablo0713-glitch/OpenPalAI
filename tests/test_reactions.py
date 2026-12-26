import io
import json
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from core.agent import AgentCore
from core.initiative import Initiative
from core.persona import MessageContext
from core.tools import ToolRegistry
from interfaces.discord_bot.media import send_file
from interfaces.reactions import router
from memory import reactions
from memory.file_store import FileMemoryStore


@pytest.fixture
def gif(tmp_path, monkeypatch):
    monkeypatch.setattr(reactions, "data_dir", lambda: tmp_path)
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), "red").save(
        buf, format="GIF", save_all=True,
        append_images=[Image.new("RGB", (16, 16), "blue")], duration=100, loop=0)
    return buf.getvalue()


def test_catalog_validation_search_and_emoji(gif):
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        root = "/command/media"
        assert client.post(root, files={"file": ("fake.gif", b"bad")}).status_code == 400
        result = client.post(root, files={"file": ("wave.gif", gif)}, data={"tags": "Greeting"})
        mid = result.json()["id"]
        item = client.get(root + "?q=greet").json()[0]
        assert item["id"] == mid and not item["discord"]
        assert client.get(root + "/" + mid).content == gif
        assert client.delete(root + "/" + mid).is_success
        assert client.get(root + "/" + mid).status_code == 404
        assert any(s == "👍🏿" for s, *_ in client.get("/command/emoji").json())


@pytest.mark.asyncio
async def test_tools_and_discord_scope(gif):
    private = reactions.save(gif, "wave", "greeting")
    public = reactions.save(gif, "cheer", "greeting", True)
    registry = ToolRegistry(None)
    context = MessageContext("command", "test", "test", "test")
    async def call(name, **args):
        return await registry.dispatch(name, args, context, [])
    assert len(json.loads(await call("browse_media"))) == 2
    await call("send_media", id=private)
    assert context.media_id == private
    await call("react_to_message", emoji="not an emoji")
    assert not context.reaction
    await call("react_to_message", emoji="👍🏿")
    assert context.reaction == "👍🏿"
    context = MessageContext("discord", "test", "test", "test")
    assert [m["id"] for m in json.loads(await call("search_media", query="greeting"))] == [public]
    await call("send_media", id=private)
    assert not context.media_id
    channel = AsyncMock()
    with pytest.raises(PermissionError):
        await send_file(channel, private)
    await send_file(channel, public)
    assert channel.send.await_args.kwargs["file"].fp.read() == gif
    context.platform = "hol"
    assert "unavailable" in (await call("browse_media")).lower()


@pytest.mark.asyncio
async def test_initiative_respects_approval_and_settings(gif, tmp_path):
    reactions.save(gif, "private", "local")
    mid = reactions.save(gif, "wave", "happy", True)
    agent = AsyncMock()
    agent.initiate.return_value = '{"action":"media", "value":0}'
    engine = Initiative(tmp_path / "state", agent, AsyncMock())
    cfg = {"initiative": {}, "agent_name": "Iris"}
    decision = await engine.decide("iris", "discord", cfg, {})
    assert decision[:2] == ("media", f"[[media:{mid}]]")
    assert "private" not in agent.initiate.await_args.args[2]
    cfg["tools"] = {"media": False}
    with pytest.raises(ValueError):
        await engine.decide("iris", "discord", cfg, {})


@pytest.mark.asyncio
async def test_persisted_uploads_excluded_from_background_context(tmp_path):
    agent = object.__new__(AgentCore)
    agent._person_map = None
    agent._memory = FileMemoryStore(str(tmp_path), 10)
    src = {"type":"base64", "media_type":"image/gif", "data":"R0lG"}
    await agent._memory.append_turn("u", "c", "command", "user", [{"type":"image", "source":src}])
    assert "images" not in (await agent.get_conversation_history("u", "c"))[0]
    assert (await agent.get_conversation_history("u", "c", include_images=True))[0]["images"] == [src]
