from __future__ import annotations

import logging

from core.persona import MessageContext
from memory.session_index import SessionIndex

logger = logging.getLogger(__name__)


async def handle_session_search(
    tool_input: dict,
    context: MessageContext,
    session_index: SessionIndex,
) -> str:
    query = tool_input.get("query", "").strip()
    limit = int(tool_input.get("limit", 5))
    limit = max(1, min(limit, 10))

    if not query:
        return "query is required."

    return await search_context(query, limit, context, session_index) or "No matching sessions found."


async def search_context(query: str, limit: int, context: MessageContext,
                         session_index: SessionIndex, *, exclude_event: str | None = None) -> str:
    """Return only matching evidence. The interactive tool supplies its own empty message."""
    rows = await session_index.search(
        query, limit, agent_id=context.agent_id,
        user_ids=context.source_accounts, audience=context.audience,
        user_sources_only=context.user_sources_only, exclude_event=exclude_event,
    )

    if not rows:
        return ""

    lines = [f"Session search results for: {query!r}\n"]
    for r in rows:
        platform = r.get("platform", "?").upper()
        ts = r.get("timestamp", "")[:10]
        role = r.get("role", "?")
        name = context.address_name or r.get("display_name", "")
        snippet = r.get("snippet", "")
        who = f"{name} · " if name and role == "user" else ""
        lines.append(f"[{platform} | {ts} | {who}{role}] {snippet}")

    return "\n".join(lines)
