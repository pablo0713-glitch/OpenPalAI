from __future__ import annotations

import asyncio
import logging
import os
import hashlib
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import chromadb
    from memory.session_index import SessionIndex

logger = logging.getLogger(__name__)

_LOOP = asyncio.get_event_loop


def _safe_id(person_id: str) -> str:
    return hashlib.blake2b(person_id.encode("utf-8"), digest_size=24).hexdigest()


class VectorMemoryStore:
    """
    ChromaDB PersistentClient storing semantic embeddings of conversation turns.

    One collection per person_id, keyed by the full agent/person namespace.
    ChromaDB is synchronous — all public methods use run_in_executor to avoid
    blocking the asyncio event loop.

    Doc ID = str(session_id) from sessions.db. Since SQLite AUTOINCREMENT ids
    are never reused, this gives stable, deduplicated keys across re-runs.

    Default embedding: ChromaDB's bundled ONNXMiniLM_L6_V2 (no extra deps).
    anonymized_telemetry is always disabled.
    """

    def __init__(self, memory_dir: str, session_index: SessionIndex | None = None) -> None:
        self._session_index = session_index
        self._chroma_dir = os.path.join(memory_dir, "chroma")
        os.makedirs(self._chroma_dir, exist_ok=True)
        self._client: chromadb.ClientAPI | None = None
        self._collections: dict[str, Any] = {}
        self._client_lock = asyncio.Lock()

    def _get_client(self) -> chromadb.ClientAPI:
        if self._client is None:
            import chromadb
            from chromadb.config import Settings as ChromaSettings

            self._client = chromadb.PersistentClient(
                path=self._chroma_dir,
                settings=ChromaSettings(anonymized_telemetry=False),
            )
        return self._client

    def board_collection(self):
        """Shared board evidence never enters person-scoped session collections."""
        return self._get_client().get_or_create_collection(
            name="board_posts_v1", metadata={"hnsw:space": "cosine"})

    def _get_collection(self, person_id: str) -> Any:
        safe = _safe_id(person_id)
        if safe not in self._collections:
            self._collections[safe] = self._get_client().get_or_create_collection(
                name=f"v2_mem_{safe}",
                metadata={"hnsw:space": "cosine"},
            )
        return self._collections[safe]

    async def _run(self, fn, *args, **kwargs):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, lambda: fn(*args, **kwargs))

    async def add_turn(
        self,
        person_id: str,
        session_id: int,
        content: str,
        metadata: dict,
    ) -> None:
        """Add or update a turn in the vector index. Idempotent by session_id."""
        if not content or not content.strip():
            return
        doc_id = str(session_id)

        def _upsert():
            col = self._get_collection(person_id)
            safe_meta = {
                k: (v if isinstance(v, (str, int, float, bool)) else str(v))
                for k, v in metadata.items()
            }
            safe_meta["namespace"] = person_id
            col.upsert(
                ids=[doc_id],
                documents=[content[:2000]],
                metadatas=[safe_meta],
            )

        try:
            await self._run(_upsert)
            # Scoring can finish while embedding or replaying a startup snapshot.
            if self._session_index and metadata.get("importance") == -1:
                score = await self._session_index.saved_score(session_id)
                if score is not None:
                    await self.set_importance_batch(person_id, {session_id: score})
        except Exception as exc:
            logger.warning("VectorMemoryStore.add_turn failed (id=%s): %s", session_id, exc)

    async def set_importance_batch(self, person_id: str, scores: dict[int, float]) -> None:
        """Update existing vector metadata with scored importance values."""
        if not scores:
            return
        ids = [str(session_id) for session_id in scores]

        def _update():
            col = self._get_collection(person_id)
            existing = col.get(ids=ids, include=["metadatas"])
            found_ids = existing.get("ids", [])
            metadatas = existing.get("metadatas", [])
            if not found_ids:
                return
            updated = []
            for doc_id, meta in zip(found_ids, metadatas):
                next_meta = dict(meta or {})
                next_meta["importance"] = max(0.0, min(1.0, float(scores[int(doc_id)])))
                updated.append(next_meta)
            col.update(ids=found_ids, metadatas=updated)

        try:
            await self._run(_update)
        except Exception as exc:
            logger.warning("VectorMemoryStore.set_importance_batch failed: %s", exc)

    async def semantic_search(
        self,
        person_id: str,
        query: str,
        n_results: int = 5,
        importance_threshold: float | None = None,
        user_ids: tuple[str, ...] | None = None,
        user_sources_only: bool = False,
        audience: str | None = None,
        agent_id: str | None = None,
    ) -> list[dict]:
        """
        Return up to n_results turns semantically similar to query.
        Optionally filter to turns with importance >= importance_threshold.
        Each result: {content, metadata, distance}.
        """
        if not query.strip():
            return []

        filters = [{"namespace": person_id}]
        if audience is not None:
            if not audience or not agent_id or not user_ids:
                return []
            filters.extend([{"audience": audience}, {"agent_id": agent_id}])
        if user_ids is not None:
            if not user_ids:
                return []
            filters.append({"user_id": {"$in": list(user_ids)}})
        if user_sources_only:
            filters.append({"role": "user"})
        if importance_threshold is not None:
            filters.append({"importance": {"$gte": float(importance_threshold)}})
        where = {"$and": filters} if len(filters) > 1 else next(iter(filters), None)

        def _query():
            col = self._get_collection(person_id)
            if not col.count():
                return None
            kwargs: dict = dict(
                query_texts=[query],
                n_results=min(n_results, max(col.count(), 1)),
            )
            if where:
                kwargs["where"] = where
            return col.query(**kwargs)

        try:
            result = await self._run(_query)
            if not result:
                return []
            docs = result.get("documents", [[]])[0]
            metas = result.get("metadatas", [[]])[0]
            dists = result.get("distances", [[]])[0]
            matches = [
                {"id": source, "content": d, "metadata": m, "distance": dist}
                for source, d, m, dist in zip(result.get("ids", [[]])[0], docs, metas, dists)
                if audience is None or (
                    m and m.get("agent_id") == agent_id and m.get("audience") == audience
                    and m.get("user_id") in user_ids and (not user_sources_only or m.get("role") == "user")
                )
            ]
            if self._session_index is not None and audience is not None and matches:
                current = await self._session_index.recall_rows(
                    [int(m["id"]) for m in matches], agent_id=agent_id, user_ids=user_ids,
                    audience=audience, user_sources_only=user_sources_only, exclude_event=None)
                matches = [dict(m, content=current[int(m["id"])]["snippet"])
                           for m in matches if int(m["id"]) in current]
            return matches
        except Exception as exc:
            logger.warning("VectorMemoryStore.semantic_search failed: %s", exc)
            return []

    async def delete_turns_for_user(self, person_id: str, user_id: str) -> None:
        """Remove all turns for a specific user_id within a person collection."""
        def _delete():
            col = self._get_collection(person_id)
            col.delete(where={"user_id": user_id})

        try:
            await self._run(_delete)
        except Exception as exc:
            logger.warning("VectorMemoryStore.delete_turns_for_user failed: %s", exc)

    async def has_document(self, person_id: str, session_id: int, *, audience: str = "") -> bool:
        """Check if a session_id is already indexed (used by backfill)."""
        def _get():
            col = self._get_collection(person_id)
            found = col.get(ids=[str(session_id)], include=["metadatas"])
            if audience and found.get("ids"):
                meta = found["metadatas"][0] or {}
                if not meta.get("audience"):
                    col.update(ids=found["ids"], metadatas=[{"audience": audience}])
            return found

        try:
            result = await self._run(_get)
            return bool(result.get("ids"))
        except Exception:
            return False
