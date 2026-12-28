import base64
import io
import json
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from scripts import benchmark_vision


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["ollama", "openrouter"])
async def test_synthetic_probe(provider):
    adapter = AsyncMock(provider=provider, model="synthetic")

    async def decide(**kwargs):
        assert kwargs["purpose"] == "lake"
        data = kwargs["messages"][0]["content"][1]["source"]["data"]
        image = Image.open(io.BytesIO(base64.b64decode(data)))
        red, _, blue = image.getpixel((128, 128))
        return json.dumps(dict(action="turn", value="left" if red > blue else "right"))

    adapter.create_simple.side_effect = decide
    report = await benchmark_vision.probe(adapter, 1)
    assert report["correct"] == 2 and report["unusable"] == 0
    adapter.create_simple.side_effect = ['{"action":"turn","value":"right"}', 'private',
                                         TimeoutError("secret"), '{"action":"wait"}']
    report = await benchmark_vision.probe(adapter, 2)
    assert report["correct"] == 0 and report["unusable"] == 3
    assert "secret" not in str(report) and "private" not in str(report)
