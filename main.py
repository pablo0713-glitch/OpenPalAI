from __future__ import annotations

import asyncio
import logging
import os
import secrets
import sys

import uvicorn
from fastapi.staticfiles import StaticFiles
from pathlib import Path

from config.settings import load_settings
from config.paths import data_dir
from core.agent import AgentCore
from core.librarian_agent import LibrarianAgent
from core.memory_curator import MemoryCuratorAgent
from core.model_adapter import create_adapter
from core.persona import get_agent_config, get_legacy_agent_id
from core.rate_limiter import RateLimiter
from core.recall_agent import SemanticRecallAgent
from core.supporting_agent import make_supporting_adapter
from core.tools import ToolRegistry
from interfaces.community_center import create_community_center_router
from interfaces.discord_bot.bot import OpenPalAIBot
from config.discord_bots import connections
from interfaces.debug_server import create_debug_router, install_log_handler
from interfaces.setup_server import create_setup_router, patch_scripts_from_env
from interfaces.sl_bridge.sensor_store import SensorStore
from interfaces.sl_bridge.server import create_sl_app
from memory.consolidator import MemoryConsolidator
from memory.reset import apply_pending_reset, MARKER
from memory.file_store import FileMemoryStore
from memory.avatar_store import AvatarStore
from memory.library_store import LibraryStore
from memory.location_store import LocationStore
from memory.person_map import PersonMap, canonical_owner_id, migrate_owner_identity
from memory.session_index import SessionIndex
from memory.vector_store import VectorMemoryStore

PERSON_MAP_PATH = str(data_dir() / "person_map.json")
SHUTDOWN_TIMEOUT_SECS = 10


async def _serve_with_background(server, tasks, bot=None) -> None:
    """The HTTP server owns the application lifetime, including background work."""
    try:
        await server.serve()
    finally:
        logger.info("Shutting down background tasks...")
        for task in tasks:
            task.cancel()
        if bot is not None:
            clients = bot.values() if isinstance(bot, dict) else [bot]
            tasks = [*tasks, *(asyncio.create_task(client.close()) for client in clients)]
        if tasks:
            done, pending = await asyncio.wait(tasks, timeout=SHUTDOWN_TIMEOUT_SECS)
            for task in done:
                if not task.cancelled():
                    exc = task.exception()
                    if exc is not None:
                        logger.warning("Background task ended with an error: %s", exc)
            for task in pending:
                task.cancel()
            if pending:
                logger.warning(
                    "%d background task(s) did not stop within %s seconds.",
                    len(pending), SHUTDOWN_TIMEOUT_SECS,
                )
        logger.info("Server shutdown cleanup complete.")

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def _backfill_vector_store(
    session_index: SessionIndex,
    vector_store: VectorMemoryStore,
    person_map: PersonMap,
) -> None:
    """Index all existing sessions.db rows into ChromaDB if not already there.
    Runs as a fire-and-forget background task on startup.
    Safe to re-run — ChromaDB upsert is idempotent by session_id doc id.
    """
    import aiosqlite
    db_path = session_index._db_path
    await session_index._ensure_ready()
    try:
        async with aiosqlite.connect(db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT id, agent_id, user_id, channel_id, platform, role, content, "
                "timestamp, display_name, importance, audience FROM sessions ORDER BY id ASC"
            ) as cur:
                batch = []
                processed = 0
                async for row in cur:
                    if row["agent_id"] not in get_agent_config()["agents"]:
                        continue
                    batch.append(dict(row))
                    if len(batch) >= 100:
                        for r in batch:
                            # Resolve person_id from PersonMap
                            pid = person_map.get_person_id(r["user_id"]) or r["user_id"]
                            memory_namespace = (
                                f"{r['agent_id']}::{pid}" if r.get("agent_id") else pid
                            )
                            if not await vector_store.has_document(memory_namespace, r["id"], audience=r["audience"]):
                                meta = {
                                    "agent_id": r.get("agent_id", ""),
                                    "user_id": r["user_id"],
                                    "channel_id": r["channel_id"],
                                    "platform": r["platform"],
                                    "role": r["role"],
                                    "timestamp": r["timestamp"],
                                    "audience": r["audience"],
                                    "display_name": r["display_name"],
                                    "importance": float(r["importance"]),
                                }
                                await vector_store.add_turn(memory_namespace, r["id"], r["content"], meta)
                        processed += len(batch)
                        if processed % 1000 == 0:
                            logger.info("Vector backfill: %d rows indexed", processed)
                        batch = []
                        await asyncio.sleep(0.1)
                # Final partial batch
                for r in batch:
                    pid = person_map.get_person_id(r["user_id"]) or r["user_id"]
                    memory_namespace = f"{r['agent_id']}::{pid}" if r.get("agent_id") else pid
                    if not await vector_store.has_document(memory_namespace, r["id"], audience=r["audience"]):
                        meta = {
                            "agent_id": r.get("agent_id", ""),
                            "user_id": r["user_id"],
                            "channel_id": r["channel_id"],
                            "platform": r["platform"],
                            "role": r["role"],
                            "timestamp": r["timestamp"],
                            "audience": r["audience"],
                            "display_name": r["display_name"],
                            "importance": float(r["importance"]),
                        }
                        await vector_store.add_turn(memory_namespace, r["id"], r["content"], meta)
                processed += len(batch)
        if processed:
            logger.info("Vector backfill complete: %d rows processed", processed)
    except Exception as exc:
        logger.warning("Vector backfill failed: %s", exc)


