from __future__ import annotations

import json
import logging
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from config.providers import ENDPOINTS, KEYS, LOCAL, custom_endpoint
from core.capability_registry import DECISIONS, registry
from core.memory_output import SCHEMAS, InvalidDecision, TruncatedDecision, ollama_options
from core.model_scheduler import shared_scheduler

logger = logging.getLogger(__name__)

try:
    from openai import AsyncOpenAI as _AsyncOpenAI
    _OPENAI_AVAILABLE = True
except ImportError:
    _OPENAI_AVAILABLE = False


# ------------------------------------------------------------------ response types

@dataclass
class ToolCall:
    id: str
    name: str
    input: dict


@dataclass
class ModelResponse:
    stop_reason: str                              # "end_turn" | "tool_use"
    text: str                                     # extracted text (may be empty)
    tool_calls: list[ToolCall] = field(default_factory=list)
    history_content: list = field(default_factory=list)   # Anthropic-format dicts
    usage: dict | None = None


# ------------------------------------------------------------------ abstract base

def visible_text(text: str) -> str:
    text = re.sub(r"(?is)<think\b[^>]*>.*?(?:</think\s*>|$)", "", text)
    return re.sub(r"(?is)^.*</think\s*>", "", text).strip()


class ModelAdapter(ABC):
    temperature: float | None = None

    def sampling(self) -> dict:
        return {} if self.temperature is None else {"temperature": self.temperature}

    @abstractmethod
    async def create(
        self,
        *,
        system: str,
        messages: list,
        tools: list[dict],
        tool_choice: dict,
        max_tokens: int,
    ) -> ModelResponse: ...

    @abstractmethod
    async def create_simple(
        self,
        *,
        system: str,
        messages: list[dict],
        max_tokens: int,
        purpose: str = "probe",
    ) -> str:
        """No-tool call used by memory consolidation."""
        ...


# ------------------------------------------------------------------ Anthropic adapter

