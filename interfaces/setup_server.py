from __future__ import annotations

import asyncio
import base64
import binascii
import copy
import io
import json
import logging
import os

import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

import aiosqlite
import httpx
from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel

from config.paths import data_dir, env_path
from config import discord_bots
from config.providers import ENDPOINTS, KEYS, custom_endpoint, validate_connections
from core.memory_access import legacy_policy, validate_discord_memory, valid_id
from core.persona import IDENTITY_FILES
from core.model_profiles import apply_profiles, checked_models, ensure_profiles, model_environment
from core.tool_handlers.journal import review_growth
from memory.person_map import canonical_owner_id, migrate_owner_identity

logger = logging.getLogger(__name__)

_startup_script_updated: bool = False  # set True when startup finds a newer template

_ROOT = Path(__file__).parent.parent
_DATA_DIR = data_dir()
_ENV_PATH = env_path()
_CONFIG_PATH = _DATA_DIR / "agent_config.json"
_IDENTITY_DIR = _DATA_DIR / "identity"
_AGENTS_DIR = _DATA_DIR / "agents"
_MEMORY_AGENTS_DIR = _DATA_DIR / "memory" / "agents"
_SETUP_DIR = _ROOT / "setup"

_PERSON_MAP_PATH = _DATA_DIR / "person_map.json"
_NOTES_DIR = _DATA_DIR / "notes"
_LIBRARY_DIR = _DATA_DIR / "library"

_SENSITIVE_KEYS = {
    "VOICE_API_KEY",
    *KEYS.values(),
    "DISCORD_TOKEN",
    "SL_BOT_PASSWORD",
    "SL_BRIDGE_SECRET",
    "SEARCH_API_KEY",
}
_MASK = "••••••••"


class _DiscordBot(BaseModel):
    enabled: bool
    token: str
    guilds: str = ""
    active: str = ""


class _ModelQuery(BaseModel):
    provider: str
    key: str = ""


class _SetupBody(BaseModel):
    discord_bots: dict[str, _DiscordBot] | None = None
    env: dict[str, str]
    agent_config: dict[str, Any]


class _ScriptUpdateBody(BaseModel):
    url: str
    secret: str
    triggers: list[str]
    opensim: bool = False


class _CompanionCreateBody(BaseModel):
    agent_name: str = ""
    id: str = ""


class _LibraryWriteBody(BaseModel):
    filename: str
    content: str


class _ProfileSelection(BaseModel):
    agent_id: str
    kind: str
    profile_id: str


class _AgentsCfgBody(BaseModel):
    supporting_agents: dict


def _asset_version(path: Path) -> int:
    try:
        return int(path.stat().st_mtime)
    except OSError:
        return 0


def _normalize_creds(text: str) -> str:
    """Replace all credential/config fields with a fixed placeholder for structural comparison."""
    for pattern in (
        r'(string\s+SERVER_URL\s*=\s*")[^"]*(")',
        r'(string\s+SECRET\s*=\s*")[^"]*(")',
        r'(string\s+GRID\s*=\s*")[^"]*(")',
        r'(list\s+TRIGGER_NAMES\s*=\s*\[)[^\]]*(\])',
        r'(local\s+SERVER_URL\s*=\s*")[^"]*(")',
        r'(local\s+SECRET\s*=\s*")[^"]*(")',
        r'(local\s+GRID\s*=\s*")[^"]*(")',
    ):
        text = re.sub(pattern, lambda m: m.group(1) + "__" + m.group(2), text)
    return text


def _template_has_changed(template_path: Path, output_path: Path) -> bool:
    """True if the template has structural changes vs the current output file."""
    if not output_path.exists():
        return True
    try:
        return _normalize_creds(template_path.read_text(encoding="utf-8")) != \
               _normalize_creds(output_path.read_text(encoding="utf-8"))
    except OSError:
        return True


