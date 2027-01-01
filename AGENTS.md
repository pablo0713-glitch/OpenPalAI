# OpenPalAI — Agent Guide

This file is the canonical project guide for coding agents working in this repo. `CLAUDE.md` and `GEMINI.md` intentionally point here so implementation guidance stays in one place.

## Working branch

Start OpenPalAI work on `main`. Check it against `origin/main` before editing. Preserve local changes and use a separate worktree for `main` if another branch has unfinished work.

## Documentation maintenance

Review all four project documents for every change. Update all four in the same pull request or direct push as any product change, including fixes, configuration, dependencies and deployment. Check the final diff against the implementation before pushing.

- [README.md](README.md) covers setup, everyday use, upgrades and troubleshooting.
- [FEATURES.md](FEATURES.md) explains workflows, prerequisites, limits and privacy implications.
- [ARCHITECTURE.md](ARCHITECTURE.md) traces the affected components, data flow and runtime behavior.
- [CHANGELOG.md](CHANGELOG.md) records the change under Unreleased with any migration steps. Preserve prior entries.

Keep edits specific to each audience. Avoid timestamp-only updates. For standalone documentation, CI or test changes, correct the affected files only. Run `bash scripts/check-docs.sh origin/main` before pushing. The check verifies file changes. Review accuracy and links separately.

## Codex commit attribution

When Codex creates a commit, include the following trailer exactly once at the end of the commit message. Leave a blank line before the trailer block and preserve any other co-authors.

```text
Co-authored-by: Codex <noreply@openai.com>
```

## Project Identity

OpenPalAI is a self-hosted companion-agent framework for Community Center browser chat, Discord, Second Life, and OpenSimulator. It is a personal companion system turned into a reusable framework: multi-companion, multi-platform, memory-heavy, and designed for long-running relationships rather than one-off chat.

The main promise is ownership and continuity: the user controls the code, model provider, data, identity files, memory archive, and platform bridges.

## Core Architecture

Second Life and OpenSimulator compatibility development has halted. Existing bridges, Lua/LSL scripts, and integration documentation are retained as-is for existing users and MIT-licensed forks. Do not present unfinished virtual-world features as planned upstream work. The framework remains platform agnostic, with Community Center as the primary interface.

Heart of the Lake is an independent HTTP integration. Read [INITIATIVE.md](INITIATIVE.md) for current behavior and [HEART_OF_THE_LAKE.md](HEART_OF_THE_LAKE.md) for remaining work and pilot checks. Keep lake tests offline by default and protect the return keys in `initiative.json`.

Every platform request flows through `AgentCore.handle_message()` in `core/agent.py`.

The high-level flow is:

1. Platform handler creates `MessageContext`.
2. `AgentCore` resolves canonical person identity through `PersonMap`.
3. Agent-scoped recent history, curated memory, STM bridge, sensor context, and library modules are loaded.
4. `build_system_prompt_blocks()` assembles Anthropic-style prompt blocks.
5. The async tool loop runs through `ModelAdapter`.
6. Successful user and assistant turns are persisted and indexed.
7. Background jobs update STM, score importance, consolidate memory, and backfill vectors.

Important files:

```text
main.py                          App entry point and background task startup
config/settings.py               Env-backed runtime settings
config/paths.py                  Sandbox-aware data/.env path helpers
core/agent.py                    Shared brain and tool loop
core/persona.py                  Companion registry, identity files, prompt assembly
core/model_adapter.py            Anthropic/OpenAI-compatible/local provider adapter
core/tools.py                    Tool schemas and dispatch
memory/file_store.py             Recent JSON conversation history + indexing hook
memory/session_index.py          SQLite FTS5 archive, importance, consolidation state
memory/vector_store.py           ChromaDB semantic memory
memory/consolidator.py           Background scoring and durable memory consolidation
memory/person_map.py             Canonical identity map
interfaces/community_center.py     Browser chat, uploads, group chat, library browser
interfaces/debug_server.py       Memory screen including Memory Pipeline
interfaces/setup_server.py       Setup wizard API and config writes
interfaces/sl_bridge/server.py   SL/OpenSim HTTP bridge
interfaces/discord_bot/bot.py    Discord client
setup/wizard.js                  Browser setup wizard
command/app.js                   Community Center frontend
lua/agent_companion.lua.template Cool VL Viewer automation template
lsl/companion_bridge.lsl.template LSL HUD fallback/object scanner
```

