"""Saved model choices. Connections and credentials stay in server settings."""
from __future__ import annotations

import copy
import re

from config.providers import KEYS, LOCAL
from core.capabilities import temperature

ROLES = ("memory_curator", "librarian", "semantic_recall")


def model(provider, name, value=None):
    return dict(model_provider=provider, model_name=name, temperature=value)


def default_model(env):
    provider = (env.get("MODEL_PROVIDER") or "anthropic").lower()
    if provider == "anthropic":
        name = env.get("CLAUDE_MODEL") or "claude-sonnet-4-6"
    elif provider == "ollama":
        name = env.get("OLLAMA_MODEL") or "llama3.2"
    else:
        name = env.get("OPENAI_MODEL") or {"openai": "gpt-4o", "gemini": "gemini-2.5-flash",
                                          "grok": "grok-3", "openrouter": "openai/gpt-4o"}.get(provider, "")
    return model(provider, name)


def seed(current, env, *, supporting=False):
    """Preserve mixed/inherited installations without labeling them Local or Cloud."""
    roles = ROLES if supporting else ("main",)
    local = model("ollama", env.get("OLLAMA_MODEL") or "llama3.2")
    cloud = model("anthropic", env.get("CLAUDE_MODEL") or "claude-sonnet-4-6")
    items = {
        key: {"name": key.title(), "models": {role: spec.copy() for role in roles}}
        for key, spec in (("local", local), ("cloud", cloud))
    }
    providers = {spec.get("model_provider") or "" for spec in current.values()}
    if providers <= LOCAL.keys():
        selected = "local"
    elif providers <= (KEYS.keys() - {"custom"}):
        selected = "cloud"
    else:
        selected = "existing"
        items[selected] = {"name": "Follow default" if providers == {""} else "Current settings"}
    items[selected]["models"] = copy.deepcopy(current)
    return {"selected": selected, "items": items}


def ensure_profiles(cfg, env):
    """Called on a detached registry, including for upgrades before the first save."""
    fallback = default_model(env)
    for agent in cfg["agents"].values():
        if not agent.get("model_profiles"):
            spec = agent.get("model_override") or {}
            active = model(spec.get("model_provider") or fallback["model_provider"],
                           spec.get("model_name") or fallback["model_name"], spec.get("temperature"))
            agent["model_profiles"] = seed({"main": active}, env)
    if not cfg.get("supporting_profiles"):
        current = cfg.get("supporting_agents", {})
        specs = {role: current.get(role) or model("", "") for role in ROLES}
        cfg["supporting_profiles"] = seed(specs, env, supporting=True)


def checked_models(book, *, supporting=False):
    """Validate inactive definitions too, without requiring unused provider keys."""
    roles = ROLES if supporting else ("main",)
    items = book.get("items") if isinstance(book, dict) else None
    if not isinstance(items, dict) or set(book) != {"selected", "items"} or not {"local", "cloud"} <= items.keys():
        raise ValueError("Step 2 requires Local and Cloud profiles.")
    selected = book.get("selected")
    if not isinstance(selected, str) or selected not in items:
        raise ValueError("Select an available model profile in Step 2.")
    names = set()
    for key, entry in items.items():
        if (not re.fullmatch(r"[a-z0-9-]{1,64}", key) or not isinstance(entry, dict)
                or set(entry) != {"name", "models"}):
            raise ValueError("Invalid model profile.")
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip() or name.strip().casefold() in names:
            raise ValueError("Model profile names must be unique and nonempty.")
        if key in {"local", "cloud"} and name != key.title():
            raise ValueError("Local and Cloud have fixed names.")
        names.add(name.strip().casefold())
        specs = entry.get("models")
        if not isinstance(specs, dict) or set(specs) != set(roles):
            raise ValueError(f"Complete every model in {name}.")
        for spec in specs.values():
            if not isinstance(spec, dict) or set(spec) - {"model_provider", "model_name", "temperature"}:
                raise ValueError("Only model settings belong in a profile.")
            provider, model_id = spec.get("model_provider", ""), spec.get("model_name", "")
            if not isinstance(provider, str) or not isinstance(model_id, str) or (model_id and not model_id.isprintable()):
                raise ValueError("Use a single-line model ID.")
            if provider or not supporting:
                if (provider not in KEYS and provider not in LOCAL) or not model_id.strip():
                    raise ValueError(f"Step 2 — enter a provider and model ID for {name}.")
            if ((key == "local" and provider not in LOCAL)
                    or (key == "cloud" and provider not in KEYS.keys() - {"custom"})):
                raise ValueError(f"Choose a {key} provider for {name}, or create a custom profile.")
            if not supporting or spec.get("temperature") != "inherit":
                temperature(spec)
    return copy.deepcopy(items[selected]["models"])


def apply_profiles(cfg):
    for agent in cfg["agents"].values():
        if agent.get("model_profiles"):
            agent["model_override"] = checked_models(agent["model_profiles"])["main"]
    if cfg.get("supporting_profiles"):
        cfg["supporting_agents"] = checked_models(cfg["supporting_profiles"], supporting=True)


def model_environment(spec):
    """Keep startup defaults and inherited supporting jobs on the selected model."""
    provider = spec["model_provider"]
    key = {"anthropic": "CLAUDE_MODEL", "ollama": "OLLAMA_MODEL"}.get(provider, "OPENAI_MODEL")
    return {"MODEL_PROVIDER": provider, key: spec["model_name"]}
