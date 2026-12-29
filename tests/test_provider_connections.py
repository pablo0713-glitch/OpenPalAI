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


def test_catalog_uses_only_named_key(wizard, respx_mock):
    route = respx_mock.get(ENDPOINTS["openrouter"] + "/models").mock(return_value=httpx.Response(
        200, json={"data": [{"id": "example", "supported_parameters": ["tools"],
                             "architecture": {"input_modalities": ["image"]}}]}))
    result = wizard.post("/setup/models", json={"provider": "openrouter", "key": setup_server._MASK})
    assert route.calls.last.request.headers["authorization"] == "Bearer openrouter-test-secret"
    assert result.json()["models"] == [{"id": "example", "features": ["tools", "image input"]}]
    assert wizard.post("/setup/models", json={"provider": "custom", "key": setup_server._MASK}).status_code == 400
