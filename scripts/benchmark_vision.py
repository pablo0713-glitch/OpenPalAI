"""Measure synthetic visual decisions without opening a world or using companion data."""
import argparse
import asyncio
import base64
import io
import json
import shutil
import statistics
import subprocess
import time

from PIL import Image, ImageDraw

from core.initiative import decision_object
from core.memory_output import decision_budget


def scene(side):
    image = Image.new("RGB", (512, 256), "white")
    draw = ImageDraw.Draw(image)
    for x, position in ((128, "left"), (384, "right")):
        draw.ellipse((x - 64, 64, x + 64, 192), fill="red" if position == side else "blue")
    buf = io.BytesIO()
    image.save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def sample_memory():
    """Host-wide samples, including unrelated processes. Missing sensors stay unknown."""
    values = {}
    try:
        import psutil
        ram = psutil.virtual_memory()
        values["host_ram_mib"] = (ram.total - ram.available) // 2**20
    except (ImportError, OSError):
        pass
    driver = shutil.which("nvidia-smi")
    if driver:
        try:
            output = subprocess.check_output(
                [driver, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                stderr=subprocess.DEVNULL, timeout=2, text=True)
            values["total_nvidia_vram_mib"] = sum(int(v) for v in output.splitlines())
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    return values


async def monitor(stop, peaks):
    while not stop.is_set():
        for key, value in (await asyncio.to_thread(sample_memory)).items():
            peaks[key] = max(peaks.get(key, 0), value)
        try:
            await asyncio.wait_for(stop.wait(), 0.5)
        except asyncio.TimeoutError:
            pass


async def probe(adapter, pairs):
    trials = []
    for side in ("left", "right") * pairs:
        content = [{"type": "text", "text": "Turn toward the red circle."},
                   {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                "data": scene(side)}}]
        started = time.monotonic()
        try:
            raw = await asyncio.wait_for(adapter.create_simple(
                purpose="lake", max_tokens=decision_budget(adapter.provider),
                system="Return only JSON with action turn and value left or right.",
                messages=[{"role": "user", "content": content}]), 60)
            choice = decision_object(raw)
            if choice.get("action") != "turn" or choice.get("value") not in ("left", "right"):
                result = "invalid"
            else:
                result = "correct" if choice["value"] == side else "wrong"
        except Exception as exc:
            result = type(exc).__name__
        trials.append(dict(result=result, ms=round((time.monotonic() - started) * 1000)))
    return dict(provider=adapter.provider, model=adapter.model, trials=trials,
                correct=sum(t["result"] == "correct" for t in trials),
                unusable=sum(t["result"] not in ("correct", "wrong") for t in trials),
                median_ms=statistics.median(t["ms"] for t in trials))


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", required=True, help="Must match the configured provider")
    parser.add_argument("--model", help="Model ID override")
    parser.add_argument("--pairs", type=int, choices=range(1, 11), default=2)
    args = parser.parse_args()
    from config.settings import load_settings
    from core.model_adapter import make_adapter
    settings = load_settings()
    if settings.model_provider != args.provider:
        parser.error("Provider differs from Setup. No requests sent.")
    adapter = make_adapter(settings, model_name=args.model)
    stop, peaks = asyncio.Event(), {}
    task = asyncio.create_task(monitor(stop, peaks))
    try:
        if adapter.provider != args.provider or not adapter.model:
            parser.error("Check the selected provider and model. No requests sent.")
        report = await probe(adapter, args.pairs)
    finally:
        stop.set()
        await task
        await adapter.adapter._client.close()
    report["sampled_host_peaks"] = peaks
    print(json.dumps(report, indent=2))
    if report["unusable"] or report["correct"] != len(report["trials"]):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
