import base64
import io
import json
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from core import persona
from interfaces import community_center, setup_server


def settings_client(tmp_path, monkeypatch):
    path = tmp_path / "agent_config.json"
    monkeypatch.setattr(persona, "_AGENT_CONFIG_PATH", path)
    monkeypatch.setattr(persona, "_agent_config_cache", None)
    monkeypatch.setattr(setup_server, "_CONFIG_PATH", path)
    monkeypatch.setattr(setup_server, "_ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(setup_server, "_migrate_owner_key", lambda name: None)
    monkeypatch.setattr(community_center, "resolve_model", lambda *args: ("local", "test"))
    app = FastAPI()
    app.include_router(setup_server.create_setup_router())
    settings = SimpleNamespace(library_dir=tmp_path, memory_dir=tmp_path)
    app.include_router(community_center.create_community_center_router(None, settings))
    return TestClient(app)


def test_center_title_is_shared_and_independent_of_legacy_owner(tmp_path, monkeypatch):
    client = settings_client(tmp_path, monkeypatch)
    agents = {name: {"agent_name": name} for name in ("ivy", "ray")}
    (tmp_path / "agent_config.json").write_text(json.dumps({
        "command_center_name": "Sam", "agents": agents,
    }))

    def save(**fields):
        return client.post("/setup/config", json={"env": {}, "agent_config": fields})

    assert client.get("/command/status").json()["community_center_title"] == "Community Center"
    assert save(agents=agents, community_center_title="  Garden & Café  ").is_success
    assert save(agents=agents).is_success
    assert save(community_center_title="x" * 81).status_code == 400
    assert client.get("/setup/config").json()["agent_config"]["community_center_title"] == "Garden & Café"
    for agent_id in agents:
        status = client.get("/command/status", params={"agent_id": agent_id}).json()
        assert status["community_center_title"] == "Garden & Café"
        assert status["community_center_name"] == "Sam"
    assert save(community_center_title="  ").is_success
    status = client.get("/command/status").json()
    assert status["community_center_title"] == "Community Center"
    assert status["community_center_name"] == "Sam"


def test_user_avatar_round_trip(tmp_path, monkeypatch):
    client = settings_client(tmp_path, monkeypatch)
    png = io.BytesIO()
    Image.new("RGB", (2, 2)).save(png, format="PNG")
    avatar = "data:image/png;base64," + base64.b64encode(png.getvalue()).decode()
    agents = {name: {"agent_name": name, "agent_profile_image": name} for name in ("ivy", "ray")}

    def save(**fields):
        return client.post("/setup/config", json={"env": {}, "agent_config": fields})

    assert save(agents=agents).is_success
    assert client.get("/command/status").json()["user_profile_image"] == ""
    assert save(agents=agents, user_profile_image=avatar).is_success
    assert save(agents=agents).is_success
    assert save(user_profile_image="https://example.com/photo").status_code == 400
    def padded_image(size):
        data = png.getvalue().ljust(size, b"\0")
        return "data:image/png;base64," + base64.b64encode(data).decode()

    limit = 5 * 1024 * 1024
    over = padded_image(limit + 1)
    assert save(user_profile_image=over).status_code == 400
    assert save(agent_profile_image=over).status_code == 400
    assert save(agents={"ivy": {"agent_profile_image": over}}).status_code == 400
    assert client.get("/setup/config").json()["agent_config"]["user_profile_image"] == avatar
    for name in agents:
        status = client.get("/command/status", params={"agent_id": name}).json()
        assert status["user_profile_image"] == avatar
        assert status["agent_profile_image"] == name
    assert save(user_profile_image="").is_success
    status = client.get("/command/status").json()
    assert status["user_profile_image"] == ""
    assert status["agent_profile_image"] == "ivy"
    exact = padded_image(limit)
    assert save(user_profile_image=exact, agent_profile_image=exact).is_success
