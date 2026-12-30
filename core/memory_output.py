"""Output contracts for background model calls. Never log model text here."""
import json
import re


def _object(**fields):
    return {"type": "object", "properties": fields, "required": list(fields),
            "additionalProperties": False}


def _change(action, *fields):
    return _object(action={"type": "string", "enum": [action]},
                   sources={"type": "array", "items": {"type": "integer"}, "minItems": 1},
                   **{key: {"type": "string"} for key in fields})


class InvalidDecision(ValueError):
    """A model decision could not be read safely."""


class Reconsider(InvalidDecision):
    """An understood proposal needs a different plan, not a JSON repair."""


class TruncatedDecision(InvalidDecision):
    def __init__(self, limit, usage=None):
        used = getattr(usage, "completion_tokens", None)
        if used is None:
            used = getattr(usage, "output_tokens", None)
        reasoning = getattr(getattr(usage, "completion_tokens_details", None), "reasoning_tokens", None)
        info = [f"limit {limit} tokens"]
        if type(used) is int:
            info.append(f"{used} generated")
        if type(reasoning) is int:
            info.append(f"{reasoning} reasoning")
        super().__init__("Truncated response (" + ", ".join(info) + ")")


def decision_budget(provider, retry=False):
    if retry:
        return 2048
    return 1024 if provider == "openrouter" else 512


SCHEMAS = {
    "destination": {
        "type": "object", "additionalProperties": False, "required": ["destination"],
        "properties": {"destination": {"type": "string"}, "topic": {"type": "string"},
                       "minutes": {"type": "integer"}},
    },
    "initiative": {
        "type": "object", "additionalProperties": False, "required": ["action"],
        "properties": {
            **{name: {"type": "string"} for name in (
                "action", "value", "goal", "next_interest", "reflection", "topic", "title")},
            "thread_id": {"type": "integer"},
            "minutes": {"type": "integer"},
        },
    },
    "curator": _object(scores={"type": "array", "items": _object(
        id={"type": "integer"}, score={"type": "number", "minimum": 0, "maximum": 1})}),
    "curator_gate": _object(consolidate={"type": "boolean"}),
    "consolidation": _object(changes={"type": "array", "items": {"anyOf": [
        _change("add", "text"), _change("reinforce", "target"),
        _change("supersede", "target", "text"),
    ]}}),
}


SCHEMAS["lake"] = {
    **SCHEMAS["initiative"],
    "properties": {
        **SCHEMAS["initiative"]["properties"],
        **{key: {"type": "string"} for key in ("go", "say", "act", "join", "at")},
        "seconds": {"type": "integer"},
    },
}


def ollama_options(model, purpose):
    if purpose not in SCHEMAS:
        return {}
    options = {"response_format": {"type": "json_schema", "json_schema": {
        "name": purpose, "schema": SCHEMAS[purpose],
    }}}
    # Ollama 0.40.26 maps "none" to think=false. Do not assume this for
    # models that require reasoning or have unknown thinking controls.
    if model.lower().split(":")[0] in {"qwen3.5", "gemma4"}:
        options["reasoning_effort"] = "none"
    return options


class InvalidGate(ValueError):
    """A missing or invalid decision must never authorize a write or skip."""


def decode_object(raw):
    """Allow one complete Markdown fence, never partial JSON or surrounding prose."""
    fenced = re.fullmatch(r"\s*```(?:json)?\s*(.*?)\s*```\s*", raw, re.I | re.S)
    return json.loads(fenced.group(1) if fenced else raw)