class AnthropicAdapter(ModelAdapter):
    def __init__(self, client: Any, model: str) -> None:
        self._client = client
        self._model = model

    async def create(self, *, system, messages, tools, tool_choice, max_tokens) -> ModelResponse:
        kwargs: dict = dict(
            model=self._model,
            max_tokens=max_tokens,
            system=system,
            tools=tools,
            tool_choice=tool_choice,
            messages=messages,
        )
        if isinstance(system, list):
            kwargs["extra_headers"] = {"anthropic-beta": "prompt-caching-2024-07-31"}
        started = time.perf_counter()
        response = await self._client.messages.create(**kwargs, **self.sampling())
        elapsed = time.perf_counter() - started

        text_parts: list[str] = []
        tool_calls: list[ToolCall] = []
        history_content: list = []

        for block in response.content:
            btype = getattr(block, "type", None) or (block.get("type") if isinstance(block, dict) else None)

            if btype == "text":
                text = getattr(block, "text", None) or (block.get("text", "") if isinstance(block, dict) else "")
                text_parts.append(text)
                history_content.append({"type": "text", "text": text})

            elif btype == "tool_use":
                bid   = getattr(block, "id",    None) or (block.get("id")    if isinstance(block, dict) else "")
                bname = getattr(block, "name",  None) or (block.get("name")  if isinstance(block, dict) else "")
                binput = getattr(block, "input", None) or (block.get("input", {}) if isinstance(block, dict) else {})
                tool_calls.append(ToolCall(id=bid, name=bname, input=binput))
                history_content.append({"type": "tool_use", "id": bid, "name": bname, "input": binput})

        # A private block can span multiple text parts. Filter before history or display.
        combined = "\n".join(text_parts)
        visible = visible_text(combined)
        if visible != combined.strip():
            history_content = [b for b in history_content if b["type"] != "text"]
            if visible:
                history_content.insert(0, {"type": "text", "text": visible})

        if not text_parts and not tool_calls:
            logger.debug(
                "No text or tool_use in response.content (len=%d, stop=%s): %r",
                len(response.content), response.stop_reason, response.content,
            )

        if hasattr(response, "usage") and response.usage:
            u = response.usage
            logger.debug(
                "usage: in=%d out=%d cache_read=%d cache_write=%d",
                getattr(u, "input_tokens", 0),
                getattr(u, "output_tokens", 0),
                getattr(u, "cache_read_input_tokens", 0),
                getattr(u, "cache_creation_input_tokens", 0),
            )

        raw_stop = response.stop_reason
        if raw_stop == "max_tokens":
            logger.warning("max_tokens hit — text=%d chars, tool_calls=%d", len("".join(text_parts)), len(tool_calls))
        stop_reason = "tool_use" if raw_stop == "tool_use" else raw_stop or "end_turn"
        return ModelResponse(
            stop_reason=stop_reason,
            text=visible,
            tool_calls=tool_calls,
            history_content=history_content,
            usage=chat_usage(response, kwargs, history_content, anthropic=True, elapsed=elapsed),
        )

    async def create_simple(self, *, system, messages, max_tokens, purpose="probe") -> str:
        kwargs: dict = dict(model=self._model, max_tokens=max_tokens, messages=messages)
        if system:
            kwargs["system"] = system
        if purpose in DECISIONS:
            # Collect one typed response. This synthetic tool is never dispatched.
            kwargs.update(tools=[dict(name=purpose, description="Return the decision",
                                      input_schema=SCHEMAS[purpose])],
                          tool_choice=dict(type="tool", name=purpose, disable_parallel_tool_use=True))
        response = await self._client.messages.create(**kwargs, **self.sampling())
        if purpose in DECISIONS:
            if response.stop_reason == "max_tokens":
                raise TruncatedDecision(max_tokens, getattr(response, "usage", None))
            calls = [b for b in response.content if b.type == "tool_use"]
            if len(calls) != 1 or calls[0].name != purpose:
                raise InvalidDecision("Missing or ambiguous decision")
            return json.dumps(calls[0].input)
        return visible_text("\n".join(b.text for b in response.content if getattr(b, "type", "") == "text"))


# ------------------------------------------------------------------ OpenAI-compatible adapter
# Handles: OpenAI, OpenRouter, Google Gemini (compat endpoint), Grok (xAI),
#          LM Studio, Ollama — any provider with an OpenAI-compatible /v1 API.

