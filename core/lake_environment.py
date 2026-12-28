"""Extract comparable lake reports without inferring events between observations."""
from core.continuity import note


class InvalidReply(ValueError):
    """Never include response content in Activity errors."""


def validate(data, key, *, arrival=False):
    if not isinstance(data, dict) or data.get("error") or data.get("ok") is False or data.get("success") is False:
        raise InvalidReply()
    if arrival or "key" in data:
        identity = data.get("key", key)
        if (not data or not isinstance(identity, str) or not identity.strip()
                or (key and identity != key)):
            raise InvalidReply()


def opportunities(data):
    """Recognize only known, reversible suggestions. Never forward arbitrary API fields."""
    if not isinstance(data, dict):
        return []
    ideas = []
    for field in ("actions", "suggestions", "options"):
        items = data.get(field)
        if not isinstance(items, list):
            continue
        for item in items[:20]:
            if isinstance(item, dict) and len(item) == 1:
                name, value = next(iter(item.items()))
                item = f"{name}={value}" if isinstance(value, str) else None
            if not isinstance(item, str):
                continue
            idea = {"go=tree": "go tree", "go=arbour": "go arbour",
                    "at=table": "inspect table", "at=doings": "inspect doings",
                    "act=sit": "sit", "wait": "wait", "look": "look"}.get(item)
            if idea and idea not in ideas:
                ideas.append(idea)
    return ideas


def snapshot(data, key, previous=None):
    labels = {}
    if isinstance(data, dict):
        for field in ("location", "place", "season", "year", "century", "weather"):
            value = data.get(field)
            label = note(str(value) if type(value) is int else value, key)
            if label and len(label) <= 60:
                labels[field] = label

    before = (previous or {}).get("current", {})
    changes = {
        field: {"from": before[field], "to": value}
        for field, value in labels.items()
        if field in before and before[field] != value
    }
    return {"current": labels, "changed since previous report": changes}
