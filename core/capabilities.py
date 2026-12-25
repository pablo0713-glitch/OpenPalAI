"""Exact matches only. A compatible endpoint need not implement the upstream API."""
import math

# Chat Completions and Messages API temperature ranges, without extended thinking.
# https://platform.openai.com/docs/api-reference/chat/create
# https://platform.claude.com/docs/en/api/messages/create
CATALOG = {
    "openai": {
        **{name: [0, 2] for name in ("gpt-4o", "gpt-4o-mini", "gpt-4.1",
                                    "gpt-4.1-mini", "gpt-4.1-nano")},
        **{name: False for name in ("o1", "o3", "o3-mini", "o4-mini",
                                    "gpt-5", "gpt-5-mini", "gpt-5-nano")},
    },
    "anthropic": {name: [0, 1] for name in (
        "claude-sonnet-4-6", "claude-opus-4-6", "claude-haiku-4-5-20251001",
        "claude-sonnet-4-5", "claude-haiku-4-5",
    )},
}


# Track provider token streaming independently from server-side operation events.
STREAMING = {
    "openai": {"gpt-4o", "gpt-4o-mini", "gpt-4.1", "gpt-4.1-mini", "gpt-4.1-nano"},
    "anthropic": {"claude-sonnet-4-6", "claude-opus-4-6", "claude-haiku-4-5-20251001"},
}


def capabilities(provider, model):
    bounds = CATALOG.get(provider, {}).get(model)
    return dict(temperature=bounds, streaming=True if model in STREAMING.get(provider, ()) else None,
                reasoning_summary=None)


def temperature(config, default=None):
    value = config.get("temperature")
    if value == "inherit" and default is not None:
        value = temperature(default)
    if value is None:
        return None
    if type(value) not in (int, float) or not 0 <= value < math.inf:
        raise ValueError("Temperature must be a finite, non-negative number.")
    model = (config.get("model_name") or "").strip()
    bounds = capabilities(config.get("model_provider"), model)["temperature"]
    if bounds is False:
        raise ValueError(f"{model} does not support custom temperature.")
    if bounds is not None and not bounds[0] <= value <= bounds[1]:
        raise ValueError(f"Temperature for {model} must be between {bounds[0]} and {bounds[1]}.")
    return value


def validate_registry(cfg):
    agents = cfg.get("agents", {})
    default = agents.get(cfg.get("default_agent_id"), {}).get("model_override") or {}
    for name, agent in agents.items():
        try:
            temperature(agent.get("model_override") or {})
        except ValueError as exc:
            raise ValueError(f"Step 2 ({name}) — {exc}") from exc
    for name, spec in cfg.get("supporting_agents", {}).items():
        if spec.get("model_provider") and not str(spec.get("model_name") or "").strip() and spec.get("temperature") is not None:
            raise ValueError(f"Step 7 ({name}) — enter a model name to configure temperature.")
        target = spec if spec.get("model_provider") else {
            **spec, "model_provider": default.get("model_provider"),
            "model_name": spec.get("model_name") or default.get("model_name"),
        }
        try:
            temperature(target, default)
        except ValueError as exc:
            raise ValueError(f"Step 7 ({name}) — {exc}") from exc