## Run And Verify

Local direct run:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python check_install.py
./run.sh
```

Windows direct run:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python check_install.py
.\run.bat
```

Compile check after Python edits:

```bash
python -m compileall main.py core interfaces memory config check_install.py
```

## Persistent Sandboxes

Use sandboxes for stable testing without touching live/local `data/` or `.env`.

Linux/Fedora/Podman sandbox:

```bash
./scripts/sandbox-linux.sh up
./scripts/sandbox-linux.sh logs
./scripts/sandbox-linux.sh down
```

Windows PowerShell sandbox:

```powershell
.\scripts\sandbox-windows.ps1 check
.\scripts\sandbox-windows.ps1 up
```

Sandbox state:

```text
.sandbox/linux/.env
.sandbox/linux/data/
.sandbox/linux/cache/

.sandbox/windows/.env
.sandbox/windows/data/
.sandbox/windows/.venv/
```

Path isolation is implemented with:

- `OPENPALAI_DATA_DIR`
- `OPENPALAI_ENV_FILE`
- `MEMORY_DIR`
- `NOTES_DIR`
- `LIBRARY_DIR`

Pull live VPS data into a sandbox only when needed:

```bash
REMOTE=user@host REMOTE_PATH=/path/to/companion-agent ./scripts/pull-live-data.sh
```

```powershell
.\scripts\pull-live-data-windows.ps1 -Remote user@host -RemotePath /path/to/companion-agent
```

By default, live `.env`, ChromaDB vectors, and cache are not copied. Let Chroma rebuild locally from `sessions.db` unless a test specifically needs the live vector store.

See `SANDBOXES.md` for details.

## Memory System

- Use `sessions.db` for durable turn history and consolidation. Recent JSON files provide working context. Chroma is a derived index.
- Scope recall, neighboring turns and writes by companion, account and audience. Private follow-ups use inbound messages only. Preserve the access checks in [MEMORY_POLICY.md](MEMORY_POLICY.md).
- Resolve linked accounts through `PersonMap`. **Your Community Center Name** identifies the owner. The shared title is display only.
- Preserve source IDs, audit records, retry behavior and explicit corrections when changing consolidation. Keep scoring and review criteria in `core/memory_curator.py`.
- Keep default `persona.md` in `core/persona.py` and `setup/wizard.js` aligned. Keep operating rules independent of editable identity. Only audience-safe growth saved by the owner or through explicit direct mode belongs in `self.md`. Preserve private owner scoping for `user.md`. Never inject pending proposals or private journal entries into identity.

See [MEMORY_SYSTEM.md](MEMORY_SYSTEM.md) for the pipeline and [the memory library module](data/library/memory_system.md) for companion-facing reference material.

Run `python -m scripts.replay_memory` and `python -m scripts.check_memory_session` for regression checks. The latter uses temporary storage and scripted replies by default.

## Multi-Companion Rules

`data/agent_config.json` stores companion registry data:

- `default_agent_id`
- `community_center_name`
- `community_center_title`
- `agents`
- `supporting_agents`

Every request should carry an `agent_id`. Use these APIs from `core/persona.py`:

- `get_default_agent_id(cfg=None)`
- `get_companion_agent(agent_id=None, cfg=None)`
- `list_companion_agents(platform=None, selectable_only=False, cfg=None)`
- `resolve_platform_agent_id(platform, requested=None, require_selectable=False, cfg=None)`
- `get_agent_identity_dir(agent_id=None)`

Do not read tool config from `get_agent_config().get("tools")` inside request handlers. Use `get_companion_agent(context.agent_id)`.

## Platform Rules

- User IDs are namespaced: `command_user_*`, `discord_*`, `sl_*`.
- `MessageContext.platform` drives platform behavior.
- `MessageContext.agent_id` drives companion behavior.
- `sl_action` is only available when `platform == "sl"`.
- SL bridge returns HTTP 200 with errors in JSON body to avoid LSL throttle/retry problems.
- Discord and SL currently use default platform bindings, while Community Center supports active companion selection and group chat.

