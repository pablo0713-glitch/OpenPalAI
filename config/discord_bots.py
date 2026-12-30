"""Discord credentials live in the environment. Each registry entry holds only a reference."""
import os
import re
from dataclasses import replace
from uuid import uuid4

from core.memory_access import valid_id

PREFIX = "DISCORD_BOT_TOKEN_"
MASK = "••••••••"


def binding(companion):
    return (companion.get("platform_bindings") or {}).get("discord", {})


def token_key(ref):
    if ref == "primary":
        return "DISCORD_TOKEN"
    if isinstance(ref, str) and re.fullmatch("[a-f0-9]{32}", ref):
        return PREFIX + ref.upper()
    raise ValueError("Invalid Discord credential reference.")


def configured(cfg):
    return any("credential" in binding(c) for c in cfg["agents"].values())


def split_ids(value):
    return [item.strip() for item in value.split(",") if item.strip()]


def setup_values(cfg, env):
    from core.persona import resolve_platform_agent_id
    default = resolve_platform_agent_id("discord", cfg=cfg) if not configured(cfg) else None
    result = {}
    for aid, comp in cfg["agents"].items():
        room = binding(comp)
        ref = room.get("credential", "primary" if aid == default else None)
        saved = bool(env.get(token_key(ref))) if ref else False
        if aid == default:
            enabled = saved and env.get("DISCORD_ENABLED", "true").lower() not in ("0", "off", "false", "no")
            guilds = env.get("DISCORD_ALLOWED_GUILD_IDS", "").partition("#")[0].strip()
            active = env.get("DISCORD_ACTIVE_CHANNEL_IDS", "").partition("#")[0].strip()
        else:
            enabled = bool(ref and room.get("enabled"))
            guilds = ",".join(room.get("guilds", []))
            active = ",".join(room.get("active", []))
        result[aid] = dict(enabled=enabled, token=MASK if saved else "", guilds=guilds, active=active)
    return result


def save_connections(cfg, previous, submitted, env, updates):
    from core.persona import resolve_platform_agent_id
    default = resolve_platform_agent_id("discord", cfg=previous) if not configured(previous) else None
    used = set()
    for aid, comp in cfg["agents"].items():
        item = submitted.get(aid)
        if item is None:
            raise ValueError("Reload Setup to configure every Discord connection.")
        old = binding(previous["agents"].get(aid, {}))
        ref = old.get("credential") or ("primary" if aid == default else uuid4().hex)
        key = token_key(ref)
        token = item.token.strip()
        if token == MASK:
            token = env.get(key, "")
        else:
            if token and not re.fullmatch(r"[A-Za-z0-9._-]+", token):
                raise ValueError("Check the Discord bot token in Step 4.")
            updates[key] = token
        if item.enabled and not token:
            raise ValueError("Every enabled Discord companion needs its own bot token in Step 4.")
        if token and token in used:
            raise ValueError("Use a separate Discord bot token for each companion.")
        used.add(token)
        guilds, active = split_ids(item.guilds), split_ids(item.active)
        if not all(valid_id(i) for i in guilds + active):
            raise ValueError("Use numeric Discord server and active channel IDs in Step 4.")
        room = comp.setdefault("platform_bindings", {}).setdefault("discord", {})
        channels = room.get("channels", [])
        if channels and not set(active).issubset(channels):
            raise ValueError("Include all active channels in this companion’s channel list or leave the list empty.")
        opts = comp.get("initiative", {})
        if opts.get("discord") and (not item.enabled or str(opts.get("channel")) not in active):
            raise ValueError("Choose an active channel on this companion’s bot for independent posts.")
        room.update(enabled=item.enabled, credential=ref, guilds=guilds, active=active)
        if ref == "primary":
            updates.update(DISCORD_ENABLED=str(item.enabled).lower(), DISCORD_ACTIVE_CHANNEL_IDS=",".join(active),
                           DISCORD_ALLOWED_GUILD_IDS=",".join(guilds))


def connections(cfg, settings):
    """Yield one client configuration per bot, retaining pre-upgrade single-token setups."""
    if not configured(cfg):
        if settings.discord_token:
            yield None, settings
        return
    used = set()
    for aid, comp in cfg["agents"].items():
        room = binding(comp)
        if not room.get("credential") or room.get("enabled") is not True:
            continue
        token = os.getenv(token_key(room["credential"]), "").strip()
        if not token or token in used:
            continue
        used.add(token)
        yield aid, replace(settings, discord_token=token,
                           discord_allowed_guild_ids=list(map(int, room["guilds"])),
                           discord_active_channel_ids=list(map(int, room["active"])))
