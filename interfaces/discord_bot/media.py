import asyncio
import io

import discord
from memory import reactions


async def send_file(channel, mid):
    item = await asyncio.to_thread(reactions.fetch, mid, True)
    if not item:
        raise PermissionError("Reaction unavailable for Discord")
    suffix = item["mime"].split("/")[-1]
    await channel.send(file=discord.File(io.BytesIO(item["content"]), filename=f"reaction.{suffix}"),
                       allowed_mentions=discord.AllowedMentions.none())
