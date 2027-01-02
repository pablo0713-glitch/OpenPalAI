"""No live providers or real credentials."""
import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from config.providers import ENDPOINTS, KEYS, custom_endpoint
from config.settings import load_settings
from core import persona
from core.model_adapter import make_adapter
from core.supporting_agent import make_supporting_adapter
from interfaces import setup_server


def test_provider_isolation(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "openai")
    monkeypatch.setenv("CUSTOM_BASE_URL", "https://private.example/api/v1")
    for provider, key in KEYS.items():
        monkeypatch.setenv(key, provider + "-test-secret")
    settings = load_settings()
    for provider, endpoint in {**ENDPOINTS, "custom": settings.custom_base_url}.items():
        client = make_adapter(settings, provider, "example").adapter._client
        assert str(client.base_url).rstrip("/") == endpoint
        assert client.api_key == provider + "-test-secret"
    cfg = {"supporting_agents": {"librarian": {"model_provider": "groq", "model_name": "small"}}}
    assert make_supporting_adapter(settings, cfg, "librarian").adapter._client.api_key == "groq-test-secret"
    assert make_adapter(settings, "ollama", "local").adapter._client.api_key == "no-key"
    monkeypatch.delenv("GROQ_API_KEY")
    with pytest.raises(ValueError, match="GROQ_API_KEY"):
        make_supporting_adapter(load_settings(), cfg, "librarian")
    monkeypatch.setenv("MODEL_PROVIDER", "groq")
    with pytest.raises(EnvironmentError, match="GROQ_API_KEY"):
        load_settings()


@pytest.mark.parametrize("url", ["http://remote.example/v1", "https://user:pass@example.org",
                                  "https://example.org?key=test", "file:///tmp", ""])
def test_custom_url(url):
    with pytest.raises(ValueError):
        custom_endpoint(url)
    assert custom_endpoint("http://localhost:8000/v1/") == "http://localhost:8000/v1"


@pytest.fixture
def wizard(tmp_path, monkeypatch):
    path = tmp_path / "agents.json"
    monkeypatch.setattr(persona, "_AGENT_CONFIG_PATH", path)
    monkeypatch.setattr(persona, "_agent_config_cache", None)
    monkeypatch.setattr(setup_server, "_CONFIG_PATH", path)
    monkeypatch.setattr(setup_server, "_ENV_PATH", tmp_path / ".env")
    monkeypatch.setattr(setup_server, "_AGENTS_DIR", tmp_path / "agents")
    monkeypatch.setattr(setup_server, "_IDENTITY_DIR", tmp_path / "identity")
    monkeypatch.setattr(setup_server, "_migrate_owner_key", lambda name: None)
    setup_server._write_dotenv({key: p + "-test-secret" for p, key in KEYS.items()})
    setup_server._write_dotenv({"MODEL_PROVIDER": "openai", "CUSTOM_BASE_URL": "https://original.example/v1"})
    app = FastAPI()
    app.include_router(setup_server.create_setup_router())
    return TestClient(app)


def test_masked_save_and_rotation(wizard):
    result = wizard.get("/setup/config")
    assert "-test-secret" not in result.text
    body = result.json()
    assert all(body["env"][key] == setup_server._MASK for key in KEYS.values())
    body["env"]["DEEPSEEK_API_KEY"] = "replacement"
    assert wizard.post("/setup/config", json=body).is_success
    saved = setup_server._read_dotenv()
    assert saved["OPENAI_API_KEY"] == "openai-test-secret"
    assert saved["DEEPSEEK_API_KEY"] == "replacement"
    body["env"]["CUSTOM_BASE_URL"] = "https://different.example/v1"
    assert wizard.post("/setup/config", json=body).status_code == 400
    assert setup_server._read_dotenv() == saved