def _patch_scripts(url: str, secret: str, grid: str, triggers: list[str], force_template: bool = False) -> dict[str, str]:
    """Patch SERVER_URL / SECRET / GRID / TRIGGER_NAMES into the LSL and Lua scripts.

    If force_template=True (used on startup), always copies the .template over the
    output file first so git-pulled template changes are picked up automatically.
    If force_template=False (wizard button), only copies when the output is absent.

    Returns the results dict. Sets the module-level _startup_script_updated flag
    when force_template=True and a structurally changed template is detected.
    """
    global _startup_script_updated
    lsl_path = _ROOT / "lsl" / "companion_bridge.lsl"
    lua_path = _ROOT / "lua" / "agent_companion.lua"
    for path in (lsl_path, lua_path):
        template = path.with_suffix(path.suffix + ".template")
        if template.exists() and (force_template or not path.exists()):
            if force_template and _template_has_changed(template, path):
                _startup_script_updated = True
            shutil.copy(template, path)
    triggers_lsl = ", ".join(f'"{t}"' for t in triggers if t)
    results: dict[str, str] = {}

    def _sub(pattern: str, value: str, text: str) -> str:
        return re.sub(pattern, lambda m: m.group(1) + value + m.group(2), text)

    if lsl_path.exists():
        try:
            text = lsl_path.read_text(encoding="utf-8")
            text = _sub(r'(string\s+SERVER_URL\s*=\s*")[^"]*(")', url, text)
            text = _sub(r'(string\s+SECRET\s*=\s*")[^"]*(")', secret, text)
            text = _sub(r'(string\s+GRID\s*=\s*")[^"]*(")', grid, text)
            text = re.sub(
                r'(list\s+TRIGGER_NAMES\s*=\s*\[)[^\]]*(\])',
                lambda m: m.group(1) + triggers_lsl + m.group(2),
                text,
            )
            lsl_path.write_text(text, encoding="utf-8")
            results["lsl"] = "ok"
        except Exception as exc:
            results["lsl"] = str(exc)
    else:
        results["lsl"] = "not found"

    if lua_path.exists():
        try:
            text = lua_path.read_text(encoding="utf-8")
            text = _sub(r'(local\s+SERVER_URL\s*=\s*")[^"]*(")', url, text)
            text = _sub(r'(local\s+SECRET\s*=\s*")[^"]*(")', secret, text)
            text = _sub(r'(local\s+GRID\s*=\s*")[^"]*(")', grid, text)
            lua_path.write_text(text, encoding="utf-8")
            results["lua"] = "ok"
        except Exception as exc:
            results["lua"] = str(exc)
    else:
        results["lua"] = "not found"

    return results


def patch_scripts_from_env() -> None:
    """Read SL config from .env and patch both scripts. Called on every startup."""
    env = _read_dotenv()
    url = env.get("SL_BRIDGE_URL", "")
    if not url:
        return  # SL not configured — nothing to patch
    secret = env.get("SL_BRIDGE_SECRET", "")
    opensim = env.get("OPENSIM_ENABLED", "false").lower() == "true"
    grid = "opensim" if opensim else "sl"
    triggers_raw = env.get("SL_TRIGGER_NAMES", "")
    triggers = [t.strip() for t in triggers_raw.split(",") if t.strip()]
    results = _patch_scripts(url, secret, grid, triggers, force_template=True)
    logger.info("Script patch on startup: %s", results)


_PROFILE_IMAGE_BYTES = 5 * 1024 * 1024


def _validate_profile_image(value: str, *, user: bool = False) -> None:
    if value == "":
        return
    error = "Choose a profile image up to 5 MB."
    if not isinstance(value, str) or len(value) > 4 * ((_PROFILE_IMAGE_BYTES + 2) // 3) + 256:
        raise ValueError(error)
    # Existing companion profiles can reference an image instead of embedding one.
    if not user and not value.lower().startswith("data:"):
        return
    header, _, encoded = value.partition(",")
    try:
        data = base64.b64decode(encoded, validate=True)
    except binascii.Error as exc:
        raise ValueError(error) from exc
    if not data or len(data) > _PROFILE_IMAGE_BYTES:
        raise ValueError(error)
    if not user:
        return
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data), formats=["PNG", "JPEG", "WEBP", "GIF"]) as image:
            if header != f"data:{Image.MIME[image.format]};base64":
                raise ValueError(error)
            image.verify()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError(error) from exc


