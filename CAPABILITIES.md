# Capability registry

Open **Community Center → Brain** and select a companion. Refresh to evaluate current settings and runtime state. For live activity controls, visit **Activity**. The capabilities view does not send a message, call a provider, request microphone access or start a visit.

## What a decision means

`core/capability_registry.py` supplies the shared runtime policy. A capability has an ID, a state, an eligibility decision, a reason and an optional tool schema. Eligibility applies to the operation being evaluated. For example, a scheduled visit may be eligible for a decision while public speech during that visit is restricted. An offered tool can still reject invalid input.

| Path | Policy and execution |
| --- | --- |
| Direct chat, groups, Discord and legacy bridge | AgentCore resolves the companion and audience. ToolRegistry gets the applicable schemas from the registry. Later rounds can lose tools. Dispatch checks both the original grant and live policy. |
| Archive and memory | Automatic recall uses the configured mode, known audience and archive. Private follow-ups require a private context. PersonMap, evidence scopes and the individual memory handlers continue to control access to records. |
| Reactions and external tools | Media requires a supported channel. Discord files require public approval. MCP requires private Community Center chat, local approval, a trusted endpoint and the optional client package. The remote handler checks the approved schema again. |
| Destination selection | Enabled destinations come from the engine’s registered adapters and companion settings. The registry evaluates timing, daily caps, links, pauses and Discord availability. The selector receives eligible destinations for one companion and may rest. |
| Scheduled chat | The model chooses from post, rest or pass and eligible GIF or media choices. Repetition and greeting rules apply to the proposed text. Delivery rechecks the destination, policy, target and granted action after saving pending state. |
| Message Board | Private Community Center chat grants board tools and context. The opt-in board destination can rest, start a thread or reply to a listed open discussion. It uses the public profile and board excerpts, with no private journal or direct chat history. Delivery rechecks permissions and thread activity. |
| World visits | Adapters supply permitted actions for the current scene. The registry filters by visit phase. Visual actions apply only to the frame used in that decision. Attempt limits, request validation and social boundaries remain with the world provider. Recovery observations and owner-requested arrivals have narrow grants. Departure remains possible when normal activity is disabled. |
| Voice | The server validates transcription configuration. Browser controls supply recording and playback state. The browser controls the microphone, plays replies and reports permission denial after an attempted recording. The SL voice endpoint remains a stub. |

## Model inventory

Production model calls created by `make_adapter` go through `ScheduledAdapter`. Unknown purposes and chat tools on specialist requests are rejected before contacting the provider. A provider may encode a structured decision as a synthetic tool call. That output is parsed as a proposal and never enters the chat tool dispatcher.

| Purpose | Scope |
| --- | --- |
| `chat` | Current conversation and granted schemas |
| `probe` | Decide whether recent context warrants scoped archive retrieval |
| `stm` | Summarize an exchange |
| `recall` | Rank supplied memory candidates |
| `librarian` | Select relevant library material |
| `curator`, `curator_gate`, `consolidation` | Score, evaluate or propose durable memory updates |
| `destination` | Choose an eligible destination or rest |
| `initiative` | Propose an activity, including a visit or custom world action |
| `lake` | Propose an in-visit action with current scene and optional image |

## Diagnostics and privacy

The private report includes local checks and recent outcomes. Public and group prompts omit the private overview, role inventory and health history. Timestamps use UTC. Each process retains up to 2,048 operation records, keyed by companion, platform and operation. Shared service checks such as transcription have their own scope. The store retains timestamps and counters only. Restarting clears it.

Completion means the observed operation returned. A model response may still fail validation. A queued reaction may still fail delivery. A prior failure does not permanently disable retries. Check Activity for world outcomes and Memory for archive processing. Browser support, configured credentials and registered roles do not prove end-to-end availability.

## Adding a provider

1. Define the schema and handler. Register the eligibility rule in `CapabilityRegistry.tools` and route the handler through `ToolRegistry._invoke`. Keep audience-specific checks at the resource boundary.
2. For a new model purpose, add it to `PURPOSES` and use the scheduled adapter. For structured decisions supply the provider schema, parser, action set and validator.
3. Register worlds and channels on the initiative engine. World context generation must be safe for offline preview with a detached state copy. Keep network operations in the adapter’s execution methods. Use lowercase action identifiers containing letters, digits and underscores.
4. Add offline tests for allowed actions, revocation during an await, unsupported audiences, redaction and parity between eligibility and delivery. Run `python -m pytest -q` with isolated data and environment paths.