async def _run_setup_wizard_only() -> None:
    from fastapi import FastAPI
    app = FastAPI()
    app.include_router(create_setup_router())
    app.mount(
        "/setup/static",
        StaticFiles(directory=str(Path(__file__).parent / "setup")),
        name="setup_static",
    )
    port = int(os.getenv("SL_BRIDGE_PORT", "8080"))
    host = os.getenv("SL_BRIDGE_HOST", "0.0.0.0")
    logger.warning(
        "Missing required config — wizard-only mode. Open http://localhost:%s/setup to configure.",
        port,
    )
    config = uvicorn.Config(
        app, host=host, port=port, log_level="warning",
        timeout_graceful_shutdown=SHUTDOWN_TIMEOUT_SECS,
    )
    server = uvicorn.Server(config)
    await server.serve()


async def main() -> bool:
    try:
        settings = load_settings()
        from config.providers import validate_connections
        try:
            validate_connections(get_agent_config(), settings.model_provider, os.environ)
        except ValueError as exc:
            raise EnvironmentError(str(exc)) from exc
    except EnvironmentError as exc:
        logger.error("%s", exc)
        await _run_setup_wizard_only()
        return False

    completed_reset = apply_pending_reset(settings)
    if completed_reset:
        logger.warning("Confirmed memory reset completed before storage initialization.")
    patch_scripts_from_env()

    os.makedirs(settings.memory_dir, exist_ok=True)
    os.makedirs(settings.notes_dir, exist_ok=True)
    os.makedirs(settings.library_dir, exist_ok=True)

    session_index = SessionIndex(db_path=Path(settings.memory_dir) / "sessions.db")
    vector_store = VectorMemoryStore(settings.memory_dir, session_index)
    memory = FileMemoryStore(
        settings.memory_dir, settings.memory_max_history, session_index, vector_store
    )
    await memory.recover_history()
    sensor_store = SensorStore()
    location_store = LocationStore(settings.memory_dir)
    avatar_store = AvatarStore(settings.memory_dir)
    library_store = LibraryStore(settings.library_dir)

    # Backfill display names into any existing session rows that predate this field.
    known_avatars = await avatar_store.get_all()
    if known_avatars:
        avatar_map = {uid: entry["display_name"] for uid, entry in known_avatars.items() if entry.get("display_name")}
        await session_index.backfill_display_names(avatar_map)

    # Build per-agent adapters from agent_config.json["supporting_agents"]
    adapter = create_adapter(settings)
    agent_cfg = get_agent_config()
    await session_index.backfill_agent_ids(get_legacy_agent_id(agent_cfg))

    curator_adapter = make_supporting_adapter(settings, agent_cfg, "memory_curator")
    curator = MemoryCuratorAgent(curator_adapter)

    librarian_adapter = make_supporting_adapter(settings, agent_cfg, "librarian")
    librarian_agent = LibrarianAgent(librarian_adapter, library_store)

    recall_adapter = make_supporting_adapter(settings, agent_cfg, "semantic_recall")
    recall_agent = SemanticRecallAgent(recall_adapter, vector_store)

    tool_registry = ToolRegistry(
        settings, session_index,
        librarian_agent=librarian_agent,
        recall_agent=recall_agent,
    )
    rate_limiter = RateLimiter(settings.rate_limit_capacity, settings.rate_limit_refill_rate)

    owner_person_id = canonical_owner_id(agent_cfg.get("community_center_name"))
    migrate_owner_identity(
        PERSON_MAP_PATH,
        owner_person_id,
        memory_dir=settings.memory_dir,
        notes_dir=settings.notes_dir,
    )
    person_map = PersonMap.load(PERSON_MAP_PATH, canonical_owner=owner_person_id)
    logger.info("Person map loaded: %d person(s) linked", len(person_map.all_persons()))

    consolidator = MemoryConsolidator(
        adapter=adapter,
        memory_store=memory,
        person_map=person_map,
        notes_dir=settings.notes_dir,
        memory_dir=settings.memory_dir,
        curator=curator,
        session_index=session_index,
        vector_store=vector_store,
        importance_threshold=settings.importance_threshold,
        scoring_delay_seconds=settings.scoring_delay_seconds,
        scoring_batch_size=settings.importance_score_batch_size,
    )

    agent = AgentCore(
        adapter=adapter,
        memory=memory,
        tool_registry=tool_registry,
        rate_limiter=rate_limiter,
        settings=settings,
        person_map=person_map,
        library_store=library_store,
    )

    # Track backfill so shutdown cancels it along with the recurring jobs.
    tasks = [
        asyncio.create_task(consolidator.scoring_loop(), name="memory-scoring"),
        asyncio.create_task(_backfill_vector_store(session_index, vector_store, person_map))
    ]

    tasks.append(asyncio.create_task(consolidator.consolidation_loop(), name="memory-notes"))
    from memory.board_memory import maintain
    tasks.append(asyncio.create_task(maintain(vector_store, curator), name="board-memory"))

    agent.memory_jobs = {task.get_name(): task for task in tasks
                         if task.get_name() in {"memory-scoring", "memory-notes", "board-memory"}}

    # ---- Discord bot ----
    bot = {}
    for aid, connection in connections(agent_cfg, settings):
        client = OpenPalAIBot(agent, connection, agent_id=aid)
        bot[aid] = client
        tasks.append(asyncio.create_task(client.run_connection(), name=f"discord-{aid or 'legacy'}"))
        logger.info("Starting Discord connection for %s", aid or "legacy shared bot")

    # ---- Second Life HTTP bridge (always runs) ----
    sl_app = create_sl_app(agent, settings, sensor_store, location_store, avatar_store, session_index)

    # ---- Memory page and Community Center shutdown ----
    shutdown_token = secrets.token_urlsafe(32)
    async def request_shutdown() -> None:
        server.should_exit = True

    install_log_handler(asyncio.get_running_loop())
    sl_app.include_router(create_debug_router(
        sensor_store, agent, session_index, shutdown_callback=request_shutdown,
        completed_reset=completed_reset, shutdown_token=shutdown_token,
    ))

    # ---- Setup wizard ----
    sl_app.include_router(create_setup_router())
    sl_app.include_router(create_community_center_router(agent, settings, shutdown_token=shutdown_token))
    from interfaces.activity import install_activity
    install_activity(sl_app, agent, bot, settings)
    sl_app.mount(
        "/setup/static",
        StaticFiles(directory=str(Path(__file__).parent / "setup")),
        name="setup_static",
    )
    sl_app.mount(
        "/command/static",
        StaticFiles(directory=str(Path(__file__).parent / "command")),
        name="command_static",
    )

    config = uvicorn.Config(
        sl_app,
        host=settings.sl_bridge_host,
        port=settings.sl_bridge_port,
        log_level="info",
        timeout_graceful_shutdown=SHUTDOWN_TIMEOUT_SECS,
    )
    server = uvicorn.Server(config)
    logger.info(
        "Open Community Center at http://localhost:%s/command",
        settings.sl_bridge_port,
    )

    await _serve_with_background(server, tasks, bot)
    return (data_dir() / MARKER).is_file()


if __name__ == "__main__":
    restart = asyncio.run(main())
    # Replace the process only after asyncio has drained tasks and executor writes.
    # A fresh interpreter releases native vector clients and every in-memory cache.
    if restart:
        os.execv(sys.executable, [sys.executable, str(Path(__file__).resolve())])
