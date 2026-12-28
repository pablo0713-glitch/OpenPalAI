"""Visit-local audience state for public lake speech. Never infer identity from names."""
from core import continuity


def observe(row, data, cfg, action, now):
    if action == "arrive":
        row.pop("lake_audience", None)
    if cfg.get("listen") is not True or not (
            continuity.enabled(cfg) or cfg.get("speak") is True or cfg.get("join_dance") is True):
        return
    state = row.setdefault("lake_audience", {})
    holds = state.setdefault("holds", {})
    for identifier, until in list(holds.items()):
        if until and until <= now:
            del holds[identifier]
    # A speech response may omit the audience, or describe a different one.
    if action == "say":
        if not state.get("present") or state.get("anonymous"):
            state["quiet_until"] = now + 300
        for identifier in state.get("present", []):
            holds.setdefault(identifier, now + 300)

    guests = data.get("nearby", data.get("people"))
    if not isinstance(guests, list):
        state["fresh"] = False
        return
    state.update(present=[], fresh=True, anonymous=False)
    if len(guests) > 64:
        state["incomplete"] = True
    else:
        state.pop("incomplete", None)
    for guest in guests[:64]:
        if not isinstance(guest, dict) or guest.get("self"):
            continue
        raw = guest.get("id")
        identifier = str(raw).strip() if type(raw) in (int, str) else ""
        declined = guest.get("declined") is True or guest.get("do_not_disturb") is True
        if not identifier or len(identifier) > 128 or (row.get("key") and row["key"] in identifier):
            state["anonymous"] = True
            if declined:
                state["anonymous_refusal"] = True
            continue
        state["present"].append(identifier)
        if declined:
            holds[identifier] = 0  # No expiry during this visit.
        if continuity.enabled(cfg):
            continuity.encounter(row, identifier, guest.get("name"), row["started"], "visits seen")
    if len(holds) > 128:
        state["full"] = True
        holds.clear()


def boundary(row, now):
    state = row.get("lake_audience", {})
    if state.get("anonymous_refusal") or state.get("full") or state.get("incomplete"):
        return "Keep quiet because the audience boundary cannot be resolved."
    holds = state.get("holds", {})
    active = [holds[i] for i in state.get("present", []) if i in holds]
    if 0 in active:
        return "A guest requested space. Do not approach or pursue them."
    if state.get("quiet_until", 0) > now or any(until > now for until in active):
        return "Give the audience time after public speech. Do not repeat an approach."
    return ""


def familiar(row):
    state = row.get("lake_audience", {})
    if not state.get("fresh"):
        return []
    guests = [c for c in row.get("contacts", [])
              if c["id"] in state["present"] and c["count"] > 1]
    return continuity.public_contacts({"contacts": guests[:6]})
