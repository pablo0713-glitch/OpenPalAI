import json
import base64
from io import BytesIO
from types import SimpleNamespace

import httpx
import pytest
from PIL import Image
from core.agent import AgentCore
from core.lake_vision import thumbnail

from core.model_adapter import make_adapter
from core.memory_output import InvalidDecision
from scripts.check_decisions import probe


@pytest.fixture(autouse=True)
def intercept_sdk(monkeypatch, respx_mock):
    # Newer SDKs ship a separate HTTP transport that respx doesn't intercept.
    import importlib

    async def send(self, request, **kwargs):
        transport = importlib.import_module(type(request).__module__.split(".")[0])
        response = respx_mock.handler(httpx.Request(request.method, str(request.url), content=request.content))
        return transport.Response(response.status_code, headers=dict(response.headers),
                                  content=response.content, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    try:
        import httpx2
    except ImportError:
        return
    monkeypatch.setattr(httpx2.AsyncClient, "send", send)


def adapter(provider):
    settings = SimpleNamespace(provider_keys={provider: "test"}, custom_base_url="https://custom.example/v1",
                               ollama_base_url="", openai_base_url="")
    return make_adapter(settings, provider, "mistralai/mistral-nemo" if provider == "openrouter" else "test")


def completion(text, finish="stop"):
    return httpx.Response(200, json={"id": "test", "model": "test", "created": 1,
        "object": "chat.completion", "choices": [{"index": 0, "finish_reason": finish,
        "message": {"role": "assistant", "content": text}}]})


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["anthropic", "openai", "openrouter", "gemini", "grok", "groq", "deepseek", "together", "custom", "lm_studio", "ollama"])
async def test_decision_contracts(provider, respx_mock):
    client = adapter(provider)
    payloads = []

    def respond(request):
        data = json.loads(request.content)
        payloads.append(data)
        purpose, result = (("initiative", {"action": "look"}) if len(payloads) == 1
                           else ("destination", {"destination": "hol"}))
        if provider == "anthropic":
            assert data["tool_choice"]["name"] == purpose
            schema = data["tools"][0]["input_schema"]
            assert schema["required"] == list(result)
            return httpx.Response(200, json={"id": "msg", "type": "message", "role": "assistant",
                "model": "test", "stop_reason": "tool_use", "usage": {"input_tokens": 5, "output_tokens": 5},
                "content": [{"type": "tool_use", "id": "tool", "name": purpose, "input": result}]})
        assert data["response_format"]["json_schema"]["name"] == purpose
        assert data["response_format"]["json_schema"]["schema"]["required"] == list(result)
        assert ("provider" in data) == (provider == "openrouter")
        if provider == "openrouter":
            assert data["provider"]["require_parameters"]
        return completion(json.dumps(result))

    respx_mock.post().mock(side_effect=respond)
    await probe(client)
    assert len(payloads) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["openrouter", "ollama"])
