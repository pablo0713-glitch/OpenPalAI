"""Live, synthetic decision probe. Uses the configured provider and no companion state."""
import argparse
import asyncio
import json
import os

from config.settings import load_settings
from core.initiative import decision_object
from core.memory_output import InvalidDecision, TruncatedDecision, decision_budget
from core.model_adapter import make_adapter


async def probe(adapter):
    for purpose, field, allowed in [
        ("initiative", "action", ["look", "wait"]),
        ("destination", "destination", ["hol", "rest"]),
    ]:
        for retry in (False, True):
            try:
                raw = await adapter.create_simple(
                    purpose=purpose, system=f"Return only a JSON object with {field} set to one available choice.",
                    messages=[{"role": "user", "content": json.dumps({"available": allowed, "scene": "A quiet lake"})}],
                    max_tokens=decision_budget(adapter.provider, retry))
                break
            except TruncatedDecision as exc:
                if retry:
                    raise
                print(f"{purpose} • {exc} • retrying once")
        value = decision_object(raw).get(field)
        if value not in allowed:
            raise InvalidDecision("Unexpected choice")
        print(f"PASS {purpose} • {field}={value}")


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", help="Exact model ID on the configured provider")
    args = parser.parse_args()
    if os.getenv("MODEL_PROVIDER", "").lower() != "openrouter":
        raise SystemExit("Select OpenRouter in Setup before running this OpenRouter check.")
    if not os.getenv("OPENROUTER_API_KEY"):
        raise SystemExit("No configured OpenRouter credential. No requests sent.")
    settings = load_settings()
    adapter = make_adapter(settings, model_name=args.model)
    if not adapter.model:
        raise SystemExit("Supply the exact OpenRouter model ID with --model.")
    print(f"Testing {adapter.provider} / {adapter.model} with synthetic data")
    try:
        await probe(adapter)
        print(f"Decision format: {adapter.adapter.decision_format}")
    except InvalidDecision as exc:
        raise SystemExit(f"FAIL {exc}") from None
    except Exception as exc:
        raise SystemExit(f"FAIL {type(exc).__name__} (HTTP {getattr(exc, 'status_code', 'unknown')})") from None
    finally:
        await adapter.adapter._client.close()


if __name__ == "__main__":
    asyncio.run(main())
