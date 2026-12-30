"""Resolve grants from server identity and destination, never model arguments."""
import re
from collections import defaultdict
from dataclasses import dataclass


@dataclass(frozen=True)
class Scope:
    audience: str
    accounts: tuple[str, ...]
    namespaces: tuple[str, ...]


def valid_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[1-9][0-9]{0,19}", value)) and int(value) < 2**64


def validate_discord_memory(policy):
    if not isinstance(policy, dict) or type(policy.get("enabled")) is not bool:
        raise ValueError("Invalid Discord memory preference.")
    ids = policy.get("channels")
    if not isinstance(ids, list) or any(not valid_id(item) for item in ids):
        raise ValueError("Enter numeric Discord channel IDs in Step 4.")
    if len(set(ids)) != len(ids):
        raise ValueError("Remove duplicate trusted Discord channels in Step 4.")
    if policy["enabled"] and not ids:
        raise ValueError("Add a trusted Discord channel or disable private memory in Step 4.")


def legacy_policy(agent_id, grants):
    ids = []
    for grant in grants:
        match = re.fullmatch(re.escape(agent_id) + r"@guild:[0-9]+:discord_([0-9]+)", grant.strip())
        if match and valid_id(match[1]) and match[1] not in ids:
            ids.append(match[1])
    return {"enabled": bool(ids), "channels": ids}


def trusted(ctx, settings):
    from core.persona import get_agent_config
    if ctx.owner_account and ctx.audience.startswith("room:"):
        agent = get_agent_config().get("agents", {}).get(ctx.agent_id, {})
        binding = agent.get("platform_bindings", {}).get(ctx.platform, {})
        grants = binding.get("trusted_rooms", [])
        return (binding.get("enabled") is True and binding.get("owner_id") == ctx.user_id
                and isinstance(grants, list) and [ctx.external_instance, ctx.channel_id] in grants)
    owner = str(getattr(settings, "owner_discord_id", "")).strip().removeprefix("discord_")
    if not (ctx.agent_id and ctx.owner_account and ctx.platform == "discord"
            and ctx.guild_id and valid_id(owner) and ctx.user_id == "discord_" + owner):
        return False
    companion = get_agent_config().get("agents", {}).get(ctx.agent_id)
    if companion is None:
        return False
    # An explicit off setting overrides legacy grants, including after a restart.
    if "discord_memory" not in companion:
        return f"{ctx.agent_id}@{ctx.audience}" in getattr(settings, "trusted_rooms", ())
    policy = companion["discord_memory"]
    try:
        validate_discord_memory(policy)
    except ValueError:
        return False
    return policy["enabled"] and ctx.channel_id in {"discord_" + cid for cid in policy["channels"]}


async def resolve(ctx, settings, people, index):
    ctx.trusted_room = trusted(ctx, settings)
    ctx.extra_scopes = ()
    home = ctx.owner_account and ctx.platform == "command" and ctx.audience == "private"
    if not ctx.agent_id or not index or not (home or ctx.audience.startswith(("guild:", "group:", "room:"))):
        return
    groups = defaultdict(list)
    for audience, uid in await index.room_accounts(ctx.agent_id, None if home else ctx.audience):
        if home or uid != ctx.user_id:
            groups[audience].append(uid)
    if home:
        groups["home"] = list(ctx.source_accounts)
        prior, ctx.home_revision = await index.prior_home(ctx.agent_id, ctx.account_key, ctx.channel_id)
        if prior:
            ctx.cite("home", prior)
    if ctx.trusted_room:
        groups["private"] = [ctx.user_id, *people.get_linked_ids(ctx.user_id)]
        groups[ctx.storage_audience] = [ctx.user_id]
    ctx.extra_scopes = tuple(
        Scope(room, tuple(ids), people.vector_sources(tuple(ids)) if people else tuple(ids))
        for room, ids in groups.items()
    )
