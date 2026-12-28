"""Ephemeral, size-limited lake views."""
import asyncio
import base64
from io import BytesIO

import httpx
from PIL import Image
from core.world_vision import Frame


def frame(data):
    with Image.open(BytesIO(data), formats=["JPEG", "PNG"]) as image:
        if image.width * image.height > 8_000_000:
            raise ValueError("Oversized lake view")
        original = image.size
        image.thumbnail((896, 896))
        out = BytesIO()
        image.convert("RGB").save(out, "JPEG", quality=82)
        return Frame(base64.b64encode(out.getvalue()).decode("ascii"), image.size, original)


def thumbnail(data):
    return frame(data).jpeg


async def see(key):
    data = bytearray()
    async with httpx.AsyncClient(timeout=8) as client:
        async with client.stream("POST", "https://heartofthelake.love/api/see",
                                 data={"key": key}) as response:
            response.raise_for_status()
            async for block in response.aiter_bytes(65536):
                data.extend(block)
                if len(data) > 4_194_304:
                    raise ValueError("Oversized lake response")
    return await asyncio.to_thread(frame, data)