## Prompt And Tool Rules

- Use `AsyncAnthropic`; do not use sync clients in async handlers.
- `build_system_prompt_blocks()` returns a list of Anthropic content blocks. Do not flatten it before calling the tool loop.
- Prompt Block 0 is the cache anchor: identity, platform awareness, and curated memory.
- Dynamic sensor context, STM bridge, and library modules should stay out of the cached static block.
- New tools need a schema in `core/tools.py`, handler in `core/tool_handlers/`, eligibility in `CapabilityRegistry.tools` and dispatch in `ToolRegistry._invoke`. See [CAPABILITIES.md](CAPABILITIES.md) for the model, autonomy and diagnostic rules.

## Companion Library maintenance

Use `category: OpenPalAI` for bundled guides. Keep the Library meter, save warnings and runtime inclusion on the same `always_on_plan` calculation.

Keep identity, behavior, privacy, live permissions and essential tool usage in the active prompt. Put feature explanations, setup and troubleshooting in on-demand guides. Each guide needs both companion decision instructions and steps the companion can give a user, including how to verify results. Tag it `openpalai-guide` and put its three search topics first. Check the prompt cost of new recurring text and test with Library access disabled.

For every feature addition, change or removal, scan all tracked `data/library/*.md` guides for affected instructions, examples, defaults, permissions and cross-references. Update them in the same change, remove obsolete guidance and add a module for any uncovered workflow. Keep the `openpalai` index current and mirror memory guide edits in `memory_system_library_module_doc_for_Agent.md`.

Follow the [Library maintenance instructions](ARCHITECTURE.md#companion-guides). Verify discovery and retrieval with `LibraryStore`. Only intentionally authored, public guide files are exceptions to the runtime data exclusion below.

## File And Data Path Rules

- Runtime data must respect `OPENPALAI_DATA_DIR`.
- Runtime `.env` must respect `OPENPALAI_ENV_FILE`.
- Do not hardcode `data/...` for config, identity, memory, notes, library, or person map paths.
- Prefer existing helpers and store APIs:
  - `FileMemoryStore`
  - `SessionIndex`
  - `VectorMemoryStore`
  - `PersonMap`
  - setup server path globals derived from `config.paths`

## LSL And Lua Constraints

- Cool VL Viewer Lua is the preferred SL automation path.
- LSL HUD remains available as fallback/object scanner.
- LSL should compile with Mono, not LSO.
- Do not reintroduce LSO-era memory reductions without a clear reason.
- Keep OpenSimulator HTTP body limits in mind.
- `SECRET` and `SERVER_URL` in generated scripts must match `.env` / setup wizard config.

## Engineering Standards

- Make small, surgical changes.
- Preserve unrelated user changes.
- Avoid speculative abstractions.
- Prefer repo patterns over new frameworks.
- Use `rg` for search.
- Use `apply_patch` for manual edits.
- For frontend changes, keep Community Center practical and workflow-focused.
- For memory changes, preserve observability in `/memory` Memory Pipeline.

## Do Not

- Do not commit `.env`, `.venv/`, `.sandbox/`, or runtime `data/`.
- Do not use `model_dump()` on Anthropic SDK response objects.
- Do not add blocking HTTP or filesystem-heavy operations inside async request handlers without executor/thread handling.
- Do not make memory consolidation depend on trimmed JSON history.
- Do not bypass `PersonMap` for canonical identity.
- Do not treat silence from `asyncio.create_task()` background jobs as success; add logs or debug state when changing them.

## Useful Commands

```bash
python check_install.py
python -m compileall main.py core interfaces memory config check_install.py
./scripts/sandbox-linux.sh up
./scripts/sandbox-linux.sh logs
REMOTE=user@host REMOTE_PATH=/path/to/companion-agent ./scripts/pull-live-data.sh
```

```powershell
.\scripts\sandbox-windows.ps1 check
.\scripts\sandbox-windows.ps1 up
.\scripts\pull-live-data-windows.ps1 -Remote user@host -RemotePath /path/to/companion-agent
```
