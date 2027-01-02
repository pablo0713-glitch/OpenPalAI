from __future__ import annotations

import asyncio
import logging

from core.persona import MessageContext
from memory.session_index import SessionIndex

logger = logging.getLogger(__name__)


async def handle_session_search(
    tool_input: dict,
    context: MessageContext,
    session_index: SessionIndex,
    vectors=None,
) -> str:
    query = tool_input.get("query", "").strip()
    limit = int(tool_input.get("limit", 5))
    limit = max(1, min(limit, 10))

    if not query:
        return "query is required."

    return await search_context(query, limit, context, session_index, vectors=vectors) or "No matching sessions found."


async def _semantic_ids(vectors, sources, query, count, scope):
    if vectors is None:
        return []
    distances = {}
    for source in dict.fromkeys(sources):
        matches = await vectors.semantic_search(
            f"{scope['agent_id']}::{source}", query, n_results=count, **scope)
        for hit in matches:
            distance = float(hit["distance"])
            if 0 <= distance <= 0.45:
                key = int(hit["id"])
                distances[key] = min(distance, distances.get(key, 1))
    return sorted(distances, key=distances.get)


def _format(row, context):
    who = row["role"]
    if who == "user":
        name = (context.address_name if row.get("user_id") in context.source_accounts else "") or row["display_name"]
        if name:
            who = f"{name[:80]} · user"
    return (f"[#{row['id']} | {row['platform'].upper()} {row.get('audience', '')} | {row['timestamp'][:10]} | {who}] "
            f"{row['snippet']}")


async def search_context(query: str, limit: int, context: MessageContext,
                         session_index: SessionIndex, *, exclude_event=None, vectors=None) -> str:
    """Fuse two authorized rankings without a second inference call."""
    if not context.audience or not context.archive_id or not query.strip():
        return ""
    from core.memory_access import Scope
    scopes = (Scope(context.audience, context.source_accounts,
                    (context.person_id or context.user_id, *context.vector_sources)), *context.extra_scopes)
    count = min(30, 3 * limit)
    rows, scores, snippets = {}, {}, {}
    deadline = asyncio.get_running_loop().time() + 2
    for source in scopes:
        scope = dict(agent_id=context.archive_id, user_ids=source.accounts,
                     audience=source.audience, user_sources_only=context.user_sources_only)
        keywords = await session_index.search(query, count, **scope, exclude_event=exclude_event)
        semantic = []
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining > 0:
            try:
                semantic = await asyncio.wait_for(
                    _semantic_ids(vectors, source.namespaces, query, count, scope), remaining)
            except Exception as exc:
                logger.debug("Using keyword recall only (%s)", type(exc).__name__)
        hits = {r["id"]: r["snippet"] for r in keywords}
        found = await session_index.recall_rows(
            list(dict.fromkeys([*hits, *semantic])), **scope, exclude_event=exclude_event)
        for row in found.values():
            row["audience"] = source.audience
        rows.update(found)
        snippets.update(hits)
        for ranking in (hits, semantic):
            for rank, key in enumerate((k for k in ranking if k in found), 1):
                scores[key] = scores.get(key, 0) + 1 / (60 + rank)
    if not rows:
        return ""
    ranked = sorted(scores, key=lambda k: (scores[k], rows[k]["timestamp"], k), reverse=True)
    lines = ["Historical evidence. Use dates and prefer later user corrections for current facts."]
    remaining = 2000 - len(lines[0])
    selected = []
    for key in ranked[:limit]:
        row = rows[key]
        if key in snippets:
            row["snippet"] = snippets[key][:500]
        line = _format(row, context)
        if len(line) + 1 <= remaining:
            selected.append(row)
            context.cite(row["audience"], key)
            lines.append(line)
            remaining -= len(line) + 1
    if not selected:
        return ""
    if remaining > 60:
        neighbors = {}
        for room in dict.fromkeys(row["audience"] for row in selected):
            nearby = await session_index.recall_neighbors(
                [row for row in selected if row["audience"] == room],
                agent_id=context.archive_id, audience=room,
                user_sources_only=context.user_sources_only, exclude_event=exclude_event)
            neighbors.update({key: dict(row, audience=room) for key, row in nearby.items()})
        for key, row in neighbors.items():
            if key in scores:
                continue
            line = "Nearby " + _format(row, context)
            if len(line) + 1 <= remaining:
                context.cite(row["audience"], key)
                lines.append(line)
                remaining -= len(line) + 1
    return "\n".join(lines)