class OpenAICompatibleAdapter(ModelAdapter):
    ollama_structured = False
    provider = ""
    decision_format = "json_schema"

    def __init__(self, base_url: str, model: str, api_key: str = "openai") -> None:
        if not _OPENAI_AVAILABLE:
            raise ImportError("openai package required: pip install openai")
        self._model = model
        self._client = _AsyncOpenAI(base_url=base_url.rstrip("/"), api_key=api_key, max_retries=0)

    async def create(self, *, system, messages, tools, tool_choice, max_tokens) -> ModelResponse:
        oai_messages = _to_openai_messages(_flatten_system_blocks(system), messages)
        oai_tools = _to_openai_tools(tools) if tools else None
        oai_tc = "auto" if tool_choice.get("type") == "auto" else "none"

        kwargs: dict = dict(model=self._model, messages=oai_messages, max_tokens=max_tokens)
        if oai_tools and oai_tc != "none":
            kwargs["tools"] = oai_tools
            kwargs["tool_choice"] = oai_tc

        started = time.perf_counter()
        response = await self._client.chat.completions.create(**kwargs, **self.sampling())
        elapsed = time.perf_counter() - started
        choice = response.choices[0]
        msg = choice.message
        finish = choice.finish_reason

        text = visible_text(msg.content or "")
        tool_calls: list[ToolCall] = []
        history_content: list = []

        if text:
            history_content.append({"type": "text", "text": text})

        for tc in (msg.tool_calls or []):
            try:
                inp = json.loads(tc.function.arguments)
            except (json.JSONDecodeError, TypeError):
                inp = {}
            tool_calls.append(ToolCall(id=tc.id, name=tc.function.name, input=inp))
            history_content.append({
                "type": "tool_use",
                "id": tc.id,
                "name": tc.function.name,
                "input": inp,
            })

        if hasattr(response, "usage") and response.usage:
            u = response.usage
            cached = getattr(getattr(u, "prompt_tokens_details", None), "cached_tokens", 0) or 0
            logger.debug(
                "usage: in=%d out=%d cached=%d",
                getattr(u, "prompt_tokens", 0),
                getattr(u, "completion_tokens", 0),
                cached,
            )

        stop_reason = "tool_use" if (finish == "tool_calls" and tool_calls) else "end_turn"
        return ModelResponse(
            stop_reason=stop_reason,
            text=text,
            usage=chat_usage(response, kwargs, history_content, elapsed=elapsed),
            tool_calls=tool_calls,
            history_content=history_content,
        )

    async def create_simple(self, *, system, messages, max_tokens, purpose="probe") -> str:
        oai_messages = _to_openai_messages(_flatten_system_blocks(system), messages)

        options = ollama_options(self._model, purpose) if self.ollama_structured else {}
        decision = purpose in DECISIONS
        structured = decision and self.provider in {*ENDPOINTS, "lm_studio", "custom"}
        while True:
            mode = self.decision_format
            if structured:
                fmt = {"type": mode}
                if mode == "json_schema":
                    fmt["json_schema"] = {"name": purpose, "schema": SCHEMAS[purpose]}
                options = {"response_format": fmt}
                if self.provider == "openrouter":
                    options["extra_body"] = {"provider": {"require_parameters": True}}
            try:
                response = await self._client.chat.completions.create(
                    model=self._model, **options, **self.sampling(),
                    messages=oai_messages, max_tokens=max_tokens)
                break
            except Exception as exc:
                # Downgrade only on an explicit format rejection, never auth, cost or timeout errors.
                if not (structured and mode == "json_schema" and
                        getattr(exc, "status_code", None) in (400, 404, 422) and
                        re.search(r"response.format|json.schema|structured.output|support.*requested parameters",
                                  str(exc), re.I)):
                    raise
                self.decision_format = "json_object"
                logger.info("Using JSON object mode for %s decisions", self.provider)
        if decision and not response.choices:
            raise InvalidDecision("Empty response")
        choice = response.choices[0]
        text = visible_text(choice.message.content or "")
        if purpose in SCHEMAS:
            finish = getattr(choice, "finish_reason", None)
            if finish not in ("stop", "length", "content_filter", "tool_calls", None):
                finish = "other"
            logger.info("Model output task=%s model=%s finish=%s visible_chars=%d structured=%s",
                        purpose, self._model, finish, len(text), bool(options))
            if decision:
                if finish == "length":
                    raise TruncatedDecision(max_tokens, getattr(response, "usage", None))
                if finish not in ("stop", None):
                    raise InvalidDecision("Incomplete response")
                if not text:
                    raise InvalidDecision("Empty response")
            if finish == "length":
                raise ValueError("Truncated memory response")
            if not text:
                raise ValueError("Empty memory response")
        return text


# ------------------------------------------------------------------ conversion helpers

def _flatten_system_blocks(system: Any) -> str:
    """Flatten a list of system content blocks to a plain string (for non-Anthropic adapters)."""
    if isinstance(system, str):
        return system
    if isinstance(system, list):
        return "\n\n".join(b.get("text", "") for b in system if isinstance(b, dict))
    return str(system) if system else ""


def _block_type(block: Any) -> str:
    if isinstance(block, dict):
        return block.get("type", "")
    return getattr(block, "type", "")


def _get_field(block: Any, field_name: str) -> Any:
    if isinstance(block, dict):
        return block.get(field_name)
    return getattr(block, field_name, None)


