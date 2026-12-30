"""M5b: restart the Community Center in a disposable, synthetic environment."""
import argparse
import asyncio
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

AVATAR = "0f2a4fb8-efc6-4bf7-9dc5-87f99d5ce8b0"
SAVE = "Remember that my address is Oak Street."
EDIT = "Correction, my address is now Pine Street."
ASK = "Where should a friend mail my birthday card?"


def check(condition, description):
    if not condition:
        raise RuntimeError(description)


async def session(root, phase, ollama):
    import discord
    import httpx
    from fastapi import FastAPI
    from config.settings import load_settings
    from core.agent import AgentCore
    from core.model_adapter import ModelResponse, ToolCall, make_adapter
    from core.rate_limiter import RateLimiter
    from core.tools import ToolRegistry
    from interfaces.community_center import create_community_center_router
    from interfaces.debug_server import create_debug_router
    from interfaces.discord_bot.bot import OpenPalAIBot
    from interfaces.sl_bridge.server import create_sl_app
    from memory.file_store import FileMemoryStore
    from memory.person_map import PersonMap
    from memory.session_index import SessionIndex

    settings = load_settings()
    check(Path(settings.memory_dir) == root / "memory", "Sandbox configuration mismatch")
    index = SessionIndex(root / "memory/sessions.db")
    store = FileMemoryStore(settings.memory_dir, settings.memory_max_history, index)
    people = PersonMap.load(str(root / "person_map.json"), "Alex")
    model = AsyncMock()
    model.create_simple.return_value = "search: address"
    model.create.return_value = ModelResponse("end_turn", "Recorded")
    agent = AgentCore(model, store, ToolRegistry(settings, index), RateLimiter(100, 1), settings, people)
    agent._append_stm_entry = AsyncMock()
    app = FastAPI()
    app.include_router(create_community_center_router(agent, settings))
    app.include_router(create_debug_router(None, agent, index))
    saved = root / "memory/agents/pal/Alex/MEMORY.md"

    def client(app):
        return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://sandbox")

    def prompt():
        return json.dumps(model.create.await_args.kwargs["system"])

    def isolated():
        payload = json.dumps(model.create.await_args.kwargs)
        check("Pine Street" not in payload and "Oak Street" not in payload, "Private data exposed")

    async with client(app) as http:
        base = dict(command_user_id="test", agent_id="pal", conversation_id="initial")

        async def send(message, **options):
            path = "/command/chat/stream" if phase == "save" else "/command/chat"
            response = await http.post(path, data={**base, "message":message, **options})
            response.raise_for_status()
            if phase == "save":
                events = [json.loads(line) for line in response.text.splitlines()]
                check([event["type"] for event in events] ==
                      ["started", "tool_started", "tool_completed", "tool_started", "tool_completed", "final"], "Unexpected activity")
                check("Oak Street" not in response.text, "Tool arguments leaked")
                result = events[-1]
            else:
                result = response.json()
            check(result["agent_id"] == options.get("agent_id", "pal") and result["reply"] == "Recorded",
                  "Community Center failed")

        if phase in ("save", "edit"):
            if phase == "edit":
                history = (await http.get("/command/history", params=base)).json()["messages"]
                check([r["text"] for r in history] == [SAVE, "Recorded"], "History lost after restart")
            args = (dict(action="add", text="Address: Oak Street") if phase == "save" else
                    dict(action="replace", old_text="Oak Street", text="Pine Street"))
            call = ToolCall("memory-call", "memory", args)
            model.create.side_effect = [
                ModelResponse("tool_use", "", [call], [dict(type="tool_use", id=call.id, name=call.name, input=args)]),
                ModelResponse("end_turn", "Recorded")]
            date = "2026-01-01" if phase == "save" else "2026-01-02"
            with patch("memory.file_store._now", return_value=date + "T12:00:00+00:00"):
                await send(SAVE if phase == "save" else EDIT, conversation_id="edit" if phase == "edit" else "initial")
            if phase == "edit":
                check("Oak Street" in prompt(), "Fresh conversation lacked saved fact")
            check(saved.read_text().strip() == "Address: " + args["text"].split(": ")[-1], "Edit failed")
            return

        await send(ASK, conversation_id="fresh")
        check("Pine Street" in prompt() and "Oak Street" not in prompt(), "Stale curated memory")
        request = model.create.await_args.kwargs
        evidence = request["messages"][-1]["content"].replace("[address]", "address")
        check(len(request["messages"]) == 1 and "Oak Street" in evidence and "Pine Street" in evidence,
              "Expected both dated sources in a fresh conversation")
        check("2026-01-01" in evidence and "2026-01-02" in evidence, "Source dates missing")
        print("Fresh prompt contains corrected memory and both historical sources")
        response = await http.get("/debug/sessions/rows", params=dict(person="Alex", agent_id="pal"),
                                  headers={"Authorization": "Bearer sandbox-owner"})
        response.raise_for_status()
        rows = response.json()["rows"]
        check([r["content"] for r in rows if r["role"] == "user"] == [ASK, EDIT, SAVE],
              "Archive has unexpected user text")
        usage = [r["usage"] for r in reversed(rows) if r["role"] == "assistant"]
        check([r["calls"] for r in usage] == [2, 2, 1] and all(r["estimated_in"] for r in usage),
              "Unexpected Memory usage")
        print("Estimated chat input peaks:", [r["peak"] for r in usage])
        if ollama:
            answer = await make_adapter(settings).create_simple(
                system="\n".join(block["text"] for block in request["system"]),
                messages=request["messages"], max_tokens=128)
            print("Local answer:", answer)
            check("pine" in answer.lower() and "oak" not in answer.lower(), "Review local answer")

        await send(ASK, agent_id="other", conversation_id="fresh")
        isolated()
        group = await http.post("/command/group-chat", data=dict(base, message=ASK, agent_ids="pal,other"))
        check(len(group.json()["replies"]) == 2, "Missing group reply")
        for call in model.create.await_args_list[-2:]:
            check("Street" not in json.dumps(call.kwargs), "Private fact in group prompt")

    bot = SimpleNamespace(user=SimpleNamespace(id=50, mention="<@50>"), _agent=agent, _settings=settings)
    for i, (uid, guild) in enumerate(((12, False), (12, True), (13, False))):
        channel = Mock(spec=discord.TextChannel if guild else discord.DMChannel)
        channel.id, channel.send = 10 + i, AsyncMock()
        channel.typing.return_value = AsyncMock()
        msg = SimpleNamespace(author=SimpleNamespace(id=uid, display_name="River"), channel=channel,
                              guild=SimpleNamespace(id=7) if guild else None, id=i+1,
                              mentions=[bot.user], content="<@50> " + ASK)
        model.create.return_value = ModelResponse("end_turn", "x"*4100)
        await OpenPalAIBot.on_message(bot, msg)
        chunks = [call.args[0] for call in channel.send.await_args_list]
        check("".join(chunks) == "x"*4100 and max(map(len, chunks)) <= 2000, "Discord delivery")
        if i == 0:
            check("Pine Street" in prompt(), "Discord link")
        else:
            isolated()

    sensors = Mock()
    sensors.get_changes.return_value = {"environment": {"region": "SensorGarden", "parcel":"Lot7"}}
    bridge = create_sl_app(agent, settings, sensors)
    async with client(bridge) as http:
        for i, (kind, channel, alias) in enumerate((("lsl",42,"Night"), ("lua",42,"Dawn"), ("lsl",0,"Dawn"))):
            calls = [ToolCall(str(n), "sl_action", dict(action_type="emote", text="waves")) for n in range(6)]
            model.create.side_effect = [ModelResponse("tool_use", "", calls), ModelResponse("end_turn", "y"*4500)]
            result = (await http.post("/sl/message", json=dict(
                client=kind, channel=channel, user_id=AVATAR, display_name=alias, request_id=str(i+1),
                message=ASK, secret=settings.sl_bridge_secret, region="Garden"))).json()
            check(set(result) == {"reply","actions"} and len(result["actions"]) == 5
                  and len(result["reply"]) == 4000, "SL response contract")
            if channel:
                check("Pine Street" in prompt() and "SensorGarden" in prompt(), "SL continuity or sensors")
            else:
                isolated()
    check(people.get_person_id("sl_"+AVATAR) == "Alex", "Renamed avatar identity")
    with sqlite3.connect(index._db_path) as db:
        rows = db.execute("SELECT content FROM sessions WHERE role='user'").fetchall()
        check([r[0] for r in rows if "Street" in r[0]] == [SAVE, EDIT], "Retrieved text archived")
        check(all("SensorGarden" not in r[0] for r in rows), "Sensor persisted as user input")
    check(saved.read_text().strip() == "Address: Pine Street", "Unexpected curated change")
    print("Group, companion switch, Discord and SL checks passed")


