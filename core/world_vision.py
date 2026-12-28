"""World-independent sampling policy. Only counters and timings survive a turn."""
import asyncio
import time
from dataclasses import dataclass, field

from core import visit_limits


@dataclass(frozen=True)
class Frame:
    """A resized image and its coordinate space, scoped to one decision."""
    jpeg: str = field(repr=False)
    size: tuple[int, int]
    original: tuple[int, int]

    def point(self, x, y):
        def scale(pixel, shown, source):
            if not 0 <= pixel < shown:
                raise ValueError("Point outside view")
            return round(pixel * (source - 1) / (shown - 1)) if shown > 1 else source // 2

        return scale(x, self.size[0], self.original[0]), scale(y, self.size[1], self.original[1])


def mode(cfg):
    if "vision_mode" not in cfg:
        return "on_demand" if cfg.get("vision") is True else "text"
    value = cfg["vision_mode"]
    return value if value in ("on_demand", "hybrid", "visual") else "text"


def plan(cfg, row):
    """Return 'sample', 'offer' or 'text' once per decision, never per inference retry."""
    selected = mode(cfg)
    if selected == "text" or row.get("vision_failed"):
        return "text"
    stats = row.setdefault("view_stats", {})
    turn = stats.get("turns", 0)
    stats["turns"] = turn + 1
    left = visit_limits.remaining(row, cfg)
    if row.get("want_image") and selected == "on_demand":
        return "sample"
    if selected == "on_demand":
        return "text" if left.get("model") == 1 else "offer"
    # Automatic images must leave room for a real action and a text fallback.
    if left.get("request") == 1 or left.get("model") == 1:
        return "text"
    try:
        interval = max(2, min(30, int(cfg.get("vision_interval", 4))))
    except (TypeError, ValueError, OverflowError):
        interval = 4
    return "sample" if selected == "visual" or turn % interval == 0 else "text"


async def sample(world, row, cfg, save):
    stats = row["view_stats"]
    visit_limits.reserve(row, cfg, "request")
    stats.pop("model_ms", None)
    stats.pop("fetch_ms", None)
    stats["last"] = "Image requested"
    stats["attempts"] = stats.get("attempts", 0) + 1
    await save()
    start = time.monotonic()
    try:
        image = await asyncio.wait_for(world.view(row), 12)
        if not image:
            raise ValueError("Empty image")
        return image
    except Exception:
        row["vision_failed"] = True
        stats["last"] = "Image retrieval failed"
        return None
    finally:
        stats["fetch_ms"] = round((time.monotonic() - start) * 1000)