def test_profile_switches_and_restart(wizard):
    body = wizard.get("/setup/config").json()
    cfg = body["agent_config"]
    aid = cfg["default_agent_id"]
    main = cfg["agents"][aid]["model_profiles"]
    assert set(main["items"]) == {"local", "cloud"}
    main["items"]["writer"] = {"name": "Writer", "models": {"main": {
        "model_provider": "openai", "model_name": "gpt-4o", "temperature": 0.6}}}
    main["selected"] = "writer"
    supporting = cfg["supporting_profiles"]
    supporting["items"]["local"]["models"]["librarian"]["model_name"] = "small-book"
    assert wizard.post("/setup/config", json=body).is_success

    def select(kind, key):
        return wizard.post("/setup/model-profile", json={
            "agent_id": aid, "kind": kind, "profile_id": key})

    assert select("supporting", "local").json()["restart_required"]
    assert select("main", "local").json()["restart_required"]
    assert setup_server._read_dotenv()["MODEL_PROVIDER"] == "ollama"
    assert select("main", "writer").is_success
    assert select("main", "removed").status_code == 409
    persona.reload_agent_config()
    loaded = persona.get_agent_config()
    assert loaded["agents"][aid]["model_override"]["temperature"] == 0.6
    assert loaded["supporting_profiles"]["selected"] == "local"
    assert loaded["supporting_agents"]["librarian"]["model_name"] == "small-book"
    assert setup_server._read_dotenv()["OPENAI_MODEL"] == "gpt-4o"
    assert "-test-secret" not in setup_server._CONFIG_PATH.read_text()
    assert "-test-secret" not in wizard.get("/setup/config").text

    body = wizard.get("/setup/config").json()
    main = body["agent_config"]["agents"][aid]["model_profiles"]
    main["selected"] = "local"
    del main["items"]["writer"]
    assert wizard.post("/setup/config", json=body).is_success
    assert select("main", "writer").status_code == 409


def test_inactive_provider_and_failed_switch(wizard):
    body = wizard.get("/setup/config").json()
    cfg = body["agent_config"]
    aid = cfg["default_agent_id"]
    main = cfg["agents"][aid]["model_profiles"]
    main["selected"] = "local"
    body["env"]["OPENAI_API_KEY"] = ""
    assert wizard.post("/setup/config", json=body).is_success
    before = setup_server._CONFIG_PATH.read_bytes()
    result = wizard.post("/setup/model-profile", json={
        "agent_id": aid, "kind": "main", "profile_id": "cloud"})
    assert result.status_code == 400 and "OPENAI_API_KEY" in result.text
    assert setup_server._CONFIG_PATH.read_bytes() == before
    assert setup_server._read_dotenv()["MODEL_PROVIDER"] == "ollama"
    main["items"]["local"]["models"]["main"]["model_provider"] = "openai"
    assert wizard.post("/setup/config", json=body).status_code == 400


def test_main_profile_is_per_companion(wizard):
    result = wizard.post("/setup/companion", json={"agent_name": "Iris"})
    aid = result.json()["id"]
    before = persona.get_agent_config()
    default = before["default_agent_id"]
    assert aid != default
    saved_env = setup_server._read_dotenv()
    response = wizard.post("/setup/model-profile", json={
        "agent_id": aid, "kind": "main", "profile_id": "local"})
    assert response.is_success, response.text
    after = persona.get_agent_config()
    assert after["agents"][aid]["model_override"]["model_provider"] == "ollama"
    assert after["agents"][default] == before["agents"][default]
    assert after["supporting_agents"] == before["supporting_agents"]
    assert setup_server._read_dotenv() == saved_env


def test_catalog_uses_only_named_key(wizard, respx_mock):
    route = respx_mock.get(ENDPOINTS["openrouter"] + "/models").mock(return_value=httpx.Response(
        200, json={"data": [{"id": "example", "supported_parameters": ["tools"],
                             "architecture": {"input_modalities": ["image"]}}]}))
    result = wizard.post("/setup/models", json={"provider": "openrouter", "key": setup_server._MASK})
    assert route.calls.last.request.headers["authorization"] == "Bearer openrouter-test-secret"
    assert result.json()["models"] == [{"id": "example", "features": ["tools", "image input"]}]
    assert wizard.post("/setup/models", json={"provider": "custom", "key": setup_server._MASK}).status_code == 400