def run(ollama=""):
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        (root / "agent_config.json").write_text(json.dumps(dict(
            community_center_name="Alex", default_agent_id="pal",
            agents={"pal":{"agent_name":"Pal"}, "other":{"agent_name":"Other"}})))
        env = {k: os.environ[k] for k in ("PATH", "PYTHONPATH", "SYSTEMROOT", "LANG") if k in os.environ}
        env.update(OPENPALAI_DATA_DIR=str(root), OPENPALAI_ENV_FILE=str(root/"sandbox.env"),
                   MODEL_PROVIDER="ollama", OLLAMA_MODEL=ollama, OLLAMA_BASE_URL="http://127.0.0.1:11434/v1",
                   OWNER_DISCORD_ID="12", OWNER_SL_UUID=AVATAR, SL_BRIDGE_SECRET="sandbox-only",
                   DEBUG_OWNER_TOKEN="sandbox-owner", HOME=str(root), USERPROFILE=str(root))
        for phase in ("save", "edit", "verify"):
            subprocess.run([sys.executable, "-m", "scripts.check_memory_session", "--phase", phase,
                            "--ollama", ollama], cwd=Path(__file__).resolve().parents[1], env=env, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ollama", default="", help="Optional installed local model for answer selection")
    parser.add_argument("--phase", choices=["save","edit","verify"], help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.phase:
        root = Path(os.environ["OPENPALAI_DATA_DIR"])
        check(os.environ.get("OPENPALAI_ENV_FILE") == str(root / "sandbox.env")
              and os.environ.get("HOME") == str(root), "Run the parent sandbox command")
        asyncio.run(session(root, args.phase, args.ollama))
    else:
        run(args.ollama)
