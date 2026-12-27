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


SCHEMAS = {
    "destination": _object(destination={"type": "string"}),
    "initiative": {
        "type": "object", "additionalProperties": False, "required": ["action"],
        "properties": {
            **{name: {"type": "string"} for name in (
                "action", "value", "goal", "next_interest", "reflection", "topic")},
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
