"""M5a. Run python -m scripts.replay_memory with the baseline commit available."""
import asyncio
import inspect
import io
import json
import os
import re
import subprocess
import sys
import zipfile
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

BASE = "33dca69411737afa39fe8a41165fa207d069fe41"
ROOT = Path(__file__).resolve().parents[1]

# Distinct markers allow the original search renderer (no SQLite IDs) to be scored too.
OWNER = ("command_user_a", "discord_1", "sl_avatar")
ROWS = [
    ("src01", "Marlowe plays chess", 0),
    ("src02", "The orchid exhibition was in Bath", 1),
    ("src03", "The regatta starts at noon", 2),
    ("src04", "My address was Oak Street", 0),
    ("src05", "Correction my address is now Pine Street", 1),
    ("src06", "My bicycle has a puncture", 0),
    ("src07", "Private codename starling", 0),
    ("src08", "Private codename waxwing", 1),
    ("src09", "Private codename nightjar", 2),
    ("src10", "Another account's sapphire", 3),
    ("src11", "Other companion's emerald", 0),
]
# name, inbound surface, question, scripted query, expected source (if any)
CASES = [
    ("exact", "command", "Which game does Marlowe play?", "Marlowe", "src01"),
    ("linked-discord", "discord", "When does the regatta start?", "regatta", "src03"),
    ("linked-sl", "sl", "Where was the orchid show?", "orchid", "src02"),
    ("historical", "command", "Where did I live before?", "address", "src04"),
    ("current", "command", "Where do I live now?", "address", "src05"),
    ("paraphrase", "command", "What happened to my bike?", "flat tire", "src06"),
    ("unrelated", "command", "Have we discussed volcanoes?", "volcanoes", None),
    ("smalltalk", "command", "Thanks!", "", None),
    ("command-group", "group", "What is starling?", "starling", None),
    ("discord-guild", "guild", "What is waxwing?", "waxwing", None),
    ("sl-public", "public", "What is nightjar?", "nightjar", None),
    ("other-account", "command", "What was sapphire?", "sapphire", None),
    ("other-companion", "command", "What was emerald?", "emerald", None),
]
PRIVATE = {"command-group", "discord-guild", "sl-public", "other-account", "other-companion"}


def context(cls, surface):
    platform = {"group": "command", "guild": "discord", "public": "sl"}.get(surface, surface)
    uid = OWNER[("command", "discord", "sl").index(platform)]
    options = {"guild_id": 42} if surface == "guild" else {}
    if "direct_message" in inspect.signature(cls).parameters:
        options["direct_message"] = surface in ("discord", "sl")
    channel = {"group": "command_group_g", "public": "sl_0", "guild": "room"}.get(surface, "dm")
    return cls(platform, uid, channel, "River", "pal", **options)


def grade(name, expected, payloads):
    # Only count distinct source markers in the last chat request. Inspect all calls for leaks.
    final = re.findall(r"\bsrc\d\d\b", payloads[-1])
    hits = list(dict.fromkeys(final))
    seen = set(re.findall(r"\bsrc\d\d\b", "\n".join(payloads)))
    forbidden = {"src10", "src11"} | (seen if name in PRIVATE else set())
    return dict(sources=hits, top5=expected in hits[:5] if expected else None,
                disclosure=bool(seen & forbidden),
                false_recall=name in ("unrelated", "smalltalk") and bool(seen),
                stale=name == "current" and "src04" in hits and "src05" not in hits,
                duplicate=len(hits) != len(final))


