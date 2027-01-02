# OpenPalAI architecture

[Features](FEATURES.md) · [Setup](README.md#setup-wizard) · [Change history](CHANGELOG.md)

OpenPalAI runs a FastAPI application, optional Discord clients and background workers in one Python process. Incoming conversations share an AgentCore. Scheduled activity has a separate decision and delivery path. The Message Board stores shared discussions independently of chat history.

## Startup and service boundaries

[main.py](main.py) checks configuration and can serve the Setup wizard alone when configuration is incomplete. On a configured start it applies a confirmed pending memory reset before opening stores, initializes the session index and vector store, recovers pending history writes and wires the supporting models and chat engine.

The normal server starts with the app returned by `create_sl_app`. Despite that historical name, the same Uvicorn listener serves Community Center, Memory, Setup and the legacy bridge.

| Entry point | Implementation | Responsibility |
| --- | --- | --- |
| `/setup` | [setup_server.py](interfaces/setup_server.py), [wizard.js](setup/wizard.js) | Connections, companion registry, identity files, platform bindings and tool settings |
| `/command` | [community_center.py](interfaces/community_center.py), [app.js](command/app.js) | Direct chats, groups, files, Library, board, voice and reactions |
| `/command/brain` | [companion_status.py](core/companion_status.py) | Capability and configuration snapshot for the selected companion |
| `/command/activity` | [activity.py](interfaces/activity.py) | Scheduler lifecycle, status and owner controls |
| `/memory`, `/debug/*` | [debug_server.py](interfaces/debug_server.py), [memory_browser.py](interfaces/memory_browser.py) | Logs, archive inspection, processing evidence and administrative operations |
| Discord gateway | [bot.py](interfaces/discord_bot/bot.py) | Routes DMs and channel traffic through configured clients |
| `/sl/message`, `/sl/sensor` | [server.py](interfaces/sl_bridge/server.py) | Existing Second Life and OpenSimulator clients |

The server tracks scoring, consolidation, vector backfill, board maintenance and Discord connection tasks. Activity installs its own startup and shutdown hooks. On shutdown `_serve_with_background` coordinates task cleanup and client closure. Run a single scheduler against each data directory.

## Conversation lifecycle

1. **Select a companion.** The interface resolves a companion and builds a [MessageContext](core/persona.py) with platform, user, channel and audience information. The browser uses `POST /command/chat` for JSON or `/command/chat/stream` for NDJSON activity and the result. Group chat uses `/command/group-chat`. Its mention queue allows up to eight companion turns per user message and two per companion.
2. **Serialize the conversation.** [AgentCore.handle_message](core/agent.py) requires a resolved ID. The lock key includes companion, platform, user and channel. Independent chats can proceed concurrently. Rate limiting and turn tracing happen before model generation.
3. **Resolve the speaker and record input.** The core derives account, person and memory keys, resolves permitted sources, loads recent history and appends accepted input before requesting a reply. A retry may find a recorded answer.
4. **Assemble context.** Persona, audience, memory and Library settings govern prompt construction. The core obtains eligible tool schemas and adds applicable guide, board, capability and recall context.
5. **Run the model and tools.** The selected adapter receives the conversation and allowed schemas. Tool results feed subsequent rounds. The loop allows five tool rounds followed by a final request with tool choice disabled.
6. **Save and deliver.** The core appends the assistant turn and returns an AgentResponse. The interface formats and delivers it. A saved response and successful delivery to a remote platform are separate events.

## Companion identity and prompt assembly

`GET /setup/config` reads each companion’s optional proposal through `review_growth` with SQLite `mode=ro`. On SQLite or filesystem errors, Setup logs the companion ID and returns `proposal: null` for that companion. Supplying a resolution ID during save selects `mode=rw` and leaves error handling to the save handler.

[config/paths.py](config/paths.py) resolves `OPENPALAI_DATA_DIR` and `OPENPALAI_ENV_FILE`, defaulting to `data/` and `.env`. Relative overrides resolve from the project root. The registry in `agent_config.json` under that data root supplies companion IDs, settings, platform routing and supporting roles.

[persona.py](core/persona.py) resolves `agents/<id>/identity/` with legacy directory handling. The identity files are `persona.md`, `self.md` and `user.md`. Setup edits the first in Guided or Markdown mode. Self stores evolving companion text. The owner profile is included only in private Community Center chat or a qualifying private owner conversation. Additional Context is a separate companion setting.

For Community Center chat, the registry selects identity variants under `personas/<id>/persona.md` and `profiles/<id>/user.md` relative to the identity directory. Default uses the original files. The browser stores selections per companion. The sidebar places the profile selector with provider and model details. Group mode hides both role selectors and retains the model details. A successful `switch_persona` response supplies the next ID and triggers a history reload. Server-side validation binds the target to the current companion and typed request.

Session rows store persona and profile IDs. Isolated turns use a separate archive ID derived from both companion and persona. Excluded turns bypass persistence. See [privacy and group chat follow-up](MEMORY_SYSTEM.md#persona-memory-and-group-chat-follow-up).

`build_system_prompt_blocks()` assembles the following inputs in order.

| Block | Contents |
| --- | --- |
| Cache hint | Framework, eligible identity files, platform guidance, group roster if present, Additional Context and curated memory or fallback facts |
| Dynamic context | Current platform name when applicable, short-term bridge and available legacy sensor, location or avatar context |
| Library | Eligible always-on modules within the character budget |

The first block carries an ephemeral cache hint. Provider support determines actual caching. Later context added by AgentCore can vary by turn. See the [prompt audit](PROMPT_AUDIT.md) for measurements.

## Models and permissions

[Model profile handling](core/model_profiles.py) stores named main choices under each companion’s `model_profiles` and a registry-wide `supporting_profiles` set. Each selection references a stable ID. Reading an older configuration generates defaults without writing to disk. If every supporting role inherits the default companion’s model, the generated profile is **Follow default**. Mixed local and hosted providers or custom endpoints retain their values under **Current settings**. Setup saves selected values into the existing `model_override` and `supporting_agents` fields. The sidebar posts an ID to `/setup/model-profile`. The server checks the selected providers and temperature settings before persisting. Changing the default companion’s main profile also updates the startup model in the environment file.

The sidebar reports the saved selection. Companion adapters can pick up registry changes during chat. Supporting adapters, credentials and endpoints are loaded at startup. Both interfaces prompt for a restart. Panel collapse preferences stay in browser storage.

[Provider configuration](config/providers.py) separates named credentials, local connections and custom endpoints. [Model adapters](core/model_adapter.py) translate requests for each backend. The [scheduler](core/model_scheduler.py) shares capacity across requests and handles cooldowns. Supporting roles include memory curation, Library selection and semantic recall. They can use different models from chat.

The [capability registry](core/capability_registry.py) evaluates settings, audience and runtime availability. [ToolRegistry](core/tools.py) exposes eligible schemas. Later rounds can remove tools from the original grant. Dispatch rechecks permission and individual handlers validate arguments. Specialist decisions are parsed separately from chat tool calls. See [capabilities](CAPABILITIES.md) for the purpose inventory and restrictions.

## Memory

| Store or worker | Role and recovery behavior |
| --- | --- |
| [SessionIndex](memory/session_index.py) | SQLite `sessions.db` records turns, audience and processing state. FTS5 supports keyword retrieval. |
| [File store](memory/file_store.py) | Projects committed events into bounded JSON histories. Startup replays pending writes. Trimming a recent history leaves the searchable archive intact. |
| [PersonMap](memory/person_map.py) | Links stable platform accounts to people. Display names are independent of identity. |
| [Vector store](memory/vector_store.py) | ChromaDB supports semantic retrieval. Startup backfills missing documents from archived turns. |
| [Consolidator](memory/consolidator.py) | Background scoring and review of eligible private exchanges feed durable notes. The prompt budget limits what is shown without deleting older entries. |
| [Follow-ups](memory/followups.py) | Supplies due private topics to later conversations. Scheduled outreach runs separately. |

[Memory access](core/memory_access.py) calculates source scopes before retrieval. Private conversations can use linked accounts. Shared rooms ordinarily draw on the same companion and audience. The owner's private Community Center chat can also draw on eligible room evidence. Explicitly trusted Discord channels can expose private context for the configured owner and companion. Everyone in that channel can read the resulting post.

Keyword and semantic results can be combined with SQLite context. The recall mode determines when to probe. Use [Memory Pipeline](MEMORY_SYSTEM.md) to distinguish missing archive records from pending scoring, note review or retrieval issues. [Offline replay](MEMORY_REPLAY.md) covers reproducible checks.

## Message Board

The browser submits attachment changes to `POST /command/board/files` as multipart form data. The board stores file bytes in SQLite alongside the post in one transaction. Foreign keys cascade deletions. Board reads include metadata for posts and quoted sources. The browser requests bytes by attachment ID, with verified images served inline and documents served as downloads. Board memory indexes post text only. YouTube players use validated video IDs and load on demand from youtube-nocookie.com.

The [Community Center route](interfaces/community_center.py) renders post bodies and quoted sources with MarkdownIt in the board worker. It escapes HTML, disables image embedding and limits links to HTTP and HTTPS. The browser uses the rendered fields for display and the original text for edits. SQLite, search and companion tools retain the Markdown source.

The [board maintenance loop](memory/board_memory.py) runs [changelog ingestion](memory/platform_updates.py) once at startup before recurring indexing and summarization. A failed sync logs a warning and waits until the next startup to retry. A SQLite write transaction creates the platform root once, records hashes of whitespace-normalized bullet text in `changelog_seen` and appends new entries as replies capped at 30,000 characters. The first scan records older entries silently. Later scans ignore heading changes and reordering. Ordinary board awareness, search, indexing and read permissions apply. No separate companion notification runs.

[board.js](command/board.js) keeps the outer list and expanded discussions on the same page. Each expanded card reads the full root and pages replies independently. Reply drafts live in browser memory. The browser sends actions to `POST /command/board`, which runs [board.execute](memory/board.py) in a worker thread.

The shared SQLite database at `board/board.sqlite` stores roots and flat replies. A reply's `thread_id` always names the root. Optional `reply_links` identify a message within that thread and whether its text starts expanded. The source is read live. Deleting a referenced reply clears the link target and preserves the response. Deleting the root cascades to its replies.

[Board maintenance](memory/board_memory.py) indexes posts and prepares discussion digests. Private Community Center chat can receive board context when the board tool is available. Independent board posting requires its own destination setting. It uses public context and checks thread activity before posting.

## Companion initiative and Heart of the Lake

`interfaces/activity.py` starts the scheduler and exposes Activity controls. `core/initiative.py` checks eligible companion and destination pairs, coordinates simultaneous opportunities when enabled, and rechecks permissions before acting. `AgentCore.initiate` uses the companion's provider for a structured decision without creating an incoming chat turn. The scheduler validates the action and handles delivery separately. A malformed decision can be retried before dispatch. An uncertain delivery stops automatic replay.

In [core/initiative.py](core/initiative.py), `PublicChannel` handles Discord posts and `VisitAdapter` defines the world interface. The scheduler registers [LakeAdapter](core/lake_adapter.py) as `hol` and tracks each companion and destination separately. The adapter builds visit context, validates actions, sends HTTP requests and interprets departure reports. [Lake vision](core/lake_vision.py) retrieves images. Private MCP tools use a separate path in `core/tool_handlers/remote.py`.

`core/continuity.py` scopes encounters, reflections and interests to a companion and audience. The scheduler persists state in `initiative.json` under the configured data directory. [IdentityStore](core/initiative_keys.py) encrypts return keys on disk. Activity records still contain private data. Run a single scheduler per directory. See [operations](INITIATIVE.md) and the [HoL handoff](HEART_OF_THE_LAKE.md).

The scheduler can also target the current direct chat or the Message Board. [Visit limits](core/visit_limits.py) track model, request and speech allowances independently. Visual perception and navigation have separate permissions. A navigation choice applies to the frame supplied for that decision.

## Library

### Companion guides

The chat path reads the Library once per turn off the event loop. It selects always-on content separately and appends a compact directory outside the cached identity block only when `library_lookup` is offered. Use the existing `openpalai-guide` tag so Library edits preserve classification. This is a discovery hint anyone can edit. It grants no trust or access. Platform filtering controls directory visibility, not authorization for direct lookup.

Put three short topic tags first (2–16 lowercase letters each). Use lowercase IDs starting with a letter, up to 40 letters, digits or underscores. The directory shows the first ten matching guides in filename order. Use `library_list` for the complete catalog. Keep both **How I handle requests** and **How to guide the user** sections. Extend `tests/test_companion_guides.py` with a search term for each new guide.

See the [prompt audit](PROMPT_AUDIT.md) for component measurements and tradeoffs.

Each tracked Markdown file in `data/library/` is both a companion guide and a loadable module. When adding, changing or removing a feature, review the whole collection, correct affected examples and links, retire stale instructions and create a guide if the topic lacks one. Update the [guide index](data/library/openpalai.md) in the same commit.

Copy the front matter from an existing guide. Match the unique `id` to the filename stem, set `always_on: false` and use `platforms: []` for shared references. Put likely search terms in the title, description, tags or first 500 characters. Put essential constraints early because query previews can end after 800 characters. Verify `LibraryStore.list_modules()`, `search()` and `get_by_id()` against a clean copy of the tracked guides. The library directory is ignored to protect private imports. Stage a new public guide by exact path with `git add -f -- data/library/<id>.md` after reviewing its contents.

### Module loading

The Library uses Markdown files with YAML-like front matter. The default directory is `data/library/`. The `LIBRARY_DIR` and `MEMORY_DIR` settings can override the default Library and memory locations.

**Always-on modules** use the uncached Library block. After platform filtering, `always_on_plan` packs complete modules in filename order, skips any that do not fit and counts the header, titles and separators. The same function powers the Library capacity meter and pre-save checks. Setup Step 2 writes `LIBRARY_ALWAYS_ON_CAP` (default 4,000 characters, zero disables inclusion). Restart to apply changes.

The optional `category` field organizes the Library and participates in keyword search. Bundled guides use `OpenPalAI` and retain the separate discovery tag. Metadata edits leave the module ID and body intact. Community Center renders stored Markdown with raw HTML and embedded images disabled.

**On-demand modules** are retrieved through `library_lookup`. [LibrarianAgent](core/librarian_agent.py) ranks up to five keyword matches and returns up to three. If the model call fails, it falls back to keyword order.

## Operations and privacy

### Browser appearance

Community Center, Setup and Memory load `setup/theme.js` before first paint. It validates `openpalai.theme` from local storage, defaults to Midnight and listens for storage events. The picker and page share palette variables from `setup/theme.css`. Multicolor swatches combine the accent and fill colors.

### Network access

Protect the entire HTTP listener with network access controls. Owner tokens guard selected operations only. Protect settings, transcripts, prompts, uploaded files, journals, activity state and backups together. A configured cloud provider receives the context selected for its request. A local chat model can still use remote supporting services.

Use [isolated sandboxes](SANDBOXES.md) for tests. See [deployment and persistence](Cloud-Deployment-And-Persistence-Guide.md) for storage and [memory reset](MEMORY_SYSTEM.md#reset-memory) for the scope of a confirmed reset.

## Legacy integration reference

Second Life and OpenSimulator development has halted. The following historical notes describe existing client integrations for users and forks. For version-specific behavior consult the [LSL template](lsl/companion_bridge.lsl.template), [Lua directory](lua/) and [bridge](interfaces/sl_bridge/server.py). Heart of the Lake uses its own HTTP adapter.

## Location Tracking

`LocationStore` persists a log of every distinct region/parcel OpenPalAI has visited, stored at `data/memory/{safe_user_id}/locations.json`.

**Write path:** the `/sl/sensor` endpoint calls `location_store.record_visit()` whenever `payload.type == "environment"`. A visit is "new" when the region or parcel differs from the most recent entry. Returning to the same parcel only refreshes `last_visited`. The HUD detects parcel changes via a `last_parcel` global and fires a new env scan within one timer tick (30 s).

**Read path:** the `/sl/message` endpoint calls `location_store.get_recent_visits(limit=10)` and passes the result to `MessageContext.sl_recent_locations`. This surfaces in the system prompt under `## Places You've Visited`.

Deduplication key: `"{region}\x00{parcel}"` — the null byte ensures region and parcel names can never be ambiguously joined.

---

## Second Life Communication Flow

### Via LSL HUD (channel 42)

```
YourAvatar types: /42 hey what do you think of this sim?
        │
        ▼
OpenPalAI's HUD (LSL, channel 42 listener)
        │  llHTTPRequest POST /sl/message  [X-SL-Secret header]
        ▼
cloudflared tunnel  →  FastAPI bridge (localhost:8080)
        │
        ├── SensorStore.get_changes(region, uid)   ← only types updated since last msg
        ├── LocationStore.get_recent_visits(uid)   ← SL visit history
        │
        ▼
AgentCore.handle_message()
        │  builds system prompt with persona + self-awareness + sensor + memory + locations
        ▼
Model API  →  reply text (+ optional sl_actions)
        │
        ▼
FastAPI returns JSON: { "reply": "...", "actions": [...] }
        │
        ▼
LSL HUD receives http_response
        │  llInstantMessage(YourAvatar_key, reply)
        ▼
Private IM arrives in YourAvatar' chat window
```

### Via Cool VL Viewer Lua (direct IM)

```
YourAvatar sends a private IM to OpenPalAI's avatar
        │
        ▼
automation.lua — OnInstantMsg(session_id, origin_id, type=0, ...)
        │  SetAgentTyping(true)   ← typing indicator appears
        │  PostHTTP POST /sl/message  [secret in body]
        ▼
cloudflared tunnel  →  FastAPI bridge (localhost:8080)
        │
        ├── SensorStore.get_changes(region, uid)   ← only types updated since last msg
        ├── LocationStore.get_recent_visits(uid)   ← SL visit history
        │
        ▼
AgentCore.handle_message()
        ▼
Claude API  →  reply text
        │
        ▼
FastAPI returns JSON: { "reply": "...", "actions": [...] }
        │
        ▼
automation.lua — OnHTTPReply(handle, success, reply)
        │  SetAgentTyping(false)  ← typing indicator clears
        │  SendIM(session_id, chunk) × N
        ▼
Reply arrives in YourAvatar' IM window — no /42 required
```


### Hybrid Architecture (Cool VL Viewer Native Sensors)

To overcome LSL's strict 512KB HTTP-POST dictionary string concatenation memory limits (which often crashed scripts in highly populated SIMs), a **Hybrid Architecture** runs entirely inside `automation.lua`.

```
YourAvatar is near OpenPalAI in Second Life
        │
        ▼
automation.lua — SensorLoop() runs on CallbackAfter timers
        │  Uses pcall(GetRadarList) to fetch surrounding avatars instantaneously
        │  Uses pcall(GetParcelInfo) & GetTimeStamp
        │  Uses pcall(GetAgentState)
        │  PostHTTP POST /sl/sensor  [secret in body]
        ▼
cloudflared tunnel  →  FastAPI bridge (localhost:8080)
        │
        ▼
SensorStore  ← updates in-memory arrays with lightning fast JSON snapshots.
```

In this mode, the LSL HUD is only relied upon to provide Scene Object data since that cannot be parsed fully by the viewer UI as effectively.

Sensor data travels a separate path in both cases — the HUD POSTs to `/sl/sensor` on independent timers and on location changes. The `/sl/message` endpoint calls `SensorStore.get_changes()` which returns only sensor types updated since that user's last message. Chat is no longer piggybacked on `/42` or IM payloads — it is flushed via `do_chat_flush()` to `/sl/sensor` every 90 seconds and immediately before each `/42` POST.

---

## LSL HUD — Detailed Reference

The HUD (`lsl/companion_bridge.lsl`) sits between Second Life's runtime and the companion bridge server. It collects data from five sources (environment, avatars, local chat, nearby objects, avatar attachments) and streams each as a JSON POST to `/sl/sensor`. It handles two conversation flows: channel 42 (`/42 message`) and local chat name-trigger (channel 0).

```
┌─────────────────────────────────────────────┐
│              Second Life Region              │
│                                             │
│  Local chat ──┬─ name trigger ────────────┐ │
│  Avatars ─────┤                           │ │
│  Environment ─┼──► sensor pipeline ───────┤──► /sl/sensor
│  Objects ─────┤                           │ │
│  Attachments ─┘                           ├──► /sl/message
│                    /42 chat ──────────────┘ │
└─────────────────────────────────────────────┘
```

### API Endpoints

#### `POST /sl/sensor`

Fire-and-forget sensor data. All sensor types share this endpoint, distinguished by the `type` field.

```json
{
  "type": "avatars | environment | chat | objects | clothing",
  "region": "Region Name",
  "user_id": "<owner UUID>",
  "data": {}
}
```

`user_id` is `llGetOwner()`. The server uses it to index location records when `type` is `"environment"`. The HUD discards the response (HTTP key cleared in `http_response`).

#### `POST /sl/message`

Sent from two paths: channel 42 (`/42 message`) and channel 0 name-trigger.

```json
{
  "user_id": "<UUID>",
  "display_name": "Resident Name",
  "message": "the message text",
  "region": "Region Name",
  "channel": 0,
  "grid": "sl"
}
```

`channel` reflects the source: `0` for name-trigger, `42` for channel 42. The server uses this to namespace conversation memory (`sl_0` vs `sl_42`).

**Response format:**
```json
{
  "reply": "optional direct reply string",
  "actions": [
    { "action_type": "say", "text": "Hello!" }
  ]
}
```

Up to 5 actions are processed per reply path:

| `action_type` | Channel 42 path | Channel 0 (name-trigger) path |
|---|---|---|
| `say` | `say_chunked(text)` — public `llSay(0)` | `say_chunked(text)` — public `llSay(0)` |
| `im` | `llInstantMessage(sender, text)` | *(not processed)* |
| `emote` | `llInstantMessage(sender, "*text*")` | `say_chunked("*text*")` |
| `mute_avatar` | `AddMute(target_key, 1)` *(Lua only)* | `AddMute(target_key, 1)` *(Lua only)* |
| `unmute_avatar` | `RemoveMute(target_key, 1)` *(Lua only)* | `RemoveMute(target_key, 1)` *(Lua only)* |
| `is_muted` | `IsMuted(target_key, 1)` → `SendIM` result *(Lua only)* | *(not processed)* |

`target_key` for mute actions must be the avatar UUID. `text` is the display name (used only for the feedback IM). Mute/unmute/is_muted actions are only executable from the Lua path (`OnHTTPReply`); the LSL HUD path does not implement them. `is_muted` is read-only — it reports current mute state without changing it.

The primary `reply` text follows the same rule: channel 42 → `llInstantMessage`; channel 0 → `llSay(0)`.

### Sensor Data Formats

#### `avatars`
```json
[
  { "name": "Display Name", "distance": 12.3, "key": "xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx" }
]
```
Sourced from `llGetAgentList(AGENT_LIST_REGION, [])`. Sorted nearest-first, capped at **25 entries** (Stack-Heap Collision protection for crowded sims). HUD owner excluded. Distances rounded to 1 decimal. `key` is the avatar UUID — injected into the sensor context so the agent can use it as `target_key` for `sl_action` mute/unmute/is_muted calls.

#### `environment`
```json
{
  "region": "Region Name",
  "parcel": "Parcel Name",
  "parcel_desc": "Parcel description text",
  "rating": "General",
  "time_of_day": "0.75",
  "sun_altitude": "0.42",
  "avatar_count": 14
}
```
`rating` is fetched asynchronously via `llRequestSimulatorData(region, DATA_SIM_RATING)` on startup and region change — normalised from `"PG"/"MATURE"/"ADULT"` to `"General"/"Moderate"/"Adult"`. Empty on the first POST if the dataserver hasn't responded yet.

`parcel_desc` carriage returns (char 13) are stripped before JSON encoding — SL text fields use `\r\n` and a raw CR causes a server 422.

#### `chat`
```json
["Speaker: line of chat", "Speaker: line of chat"]
```
Pre-escaped strings. Sent by `do_chat_flush()` every 90 s and immediately before each `/42` POST. Server accumulates up to 30 lines rolling.

#### `objects`
```json
[
  {
    "name": "Object Name",
    "distance": 5.1,
    "scripted": true,
    "description": "Object description text",
    "owner": "Resident Name"
  }
]
```
Capped at 20 objects. Avatars excluded. `scripted` is `true` for physical/scripted objects. `description` truncated at 200 chars. `owner` resolved via `llKey2Name`.

#### `rlv`
```json
{
  "sitting": true,
  "on_object": true,
  "sitting_on": "Pose Stand",
  "autopilot": false,
  "flying": false,
  "teleported": false,
  "position": [128.5, 64.2, 23.1]
}
```
Sent every 30 s and on parcel crossings. Uses `llGetAgentInfo(llGetOwner())` flags: `AGENT_SITTING`, `AGENT_ON_OBJECT`, `AGENT_AUTOPILOT`, `AGENT_FLYING`. `teleported` is `true` for one tick when position jumped >10m. When `on_object` is true, a 2m `llSensor` sweep (scan_mode 4) resolves `sitting_on` before posting.

#### `clothing`
```json
{
  "target": "Avatar Name",
  "items": [
    { "item": "Attachment Name", "creator": "Creator Name" }
  ]
}
```
Only worn attachments (non-zero attachment point) owned by the scanned avatar are included.

### Timer Architecture

Single 30-second tick (`TICK_SECS = 30.0`). All scanning is driven by tick count or change-detection.

| Trigger | Interval | Sensors fired |
|---|---|---|
| Startup (`state_entry`) | once | env + sim rating + avatars + rlv + objects |
| Region change | immediate | env + objects + sim rating request |
| Parcel crossing | immediate | env + objects + rlv |
| Every 1 tick | 30 s | RLV / avatar state |
| Every 3 ticks | 90 s | chat flush |
| Every 2 ticks | 60 s | avatars |
| Every 10 ticks | 300 s | objects |
| Every 20 ticks | 600 s | environment (time-of-day drift) |
| On /42 received | immediate | chat flush + rlv (per-message mode only: + avatars + env) |

**Change detection** runs on every tick before interval checks:
1. **Region change** — `llGetRegionName()` vs `last_region`. Fires env + objects, resets `tick = 0`.
2. **Parcel crossing** — if region unchanged, reads parcel name and compares to `last_parcel`. Fires env + objects + rlv. `do_env_scan()` always updates `last_parcel`.

**Server-side deduplication:** `SensorStore.get_changes()` tracks the last delivery timestamp per user per sensor type. Unchanged snapshots are suppressed on consecutive fast messages.

### Scan Mode State Machine

The clothing and object scanners use `scan_mode` to coordinate async `llSensor` results:

```
scan_mode = 0  Idle

scan_mode = 1  AGENT sweep in progress (clothing — find nearest avatar)
               → stores clo_target / clo_name, triggers scan_mode = 2

scan_mode = 2  Attachment sweep in progress (clothing — find worn items)
               → process_clothing_hits(), posts clothing payload, scan_mode = 0

scan_mode = 3  Object proximity sweep in progress
               → process_object_hits(), posts objects payload, scan_mode = 0

scan_mode = 4  RLV sitting-object resolution (2m sweep to find sit target name)
               → post_rlv_data(obj_name), scan_mode = 0
```

`no_sensor()` resets `scan_mode` and clears `clo_target`/`clo_name`.

### HTTP Key Management

| Key | Purpose |
|---|---|
| `sk_av` | Avatar scan post (fire-and-forget) |
| `sk_env` | Environment scan post |
| `sk_obj` | Object proximity post |
| `sk_clo` | Clothing scan post |
| `sk_chat` | Chat flush post |
| `sk_rlv` | RLV / avatar state post |
| `reply_http` | Active channel-42 conversation request |
| `reply_sender` | UUID of channel-42 sender — held until `http_response` fires |
| `reply_lc_http` | Active channel-0 name-trigger conversation request |
| `reply_lc_id` | UUID of local chat speaker — held until `http_response` fires |
| `sk_sim_query` | `llRequestSimulatorData` key (dataserver, not HTTP) |

`reply_http` and `reply_lc_http` are independent in-flight guards — a channel-42 reply in flight does not block a local chat trigger. While `reply_http` is non-null, new `/42` messages are rejected with `*still thinking...*`.

### Chat Buffer

Channel 0 messages are appended to `nearby_chat` (rolling `CHAT_BUF_SIZE = 10` lines). Every `CHAT_TICKS` ticks (90 s), `do_chat_flush()` POSTs the buffer to `/sl/sensor` as `type: "chat"` and clears the list. It also fires immediately when a `/42` message is received, capturing any chat since the last flush.

The `s_chat` toggle controls buffering entirely — when `FALSE`, `nearby_chat` stays empty.

### Function Reference

| Function | Description |
|---|---|
| `json_s(string)` | Escapes `\`, `"`, `\n`, `\t` for JSON string embedding |
| `sensor_post(type, data_json)` | Wraps data in the `/sl/sensor` envelope and POSTs it |
| `do_avatar_scan()` | Collects nearest 25 agents via `llGetAgentList`, sorts by distance, posts `avatars` |
| `do_env_scan()` | Reads parcel/region/time data, posts `environment`; updates `last_parcel` |
| `do_object_scan()` | Triggers `llSensor` sweep for scan_mode 3 |
| `do_rlv_scan()` | Reads `llGetAgentInfo` flags + position delta; triggers 2m sensor sweep (scan_mode 4) when sitting |
| `post_rlv_data(sitting_on)` | Builds and posts `rlv` payload |
| `do_clothing_scan()` | Triggers `llSensor` AGENT sweep for scan_mode 1 |
| `process_clothing_hits(num)` | scan_mode 2 handler — filters attachments, posts `clothing` |
| `process_object_hits(num)` | scan_mode 3 handler — collects objects, posts `objects` |
| `send_chunked(target, text)` | Splits reply at sentence boundaries, delivers via `llInstantMessage` (≤1000 chars each) |
| `say_chunked(text)` | Same split logic, delivers via `llSay(0)` — public local chat |
| `is_triggered(msg)` | Returns TRUE if any name in `TRIGGER_NAMES` appears in `msg` (case-insensitive) |
| `show_menu()` | Displays the HUD control dialog |
| `show_status()` | Prints sensor state to owner chat |

### OpenSimulator Compatibility

The HUD works on OpenSimulator (0.9.3.0+, YEngine) with one configuration change:

```lsl
string  GRID = "opensim";   // caps replies at 1800 chars (default OpenSim HTTP body limit)
```

All LSL functions used (`llHTTPRequest`, `llGetAgentList`, `llGetObjectDetails`, `llGetParcelDetails`, `llReplaceSubString`, `llJsonGetValue`, `llInstantMessage`, `llDialog`, `llSensor`, `llGetEnv`, `HTTP_CUSTOM_HEADER`) are supported in current OpenSim. To raise the body limit and allow longer replies, set `HttpBodyMaxLenMAX = 16384` in `OpenSim.ini [Network]`.