def create_setup_router() -> APIRouter:
    from core.capabilities import CATALOG, validate_registry
    router = APIRouter()

    @router.post("/setup/models")
    async def list_models(body: _ModelQuery):
        # A saved credential never follows a browser-provided URL or redirect.
        provider = body.provider
        if provider not in ENDPOINTS and provider != "anthropic":
            return JSONResponse({"error": "Enter the model ID manually."}, status_code=400)
        key = body.key.strip()
        if key == _MASK:
            key = _read_dotenv().get(KEYS[provider], os.getenv(KEYS[provider], ""))
        if not key:
            return JSONResponse({"error": "Enter this provider’s key first."}, status_code=400)
        url = ENDPOINTS.get(provider, "https://api.anthropic.com/v1") + "/models"
        headers = ({"x-api-key": key, "anthropic-version": "2023-06-01"}
                   if provider == "anthropic" else {"Authorization": "Bearer " + key})
        try:
            async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
                response = await client.get(url, headers=headers)
                response.raise_for_status()
                data = response.json()["data"]
            models = []
            for item in data:
                name = item.get("id")
                if not isinstance(name, str) or not name:
                    continue
                features = []
                if "tools" in (item.get("supported_parameters") or []):
                    features.append("tools")
                if "image" in ((item.get("architecture") or {}).get("input_modalities") or []):
                    features.append("image input")
                models.append({"id": name, "features": features})
            return {"models": models}
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            return JSONResponse({"error": "Model list unavailable. Check the key or enter a model ID manually."},
                                status_code=502)

    @router.post("/setup/mcp/discover")
    async def discover_mcp():
        import asyncio
        from core.tool_handlers.remote import exchange
        try:
            return await asyncio.wait_for(exchange(), 15)
        except Exception:
            return {"error": "Check OPENPALAI_MCP_URL, the MCP installation and server availability."}

    @router.post("/setup/lake-check")
    async def lake_check():
        try:
            async with httpx.AsyncClient(timeout=8) as client:
                response = await client.get("https://heartofthelake.love/enter")
                response.raise_for_status()
                return {"reachable": "/api/arrive" in response.text}
        except httpx.HTTPError:
            return {"reachable": False}

    @router.get("/setup")
    async def setup_index() -> HTMLResponse:
        html = (_SETUP_DIR / "index.html").read_text(encoding="utf-8")
        css_version = _asset_version(_SETUP_DIR / "style.css")
        js_version = _asset_version(_SETUP_DIR / "wizard.js")
        html = html.replace("/setup/static/style.css", f"/setup/static/style.css?v={css_version}")
        html = html.replace("/setup/static/wizard.js", f"/setup/static/wizard.js?v={js_version}")
        return HTMLResponse(html, headers={"Cache-Control": "no-store"})

    @router.get("/setup/status")
    async def setup_status() -> JSONResponse:
        configured = _CONFIG_PATH.exists()
        agent_name = "Agent"
        if configured:
            try:
                from core.persona import get_agent_config
                cfg = get_agent_config()
                agent_name = cfg.get("agent_name", "Agent")
            except Exception:
                pass
        return JSONResponse({"configured": configured, "agent_name": agent_name})

    @router.get("/setup/config")
    async def get_config(request: Request) -> JSONResponse:
        env_vals = _read_dotenv()
        env_vals.setdefault("LIBRARY_ALWAYS_ON_CAP", os.getenv("LIBRARY_ALWAYS_ON_CAP", "4000"))
        credentials = {**os.environ, **env_vals}
        env_vals = {k: v for k, v in env_vals.items() if not k.upper().startswith(discord_bots.PREFIX)}
        env_vals.pop("DEBUG_OWNER_TOKEN", None)
        for key in KEYS.values():
            if credentials.get(key):
                env_vals[key] = _MASK
        if credentials.get("CUSTOM_BASE_URL"):
            env_vals["CUSTOM_BASE_URL"] = credentials["CUSTOM_BASE_URL"]
        for key in list(env_vals):
            if env_vals[key] and (key.upper() in _SENSITIVE_KEYS or key.upper().endswith("_API_KEY")):
                env_vals[key] = _MASK

        from core.persona import (
            get_agent_config,
            get_agent_identity_dir,
            get_default_agent_id,
            get_default_config,
            get_default_identity,
        )
        # Deepcopy so we never mutate the cached config when injecting identity.
        base_cfg = get_agent_config() if _CONFIG_PATH.exists() else get_default_config()
        agent_cfg = copy.deepcopy(base_cfg)
        ensure_profiles(agent_cfg, credentials)
        defaults = get_default_identity()

        def _load_identity(aid: str) -> dict[str, Any]:
            identity_dir = get_agent_identity_dir(aid, agent_cfg)
            try:
                proposal = review_growth(aid)
            except (sqlite3.Error, OSError) as exc:
                logger.warning("Could not read journal proposal for %s: %s", aid, exc)
                proposal = None
            for kind, filename in (("personas", "persona.md"), ("profiles", "user.md")):
                for key, item in agent_cfg["agents"][aid].get(kind, {}).items():
                    if key != "default":
                        path = identity_dir / kind / key / filename
                        item["text"] = path.read_text(encoding="utf-8") if path.exists() else ""
            out: dict[str, Any] = {"proposal": proposal}
            for fname in IDENTITY_FILES:
                key = fname.replace(".", "_")
                fpath = identity_dir / fname
                out[key] = fpath.read_text(encoding="utf-8") if fpath.exists() else defaults.get(fname, "")
            return out

        grants = os.getenv("TRUSTED_MEMORY_ROOMS", env_vals.get("TRUSTED_MEMORY_ROOMS", "")).split(",")
        # Per-agent identity for the multi-companion wizard.
        agents = agent_cfg.get("agents")
        if isinstance(agents, dict):
            for aid, comp in agents.items():
                if isinstance(comp, dict):
                    comp["identity"] = await asyncio.to_thread(_load_identity, aid)
                    comp.setdefault("discord_memory", legacy_policy(aid, grants))

        # Top-level identity kept for the default agent (back-compat).
        agent_cfg["identity"] = agent_cfg["agents"][get_default_agent_id(agent_cfg)]["identity"]

        engine = getattr(request.app.state, "initiative", None)
        worlds = [{"code": code, "label": adapter.label}
                  for code, adapter in engine.worlds.items()] if engine else []
        return JSONResponse({"env": env_vals, "agent_config": agent_cfg, "temperature_ranges": CATALOG,
                             "discord_bots": discord_bots.setup_values(agent_cfg, credentials),
                             "worlds": worlds}, headers={"Cache-Control": "no-store"})

    @router.post("/setup/config")
    async def post_config(body: _SetupBody) -> JSONResponse:
        try:
            # Update .env — skip any value that is still the mask
            env_updates = {
                k: v for k, v in body.env.items()
                if v != _MASK and k.strip().upper() != "DEBUG_OWNER_TOKEN"
                and not k.upper().startswith(discord_bots.PREFIX)
            }

            from core.persona import get_agent_config, get_default_agent_id
            agent_payload = dict(body.agent_config)

            if isinstance(agent_payload.get("agents"), dict) and agent_payload["agents"]:
                # Multi-companion registry payload (new wizard).
                try:
                    normalized_cfg, identities = _build_registry_from_payload(agent_payload)
                except ValueError as exc:
                    return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
            else:
                # Legacy single-agent payload — merge onto the current default companion.
                identity = agent_payload.pop("identity", None)
                current_cfg = get_agent_config()
                default_agent_id = get_default_agent_id(current_cfg)
                default_agent = current_cfg.get("agents", {}).get(default_agent_id, {})
                updated_agent = {
                    **default_agent,
                    "id": default_agent_id,
                    "agent_name": agent_payload.get("agent_name", default_agent.get("agent_name", "Agent")),
                    "agent_profile_image": agent_payload.get("agent_profile_image", default_agent.get("agent_profile_image", "")),
                    "additional_context": agent_payload.get("additional_context", default_agent.get("additional_context", "")),
                    "tools": agent_payload.get("tools", default_agent.get("tools", {})),
                    "platform_awareness": agent_payload.get("platform_awareness", default_agent.get("platform_awareness", {})),
                    "platform_bindings": agent_payload.get("platform_bindings", default_agent.get("platform_bindings", {})),
                    "model_override": agent_payload.get("model_override", default_agent.get("model_override")),
                }
                normalized_cfg = {
                    "default_agent_id": default_agent_id,
                    "user_profile_image": agent_payload.get("user_profile_image", ""),
                    "agents": {**current_cfg.get("agents", {}), default_agent_id: updated_agent},
                    "supporting_profiles": current_cfg.get("supporting_profiles"),
                    "supporting_agents": agent_payload.get(
                        "supporting_agents",
                        current_cfg.get("supporting_agents", {}),
                    ),
                }
                identities = {default_agent_id: identity} if isinstance(identity, dict) else {}

            try:
                if "LIBRARY_ALWAYS_ON_CAP" in env_updates:
                    cap = env_updates["LIBRARY_ALWAYS_ON_CAP"]
                    if not re.fullmatch(r"[0-9]+", cap) or int(cap) > 9007199254740991:
                        raise ValueError("Enter a nonnegative whole number for the Library limit.")
                for identity in identities.values():
                    for field in ("persona_md", "self_md", "self_base", "user_md", "resolved_id"):
                        if field in identity and not isinstance(identity[field], str):
                            raise ValueError("Identity fields must be text.")
                    if len(identity.get("self_md", "")) > 2000:
                        raise ValueError("Keep self.md within 2,000 characters.")
                if "user_profile_image" not in agent_payload:
                    normalized_cfg["user_profile_image"] = get_agent_config().get("user_profile_image", "")
                _validate_profile_image(normalized_cfg["user_profile_image"], user=True)
                for companion in normalized_cfg["agents"].values():
                    _validate_profile_image(companion.get("agent_profile_image") or companion.get("profile_image") or "")
                previous = get_agent_config()
                title = agent_payload.get("community_center_title", previous.get("community_center_title", ""))
                if not isinstance(title, str) or len(title.strip()) > 80:
                    raise ValueError("Community Center title must be text up to 80 characters.")
                normalized_cfg["community_center_title"] = title.strip() or "Community Center"
                normalized_cfg["community_center_name"] = agent_payload.get(
                    "community_center_name", previous.get("community_center_name", "Community Center")
                )
                existing = previous.get("agents", {})
                owner_id = env_updates.get("OWNER_DISCORD_ID", _read_dotenv().get(
                    "OWNER_DISCORD_ID", os.getenv("OWNER_DISCORD_ID", ""))).strip().removeprefix("discord_")
                assigned = set()
                for aid, companion in normalized_cfg["agents"].items():
                    bindings = companion.get("platform_bindings") or {}
                    if not isinstance(bindings, dict) or not isinstance(bindings.get("discord", {}), dict):
                        raise ValueError("Invalid Discord channel assignments.")
                    room = bindings.get("discord", {})
                    room.pop("credential", None)
                    if "token" in room:
                        raise ValueError("Use the dedicated Discord token field.")
                    if body.discord_bots is None and discord_bots.configured(previous):
                        raise ValueError("Reload Setup before editing per-companion Discord settings.")
                    routes = room.get("channels", [])
                    if not isinstance(routes, list) or any(not valid_id(cid) for cid in routes):
                        raise ValueError("Use numeric Discord channel IDs for companion routing.")
                    for cid in routes:
                        if body.discord_bots is None and cid in assigned:
                            raise ValueError(f"Assign Discord channel {cid} to only one companion in Step 4.")
                        assigned.add(cid)
                    # Older clients may omit this field. Never restore a revoked grant.
                    if "discord_memory" not in companion:
                        if aid not in existing:
                            companion["discord_memory"] = {"enabled": False, "channels": []}
                        elif "discord_memory" in existing[aid]:
                            companion["discord_memory"] = existing[aid]["discord_memory"]
                    if "discord_memory" in companion:
                        validate_discord_memory(companion["discord_memory"])
                        if companion["discord_memory"]["enabled"] and not valid_id(owner_id):
                            raise ValueError("Enter your Discord user ID in Step 4 to enable private channel memory.")
                apply_profiles(normalized_cfg)
                default = normalized_cfg["agents"].get(normalized_cfg["default_agent_id"], {})
                if default.get("model_profiles") and "MODEL_PROVIDER" in env_updates:
                    env_updates.update(model_environment(default["model_override"]))
                validate_registry(normalized_cfg)
                if any(not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", k) or "\n" in v or "\r" in v
                       for k, v in env_updates.items()):
                    raise ValueError("Settings must use single-line environment values.")
                saved = {**os.environ, **_read_dotenv()}
                merged = {**saved, **env_updates}
                if merged.get("CUSTOM_BASE_URL"):
                    custom_endpoint(merged["CUSTOM_BASE_URL"])
                if (saved.get("CUSTOM_BASE_URL") != merged.get("CUSTOM_BASE_URL")
                        and saved.get("CUSTOM_API_KEY") and "CUSTOM_API_KEY" not in env_updates):
                    raise ValueError("Step 2 — re-enter or clear the custom key when changing its URL.")
                if "MODEL_PROVIDER" in env_updates:
                    validate_connections(normalized_cfg, merged["MODEL_PROVIDER"].lower(), merged)
                if body.discord_bots is not None:
                    discord_bots.save_connections(normalized_cfg, previous, body.discord_bots,
                                                  {**os.environ, **_read_dotenv()}, env_updates)
                elif env_updates.get("DISCORD_ENABLED") == "true":
                    for field in ("DISCORD_ACTIVE_CHANNEL_IDS", "DISCORD_ALLOWED_GUILD_IDS"):
                        ids = [s.strip() for s in env_updates.get(field, "").split(",") if s.strip()]
                        if any(not re.fullmatch(r"[0-9]{1,20}", s) for s in ids):
                            raise ValueError("Use comma-separated numeric Discord server and channel IDs in Step 4.")
                    channels = {s.strip() for s in env_updates.get("DISCORD_ACTIVE_CHANNEL_IDS", "").split(",")}
                    from core.persona import discord_agent
                    for aid, companion in normalized_cfg["agents"].items():
                        opts = companion.get("initiative", {})
                        if opts.get("discord") and (not opts.get("channel") or str(opts["channel"]) not in channels):
                            raise ValueError("Choose an active Discord channel for independent posts in Step 4.")
                        if opts.get("discord") and discord_agent(opts["channel"], normalized_cfg) != aid:
                            name = companion.get("agent_name", aid)
                            raise ValueError(f"Choose a channel handled by {name} for independent posts in Step 4.")
            except ValueError as exc:
                return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
            current = get_agent_config()
            if _CONFIG_PATH.exists() and set(normalized_cfg["agents"]) != set(current["agents"]):
                return JSONResponse({"ok": False, "error": "Companions changed. Reload setup."}, status_code=409)
            if agent_payload.get("agents") and len(agent_payload["agents"]) != len(normalized_cfg["agents"]):
                return JSONResponse({"ok": False, "error": "Duplicate or invalid companion IDs."}, status_code=400)
            from core.persona import get_agent_identity_dir, reload_agent_config
            from core.tool_handlers.self_growth import writer_lock
            async with writer_lock:
                for aid, identity in identities.items():
                    if "self_base" in identity:
                        path = get_agent_identity_dir(aid, current) / "self.md"
                        saved = path.read_text(encoding="utf-8").strip() if path.exists() else ""
                        if saved != identity["self_base"].strip():
                            return JSONResponse({"ok": False, "error":
                                f"Self changed for {aid}. Copy your edits and reload Setup before saving."},
                                status_code=409)
                _write_dotenv(env_updates)
                await asyncio.to_thread(_write_identities, normalized_cfg, identities)
                _write_registry(normalized_cfg)
                reload_agent_config()
            for aid, identity in identities.items():
                if identity.get("resolved_id"):
                    await asyncio.to_thread(review_growth, aid, identity["resolved_id"])

            # Migrate legacy owner keys to the Community Center root identity.
            _migrate_owner_key(normalized_cfg.get("community_center_name", ""))

            return JSONResponse({"ok": True})
        except Exception as exc:
            logger.exception("Setup config save failed: %s", exc)
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)

    @router.get("/setup/scripts")
    async def get_scripts() -> JSONResponse:
        lsl_path = _ROOT / "lsl" / "companion_bridge.lsl"
        lua_path = _ROOT / "lua" / "agent_companion.lua"
        return JSONResponse({
            "lsl": lsl_path.read_text(encoding="utf-8") if lsl_path.exists() else None,
            "lua": lua_path.read_text(encoding="utf-8") if lua_path.exists() else None,
            "updated_on_startup": _startup_script_updated,
        })

    @router.post("/setup/update-scripts")
    async def update_scripts(body: _ScriptUpdateBody) -> JSONResponse:
        grid = "opensim" if body.opensim else "sl"
        results = _patch_scripts(body.url, body.secret, grid, body.triggers)
        ok = all(v == "ok" for v in results.values())
        return JSONResponse({"ok": ok, "results": results})

    # ---- Library CRUD -------------------------------------------------------

    @router.get("/setup/library")
    async def library_list() -> JSONResponse:
        from memory.library_store import LibraryStore
        _LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
        store = LibraryStore(str(_LIBRARY_DIR))
        return JSONResponse(store.list_modules())

    @router.get("/setup/library/{module_id}")
    async def library_get(module_id: str) -> JSONResponse:
        from memory.library_store import LibraryStore
        store = LibraryStore(str(_LIBRARY_DIR))
        mod = store.get_by_id(module_id)
        if mod is None:
            return JSONResponse({"error": f"Module '{module_id}' not found."}, status_code=404)
        return JSONResponse({
            "id": mod.id, "title": mod.title, "description": mod.description,
            "category": mod.category,
            "always_on": mod.always_on, "platforms": mod.platforms, "tags": mod.tags,
            "content": mod.content, "filename": mod.filename,
        })

    @router.post("/setup/library")
    async def library_write(body: _LibraryWriteBody) -> JSONResponse:
        filename = body.filename.strip()
        if not filename.endswith(".md"):
            filename += ".md"
        # Sanitize: only allow safe filenames
        safe = re.sub(r"[^a-zA-Z0-9_\-. ]", "", filename).strip()
        if not safe:
            return JSONResponse({"error": "Invalid filename."}, status_code=400)
        _LIBRARY_DIR.mkdir(parents=True, exist_ok=True)
        path = _LIBRARY_DIR / safe
        path.write_text(body.content, encoding="utf-8")
        return JSONResponse({"ok": True, "filename": safe})

    @router.delete("/setup/library/{module_id}")
    async def library_delete(module_id: str) -> JSONResponse:
        from memory.library_store import LibraryStore
        store = LibraryStore(str(_LIBRARY_DIR))
        mod = store.get_by_id(module_id)
        if mod is None:
            return JSONResponse({"error": f"Module '{module_id}' not found."}, status_code=404)
        path = _LIBRARY_DIR / mod.filename
        if path.exists():
            path.unlink()
        return JSONResponse({"ok": True})

    # ---- Supporting agents config -------------------------------------------

    @router.post("/setup/model-profile")
    async def select_model_profile(body: _ProfileSelection) -> JSONResponse:
        from core.persona import get_agent_config, reload_agent_config
        from core.tool_handlers.self_growth import writer_lock

        async with writer_lock:
            cfg = copy.deepcopy(get_agent_config())
            agent = cfg["agents"].get(body.agent_id)
            if not agent or body.kind not in ("main", "supporting"):
                return JSONResponse({"error": "Unknown companion or profile type."}, status_code=400)
            env = {**os.environ, **_read_dotenv()}
            # Only materialize the selected set. Other companions may still
            # inherit the server default without a saved profile of their own.
            source = copy.deepcopy(cfg)
            ensure_profiles(source, env)
            main = body.kind == "main"
            book = source["agents"][body.agent_id]["model_profiles"] if main else source["supporting_profiles"]
            if body.profile_id not in book["items"]:
                return JSONResponse({"error": "Profile unavailable. Refresh the page."}, status_code=409)
            book["selected"] = body.profile_id
            try:
                if main:
                    agent["model_profiles"] = book
                    agent["model_override"] = checked_models(book)["main"]
                else:
                    cfg["supporting_profiles"] = book
                    cfg["supporting_agents"] = checked_models(book, supporting=True)
                validate_registry(cfg)
                default = cfg["agents"][cfg["default_agent_id"]].get("model_override") or {}
                provider = default.get("model_provider") or env.get("MODEL_PROVIDER", "anthropic")
                validate_connections(cfg, provider, env)
            except ValueError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
            if main and body.agent_id == cfg["default_agent_id"]:
                _write_dotenv(model_environment(default))
            _write_registry(cfg)
            reload_agent_config()
        return JSONResponse({"ok": True, "restart_required": True})

    @router.get("/setup/agents")
    async def agents_get() -> JSONResponse:
        from core.persona import get_agent_config, get_default_config
        agent_cfg = get_agent_config() if _CONFIG_PATH.exists() else {}
        defaults = get_default_config()
        supporting = agent_cfg.get("supporting_agents", defaults.get("supporting_agents", {}))
        return JSONResponse(supporting)

    @router.post("/setup/agents")
    async def agents_save(body: _AgentsCfgBody) -> JSONResponse:
        from core.persona import get_agent_config
        agent_cfg = get_agent_config() if _CONFIG_PATH.exists() else {}
        agent_cfg = copy.deepcopy(agent_cfg)
        agent_cfg["supporting_agents"] = body.supporting_agents
        book = agent_cfg.get("supporting_profiles")
        if book:
            book["items"][book["selected"]]["models"] = body.supporting_agents
        try:
            if book:
                checked_models(book, supporting=True)
            validate_registry(agent_cfg)
        except ValueError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        _CONFIG_PATH.write_text(json.dumps(agent_cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        from core.persona import reload_agent_config
        reload_agent_config()
        return JSONResponse({"ok": True})

    # ---- Companion CRUD -----------------------------------------------------

    @router.post("/setup/companion")
    async def create_companion(body: _CompanionCreateBody) -> JSONResponse:
        from core.persona import (
            _default_companion,
            _normalize_agent_id,
            get_agent_config,
            reload_agent_config,
        )
        # Older versions deleted config without retiring archive IDs.
        archived = await _archived_companion_ids()
        cfg = copy.deepcopy(get_agent_config())
        agents = cfg["agents"]
        retired = set(cfg.get("retired_agent_ids", [])) | (archived - set(agents))
        cfg["retired_agent_ids"] = sorted(retired)

        base = _normalize_agent_id(body.id or body.agent_name or "companion")
        agent_id = base
        suffix = 2
        while agent_id in agents or agent_id in retired:
            agent_id = f"{base}-{suffix}"
            suffix += 1

        companion = _default_companion(agent_id)
        companion["discord_memory"] = {"enabled": False, "channels": []}
        if body.agent_name.strip():
            companion["agent_name"] = body.agent_name.strip()
        agents[agent_id] = companion

        _write_registry(cfg)
        _write_identities(cfg, {agent_id: {}})  # seed default identity files
        reload_agent_config()
        ensure_profiles(cfg, {**os.environ, **_read_dotenv()})
        return JSONResponse({"ok": True, "id": agent_id, "agent_name": companion["agent_name"],
                             "model_profiles": companion["model_profiles"]})

    @router.delete("/setup/companion/{agent_id}")
    async def delete_companion(agent_id: str) -> JSONResponse:
        from core.persona import (
            _normalize_agent_id,
            get_agent_config,
            get_default_agent_id,
            reload_agent_config,
        )
        cfg = copy.deepcopy(get_agent_config())
        agents = cfg.get("agents")
        if not isinstance(agents, dict):
            agents = {}
        target = agent_id
        if target != _normalize_agent_id(target) or target not in agents:
            return JSONResponse({"ok": False, "error": f"Companion '{target}' not found."}, status_code=404)
        if len(agents) <= 1:
            return JSONResponse({"ok": False, "error": "Cannot delete the last companion."}, status_code=400)

        ref = discord_bots.binding(agents[target]).get("credential")
        if ref:
            _write_dotenv({discord_bots.token_key(ref): ""})
        del agents[target]
        cfg.setdefault("retired_agent_ids", []).append(target)
        if _normalize_agent_id(str(cfg.get("default_agent_id"))) == target:
            cfg["default_agent_id"] = next(iter(agents))

        _write_registry(cfg)
        for path in (_AGENTS_DIR / target, _MEMORY_AGENTS_DIR / target, _NOTES_DIR / target,
                     _NOTES_DIR / ".private" / target):
            shutil.rmtree(path, ignore_errors=True)
        reload_agent_config()
        return JSONResponse({"ok": True, "default_agent_id": cfg["default_agent_id"]})

    return router


# ------------------------------------------------------------------ companion helpers

def _build_registry_from_payload(payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, dict]]:
    """Normalize a multi-companion wizard payload into the registry written to disk.

    Returns the registry and per-companion persona, self, owner profile and review decisions.
    Identity blocks are stripped from the stored companions (they live as files, not in JSON).
    """
    from core.persona import _normalize_agent_id

    raw_agents = payload.get("agents") or {}
    agents: dict[str, Any] = {}
    identities: dict[str, dict] = {}
    for raw_id, raw in raw_agents.items():
        if not isinstance(raw, dict):
            continue
        aid = _normalize_agent_id(str(raw.get("id") or raw_id))
        companion = {k: v for k, v in raw.items() if k != "identity"}
        from core.persona import role_settings
        companion.update(role_settings(raw))
        companion["id"] = aid
        agents[aid] = companion
        identity = raw.get("identity")
        if isinstance(identity, dict):
            identities[aid] = identity

    first_id = next(iter(agents), "aria")
    default_id = _normalize_agent_id(str(payload.get("default_agent_id") or first_id))
    if default_id not in agents:
        default_id = first_id

    registry = {
        "default_agent_id": default_id,
        "user_profile_image": payload.get("user_profile_image", ""),
        "agents": agents,
        "supporting_agents": payload.get("supporting_agents", {}),
        "supporting_profiles": payload.get("supporting_profiles"),
    }
    return registry, identities


def _write_identities(registry: dict[str, Any], identities: dict[str, dict]) -> None:
    """Write each agent's identity files to its per-agent dir; mirror the original owner to the legacy dir."""
    from core.persona import get_default_identity, get_legacy_agent_id

    defaults = get_default_identity()
    legacy_id = get_legacy_agent_id()
    for aid, identity in identities.items():
        targets = [_AGENTS_DIR / aid / "identity"]
        for kind, filename in (("personas", "persona.md"), ("profiles", "user.md")):
            for key, item in registry["agents"][aid].get(kind, {}).items():
                if "text" in item and key != "default":
                    folder = targets[0] / kind / key
                    folder.mkdir(parents=True, exist_ok=True)
                    (folder / filename).write_text(item.pop("text"), encoding="utf-8")
        if aid == legacy_id:
            targets.append(_IDENTITY_DIR)
        for identity_dir in targets:
            identity_dir.mkdir(parents=True, exist_ok=True)
            for fname in IDENTITY_FILES:
                key = fname.replace(".", "_")
                if key not in identity and (identity_dir / fname).exists():
                    continue
                content = (identity.get(key) or "").strip() or defaults.get(fname, "")
                (identity_dir / fname).write_text(content, encoding="utf-8")


async def _archived_companion_ids() -> set[str]:
    db_path = Path(os.getenv("MEMORY_DIR") or _MEMORY_AGENTS_DIR.parent) / "sessions.db"
    if not db_path.is_file():
        return set()
    async with aiosqlite.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True) as db:
        async with db.execute("PRAGMA table_info(sessions)") as cur:
            if not any(row[1] == "agent_id" for row in await cur.fetchall()):
                return set()
        async with db.execute("SELECT DISTINCT agent_id FROM sessions WHERE agent_id != ''") as cur:
            return {row[0] for row in await cur.fetchall()}