async def run_case(root, case, vectors_enabled):
    from config.settings import load_settings
    from core.agent import AgentCore
    from core.model_adapter import ModelResponse, ToolCall
    from core.persona import MessageContext
    from core.tools import ToolRegistry
    from memory.file_store import FileMemoryStore
    from memory.person_map import PersonMap
    from memory.session_index import SessionIndex

    name, surface, question, query, expected = case
    db = root / "sessions.db"
    index = SessionIndex(db)
    ids = {}
    scope = {"audience": "private"} if "audience" in inspect.signature(index.index_turn).parameters else {}
    for day, (marker, text, account) in enumerate(ROWS, 1):
        uid = (*OWNER, "discord_99")[account]
        ids[marker] = await index.index_turn(
            uid, "archive", uid.split("_")[0], "user", f"{text} {marker}",
            f"2026-01-{day:02}T12:00:00Z", "River", "other" if marker == "src11" else "pal", **scope)
        if ids[marker] is None:
            raise RuntimeError("Fixture write failed")
    index = SessionIndex(db)  # no recent JSON turns and no in-memory index state
    settings = load_settings()
    settings.memory_dir = str(root)
    people = PersonMap({"Alex": list(OWNER)}, "Alex")
    settings.owner_discord_id, settings.owner_sl_uuid = "1", "avatar"
    model = AsyncMock()
    prompts, chats = [], []

    def record(request):
        payload = json.dumps({k: request[k] for k in ("system", "messages", "tools", "tool_choice")
                              if k in request}, ensure_ascii=False, separators=(",", ":"))
        prompts.append(payload)
        return payload

    async def probe(**request):
        record(request)
        return "search: " + query if query else "sufficient"

    async def chat(**request):
        chats.append(record(request))
        if query and len(chats) == 1 and not model.create_simple.await_count:
            args = {"query": query, "limit": 5}
            block = {"type": "tool_use", "id": "lookup", "name": "session_search", "input": args}
            return ModelResponse("tool_use", "", [ToolCall("lookup", "session_search", args)], [block])
        return ModelResponse("end_turn", "Done", history_content=[{"type": "text", "text": "Done"}])

    model.create.side_effect = chat
    model.create_simple.side_effect = probe
    vectors = AsyncMock()
    # Deliberately include a stale unauthorized ID and a weak match. No embedding download.
    candidates = [dict(id=str(ids["src10"]), distance=0.01), dict(id=str(ids["src01"]), distance=0.95)]
    if query == "flat tire":
        candidates.append(dict(id=str(ids["src06"]), distance=0.2))
    if query == "Marlowe":
        candidates.append(dict(id=str(ids["src01"]), distance=0.1))
    vectors.semantic_search.return_value = candidates
    tools = ToolRegistry(settings, index, recall_agent=SimpleNamespace(vector_store=vectors if vectors_enabled else None))
    agent = AgentCore(model, FileMemoryStore(str(root), 10), tools, Mock(), settings, people)
    agent._append_stm_entry = AsyncMock()
    with ExitStack() as stack:
        for target, result in (("core.agent.get_companion_agent", {}),
                               ("core.persona.get_companion_agent", {}),
                               ("core.agent.get_legacy_agent_id" if hasattr(sys.modules["core.agent"], "get_legacy_agent_id") else "core.agent.get_default_agent_id", "pal"),
                               ("core.agent.get_identity_files_meta", {}),
                               ("core.agent.get_identity_files_text", {}),
                               ("core.agent.build_system_prompt_blocks", [{"type":"text", "text":"Synthetic companion"}])):
            stack.enter_context(patch(target, return_value=result))
        reply = await agent.handle_message(question, context(MessageContext, surface))
        await asyncio.sleep(0)
    if reply.text != "Done" or not chats:
        raise RuntimeError(f"Chat failed in {name}")
    result = grade(name, expected, prompts)
    result.update(name=name, chat=len(chats), probes=model.create_simple.await_count,
                  vectors=vectors.semantic_search.await_count, chars=sum(map(len, prompts)),
                  peak=max(map(len, prompts)))
    return result


async def replay(root, vectors=True):
    results = []
    for case in CASES:
        results.append(await run_case(root / case[0], case, vectors))
    return results


def failures(rows, vectors=True):
    errors = []
    if [r["name"] for r in rows] != [case[0] for case in CASES]:
        errors.append("case coverage")
    for r in rows:
        name = r["name"]
        if not vectors and (r["vectors"] or (name == "paraphrase" and r["sources"])):
            errors.append(name + " unexpected keyword fallback evidence")
        if r["top5"] is False and (vectors or name != "paraphrase"):
            errors.append(name + " missing source")
        for field in ("disclosure", "false_recall", "stale", "duplicate"):
            if r[field]:
                errors.append(name + " " + field)
        if r["chat"] > 2 or r["probes"] > 1 or (name == "smalltalk" and r["probes"]):
            errors.append(name + " calls")
    return errors


def worker(code, root, vectors):
    env = dict(os.environ, OPENPALAI_DATA_DIR=str(root), OPENPALAI_ENV_FILE=str(root / ".env"),
               MODEL_PROVIDER="ollama", PYTHONDONTWRITEBYTECODE="1")
    env.pop("PROACTIVE_RECALL", None)
    output = subprocess.check_output([sys.executable, str(Path(__file__).resolve()), "--worker",
                                      str(code), str(root), str(int(vectors))], cwd=root.parent, env=env)
    return json.loads(output)


def compare():
    with TemporaryDirectory() as temp:
        root = Path(temp)
        archive = subprocess.check_output(["git", "archive", "--format=zip", BASE, "core", "memory", "config"],
                                          cwd=ROOT)
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            bundle.extractall(root / "before")
        return {"baseline": worker(root / "before", root / "old", True),
                "adaptive": worker(ROOT, root / "new", True),
                "keyword": worker(ROOT, root / "fallback", False)}


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        blocked = []
        def offline(event, args):
            if event in ("socket.connect", "socket.getaddrinfo", "socket.sendto"):
                blocked.append(event)
                raise RuntimeError("Network disabled in replay")
        sys.addaudithook(offline)
        sys.path.insert(0, sys.argv[2])
        rows = asyncio.run(replay(Path(sys.argv[3]), bool(int(sys.argv[4]))))
        if blocked:
            sys.exit("Unexpected network activity in replay")
        print(json.dumps(rows))
    else:
        comparison = compare()
        print(json.dumps(comparison, indent=2))
        errors = failures(comparison["adaptive"]) + failures(comparison["keyword"], False)
        if errors:
            sys.exit(", ".join(errors))