def _estimate_tokens(value):
    # Count text and structural overhead without treating media bytes as text.
    def chars(item):
        if isinstance(item, dict):
            if item.get("type") in ("image", "image_url", "input_audio", "document"):
                return 0
            return sum(len(str(k)) + 4 + chars(v) for k, v in item.items())
        if isinstance(item, (list, tuple)):
            return sum(2 + chars(v) for v in item)
        return len(str(item))
    return (chars(value) + 3) // 4


def chat_usage(response, request, history, *, anthropic=False, elapsed=None):
    """Return counts only. Anthropic reports cached input separately."""
    usage = _get_field(response, "usage")
    def count(field):
        n = _get_field(usage, field)
        return n if type(n) is int and n >= 0 else None

    prompt = count("input_tokens" if anthropic else "prompt_tokens")
    output = count("output_tokens" if anthropic else "completion_tokens")
    if anthropic and prompt is not None:
        prompt += (count("cache_read_input_tokens") or 0) + (count("cache_creation_input_tokens") or 0)
    estimated_in = not prompt
    estimated_out = output is None or (not output and bool(history))
    if estimated_in:
        prompt = _estimate_tokens({k: request[k] for k in ("system", "messages", "tools", "tool_choice")
                                   if k in request})
    if estimated_out:
        output = _estimate_tokens(history)
    return dict(input=prompt, output=output, estimated_in=estimated_in,
                estimated_out=estimated_out, model=request.get("model", ""),
                provider_ms=round(elapsed * 1000, 2) if elapsed is not None else None)


def _to_openai_messages(system: str, messages: list) -> list[dict]:
    result: list[dict] = [{"role": "system", "content": system}]

    for msg in messages:
        role = msg["role"] if isinstance(msg, dict) else getattr(msg, "role", "user")
        content = msg["content"] if isinstance(msg, dict) else getattr(msg, "content", "")

        if role == "user":
            if isinstance(content, str):
                result.append({"role": "user", "content": content})
            elif isinstance(content, list):
                tool_results = [b for b in content if _block_type(b) == "tool_result"]
                if tool_results:
                    for tr in tool_results:
                        result.append({
                            "role": "tool",
                            "tool_call_id": _get_field(tr, "tool_use_id") or "",
                            "content": str(_get_field(tr, "content") or ""),
                        })
                else:
                    user_parts: list[dict] = []
                    for block in content:
                        btype = _block_type(block)
                        if btype == "text":
                            text = _get_field(block, "text") or ""
                            if text:
                                user_parts.append({"type": "text", "text": text})
                        elif btype == "image":
                            source = _get_field(block, "source") or {}
                            media_type = source.get("media_type")
                            data = source.get("data")
                            if media_type and data:
                                user_parts.append({
                                    "type": "image_url",
                                    "image_url": {"url": f"data:{media_type};base64,{data}"},
                                })

                    if not user_parts:
                        result.append({"role": "user", "content": ""})
                    elif len(user_parts) == 1 and user_parts[0]["type"] == "text":
                        result.append({"role": "user", "content": user_parts[0]["text"]})
                    else:
                        result.append({"role": "user", "content": user_parts})

        elif role == "assistant":
            if isinstance(content, str):
                result.append({"role": "assistant", "content": content})
            elif isinstance(content, list):
                text_parts: list[str] = []
                tc_list: list[dict] = []
                for block in content:
                    btype = _block_type(block)
                    if btype == "text":
                        text_parts.append(_get_field(block, "text") or "")
                    elif btype == "tool_use":
                        tc_list.append({
                            "id": _get_field(block, "id"),
                            "type": "function",
                            "function": {
                                "name": _get_field(block, "name"),
                                "arguments": json.dumps(_get_field(block, "input") or {}),
                            },
                        })
                out: dict = {"role": "assistant", "content": " ".join(text_parts) or ""}
                if tc_list:
                    out["tool_calls"] = tc_list
                result.append(out)

    return result


