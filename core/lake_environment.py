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
    """Recognize only supported suggestions. Never forward arbitrary API fields."""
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
                    "act=sit": "sit", "wait": "wait", "look": "look",
                    "join=dance": "join dance"}.get(item)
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


def results(data):
    """Accept explicit action/status pairs only. Never infer success from a request."""
    reports = []
    for field in ("result", "results", "outcomes"):
        items = data.get(field)
        if isinstance(items, dict):
            items = [items]
        if not isinstance(items, list):
            continue
        for item in items[:12]:
            if not isinstance(item, dict):
                continue
            action, status = item.get("action"), item.get("status")
            if action in ("arrive", "leave", "do", "go", "sit", "say", "wait", "look", "inspect", "join", "turn", "step", "walk_to") and status in (
                    "completed", "failed", "pending", "cancelled", "rejected"):
                reports.append(f"{action} {status}")
    return reports[:6]


def departure_details(reply, key):
    card = reply.get("card")
    if not isinstance(card, dict):
        return []
    labels = snapshot(card, key)["current"]
    return [f"{field}={value}" for field, value in labels.items()] + results(card)


def shape(reply):
    """Fixed names and coarse types only, for comparing pilot replies without payloads."""
    kinds = {dict: "object", list: "list", str: "text", int: "number", float: "number"}
    return {field: kinds.get(type(reply[field]), "other")
            for field in ("location", "place", "season", "year", "century", "weather",
                          "nearby", "people", "speech", "messages", "events", "description", "scene",
                          "actions", "suggestions", "options", "result", "results", "outcomes", "card")
            if field in reply}
