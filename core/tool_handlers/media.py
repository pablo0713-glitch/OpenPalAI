import asyncio
import json
import emoji
from memory import reactions


async def handle(name, args, context):
    public = context.platform == "discord"
    if context.platform not in {"command", "discord"}:
        return "Unavailable on this platform."
    if name in {"search_media", "browse_media"}:
        query = str(args.get("query", ""))[:120] if name == "search_media" else ""
        page = args.get("page", 0)
        if not isinstance(page, int) or not 0 <= page <= 10000:
            return "Use a nonnegative page number."
        results = await asyncio.to_thread(reactions.catalog, query, public, 12, page * 12)
        return json.dumps(results, ensure_ascii=False)
    if name == "react_to_message":
        symbol = args.get("emoji")
        if not isinstance(symbol, str) or not emoji.is_emoji(symbol):
            return "Choose a single emoji."
        context.reaction = symbol
        return "Reaction queued for the latest message. Finish your reply."
    mid = str(args.get("id", ""))
    if not await asyncio.to_thread(reactions.fetch, mid, public):
        return "No matching approved media."
    context.media_id = mid
    return "Image queued. Finish with an optional caption. Do not repeat the ID."