def _to_openai_tools(tools: list[dict]) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t.get("description", ""),
                "parameters": t.get("input_schema", {"type": "object", "properties": {}}),
            },
        }
        for t in tools
    ]


# ------------------------------------------------------------------ provider base URLs

# ------------------------------------------------------------------ factory

class ScheduledAdapter(ModelAdapter):
    def __init__(self, adapter, provider, model, endpoint, local, settings=None):
        self.adapter = adapter
        self.provider = provider
        self.model = model
        self.scheduler = shared_scheduler(endpoint, local)
        self.background_timeout = getattr(settings, "local_background_timeout", 180) if local else 90
        self.recall_timeout = getattr(settings, "recall_timeout", 45)
        self.support_timeout = getattr(settings, "local_support_timeout", 15) if local else 15

    async def create(self, **kwargs):
        registry.model("chat", kwargs, chat=True)
        with registry.observe("model.chat"):
            return await self.scheduler.run(self.provider, self.model, "chat", self.adapter.create, kwargs)

    async def create_simple(self, *, purpose="probe", **kwargs):
        registry.model(purpose, kwargs)
        if purpose in DECISIONS or (self.provider == "ollama" and purpose in SCHEMAS):
            kwargs["purpose"] = purpose
        with registry.observe("model." + purpose):
            return await self.scheduler.run(
                self.provider, self.model, purpose, self.adapter.create_simple, kwargs,
                background_timeout=self.background_timeout,
                support_timeout=self.recall_timeout if purpose == "recall" else self.support_timeout,
            )


def make_adapter(
    settings: Any,
    provider: str | None = None,
    model_name: str | None = None,
    *, temperature_value=None,
) -> ModelAdapter:
    provider, model = resolve_model(settings, provider, model_name)
    local = provider in LOCAL
    if provider not in KEYS and not local:
        raise ValueError("Unknown model provider.")
    key = None if local else getattr(settings, "provider_keys", {}).get(provider)
    if key is None and not local:
        key = getattr(settings, KEYS[provider].lower(), "")
    if not local and not key and provider != "custom":
        raise ValueError(f"Step 2 — configure {KEYS[provider]} for {provider}.")
    if local or provider in ENDPOINTS or provider == "custom":
        if local:
            url = settings.ollama_base_url if provider == "ollama" else settings.openai_base_url
            endpoint = url or LOCAL[provider]
        elif provider == "custom":
            endpoint = custom_endpoint(settings.custom_base_url)
        else:
            endpoint = ENDPOINTS[provider]
        adapter = OpenAICompatibleAdapter(
            base_url=endpoint, model=model,
            api_key=key or "no-key",
        )
        adapter.provider = provider
        adapter.ollama_structured = provider == "ollama" and getattr(settings, "ollama_memory_json", True)
    else:
        import anthropic
        endpoint = provider = "anthropic"
        client = anthropic.AsyncAnthropic(api_key=key, base_url="https://api.anthropic.com", max_retries=0)
        adapter = AnthropicAdapter(client=client, model=model)
    from core.capabilities import temperature
    adapter.temperature = temperature(dict(model_provider=provider, model_name=model,
                                           temperature=temperature_value))
    return ScheduledAdapter(adapter, provider, model, endpoint, local, settings)


def create_adapter(settings: Any) -> ModelAdapter:
    """The default adapter built from global settings (.env)."""
    return make_adapter(settings)


def resolve_model(
    settings: Any,
    provider: str | None = None,
    model_name: str | None = None,
) -> tuple[str, str]:
    """Effective (provider, model_name) after the same fallbacks `make_adapter` applies.

    Used for display/reporting so the UI shows the model that will actually run.
    """
    provider = (provider or settings.model_provider or "anthropic").lower()
    if model_name:
        return provider, model_name
    if provider in ENDPOINTS or provider == "custom":
        return provider, settings.openai_model
    if provider in LOCAL:
        return provider, (settings.ollama_model if provider == "ollama" else settings.openai_model)
    return provider, settings.claude_model
