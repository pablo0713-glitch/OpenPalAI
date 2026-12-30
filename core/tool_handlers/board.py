import asyncio
import json
import sqlite3

from core.persona import get_companion_agent
from memory.board import execute


async def handle(args, context):
    companion = get_companion_agent(context.agent_id)
    if context.platform != "command" or context.audience != "private" or companion["id"] != context.agent_id:
        return "Tool unavailable for this conversation."
    try:
        result = await asyncio.to_thread(execute, args, "agent:" + context.agent_id,
                                         companion["agent_name"], companion["tools"].get("media", True))
        for item in result.get("items", [result]):
            if "actor" in item:
                context.cite("home", "board:" + str(item["id"]))
            if item.get("actor") == "owner":
                item["name"] = "Owner"
            if "items" in result and len(item["text"]) > 600:
                item["text"] = item["text"][:600] + "…"
        return json.dumps(result, ensure_ascii=False)
    except ValueError as exc:
        return "Board error: " + str(exc)
    except (OSError, sqlite3.Error):
        return "Board error: Storage unavailable."
