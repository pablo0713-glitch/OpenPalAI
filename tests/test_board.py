import io
import json
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from core import persona
from core.tools import ToolRegistry
from interfaces.community_center import create_community_center_router
from memory import board, reactions


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENPALAI_DATA_DIR", str(tmp_path))
    cfg = persona._legacy_to_registry({"agents": {"iris": {"agent_name": "Iris"}}})
    monkeypatch.setattr(persona, "_agent_config_cache", cfg)
    app = FastAPI()
    app.include_router(create_community_center_router(None, SimpleNamespace(library_dir=tmp_path, memory_dir=tmp_path)))
    with TestClient(app) as client:
        yield client


def test_board_files(client):
    url = "/command/board/files"

    def send(payload, files=(), remove=()):
        return client.post(url, headers={"X-Board-Upload": "1"},
                           data={"payload": json.dumps(payload), "remove": json.dumps(remove)},
                           files=[("files", f) for f in files])

    create = dict(action="create", title="Photos")
    assert send(create, [("fake.png", b"<html>")]).status_code == 400
    assert send(create, [("bad.html", b"x")]).status_code == 400
    assert send(create, [("a.txt", b"x")] * 6).status_code == 400
    assert not board.execute(dict(action="list"))["items"]
    png = io.BytesIO()
    Image.new("RGB", (5, 5)).save(png, format="PNG")
    root = send(create, [("photo.png", png.getvalue()), ("notes.md", b"# Hi")]).json()["id"]
    image, doc = board.execute(dict(action="read", id=root))["files"]
    photo = client.get(f"{url}/{image['id']}")
    assert photo.content == png.getvalue() and photo.headers["content-type"] == "image/png"
    download = client.get(f"{url}/{doc['id']}")
    assert download.content == b"# Hi" and download.headers["content-disposition"].startswith("attachment")
    reply = send(dict(action="create", thread_id=root, reply_to=root, quote=True),
                 [("data.csv", b"a,b")]).json()["id"]
    item = board.execute(dict(action="read", id=reply))
    assert item["source"]["files"] == [image, doc]
    assert send(dict(action="edit", id=reply), remove=[image["id"]]).status_code == 400
    assert send(dict(action="edit", id=root), remove=[image["id"]]).status_code == 200
    assert client.get(f"{url}/{image['id']}").status_code == 404
    board.execute(dict(action="delete", id=root))
    for file in [doc, *item["files"]]:
        assert client.get(f"{url}/{file['id']}").status_code == 404


def test_board_markdown(client):
    def post(**args):
        return client.post("/command/board", json=args).json()

    text = "**Update**\n<svg onload=alert(1)>\n[bad](javascript:alert(1))\n![pic](https://example.org/x)"
    root = post(action="create", title="News", text=text + "\n" + "x" * 300)["id"]
    topic = post(action="read", id=root)
    html = topic["html"]
    assert "<strong>Update</strong><br" in html
    assert "<svg" not in html and "<img" not in html and 'href="javascript:' not in html
    assert topic["preview_html"] == post(action="list")["items"][0]["html"]
    assert "x" * 300 not in topic["preview_html"]
    post(action="create", thread_id=root, reply_to=root, quote=True, text="- ~~old~~\n- new")
    reply, = post(action="list", thread_id=root)["items"]
    assert "<li><s>old</s>" in reply["html"]
    assert reply["source"]["html"] == html
    assert reply["source"]["text"] == topic["text"]
    assert "html" not in board.execute({"action": "read", "id": root}, "agent:iris")


@pytest.mark.asyncio
async def test_shared_board(client):
    def post(**payload):
        res = client.post("/command/board", json=payload)
        assert res.status_code == 200, res.text
        return res.json()

    ctx = persona.MessageContext("command", "user", "chat", "Owner", "iris")
    tools = ToolRegistry(SimpleNamespace())
    ctx.turn_tools = tools.get_definitions(ctx)

    async def agent(**payload):
        return await tools.dispatch("message_board", payload, ctx, [])

    thread = post(action="create", title="Ideas", text="First")["id"]
    assert "Board error" in await agent(action="delete", id=thread)
    gif = io.BytesIO()
    Image.new("RGB", (8, 8)).save(gif, format="GIF")
    mid = reactions.save(gif.getvalue(), "Wave", "hello")
    reply = json.loads(await agent(action="create", thread_id=thread, text="Café", media_id=mid))["id"]
    assert post(action="list", query="CAFÉ")["items"][0]["id"] == thread
    assert post(action="list", thread_id=thread, author="companion")["items"][0]["media_id"] == mid
    assert not post(action="list", thread_id=thread, author="owner")["items"]
    await agent(action="edit", id=reply, text="New")
    await agent(action="react", id=thread, emoji="🎉")
    post(action="react", id=thread, emoji="❤️")
    assert post(action="read", id=thread)["reactions"] == {"agent:iris": "🎉", "owner": "❤️"}
    assert post(action="read", id=reply)["text"] == "New"
    post(action="edit", id=thread, title="Plans")
    assert json.loads(await agent(action="read", id=thread))["title"] == "Plans"
    post(action="delete", id=thread)
    assert "Board error" in await agent(action="read", id=reply)
    ctx.channel_id = "command_group_1"
    assert "unavailable" in await agent(action="list")
    ctx.channel_id = "chat"
    persona.get_agent_config()["agents"]["iris"]["tools"]["message_board"] = False
    assert "unavailable" in await agent(action="list")


def test_ownership_and_paging(client):
    def agent(**args):
        return board.execute(args, "agent:iris", "Iris")

    first = agent(action="create", title="One", text="Long\n" * 1000)["id"]
    second = agent(action="create", title="Two", text="More")["id"]
    page = agent(action="list", sort="oldest", limit=1)
    assert page["items"][0]["id"] == first
    assert agent(action="list", sort="oldest", offset=page["next_offset"])["items"][0]["id"] == second
    reply = board.execute({"action":"create", "thread_id":first, "text":"hello"})["id"]
    assert agent(action="list", sort="active")["items"][0]["id"] == first
    for payload in [
        dict(action="delete", id=first), dict(action="edit", id=reply, text="changed"),
        dict(action="create", thread_id=reply, text="nested"), dict(action="react", id=first, emoji="no"),
        dict(action="create", title="bad", media_id="invalid"), dict(action="list", sort="invalid"),
    ]:
        with pytest.raises(ValueError):
            agent(**payload)
    board.execute({"action":"delete", "id":reply})
    assert agent(action="delete", id=first)["deleted"] == first


def test_reply_context(client):
    def post(**fields):
        return board.execute(dict(action="create", text="Original", **fields))["id"]

    root = post(title="Topic")
    other = post(title="Other")
    reply = post(thread_id=root, reply_to=root, quote=False)
    quoted = post(thread_id=root, reply_to=reply, quote=True)
    with pytest.raises(ValueError):
        post(thread_id=other, reply_to=reply)
    with pytest.raises(ValueError):
        post(thread_id=root, quote=True)
    board.execute(dict(action="edit", id=reply, text="Updated"))
    items = board.execute(dict(action="list", thread_id=root))["items"]
    assert not items[0]["source"]["quoted"]
    assert items[1]["source"]["quoted"]
    assert items[1]["source"]["text"] == "Updated"
    board.execute(dict(action="delete", id=reply))
    assert board.execute(dict(action="read", id=quoted))["source"]["id"] is None