def _write_registry(cfg: dict[str, Any]) -> None:
    """Write a clean registry (canonical keys only) to agent_config.json."""
    from core.persona import get_agent_config, get_legacy_agent_id

    current = get_agent_config()
    retired = set(current.get("retired_agent_ids", [])) | set(cfg.get("retired_agent_ids", []))
    if retired.intersection(cfg["agents"]):
        raise ValueError("Retired companion IDs cannot be reused")
    clean = {
        "retired_agent_ids": sorted(retired),
        "legacy_agent_id": get_legacy_agent_id(current),
        "default_agent_id": cfg.get("default_agent_id"),
        "community_center_name": cfg.get("community_center_name", "Community Center"),
        "community_center_title": cfg.get("community_center_title", "Community Center"),
        "user_profile_image": cfg.get("user_profile_image", ""),
        "agents": cfg.get("agents", {}),
        "supporting_agents": cfg.get("supporting_agents", {}),
        "supporting_profiles": cfg.get("supporting_profiles"),
    }
    _CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = _CONFIG_PATH.with_suffix(".tmp")
    temp.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
    temp.replace(_CONFIG_PATH)


# ------------------------------------------------------------------ .env helpers

def _read_dotenv() -> dict[str, str]:
    result: dict[str, str] = {}
    if not _ENV_PATH.exists():
        return result
    for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, val = stripped.partition("=")
        result[key.strip().removeprefix("export ").strip()] = val.strip()
    return result


def _migrate_owner_key(community_center_name: str) -> None:
    """Rename legacy owner keys to the Community Center root identity."""
    canonical_id = canonical_owner_id(community_center_name)
    migrate_owner_identity(
        _PERSON_MAP_PATH,
        canonical_id,
        memory_dir=_DATA_DIR / "memory",
        notes_dir=_NOTES_DIR,
    )
    logger.info("Owner identity root is '%s'", canonical_id)


def _write_dotenv(updates: dict[str, str]) -> None:
    existing_keys: set[str] = set()
    lines: list[str] = []

    if _ENV_PATH.exists():
        for line in _ENV_PATH.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key = stripped.split("=", 1)[0].strip().removeprefix("export ").strip()
                existing_keys.add(key)
                if key in updates:
                    lines.append(f"{key}={updates[key]}")
                else:
                    lines.append(line)
            else:
                lines.append(line)

    for key, val in updates.items():
        if key not in existing_keys:
            lines.append(f"{key}={val}")

    _ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
