import asyncio
import time
from datetime import date
from contextlib import suppress

import discord
from fastapi import HTTPException

from config.paths import data_dir
from core.capability_registry import registry
from core.initiative import Initiative, daily_limit, awake, visit_progress
from core import continuity, visit_limits, world_vision
from core.lake_adapter import navigation_enabled
from interfaces.discord_bot.media import send_file


def install_activity(app, agent, bot, settings, *, worlds=None):
    def access(channel_id, aid=None):
        from core.persona import get_agent_config
        client = bot.get(aid) if isinstance(bot, dict) else bot
        connection = client._settings if aid and client else settings
        comp = get_agent_config()["agents"].get(aid, {}) if aid else None
        return registry.discord(client, connection, channel_id, comp), client

    def discord_check(aid, channel):
        from core.persona import get_agent_config
        comp = get_agent_config()["agents"].get(aid, {})
        dedicated = comp.get("platform_bindings", {}).get("discord", {}).get("credential")
        return access(int(channel.removeprefix("discord_") or 0), aid if dedicated else None)[0]

    async def send(channel_id, text, aid=None):
        decision, client = access(channel_id, aid)
        if not decision.allowed:
            raise PermissionError(decision.reason)
        channel = client.get_channel(channel_id)
        if text.startswith("[[media:") and text.endswith("]]"):
            await send_file(channel, text[8:-2])
        else:
            await channel.send(text, allowed_mentions=discord.AllowedMentions.none())

    @app.on_event("startup")
    async def start():
        engine = await asyncio.to_thread(Initiative, data_dir() / "initiative.json", agent, send)
        engine.discord_check = discord_check
        for name, adapter in (worlds or {}).items():
            engine.register_world(name, adapter)
        from memory.experiences import import_retained
        await import_retained(engine)
        if any(row.get("key") or row.get("archive_initialized") for row in engine.state.values()):
            await engine.save()
        app.state.initiative = engine
        agent.initiative_state = engine.state
        agent.initiative_worlds = engine.worlds
        agent.observe_chat = engine.observe_chat
        app.state.scheduler = asyncio.create_task(engine.run())
        agent.initiative_engine = engine
        async def self_event(aid):
            await engine.record(engine.state.setdefault(aid + ":self.md", {}), "Companion updated self.md")

        if getattr(agent, "_tools", None) is not None:
            agent._tools.self_event = self_event
        agent.initiative_task = app.state.scheduler
        agent.discord_clients = bot if isinstance(bot, dict) else {None: bot}

    @app.on_event("shutdown")
    async def stop():
        app.state.scheduler.cancel()
        with suppress(asyncio.CancelledError):
            await app.state.scheduler

    @app.get("/command/activity")
    async def activity():
        from core.persona import get_agent_config
        engine = app.state.initiative
        fields = ("status", "goal", "interest", "events", "visiting", "paused", "stopped", "next",
                  "revision", "steps", "deadline", "journal", "visit_attempts", "pending", "vision_failed")
        rows = [
            dict({field: row[field] for field in fields if field in row},
                 id=key, name=comp["agent_name"], bound=bool(row.get("target")),
                 platform_label=adapter.label if adapter else None, is_world=world is not None,
                 contacts=continuity.public_contacts(row),
                 reflections=row.get("reflections", []),
                 interests=continuity.interests(engine.state, key.split(":")[0], comp["initiative"]),
                 count=row.get("count", 0) if row.get("day") == str(date.today()) else 0,
                 in_hours=awake(comp["initiative"]), daily=daily_limit(cfg, code),
                 visit_limits=visit_limits.caps(comp["initiative"]) if world is not None else None,
                 vision_mode=world_vision.mode(cfg) if world is not None else None,
                 conversation=engine.world.conversation_status(row, comp["initiative"]) if key.endswith(":hol") else None,
                 visual_navigation=bool(key.endswith(":hol") and row.get("visiting")
                                        and row.get("eyes_open") and not row.get("vision_failed")
                                        and navigation_enabled(comp["initiative"])),
                 view_stats=row.get("view_stats") if row.get("visiting") else None,
                 visit_usage=row.get("visit_usage", {}) if row.get("visiting") else None,
                 elapsed=int(time.time() - row["started"]) if row.get("visiting") and row.get("started") else None,
                 running=key in engine.jobs, independent=cfg.get("independent") is True)
            for key, comp, row in engine.targets()
            for code in [key.split(":")[1]]
            for cfg in [engine.visit_config(code, comp["initiative"])]
            for world in [engine.worlds.get(code)]
            for adapter in [world or engine.channels.get(code)]
        ]
        for aid, comp in get_agent_config()["agents"].items():
            key = aid + ":self.md"
            events = engine.state.get(key, {}).get("events")
            if events:
                rows.append(dict(id=key, name=comp["agent_name"], platform_label="Identity",
                                 events=events, events_only=True))
        return rows

    @app.post("/command/activity")
    async def control(body: dict):
        engine = app.state.initiative
        async with engine.controls:
            return await apply_control(engine, body)

    async def apply_control(engine, body):
        key, action = body.get("id"), body.get("action")
        for k, comp, row in engine.targets():
            if k == key:
                break
        else:
            raise HTTPException(404, "Destination disabled")
        world = engine.worlds.get(key.split(":")[1])
        if key in engine.identities.locked:
            raise HTTPException(409, "Restore the initiative encryption key and restart before resuming.")
        if action == "forget":
            if key in engine.jobs or row.get("visiting") or row.get("pending"):
                raise HTTPException(409, "Wait for active visits and pending actions to finish before clearing history.")
            if world is not None:
                from memory.experiences import forget
                await forget(agent, *key.split(":", 1))
            continuity.clear(row)
        elif action in ("pause", "stop", "home"):
            row.update(paused=True, visit=False)
            if key in engine.jobs:
                task = engine.jobs[key][0]
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            if action != "pause":
                if row.get("visiting"):
                    await engine.depart(row, engine.visit_config(key.split(":")[1], comp["initiative"]), world)
                row.update(stopped=True, paused=False)
        elif (action == "resume" and not key.endswith(":hol")) or (
            key.endswith(":hol") and (
                (action == "unpause" and row.get("paused") and not row.get("stopped"))
                or (action == "enable" and row.get("stopped"))
            )
        ):
            if key in engine.jobs:
                raise HTTPException(409, "Wait for the current action")
            if row.get("visiting") and row.get("stopped"):
                row.update(refresh_world=True, connect_failures=0, next=0)
                visit_progress(row, recovery="Awaiting fresh look")
            row.update(stopped=False, paused=False, pending=False)
        elif action == "visit" and world is not None and not row.get("visiting"):
            if row.get("stopped") or row.get("paused") or key in engine.jobs:
                raise HTTPException(409, "Scheduling is disabled, paused or busy")
            row.update(visit=True, next=0)
        else:
            raise HTTPException(400, "Invalid action")
        if not row.get("pending"):
            await engine.record(row, "Control • " + action)
        else:
            await engine.save()
        return {"ok": True}
