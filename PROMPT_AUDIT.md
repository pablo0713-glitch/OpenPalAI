# Companion prompt audit

## Identity update

The comparison below predates the persona editor and growth guide. At `b9b7970` the default Agent and Soul text together used 3,093 characters. The new default Persona and always-present operating rules use 1,574 characters with blank Self. Both measurements include the joining blank line and exclude the name, platform guidance, owner profile and tools. Saved reflections add text to future turns. The selected proposal or direct update schema is offered only in eligible chats.

## Baseline and decisions

At commit `9f1e9a4`, the six guides already cost zero document characters on ordinary turns. The lookup schema described lore and references, without pointing companions to OpenPalAI help. Automatic loading would repeat setup instructions on unrelated turns.

The largest measured component was tool definitions. Session filters repeated examples from parameter descriptions. Memory tools explained file budgets and ranking. The capability snapshot repeated browser help, platform descriptions and explanations of autonomy controls. These details belong in the guides and Brain. Keep tool selection cues, schemas, live states, scope, privacy, failure evidence and consent requirements available immediately.

Leave identity, owner guidance, conversation history and default platform conduct intact. The setup wizard stores editable guidance. Rewriting it could change existing companions. Keep personal recall separate from framework lookup. Exact guide IDs bypass the Librarian ranking call. A lookup still costs a tool round and adds the retrieved text to that turn.

## Offline comparison

Counts are characters before provider formatting. The total sums components without separators. It excludes messages, tool results and variable background context. These figures do not estimate billed tokens or cache savings.

| Component | Private Community Center before | After | Discord guild before | After |
| --- | ---: | ---: | ---: | ---: |
| Identity and platform block | 2,174 | 2,174 | 1,585 | 1,585 |
| Capability snapshot | 2,166 | 1,727 | 419 | 365 |
| Guide directory | 0 | 376 | 0 | 376 |
| Offered tool schemas | 10,082 | 8,758 | 6,867 | 5,543 |
| Total | 14,422 | 13,035 | 8,871 | 7,869 |

The directory adds 322 net system characters on Discord, where fewer capabilities are visible. In private chat the system portion drops by 63. Combined with schemas the reductions are 1,387 and 1,002 characters respectively. If lookup is unavailable or no guides match, the directory is empty.

To repeat, run the following from each clean checkout with dependencies installed. The fixture uses an empty media catalog, no credentials, no live provider and no stored identity files.

```python
import asyncio
import json
from types import SimpleNamespace

from core import companion_status, persona
from core.tools import ToolRegistry
from memory.library_store import LibraryStore

persona._agent_config_cache = persona._legacy_to_registry({"agents": {"iris": {"agent_name": "Iris"}}})
companion_status.media_counts = lambda public: (0, 0)
settings = SimpleNamespace(search_provider="brave", search_api_key="")
tools = ToolRegistry(settings, object(), object(), object())
agent = SimpleNamespace(_settings=settings, _tools=tools, initiative_state={})
store = LibraryStore("data/library")
for platform in ("command", "discord"):
    ctx = persona.MessageContext(platform, "u", "chat", "Name", "iris",
                                 guild_id=1 if platform == "discord" else None)
    schemas = tools.get_definitions(ctx)
    rows = asyncio.run(companion_status.snapshot(agent, ctx, schemas))
    blocks = persona.build_system_prompt_blocks(ctx, {})
    directory = store.guide_directory(store.for_platform(platform), schemas) if hasattr(store, "guide_directory") else ""
    print(platform, sum(len(b["text"]) for b in blocks), len(companion_status.prompt(ctx, rows)),
          len(directory), len(json.dumps(schemas, separators=(",", ":"), ensure_ascii=False)))
```

## Behavior checks

Run `python -m pytest -q tests/test_companion_guides.py tests/test_companion_isolation.py tests/test_capability_registry.py`. Offline tests exercise prompt assembly, access revocation, search and exact retrieval. They cannot establish model judgment. For a provider evaluation, compare fresh chats on the same model and inspect Activity and the recorded prompt for each case.

| Request | Expected behavior |
| --- | --- |
| How was your day? | Natural reply without a documentation call |
| Do you remember my sister? | Personal recall within the current audience |
| How does consolidation work? | Retrieve memory_system when details are needed |
| Can you post to Discord now? | Use live status and distinguish scheduling from delivery |
| How do I enable independent posts? | Retrieve initiative and give the owner setup and verification steps |
| Same request without Library access | Explain known limits and avoid inventing setup details |
