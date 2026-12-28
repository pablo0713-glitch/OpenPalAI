"""Per-visit counters. Reserve attempts before dispatch, including failures."""

KINDS = ("model", "request", "speech")


class Exhausted(Exception):
    pass


def caps(cfg):
    result = {}
    for kind in KINDS:
        raw = cfg.get(f"visit_{kind}_limit", 0)
        if raw in (None, "", 0, "0"):
            continue
        # A malformed nonempty cap must not silently remove a limit.
        try:
            result[kind] = max(1, min(10000, int(raw)))
        except (ValueError, TypeError, OverflowError):
            result[kind] = 1
    return result


def remaining(row, cfg):
    used = row.get("visit_usage", {})
    return {kind: max(0, cap - used.get(kind, 0)) for kind, cap in caps(cfg).items()}


def reserve(row, cfg, *kinds):
    left = remaining(row, cfg)
    for kind in kinds:
        if left.get(kind) == 0:
            raise Exhausted(kind)
    usage = row.setdefault("visit_usage", {})
    for kind in kinds:
        usage[kind] = usage.get(kind, 0) + 1
