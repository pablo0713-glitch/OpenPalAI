"""Extract comparable lake reports without inferring events between observations."""
from core.continuity import note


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
