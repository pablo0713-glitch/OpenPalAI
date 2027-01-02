from __future__ import annotations

from core.persona import MessageContext
from core.recall_agent import SemanticRecallAgent


async def handle_semantic_recall(
    tool_input: dict,
    context: MessageContext,
    recall_agent: SemanticRecallAgent,
) -> str:
    """Search conversation history by meaning rather than keywords."""
    query = (tool_input.get("query") or "").strip()
    if not query:
        return "query is required."

    limit = max(1, min(int(tool_input.get("limit", 5)), 10))
    importance_threshold = tool_input.get("importance_threshold")
    if importance_threshold is not None:
        try:
            importance_threshold = float(importance_threshold)
        except (TypeError, ValueError):
            importance_threshold = None

    if not context.audience or not context.archive_id:
        return "No authorized memories for this conversation."
    person_id = context.person_id or context.user_id
    memory_namespace = f"{context.archive_id}::{person_id}" if context.archive_id else person_id
    return await recall_agent.recall(
        person_id=memory_namespace,
        other_namespaces=tuple(f"{context.archive_id}::{source}" for source in context.vector_sources),
        address_name=context.address_name,
        query=query,
        n_results=limit,
        importance_threshold=importance_threshold,
        user_ids=context.source_accounts, user_sources_only=context.user_sources_only,
        audience=context.audience, agent_id=context.archive_id, extra_scopes=context.extra_scopes, cite=context.cite,
    )
