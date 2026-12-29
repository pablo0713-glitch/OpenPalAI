"""Fixed destinations for named credentials. Custom endpoints have a separate key."""
from urllib.parse import urlsplit

ENDPOINTS = {
    "openai": "https://api.openai.com/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "grok": "https://api.x.ai/v1",
    "groq": "https://api.groq.com/openai/v1",
    "deepseek": "https://api.deepseek.com/v1",
    "together": "https://api.together.ai/v1",
}
KEYS = {name: name.upper() + "_API_KEY" for name in (*ENDPOINTS, "anthropic", "custom")}
LOCAL = {"ollama": "http://localhost:11434/v1", "lm_studio": "http://localhost:1234/v1"}


def custom_endpoint(value):
    value = value.strip().rstrip("/")
    try:
        url = urlsplit(value)
        loopback = url.hostname in {"localhost", "127.0.0.1", "::1"}
        if (url.hostname and not url.username and not url.password and not url.query
                and not url.fragment and "@" not in url.netloc and "\\" not in value
                and not any(c.isspace() for c in value) and url.port != 0
                and (url.scheme == "https" or (loopback and url.scheme == "http"))):
            return value
    except ValueError:
        pass
    raise ValueError("Step 2 — use a custom HTTPS API base URL or HTTP on localhost, without credentials, query or fragment.")


def required_providers(cfg, default):
    roles = [a.get("model_override") or {} for a in cfg.get("agents", {}).values()]
    roles.extend(cfg.get("supporting_agents", {}).values())
    return {default} | {(role.get("model_provider") or default).lower() for role in roles}


def validate_connections(cfg, default, env):
    for provider in sorted(required_providers(cfg, default)):
        if provider in LOCAL:
            continue
        if provider == "custom":
            custom_endpoint(env.get("CUSTOM_BASE_URL", ""))
        elif provider not in KEYS:
            raise ValueError("Step 2 — unknown model provider.")
        elif not env.get(KEYS[provider], "").strip():
            raise ValueError(f"Step 2 — configure {KEYS[provider]} for {provider}.")
