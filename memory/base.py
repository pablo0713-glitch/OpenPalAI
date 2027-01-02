from __future__ import annotations

import json
import uuid
from abc import ABC, abstractmethod
from typing import Any


def exchange_id(agent_id, platform, user_id, history_key, channel_id, audience, request_id):
    """Scope delivery IDs to one account, conversation and audience."""
    scope = [agent_id, platform, user_id, history_key, channel_id, audience, request_id]
    return uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(scope)).hex


class AbstractMemoryStore(ABC):

    @abstractmethod
    async def get_history(
        self,
        user_id: str,
        channel_id: str,
        *,
        agent_id: str = "",
    ) -> list[dict[str, Any]]:
        """Return Anthropic-compatible messages list for this user/channel."""

    @abstractmethod
    async def append_turn(
        self,
        user_id: str,
        channel_id: str,
        platform: str,
        role: str,
        content: str | list[Any],
        display_name: str = "",
        *,
        agent_id: str = "",
        person_id: str = "",
        persona_id: str = "default", profile_id: str = "default",
        history_key: str = "",
        audience: str = "",
        request_id: str = "",
        accepted_at: float | None = None,
        chat_usage: list[dict] | None = None,
        evidence: dict | None = None,
    ) -> str | None:
        """Persist one turn. A repeated user request can return its stored reply."""

    @abstractmethod
    async def trim_history(
        self,
        user_id: str,
        channel_id: str,
        max_turns: int,
        *,
        agent_id: str = "",
    ) -> None:
        """Trim history to at most max_turns entries, keeping the most recent."""

    @abstractmethod
    async def get_facts(self, user_id: str, *, agent_id: str = "") -> dict[str, str]:
        """Return persistent facts dict for this user."""

    @abstractmethod
    async def upsert_fact(self, user_id: str, key: str, value: str, *, agent_id: str = "") -> None:
        """Insert or update a single fact for this user."""

    @abstractmethod
    async def get_all_conversations(self, user_id: str, *, agent_id: str = "") -> list:
        """Return all ConversationFile objects for a user_id (across all channels)."""
