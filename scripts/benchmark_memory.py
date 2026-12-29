"""Offline R5 sandbox. Run with python -m scripts.benchmark_memory."""
import asyncio
import json
import platform
import sqlite3
import time
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from core.agent import AgentCore
from core.model_adapter import ModelResponse
from core.persona import MessageContext
from memory.consolidator import MemoryConsolidator
from memory.file_store import FileMemoryStore
from memory.metrics import latencies, percentiles
from memory.person_map import PersonMap
from memory.session_index import SessionIndex


async def measure(enabled, root):
    index = SessionIndex(root / "sessions.db")
    await index._ensure_ready()
    store = FileMemoryStore(str(root), 10, index)
    settings = SimpleNamespace(memory_dir=str(root), proactive_recall=False, max_tokens=128)
    tools = Mock()
    tools.get_definitions.return_value = []
    chat, model, scoring, writing = [], [], [], []

    async def simulate(samples, delay):
        start = time.perf_counter()
        await asyncio.sleep(delay)
        samples.append((time.perf_counter() - start) * 1000)

    async def reply(**kwargs):
        await simulate(model, 0.025)
        return ModelResponse("end_turn", "Recorded", history_content=[{"type": "text", "text": "Recorded"}])

    async def score(rows):
        await simulate(scoring, 0.05)
        return {r["id"]: 0.9 for r in rows}

    async def write(agent_id, person_id, transcript, snapshot, sources):
        await simulate(writing, 0.075)
        return json.dumps({"changes": [{"action": "add", "sources": list(sources),
                                       "text": f"Synthetic note {len(writing)}"}]})

    adapter = AsyncMock()
    adapter.create.side_effect = reply
    agent = AgentCore(adapter, store, tools, Mock(), settings)
    agent._append_stm_entry = AsyncMock()
    curator = AsyncMock()
    curator.score_turns.side_effect = score
    curator.should_consolidate.return_value = True
    worker = MemoryConsolidator(adapter, store, PersonMap({}), str(root / "notes"),
                                memory_dir=str(root), curator=curator, session_index=index)
    worker._ask_model = write
    tasks = []
    if enabled:
        tasks = [asyncio.create_task(worker.scoring_loop()), asyncio.create_task(worker.consolidation_loop())]
        await asyncio.sleep(0.1)
    try:
        for i in range(45):
            ctx = MessageContext("command", "test", "chat", "Tester", "pal", request_id=str(i))
            start = time.perf_counter()
            result = await agent.handle_message(f"orchid {i}", ctx)
            chat.append((time.perf_counter() - start) * 1000)
            assert result.text == "Recorded"
            # Leave an idle gap between bursts so each group can consolidate.
            if i in (14, 29):
                await asyncio.sleep(1.5)
        if enabled:
            await asyncio.sleep(2)
        for task in tasks:
            if task.done():
                task.result()
        with sqlite3.connect(root / "sessions.db") as db:
            db.row_factory = sqlite3.Row
            rows = db.execute("SELECT * FROM sessions ORDER BY id").fetchall()
            assert len(rows) == 90
            assert db.execute("SELECT count(*) FROM sessions_fts WHERE sessions_fts MATCH 'orchid'").fetchone()[0] == 45
        user = [r for r in rows if r["role"] == "user"]
        return dict(workers=enabled, chat_ms=percentiles(chat), simulated_chat_ms=percentiles(model),
                    simulated_scoring_ms=percentiles(scoring), simulated_writer_ms=percentiles(writing),
                    user_stage_ms=latencies(user), all_stage_ms=latencies(rows),
                    missed={key: sum(r[key] is None or r[key]-r["accepted_at"] > limit for r in rows)
                            for key, limit in (("searchable_at", 1), ("scoring_started", 5)) if enabled})
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


async def main():
    print(platform.platform(), platform.python_version())
    with ExitStack() as stack:
        for name, value in (("get_companion_agent", {}), ("get_identity_files_meta", {}),
                            ("get_identity_files_text", {}), ("build_system_prompt_blocks", [{"text": "test"}])):
            stack.enter_context(patch("core.agent." + name, return_value=value))
        stack.enter_context(patch("memory.consolidator.list_companion_agents", return_value=[{"id": "pal"}]))
        stack.enter_context(patch("memory.consolidator.get_companion_agent", return_value={}))
        stack.enter_context(patch("memory.file_store.get_legacy_agent_id", return_value="pal"))
        for enabled in (False, True):
            with TemporaryDirectory() as tmp:
                print(json.dumps(await measure(enabled, Path(tmp)), indent=2))


if __name__ == "__main__":
    asyncio.run(main())