async def test_image_decision_sends_decodable_thumbnail(provider, respx_mock, monkeypatch):
    raw = BytesIO()
    Image.new("RGB", (1600, 800), "green").save(raw, "PNG")
    agent = object.__new__(AgentCore)
    client = adapter(provider)
    monkeypatch.setattr(agent, "_adapter_for", lambda aid: client)
    route = respx_mock.post().mock(return_value=completion('{"action":"sit"}'))
    await agent.initiate("iris", "Choose", "{}", image=thumbnail(raw.getvalue()))
    content = json.loads(route.calls.last.request.content)["messages"][-1]["content"]
    url = content[-1]["image_url"]["url"]
    assert url.startswith("data:image/jpeg;base64,")
    with Image.open(BytesIO(base64.b64decode(url.split(",", 1)[1]))) as view:
        view.load()
        assert view.format == "JPEG" and view.size == (896, 448)


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["ollama", "openrouter", "anthropic"])
@pytest.mark.parametrize("purpose,proposal", [
    ("lake", {"action": "do", "go": "arbour", "act": "sit", "goal": "Hear a story"}),
    ("destination", {"destination": "hol", "topic": "nature"}),
    ("destination", {"destination": "rest", "minutes": 180}),
])
async def test_optional_fields_use_one_provider_call(provider, purpose, proposal, respx_mock):
    client = adapter(provider)
    if provider == "anthropic":
        response = httpx.Response(200, json={"id": "msg", "type": "message", "role": "assistant",
            "model": "test", "stop_reason": "tool_use", "usage": {"input_tokens": 5, "output_tokens": 5},
            "content": [{"type": "tool_use", "id": "tool", "name": purpose, "input": proposal}]})
    else:
        response = completion(json.dumps(proposal))
    route = respx_mock.post().mock(return_value=response)
    raw = await client.create_simple(system="Choose", messages=[{"role":"user","content":"{}"}],
                                     max_tokens=512, purpose=purpose)
    assert json.loads(raw) == proposal and route.call_count == 1
    data = json.loads(route.calls.last.request.content)
    schema = (data["tools"][0]["input_schema"] if provider == "anthropic"
              else data["response_format"]["json_schema"]["schema"])
    assert proposal.keys() <= schema["properties"].keys() and "key" not in schema["properties"]


@pytest.mark.asyncio
async def test_openrouter_schema_fallback(respx_mock):
    client = adapter("openrouter")
    route = respx_mock.post().mock(side_effect=[
        httpx.Response(404, json={"error": {"message": "No endpoints found that support the requested parameters"}}),
        completion('{"action":"wait"}'), completion('{"destination":"rest"}')])
    await probe(client)
    assert [json.loads(c.request.content)["response_format"]["type"] for c in route.calls] == [
        "json_schema", "json_object", "json_object"]


@pytest.mark.asyncio
@pytest.mark.parametrize("text,finish,reason", [
    ("", "stop", "Empty"), ('{"action":"wait"}', "length", "Truncated"),
    ("bad", "stop", "Malformed JSON")])
async def test_provider_diagnostics(respx_mock, text, finish, reason):
    respx_mock.post().mock(return_value=completion(text, finish))
    with pytest.raises(InvalidDecision, match=reason):
        await probe(adapter("openrouter"))


@pytest.mark.asyncio
async def test_length_retry_uses_larger_budget_and_discards_first_choice(respx_mock, capsys):
    client = adapter("openrouter")
    first = completion('{"action":"look"}', "length").json()
    first["usage"] = {"prompt_tokens": 80, "completion_tokens": 1024, "total_tokens": 1104,
                      "completion_tokens_details": {"reasoning_tokens": 900}}
    route = respx_mock.post().mock(side_effect=[
        httpx.Response(200, json=first), completion('{"action":"wait"}'), completion('{"destination":"rest"}')])
    await probe(client)
    assert [json.loads(call.request.content)["max_tokens"] for call in route.calls] == [1024, 2048, 1024]
    output = capsys.readouterr().out
    assert "900 reasoning" in output and "action=wait" in output


@pytest.mark.asyncio
async def test_no_auth_retry(respx_mock):
    route = respx_mock.post().respond(401, json={"error": {"message": "response_format"}})
    with pytest.raises(Exception) as err:
        await probe(adapter("openrouter"))
    assert err.value.status_code == 401 and len(route.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["ollama", "openrouter"])
async def test_synthetic_vision_over_provider_transport(provider, respx_mock):
    from scripts.benchmark_vision import probe

    def respond(request):
        content = json.loads(request.content)["messages"][-1]["content"]
        jpeg = content[-1]["image_url"]["url"].split(",", 1)[1]
        with Image.open(BytesIO(base64.b64decode(jpeg))) as image:
            red, _, blue = image.getpixel((128, 128))
        return completion(json.dumps({"action": "turn", "value": "left" if red > blue else "right"}))

    route = respx_mock.post().mock(side_effect=respond)
    report = await probe(adapter(provider), 1)
    assert report["correct"] == route.call_count == 2
