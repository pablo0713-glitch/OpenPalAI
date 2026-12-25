# Memory System — Complete Reference

This document covers every memory layer in the companion agent: what it stores, how it works, how to configure it, and how to test it.

---

## Reset Memory

**Permanent deletion for every person, platform and companion.** Use a single server per data directory. Check the configured memory and notes paths before confirming. The server removes all contents of both directories, including SQLite, FTS, sidecars, vectors, group chats, recent histories, STM, curated profiles, explicit notes, usage statistics, processing journals, retries, locations and avatars. It removes `person_map.json`, `person_map.names.json` and `person_map.links.json` in the active data directory. Manual links and preferred names must be set up again. Configured owner IDs may link again on the next chat.

Companion identity files, setup, environment settings and the library remain. This is application-level deletion. It cannot erase external platform history, provider records, browser copies, logs, other sandboxes or backups.

1. In Debug Center select **Reset Memory**, read the warning, enter the configured owner token and type `RESET MEMORY`.
2. The server saves a pending reset marker, stops accepting connections and drains workers. The replacement process erases data before opening any stores. A scheduled reset is irreversible from the UI. Closing the browser leaves it scheduled.
3. Wait for the matching restart confirmation. Reload other open clients to discard stale chat displays. If the restart fails, check server output. A deletion failure keeps `.pending-memory-reset.json` in the data directory and blocks normal startup. Correct permissions or restore the original configured paths and restart to retry. Never point reset at a shared folder.

## Inspect archived turns

Set `DEBUG_OWNER_TOKEN` in your local `.env` to a unique random value and restart OpenPalAI. Generate a value locally with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Leave the setting blank to disable the archive API. The token protects the archive and owner account endpoints. Keep the existing debug and setup services private. Use localhost or a trusted HTTPS connection.

1. Open `/debug` and select **Memory Pipeline**, the companion and the person.
2. Click **Total turns**, **Unscored** or **Pending notes**. Enter the token in the dialog and press Enter. Closing the dialog clears the token.
3. Search for literal text, or expand **More filters** to narrow by source ID, platform, account, channel, role, UTC dates and score. Pages show the newest IDs first. Refresh to include new arrivals.
4. Select a row to see the stored text and processing evidence. Unscored turns await importance scoring. Pending notes count qualifying source turns awaiting consolidation. A single batch can produce several notes or be skipped. Notes are batch output and may have changed in current memory. Missing evidence is labeled unknown.

The viewer shows the batch target and when the oldest qualifying private turn reaches the age limit. Eligibility means the worker can start a check. Writing notes still depends on the curator, model availability and retries. The displayed count is for the entire linked person and companion, even when the search is narrower.

### Chat token usage and context growth

Select **Total turns** and click a row. The chart shows up to 30 recorded assistant replies for that companion, platform, account, channel, audience and history revision. Older replies are on the left. Refresh after sending messages. Each bar shows the largest input request for one completed reply. Hover or focus for counts, or click to inspect a reply. An optional **Model window** value shows the fraction used by input alone. Enter the actual context limit for the model you are inspecting. The output cap is a separate setting. The chart can span model changes.

- The per-reply totals sum all main chat requests, including tool rounds and empty-response retries. The peak counts a single request. Multiple rounds may send much of the same prompt again. This measures conversation usage, not billing. Failed exchanges without a stored reply, supporting agents and background tasks are excluded.
- Anthropic input includes cache reads and writes. OpenAI-compatible prompt counts already include cache hits. Missing usage fields are estimated independently. A tilde indicates a rough estimate of four characters per token including structural overhead, excluding media bytes. Estimates can be inaccurate for code, multilingual text and attachments.
- Chat provider time sums the elapsed SDK calls for the reply, excluding scheduler waits, local tool execution, storage and supporting agents. It includes network time. The timing and token fields store numeric measurements and model names without copying prompt content.
- Older rows without measurements remain unknown. A transport replay reuses the existing reply and usage record. Closing the dialog clears its token and chart.

### Pipeline measurements

The queue counts and oldest waits follow the active archive filters. Expand **Processing latency** for nearest-rank p50 and p95 on the newest 500 matching rows. Each stage has its own sample count. Missing stages and negative durations are excluded. Pending rows are absent from completion percentiles, so check queue depth alongside them. Select a turn to inspect UTC timestamps, deferred attempts, retry eligibility and a sanitized error category.

User acceptance follows the chat lock and rate check. Assistant timing starts at archive ingestion after generation. Search availability is sampled after the SQLite and FTS commit. First scoring start records the worker handoff, including subsequent scheduler wait in the time to score saved. Score saved and note written are sampled at the corresponding database update. Note timing includes batching and generation. A gate skip has no write sample. A replay can record the later recovery time. Retry deadlines are earliest attempts, not guaranteed execution times.

See the [R5 sandbox measurements](MEMORY_ROADMAP.md#r5-sandbox-measurements) for the repeatable offline workload.

## Overview

The memory system is multi-layered. Each layer serves a different time horizon and access pattern:

```
┌────────────────────────────────────────────────────────────────────┐
│ INJECTED INTO EVERY SYSTEM PROMPT (Block 0 — cached)               │
│  MEMORY.md  2,000 prompt chars  §-delimited facts, curated by agent      │
│  USER.md    1,200 prompt chars  Owner preferences and profile            │
├────────────────────────────────────────────────────────────────────┤
│ INJECTED WHEN always_on (Block 2 — uncached)                       │
│  Library modules  ≤library_always_on_cap chars  situational lore   │
├────────────────────────────────────────────────────────────────────┤
│ IDENTITY GRAPH                                                     │
│  PersonMap  Command Center root → command/Discord/SL platform IDs  │
├────────────────────────────────────────────────────────────────────┤
│ INJECTED FOR CROSS-PLATFORM CONTEXT (Block 3 — dynamic)            │
│  STM bridge  rolling 10 exchange summaries from linked platform UIDs│
├────────────────────────────────────────────────────────────────────┤
│ CONVERSATION CONTEXT (in-session, messages array)                   │
│  FileMemoryStore  JSON files  recent N turns per (user, channel)   │
├────────────────────────────────────────────────────────────────────┤
│ SEARCHABLE ON DEMAND (agent tools)                                  │
│  SessionIndex   SQLite FTS5  all turns, full-text search            │
│  VectorMemoryStore  ChromaDB  all turns, semantic similarity search │
│  LibraryStore   markdown files  situational reference modules       │
├────────────────────────────────────────────────────────────────────┤
│ BACKGROUND SCORING + CONSOLIDATION                                  │
│  MemoryCuratorAgent  importance 0.0–1.0  filters transcript         │
│  MemoryConsolidator  on score  writes MEMORY.md from high-imp turns │
└────────────────────────────────────────────────────────────────────┘
```

---

## Layer 1 — Conversation Files (FileMemoryStore)

### What it stores

Recent conversation turns per `(user_id, channel_id)` pair as JSON files on disk.

```
data/memory/{safe_user_id}/{channel_id}.json
```

Each file is a `ConversationFile` with a `turns` array of `{"role": "user"|"assistant", "content": …}` objects. Content can be a string or an Anthropic-format list (for tool_use / tool_result blocks).

### How it works

- `FileMemoryStore.get_history(user_id, channel_id)` — returns recent turns for the conversation. Called at the start of every `AgentCore.handle_message()`.
- `FileMemoryStore.append_turn(…, person_id="")` — commits the archive first, updates recent history and trims to `MEMORY_MAX_HISTORY` (default 20).
- Per `(user_id, channel_id)` asyncio locks prevent write races on concurrent messages.
- `_sanitize_tool_pairs()` is applied on load and trim — drops orphaned `tool_use`/`tool_result` blocks that appear after history slicing, which would cause Anthropic API 400 errors.

### Configuration

| Env var | Default | Description |
|---|---|---|
| `MEMORY_MAX_HISTORY` | `20` | Max turns kept per conversation file |

### Testing

```bash
# Inspect a conversation file
cat data/memory/discord_<id>/<channel_id>.json | python3 -m json.tool | head -30

# Count turns per file
python3 -c "
import json, glob
for f in glob.glob('data/memory/**/*.json', recursive=True):
    if not f.endswith('_facts.json') and 'chroma' not in f:
        d = json.load(open(f))
        if 'turns' in d:
            print(f'{len(d[\"turns\"]):3d}  {f}')
"
```

---

## Layer 2 — Curated Memory Files (MEMORY.md / USER.md)

### What it stores

Two editable Markdown files per canonical `person_id`:

```
data/memory/agents/{agent_id}/{safe_person_id}/MEMORY.md   2,000 prompt chars
data/memory/agents/{agent_id}/{safe_person_id}/USER.md     1,200 prompt chars
```

- **MEMORY.md** — agent's notes about context, facts, and the world. Updated in real time via the `memory` tool.
- **USER.md** — owner preferences, communication style, background. Updated in real time via the `memory` tool.

Both use `§` as an entry delimiter. The agent writes entries like free-form bullet points or sentences.

### How it works

Each request selects complete entries for Block 0. Pinned entries get first choice in file order. When space is tight, remaining entries rank by shared words of four or more characters with the current message, newest first on ties. Entries that do not fit are skipped and remain on disk. The Debug Center shows saved size and a default preview without a query.

Prefix an entry with `[pinned] ` in Markdown or use the `memory` tool with `action=add` and `pinned=true`. Use `pin`, `unpin`, `replace` or `remove` with a unique `old_text` match anywhere in the file. Replacement preserves a pin. The tool rejects pins that exceed the combined pin budget. Keep manually pinned entries short enough to fit together.

Hidden `.MEMORY.md.seen.json` and `.USER.md.seen.json` files record fingerprints of observed entries. Automatic consolidation skips removed text even after restart, ignoring case and whitespace differences. Explicit adds can restore entries. Removal cannot prevent paraphrases or erase chat history. Use Reset Memory for a full wipe.

**Injection format** (as it appears in the system prompt):
```
MEMORY (agent's notes) [42% — 840/2,000 chars]
§
User prefers short replies in-world.
§
YourAvatar owns the Nakano sim.

USER (owner profile) [61% — 732/1,200 chars]
§
Alex, goes by YourAvatar in SL. Builder and sim owner.
§
Prefers direct tone; dislikes over-explaining.
```

### Configuration

No env vars control these files directly. The caps (2,000 / 1,200 chars) are hardcoded in `memory/curated.py`. The wizard Step 4 (Identity) writes `data/identity/agent.md`, `soul.md`, and `user.md` — those are the persona files injected before MEMORY.md in Block 0, not to be confused with USER.md which is the agent-maintained owner profile.

### Testing

```bash
# View current curated memory for the owner
cat data/memory/agents/{agent_id}/{CommandCenterName}/MEMORY.md
cat data/memory/agents/{agent_id}/{CommandCenterName}/USER.md

# Check entry count
python3 -c "
text = open('data/memory/agents/{agent_id}/{CommandCenterName}/MEMORY.md').read()
print(f'Entries: {text.count(chr(0xa7))}')
print(f'Chars: {len(text)} / 2000')
"
```

To trigger an in-session write, send a message like: "Remember that I prefer casual language" — the agent should call the `memory` tool with `action: add`.

---

## Layer 3 — Session Index (FTS5 full-text search)

### What it stores

Every conversation turn ever written, indexed in a SQLite FTS5 table at:
```
data/memory/sessions.db
```

Schema:
```sql
CREATE TABLE sessions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_id     TEXT NOT NULL DEFAULT '',
    user_id      TEXT NOT NULL,
    channel_id   TEXT NOT NULL,
    platform     TEXT NOT NULL,
    role         TEXT NOT NULL,
    content      TEXT NOT NULL,
    timestamp    TEXT NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    importance   REAL NOT NULL DEFAULT -1.0,  -- -1.0 = unscored
    consolidated_at TEXT NOT NULL DEFAULT '',
    consolidation_run_id TEXT NOT NULL DEFAULT ''
);
```

The `sessions_fts` virtual table (FTS5) covers `content` and `display_name`. An `AFTER INSERT` trigger keeps FTS in sync.

### How it works

**Write path.** After the rate-limit check, the agent saves the original user input before model generation. A failed reply leaves the input searchable. Only a successful final answer produces an assistant event. SQLite stores each turn, its FTS entry, unscored status and pending history payload in one transaction. A database error propagates to the interface.

**Replay.** Each Command Center send gets a new request ID, including an intentional Resend. Discord supplies its message ID. A bridge without a stable delivery ID receives a fresh server-generated ID per request. Only clients reusing the same ID can deduplicate a transport retry. IDs are scoped to the account, companion, channel and audience, with distinct user and assistant events. A completed chat retry returns stored text without running tools again. A failed attempt can retry generation. This cannot guarantee exactly-once external tool side effects when a process exits during generation.

**Recovery.** Recent JSON history is replaced atomically. A last-session watermark prevents duplicates if acknowledgment is interrupted. Startup and subsequent appends replay pending rows in ID order and clear the temporary payload after success. Pending payloads may include attachment data. Protect the SQLite files and backups as carefully as conversation files. Existing rows keep their original IDs and have no retroactive replay key.

**Search:** `SessionIndex.search(query, limit)` runs an FTS5 `MATCH` query with `snippet()` highlighting. Returns a list of dicts with platform, timestamp, display_name, role, and a highlighted snippet. Chat tools supply companion, permitted account IDs and audience before ranking. Administrative queries can still inspect the full archive.

**WAL mode:** enabled on first `_ensure_ready()` call. Allows concurrent reads (backfill task) alongside writes (importance scoring).

### The importance column

Added by migration `_MIGRATE_IMPORTANCE_STMTS`. Sentinel value `-1.0` means "not yet scored by the curator". Values range 0.0–1.0 after scoring.

| Value | Meaning |
|---|---|
| `-1.0` | Unscored (default) |
| `0.0` | Pure filler |
| `0.3` | Mild context |
| `0.6` | Notable |
| `1.0` | Pivotal |

The `importance` column drives what gets included in consolidation transcripts (above threshold) and what the vector index can filter on (`importance_threshold` in `semantic_search`). `consolidated_at` and `consolidation_run_id` make consolidation idempotent: a high-importance turn is only considered for `MEMORY.md` once unless explicitly reset.

### Configuration

| Env var | Default | Description |
|---|---|---|
| `IMPORTANCE_THRESHOLD` | `0.4` | Min score for a turn to appear in consolidation transcript |
| `IMPORTANCE_SCORE_BATCH_SIZE` | `20` | Turns per curator API call |

### Testing

```bash
# Check schema
sqlite3 data/memory/sessions.db "PRAGMA table_info(sessions);"

# Score distribution
sqlite3 data/memory/sessions.db "
SELECT 
  COUNT(*) as total,
  COUNT(CASE WHEN importance = -1.0 THEN 1 END) as unscored,
  COUNT(CASE WHEN importance >= 0.6 THEN 1 END) as high_importance,
  ROUND(AVG(CASE WHEN importance != -1.0 THEN importance END), 2) as avg_score
FROM sessions;
"

# Highest-importance turns
sqlite3 data/memory/sessions.db "
SELECT importance, display_name, substr(content, 1, 80)
FROM sessions
WHERE importance >= 0.9
ORDER BY importance DESC
LIMIT 10;
"

# Test FTS5 search
sqlite3 data/memory/sessions.db "
SELECT s.display_name, s.platform, s.timestamp,
       snippet(sessions_fts, 0, '[', ']', '...', 15) AS match
FROM sessions_fts
JOIN sessions s ON s.id = sessions_fts.rowid
WHERE sessions_fts MATCH 'mesh body'
LIMIT 5;
"

# Inspect retry delays without running another curator.
sqlite3 data/memory/sessions.db "
SELECT COUNT(*) AS waiting, datetime(MIN(score_after), 'unixepoch') AS next_retry
FROM sessions WHERE importance = -1 AND score_after > unixepoch();
"
```

---

## Layer 4 — Vector Memory (ChromaDB)

### What it stores

Dense vector embeddings of all conversation turns, stored in ChromaDB at:
```
data/memory/chroma/
```

One collection per canonical `person_id`, named `mem_{safe_person_id}`. Document ID = `str(session_id)` from SQLite (stable, never reused). Metadata per document: `user_id`, `channel_id`, `platform`, `role`, `timestamp`, `display_name`, `importance`.

Embedding model: ONNXMiniLM-L6-v2 (bundled with ChromaDB — no PyTorch or sentence-transformers required). Model cached at `~/.cache/chroma/onnx_models/`. Downloaded once on first use (~80 MB).

### How it works

**Write path:** After the SQLite commit, `FileMemoryStore.append_turn()` schedules vector indexing. Calls `VectorMemoryStore.add_turn(person_id, session_id, content, metadata)`. All ChromaDB calls run in `asyncio.get_event_loop().run_in_executor(None, …)` — ChromaDB is synchronous; executor prevents event-loop blocking.

**Startup backfill:** `_backfill_vector_store()` in `main.py` fires as a fire-and-forget task. Reads all `sessions.db` rows in batches of 100, calls `VectorMemoryStore.add_turn()` for rows not yet in ChromaDB (checked via `has_document()`), sleeps 100ms between batches. Safe to re-run — idempotent by doc ID.

**Query path:** `VectorMemoryStore.semantic_search(person_id, query, n_results, importance_threshold)` calls `collection.query()` with optional `where={"importance": {"$gte": threshold}}` filter. Returns a list of dicts with `content`, `metadata`, and `distance`.

**Reasoning pass:** `SemanticRecallAgent.recall()` calls `semantic_search()` then passes raw results through a `create_simple()` call that filters noise and explains which results are actually relevant. Falls back to raw results if reasoning fails.

### Configuration

| Env var | Default | Description |
|---|---|---|
| `MEMORY_DIR` | `./data/memory` | Base dir for both `sessions.db` and `chroma/` |
| `IMPORTANCE_THRESHOLD` | `0.4` | Default threshold for `semantic_search` when called via tool |

Supporting agent model for semantic recall (in `data/agent_config.json`):
```json
{
  "supporting_agents": {
    "semantic_recall": { "model_provider": "anthropic", "model_name": "claude-sonnet-4-6" }
  }
}
```

### Testing

```bash
# Verify ChromaDB directory exists and has collections
ls -lh data/memory/chroma/
sqlite3 data/memory/chroma/chroma.sqlite3 "SELECT name FROM collections;"

# Count documents per collection
sqlite3 data/memory/chroma/chroma.sqlite3 "
SELECT c.name, COUNT(e.id) as docs
FROM collections c
LEFT JOIN embeddings e ON c.id = e.collection_id
GROUP BY c.id;
" 2>/dev/null || echo "embeddings table schema differs — check ChromaDB version"

# Trigger a semantic_recall from a running Discord session
# Send the message: "Do you recall what we discussed about sim ownership?"
# The agent should call semantic_recall tool and the response will reference past conversations.

# Manual semantic search test
python3 -c "
import asyncio
from config.settings import load_settings
from memory.vector_store import VectorMemoryStore

async def main():
    settings = load_settings()
    vs = VectorMemoryStore(settings.memory_dir)
    results = await vs.semantic_search('openpalai-carissa::Pablo', 'mesh body options', n_results=3)
    for r in results:
        print(f'sim={r[\"distance\"]:.3f}  {r[\"metadata\"][\"display_name\"]}')
        print(f'  {r[\"content\"][:100]}')
        print()

asyncio.run(main())
"
```

---

## Layer 5 — Situational Library

### What it stores

Markdown files in `data/library/` with front-matter metadata. Each file is a **library module** — a reference document with optional always-on injection and platform filtering.

```markdown
---
id: sl_gorean_rp
title: Gorean Roleplay Setting
description: Reference guide for Gor-based RP in SL
always_on: false
platforms: ["sl"]
tags: ["roleplay", "gor"]
---

# Gorean Roleplay
Full reference content here...
```

### Front-matter fields

| Field | Type | Description |
|---|---|---|
| `id` | string | Unique identifier — used in `library_lookup` calls |
| `title` | string | Human-readable name |
| `description` | string | One-line summary — used for keyword search and list display |
| `always_on` | bool | If `true`, injected into Block 2 on every message for this platform |
| `platforms` | list | `["sl"]`, `["discord"]`, or `["sl", "discord"]` — empty = all platforms |
| `tags` | list | Keywords for search |

### How it works

**Always-on injection:** on every `AgentCore.handle_message()`, `LibraryStore.get_always_on(platform)` returns modules where `always_on=true` and `platform in module.platforms` (or platforms is empty). The combined content is capped at `library_always_on_cap` chars (default 4,000) and injected as **Block 2** — uncached, so Block 0's cache stays stable.

**On-demand lookup:** the agent calls the `library_lookup` tool with a query or a specific `module_id`. The tool delegates to `LibrarianAgent.find_relevant()`, which:
1. Runs `LibraryStore.search(query)` for keyword candidates
2. Calls `create_simple()` with the candidate list + context summary
3. Returns the modules the librarian deems relevant, with reasoning

**Direct retrieval:** `library_lookup` with a `module_id` calls `LibrarianAgent.get_module()` → `LibraryStore.get_by_id()` for direct, no-reasoning retrieval.

**`library_list`:** the agent can also list all available modules (metadata only) to discover what's available before a lookup.

### Configuration

| Env var | Default | Description |
|---|---|---|
| `LIBRARY_DIR` | `./data/library` | Directory containing `*.md` module files |
| `LIBRARY_ALWAYS_ON_CAP` | `4000` | Max chars of always-on content injected per message |

Supporting agent model for librarian (in `data/agent_config.json`):
```json
{
  "supporting_agents": {
    "librarian": { "model_provider": "anthropic", "model_name": "claude-haiku-4-5-20251001" }
  }
}
```

### Creating modules

**Via wizard:** navigate to `http://localhost:8080/setup` → the wizard does not yet have a dedicated Library tab. Use the API directly for now.

**Via API:**
```bash
# Create a new module
curl -s -X POST http://localhost:8080/setup/library \
  -H 'Content-Type: application/json' \
  -d '{
    "filename": "my_rp_rules.md",
    "content": "---\nid: my_rp_rules\ntitle: RP Rules\ndescription: House rules for roleplay\nalways_on: true\nplatforms: [\"sl\"]\ntags: [\"roleplay\", \"rules\"]\n---\n\n# Roleplay Rules\nContent here..."
  }'

# List all modules
curl -s http://localhost:8080/setup/library | python3 -m json.tool

# Get a specific module
curl -s http://localhost:8080/setup/library/my_rp_rules | python3 -m json.tool

# Delete a module
curl -s -X DELETE http://localhost:8080/setup/library/my_rp_rules
```

**Direct file creation:**
```bash
cat > data/library/my_rp_rules.md << 'EOF'
---
id: my_rp_rules
title: Roleplay Rules
description: House rules for roleplay sessions
always_on: false
platforms: ["sl"]
tags: ["roleplay", "rules"]
---

# House Rules
...content...
EOF
```

### Testing

```bash
# List loaded modules
python3 -c "
from memory.library_store import LibraryStore
store = LibraryStore('data/library')
for m in store.list_modules():
    print(f'{m[\"id\"]:30s} always_on={m[\"always_on\"]}  {m[\"description\"][:50]}')
"

# Test always-on injection for SL
python3 -c "
from memory.library_store import LibraryStore
store = LibraryStore('data/library')
mods = store.get_always_on('sl')
print(f'Always-on for SL: {len(mods)} module(s)')
for m in mods:
    print(f'  {m.id}: {m.char_count} chars')
"

# Test keyword search
python3 -c "
from memory.library_store import LibraryStore
store = LibraryStore('data/library')
results = store.search('roleplay', limit=3)
for r in results:
    print(r.id, r.title)
"

# Verify Block 2 injection during SL message (check debug panel)
# Navigate to http://localhost:8080/debug → Prompts tab → select a user
# Look for 'library_context_chars' in the metadata section
```

---

## Layer 6 — Identity Map (PersonMap)

### What it stores

`data/person_map.json` links platform-specific storage IDs to one canonical person. The canonical owner identity is the setup wizard's **Command Center Name**.

```json
{
  "Pablo": [
    "command_user_<browser-id>",
    "discord_<snowflake>",
    "sl_<uuid>"
  ]
}
```

Command Center browser IDs (`command_user_*`) resolve to the canonical owner automatically. SL/OpenSim and Discord identities are keyed by stable platform IDs (`sl_<uuid>` and `discord_<id>`). Automatic linking requires a matching OWNER_SL_UUID or OWNER_DISCORD_ID. OWNER_SL_NAME and OWNER_DISCORD_NAME are optional forms of address for linked owner accounts. An account-specific preference takes precedence. Names cannot establish ownership. Existing links remain intact, including links created by older name matching. Review them before relying on cross-platform privacy.

Open **Debug → Memory Pipeline → Owner accounts**, enter the same archive token and select **Load accounts**. Review the ID and turn count across companions. Save a preferred name to apply it on the next message. Clear it to restore the configured or most recently observed name. Saving a name never changes account links.

The neighboring person_map.names.json file stores the preferred name and up to 20 recent distinct display names per account. Archived turns retain their original speaker. Use **Preview link** or **Preview unlink** to inspect the platform ID, current identity, affected accounts and dates by companion. Confirm a transfer from another person separately. Previews expire after five minutes and become invalid if the account history changes. Finish any active chats or consolidation before confirming.

**Back up `person_map.links.json` alongside `person_map.json` and `person_map.names.json`.** The links file holds manual overrides and the active memory directories. Removing it can restore old automatic links and mixed context. A manual unlink keeps the account independent even when its ID remains configured. To reverse a transfer, unlink it from the owner first. It becomes independent and is not automatically returned to the former person.

When an account leaves a person, OpenPalAI starts fresh summaries, conversation history and short-term context for that group and the departing account. Old files are preserved on disk and SQLite turns keep their original account IDs. The revised group uses user-authored archive sources for recall and automatic consolidation, since an assistant reply can quote someone else. This restriction also applies to future archived replies until source tracking is available. The viewer labels excluded scored replies **Withheld**. Old summaries are not automatically rebuilt.

### Recall boundaries and upgrade behavior

Private Command Center chats, Discord DMs and direct Second Life IMs can recall private turns for the same companion and linked accounts. The bundled SL bridge clients use channel 42 for IM replies. Set a unique SL_BRIDGE_SECRET on the server and client to enable private bridge recall. Public channel 0, unrecognized clients and bridges without a configured secret cannot access private conversation memory. The bridge reply format is unchanged.

Discord guild conversations and Command Center groups use their own history, memory and note files per account, companion and room. Searches use the same room and speaker. Only private exchanges generate cross-platform short-term summaries or enter automatic private consolidation. The Debug Center labels scored shared and unknown turns **Withheld**. The companion's identity user.md is included only for private owner chats. Keep agent.md, soul.md, shared library entries and general companion instructions suitable for all audiences.

On upgrade, the sessions database gains an audience column. Existing Command Center command_chat_ rows are recognizable as private. Older rows without reliable visibility remain available in the archive viewer, outside chat recall. Startup backfill can add the corresponding audience to existing vectors. Semantic recall checks current account IDs, companion and audience in each applicable collection, including pre-link collections. Duplicate session IDs occupy one result.

Existing curated profiles remain private. Review older MEMORY.md and USER.md files manually if they contain mixed material. Shared conversations start fresh. Old group transcript files and unscoped short-term summaries stay on disk and are excluded from new prompts. Older shared sessions therefore do not automatically resume after upgrade.

This identity map is used for curated memory paths, STM cross-platform bridging, vector namespaces, and consolidation targets.

---

## Layer 7 — Short-Term Memory Bridge (STM)

### What it stores

Rolling window of 10 exchange summaries per `user_id`, stored at:
```
data/memory/agents/{agent_id}/{account_key}/stm.private.json
```

Each entry is a 1–2 sentence third-person summary of one exchange, capped at 120 chars. Entries are generated by the main model via `create_simple()` as a fire-and-forget background task after each private reply.

### How it works

Only private conversations load STM from linked accounts into the dynamic prompt block. If the owner has both a Discord and SL account linked in `person_map.json`, a message from Discord will include the recent SL conversation summaries in the dynamic block — and vice versa.

The current conversation's own turns are already in the messages array. STM is not duplicated there.

```
## Recent Activity — DISCORD
User asked about mesh body options; agent recommended checking The Shops at Kukua.
---
User shared a screenshot of their avatar outfit; agent praised the color choices.
```

### Testing

```bash
# View current STM entries
cat data/memory/agents/<agent_id>/discord_<your_id>/stm.private.json | python3 -m json.tool

# Verify cross-platform injection
# 1. Send a message from Discord
# 2. Send a message from SL
# 3. Check the debug panel (Prompts tab) for the SL conversation
# 4. Block 3 should include "Recent Activity — DISCORD" with summaries of Discord exchanges
```

---

## Memory Consolidation Pipeline

### Overview

**Scoring** runs in a single background task. A new SQLite commit wakes the idle worker, which waits `SCORING_DELAY_SECONDS` (one second by default) to group nearby turns. It checks SQLite on startup and every five seconds while idle to recover missed notifications. Each round serves one batch of up to 20 turns per canonical person, starting with their oldest eligible account and companion. Other linked accounts share that slot. Failed or missing scores stay unscored with a retry time 60 seconds ahead in `score_after`. Restart preserves this delay. Cancellation before the score transaction commits leaves the batch available for replay. A model call can repeat after interruption.

Vector indexing and short-term summaries run independently. A late vector write checks SQLite for scores saved during embedding.

**Conversation context during scoring.** Each request uses one companion, platform account, channel, audience and history revision. This can produce smaller batches when conversations interleave. Numbered turns are the scoring targets. At a batch boundary or gap, the worker looks back up to three turns in the same conversation, including already scored turns. It includes at most 200 characters per neighbor and 1,200 additional characters across the request. The scorer sees earlier target turns directly. Unknown audiences receive no extra neighbors. After an account reassignment, assistant turns are kept separate from user updates.

The curator prompt treats assistant guesses as speculation. A short confirmation can therefore be scored against the user's earlier interview discussion. The score stays on the reporting turn. Context-only neighbors have no scoring IDs, and results outside the target set are discarded. Note generation still uses the eligible source rows.

**Note consolidation** checks the affected companion and linked person after qualifying scores commit. A separate loop checks pending private turns at startup and every minute, even when nobody sends a message. The six-hour recovery sweep also checks known people for interrupted writes.

Consolidation is driven by durable `sessions.db` rows, not by trimmed JSON conversation files. The JSON files are short working history; `sessions.db` is the source of truth for long-term memory graduation.

A batch is eligible at **15** qualifying private turns for the first memory or **30** thereafter. Smaller batches qualify when the oldest eligible message is **one hour** old, measured from its original timestamp. A single qualifying private user turn also triggers early review when the scoring worker records a score of **0.90 or higher**. A legacy score without a recorded scoring time, an assistant reply or a group message cannot trigger early review. The usual curator gate and writer validation still apply.

Each consolidation check allows eight gate and writer calls combined across all people and companions. Scoring runs separately. Busy targets rotate between checks. Unfinished rows stay pending in SQLite. For oversized turns the worker reuses completed fragments only while the inputs and memory snapshot match. Restarting discards partial results and retries the whole pending turn. Saved retry deadlines survive restart.

Explicit edits and automatic notes share a per-file lock within the server process. Model generation happens outside the lock. On commit, the writer merges the latest file and matches added entries ignoring case and whitespace differences. A pending recovery journal blocks explicit memory edits until replay or manual review. Similar wording can still produce distinct entries.

The full pipeline with `MemoryCuratorAgent` follows.

```
1. Select the next due batch for each person
        ↓
2. curator.score_turns(unscored)
   → batched curator calls, 20 turns per call
   → {"scores": [{"id": N, "score": 0.0–1.0}, ...]}
        ↓
3. session_index.finish_scoring(turns, scores, retry_at)
   → single WAL transaction
   vector_store.set_importance_batch(scores)
   → keeps Chroma metadata aligned with SQLite scores
        ↓
4. get_unconsolidated_high_importance_turns(user_ids, threshold)
   → durable transcript from sessions.db rows where consolidated_at = ''
        ↓
5. curator.should_consolidate(transcript, existing_memory)
   → lightweight gate: {"consolidate": true|false}
   → if skipped, marks source rows consolidated so they do not loop forever
        ↓
6. main model proposes add, reinforce or supersede with source IDs
        ↓
7. validate the batch, check targets again under the file lock and update MEMORY.md
8. save timestamped audit trail and consolidation_runs.jsonl with source session IDs
9. mark source rows with consolidated_at + consolidation_run_id
10. trim conversation files to 10 turns each
```

### Current facts and corrections

The writer receives the companion’s current `MEMORY.md` entries, a bounded transcript and the allowed session IDs with speaker roles. Each entry has an ID derived from its text. Reordering entries leaves IDs stable. Editing the text changes its ID. A legacy flat file is available only to the default companion.

| Proposal | Required evidence | Result |
|---|---|---|
| Add | New text and source IDs | Appends a fact. An exact match becomes reinforcement. |
| Reinforce | Existing entry ID and source IDs | Records fresh evidence and keeps one active copy. |
| Supersede | Existing entry ID, replacement text and source IDs including a user turn | Replaces the active fact. The dated audit note preserves the earlier wording and cites the correction. |

The model must return a JSON object with a `changes` array. An empty array records **No supported change**. Malformed JSON, unknown IDs, conflicting proposals and unsafe text defer the entire batch. The writer cannot target another batch's turns or modify `USER.md`. A concurrent edit that removes or changes a target invalidates the proposal. Each proposed entry must fit the 2,000-character memory prompt budget.

Open **Debug Center → Memory Pipeline → Total turns** and select a processed source to read its dated audit note. The manifest also records actions, entry IDs and source IDs. Prepared updates replay from the journal without another model call. Validation checks structure and attribution. The model still decides whether the cited statements support a correction or describe the same fact.

### Configuration

| Env var | Default | Description |
|---|---|---|
| `IMPORTANCE_THRESHOLD` | `0.4` | Min score for transcript inclusion |
| `IMPORTANCE_SCORE_BATCH_SIZE` | `20` | Turns per curator call, clamped to 1–20 |
| `SCORING_DELAY_SECONDS` | `1` | Delay after an idle wake, clamped to 0–60 seconds |

The timer and eligibility defaults live in `memory/consolidator.py`.

Supporting agents for consolidation (in `data/agent_config.json`):
```json
{
  "supporting_agents": {
    "memory_curator": { "model_provider": "anthropic", "model_name": "claude-haiku-4-5-20251001" }
  }
}
```

### Testing

```bash
# Check last consolidation time
python3 -c "
import time
from pathlib import Path
p = Path('data/memory/.last_consolidation')
if p.exists():
    t = float(p.read_text())
    elapsed = time.time() - t
    print(f'Last: {time.ctime(t)}')
    print(f'Elapsed: {elapsed/3600:.1f}h')
else:
    print('Never consolidated')
"

# Manually reset the timer to trigger consolidation on next startup
rm data/memory/.last_consolidation

# Watch consolidation logs (filter out noise)
./run.sh 2>&1 | grep -E "(consolidat|scored|curator|importance)"

# Verify results
cat data/memory/agents/{agent_id}/{CommandCenterName}/MEMORY.md
ls data/notes/{agent_id}/{CommandCenterName}/

# Test the curator gate: force all scores to 0.1 and re-run
# (consolidation should be skipped as nothing meets threshold)
sqlite3 data/memory/sessions.db "UPDATE sessions SET importance = 0.1;"
rm data/memory/.last_consolidation
# → restart; curator.should_consolidate() should return False and log "Curator gate: skipping"
```

---

## Supporting Agent Models

Each background agent uses its own `ModelAdapter`. Configure via the wizard Step 7 ("Agents") or directly in `data/agent_config.json`:

```json
{
  "supporting_agents": {
    "memory_curator": {
      "model_provider": "anthropic",
      "model_name": "claude-haiku-4-5-20251001"
    },
    "librarian": {
      "model_provider": "anthropic",
      "model_name": "claude-haiku-4-5-20251001"
    },
    "semantic_recall": {
      "model_provider": "anthropic",
      "model_name": "claude-sonnet-4-6"
    }
  }
}
```

### Model scheduling and call budget

A specialist with no provider override uses the global provider. An empty model name selects the configured default for the chosen provider. Companion overrides apply to chat. The probe, STM and note writer use the global adapter. Choose a local provider for each role that should stay on-device.

| Work | Adapter | Calls | Failure behavior |
|---|---|---|---|
| Chat and tools | Companion override or global | 1–6 per message entering the tool loop | Reports failure and retains accepted input |
| Optional proactive probe | Global | 0–1 per message | Continues without extra context |
| Private STM | Global | 0–1 after a successful reply | Skips this best-effort summary |
| Importance | `memory_curator` | 1 per batch of up to 20 turns | Missing scores remain pending for at least 60 seconds |
| Consolidation | `memory_curator` gate and global writer | 1 gate per transcript part and 1 writer per part if approved | Gate parse errors allow writing. Interruption or cooldown defers the batch. Failed writes leave sources pending |
| Semantic recall | `semantic_recall` | 1 per tool lookup with candidates | Returns only the already authorized raw candidates |
| Library | `librarian` | 1 per keyword lookup with hits, 0 for direct reads | Returns up to three keyword hits |

### Private follow-ups

Try “My exhibition ends on June 4, 2030. Ask how it went the next time we talk about the exhibition after June 5.” The companion can use the `follow_up` tool to add a short topic with a future date. Date-only values begin at midnight UTC. Precise timestamps require an explicit offset. The model decides when to call the tool. It can list the first 20 open topics in due order, resolve an answered topic or dismiss a cancelled or unwanted one. An identical topic and date cannot reopen a closed record.

Adaptive and Always check for due follow-ups locally on incoming private messages. The check uses matching topic words of four or more characters or an English catch-up cue such as “Let's catch up.” It adds at most one topic to the model's context. Off suppresses automatic checks. No scheduler runs and no message is sent on the due date. The same companion can follow up in a linked private chat. A change to the person's memory revision isolates earlier topics.

In the owner-authenticated Debug Center archive, **Private follow-ups** shows up to 50 topics for the selected person and companion, independent of the turn filters. **Offered to model** means a reply was recorded with the topic in context. The model may have chosen to leave it out of the reply. It remains open until resolved or dismissed, but is automatically offered only once. A five-minute reservation prevents concurrent chats from presenting it together and expires after an interrupted reply. Reset Memory removes the `followups` table with the rest of `sessions.db`.

### Proactive recall

In **Debug Center → Memory Pipeline**, choose a mode and enter the owner token to save it for all companions. Changes apply immediately and update `PROACTIVE_RECALL` in the configured environment file. An externally supplied environment variable takes precedence on startup.

- **Adaptive** (default) checks questions with question marks and common English references to prior conversations. Other messages skip the probe.
- **Always** checks each eligible text message. Legacy `true` selects this mode.
- **Off** disables automatic checks. Legacy `false` selects this mode. Explicit memory tools remain available.

A check sends the global adapter up to four recent turns from the same conversation (last 300 text characters each) and the first 400 characters of the current message. The probe can use that context to resolve questions such as “How did it go last time?” If the topic is unclear, it is instructed to skip search.

A search uses the existing account, audience and companion filters and excludes the current user event. Up to five primary matches and nearby context supply at most 2,000 characters of historical evidence for this reply. Empty searches and probe failures leave the message unchanged. The archive and recent conversation files retain the original user input.

For a successful private exchange without tools or a probe, expect one chat call and one STM call. The two saved turns may share a scoring batch or land in separate batches. Scoring and consolidation run outside the exchange. At INFO level, sum `calls` by random `turn` in `core.model_scheduler` logs to count requests attributed to an exchange, including its STM task. Independent batches use `turn=-`. Each record reports provider, model, task, scheduler wait and inference duration in milliseconds, and outcome. These timings exclude specialist lock waits and retrieval. No prompt or platform identifier is included in these records.

Limits apply per endpoint in one server process. Hosted endpoints allow three requests with at most one background request. Ollama and LM Studio allow one. Chat, probes and on-demand tools take priority over queued background work. On a shared local endpoint, they cancel the in-flight background inference request. A local server may continue computing after its client disconnects. Busy conversations can delay scoring and skip STM summaries.

Probe and tool reasoning have 15 seconds of inference time. Background calls have 90 seconds. Chat uses the client timeout. SDK automatic retries are disabled. HTTP 429 starts a shared cooldown of 60 seconds unless the provider specifies a delay. HTTP 503 with a retry header also starts a cooldown. The scheduler accepts `retry-after-ms`, seconds or an HTTP date. Requests during cooldown fail immediately without contacting the endpoint. SQLite retains scoring and note retry deadlines across restart. The in-process provider cooldown ends on restart.

---

## Environment Variables Reference

| Variable | Default | Description |
|---|---|---|
| `PROACTIVE_RECALL` | `adaptive` | Automatic checks for questions and memory cues. Also accepts `always` and `off`. |
| `DEBUG_OWNER_TOKEN` | unset | Required for the archive viewer, mode changes, account tools and full reset |
| `SCORING_DELAY_SECONDS` | `1` | Idle batching delay in seconds (0–60) |
| `MEMORY_MAX_HISTORY` | `20` | Max turns per conversation file |
| `MEMORY_DIR` | `./data/memory` | Root dir for all memory files |
| `NOTES_DIR` | `./data/notes` | Root dir for consolidation audit trail |
| `LIBRARY_DIR` | `./data/library` | Library module directory |
| `LIBRARY_ALWAYS_ON_CAP` | `4000` | Max chars of always-on library content per message |
| `IMPORTANCE_THRESHOLD` | `0.4` | Min score for consolidation transcript inclusion |
| `IMPORTANCE_SCORE_BATCH_SIZE` | `20` | Turns per curator scoring batch |

---

## M5b sandbox verification

Run `python -m scripts.check_memory_session` from the repository root with project dependencies installed. The script creates temporary configuration, storage and owner credentials, then starts three separate Python processes against that storage. The default run makes no provider calls. It uses the actual chat and bridge routes in process with scripted model responses. Each phase fails on a missing assertion. The temporary directory is removed at exit.

The run against `cc4ef78` used Python 3.12.14, SQLite 3.53.1, aiosqlite 0.22.1, FastAPI 0.141.1, HTTPX 0.29.0, python-multipart 0.0.32, Pydantic 2.14.4 and discord.py 2.7.1.

| Surface | Verified with synthetic inputs |
|---|---|
| Command Center | A tool call saved Oak Street. After restart, the history endpoint returned the original exchange and a fresh conversation saw the saved fact. A replacement tool call changed it to Pine Street. After another restart, “Where should a friend mail my birthday card?” produced a prompt with only Pine Street in curated memory and both dated sources in retrieval. Neither the two-companion group nor the other companion received the addresses. |
| Debug Center | The authenticated archive returned the three original user messages and estimated chat input peaks of 2,112, 2,135 and 2,176 tokens for save, correction and recall. The exchanges used two, two and one main chat calls respectively. |
| Discord | The message handler received simulated events. A linked DM saw the correction. A guild mention and an unrelated DM with the same name received neither address. The 4,100-character reply arrived intact across chunks of at most 2,000 characters. |
| Second Life | Authenticated LSL and Lua channel 42 payloads kept the same identity across a display-name change. Channel 0 withheld the private facts. The bridge capped 4,500 characters and six queued actions at 4,000 and five. The synthetic region appeared in context and stayed out of user-authored rows and the saved note. |

**Reading the measurements.** Open Debug Center → Memory Pipeline, choose the companion and person, then open Total turns with the owner token. Select a reply and inspect Peak input and the context chart. A tilde marks estimates. Enter the model's context capacity to see input as a fraction of that window. Peak input covers the largest main chat request for the reply. It excludes separate probe and background calls. These measurements used the default 20-turn recent history setting and Adaptive recall. Each phase used a new conversation, so the three peaks are not a growth curve for one long chat.

**What remains unverified.** The script controls tool calls and the probe query. It uses keyword search, skips STM generation and runs without background workers. The [offline replay](MEMORY_REPLAY.md) separately exercises simulated vector matches. No browser rendering, live Discord connection, in-world Second Life delivery or live model answer was verified here.

A loopback HTTP fixture verified the optional adapter request with openai 3.76.1, including the corrected system context and both historical sources. The fixture returned a scripted answer.

For a local answer check, start Ollama on loopback port 11434 and run `python -m scripts.check_memory_session --ollama MODEL_NAME` with an installed local model. Only the final synthetic question and assembled context go through the local adapter. The script prints the answer and checks for Pine without Oak. Review the wording manually if it mentions both addresses. This check tests answer selection with the supplied evidence. Independent model decisions to save, edit and search still need a real chat.

## Full Test Checklist

### Startup verification

```bash
./run.sh 2>&1 | grep -E "(INFO|WARNING|ERROR)" | grep -v "PyNaCl\|davey"
```

Expected on first run:
- `SessionIndex: migrating sessions.db to add importance column` (once, then gone)
- `Script patch on startup: {'lsl': 'ok', 'lua': 'ok'}`
- `Person map loaded: N person(s) linked`
- `Running scheduled memory consolidation...` (if overdue)
- `Curator scored N/N turns for ...` (if unscored turns exist)
- No `ERROR` lines

### Hybrid search (session_search and proactive recall)

Both paths combine SQLite FTS5 and ChromaDB using reciprocal rank fusion. Each source ID receives at most one contribution per ranking, weighted by 1 / (60 + rank). Vector results must have cosine distance at most 0.45. A two-second timeout or missing vector store leaves keyword search available. These are initial defaults for evaluation with local models.

SQLite checks companion, audience, permitted accounts and speaker restrictions before returning evidence. The search uses SQLite text even for vector-only matches. Only selected hits can contribute one adjacent turn per side within ten minutes in the same account, channel, platform and conversation revision. Rows without a revision cannot supply neighbors. The 2,000-character budget includes source IDs, dates and speaker labels. The explicit semantic recall tool retains its separate reasoning pass.

Send from Discord: "Do you remember what we talked about last week regarding sim ownership?"

Expected: the agent calls `session_search` with relevant keywords and returns timestamped snippets.

### Semantic recall (semantic_recall tool)

Send: "Recall our past conversations about building projects by meaning, not just keywords."

Expected: the agent calls `semantic_recall`, results reference turns with `sim:N.NN` score, the reasoning pass filters noise.

Verify ChromaDB was populated:
```bash
ls -lh data/memory/chroma/
```

### Importance scoring

```bash
sqlite3 data/memory/sessions.db "
SELECT 
  COUNT(*) as total,
  COUNT(CASE WHEN importance = -1.0 THEN 1 END) as unscored,
  COUNT(CASE WHEN importance >= 0.6 THEN 1 END) as high_importance
FROM sessions;"
```

All turns should have `importance != -1.0` after the first consolidation cycle.

### Library module

1. Create a test module:
```bash
curl -s -X POST http://localhost:8080/setup/library \
  -H 'Content-Type: application/json' \
  -d '{"filename":"test_module.md","content":"---\nid: test_module\ntitle: Test Module\ndescription: A test reference module\nalways_on: false\nplatforms: []\ntags: [\"test\"]\n---\n\n# Test Content\nThis is a test library module."}'
```

2. Ask the agent: "Can you look up the test module in the library?"

Expected: agent calls `library_list` to discover the module, then `library_lookup` with `module_id: test_module` to retrieve it.

3. Enable always-on and verify Block 2 injection:

Edit the file to set `always_on: true`, then check the debug panel (Prompts tab) — a Block 2 section with the library content should appear.

### Consolidation end-to-end

1. Delete `.last_consolidation` to force an immediate run on next startup
2. In the Debug Center, check for a pending batch that qualifies by count, age or a high-priority user turn.
3. Restart the server
4. Watch logs: scoring → gate check → note writing → trim
5. Verify `data/memory/agents/{agent_id}/{CommandCenterName}/MEMORY.md` was updated
6. Verify `data/notes/{agent_id}/{CommandCenterName}/memories_*.md` and `consolidation_runs.jsonl` exist
7. Verify conversation files were trimmed to 10 turns

### Curated memory write (memory tool)

Send from Discord: "Please remember that I prefer verbose technical explanations."

Expected: agent calls `memory` tool with `action: add, store: user, text: Prefers verbose technical explanations`.

Verify: `cat data/memory/agents/{agent_id}/{CommandCenterName}/USER.md`

### Debug panel verification

Navigate to `http://localhost:8080/debug` → Prompts tab:
- Blocks 0, 2, 3 (if library active) should be visible
- `library_context_chars` shows always-on injection size
- `block2_chars` / `has_block2` confirm library injection

---

## Data Flow Diagram

```
                    incoming message
                          │
              ┌───────────▼──────────────┐
              │      AgentCore           │
              │   handle_message()       │
              └───────────┬──────────────┘
                          │
          ┌───────────────┼──────────────────────┐
          │               │                      │
    FileMemoryStore  LibraryStore.         SensorStore
    get_history()    get_always_on()       get_changes()
          │               │                      │
          │         library_context        sensor context
          │               │                      │
          └───────────────▼──────────────────────┘
                          │
              ┌───────────▼──────────────────────────────┐
              │        build_system_prompt_blocks()       │
              │  Block 0: identity + MEMORY + USER        │ ← cached
              │  Block 2: always-on library (if any)      │ ← uncached
              │  Block 3: STM bridge + sensors            │ ← uncached
              └───────────┬──────────────────────────────┘
                          │
                    Claude API call
                     tool loop
                          │
                ┌─────────┴──────────┐
                │                    │
          tool_result           end_turn
                │                    │
           ToolRegistry          reply text
          dispatch()                 │
         ┌──┴──┬────┐               │
         │     │    │               │
     memory sl_action  library_lookup  semantic_recall
      tool   tool     → LibrarianAgent  → SemanticRecallAgent
                                            │
                                     VectorMemoryStore
                                     .semantic_search()
                                          │
                                   reasoning pass
                                   (SemanticRecallAgent)
                                          │
                                     formatted results

                          after reply
                          │
              ┌───────────▼──────────────────────────┐
              │  SQLite commit and history update    │
              │  Background work                     │
              │    → private STM summary             │
              │    → VectorMemoryStore.add_turn()    │
              │    → curator scoring on commit       │
              └──────────────────────────────────────┘

                   on eligibility
                          │
              ┌───────────▼──────────────────────────┐
              │      MemoryConsolidator               │
              │                                      │
              │  → filter to high-importance turns   │
              │  curator.should_consolidate() gate    │
              │  → main model: write notes            │
              │  → MEMORY.md (trimmed to cap)         │
              │  → memories_YYYYMMDDTHHMMSSZ.md       │
              │  → consolidation_runs.jsonl           │
              │  → trim conversation files to 10      │
              └──────────────────────────────────────┘
```

## Non technical explanation:

How OpenPalAI Remembers Things
Think of OpenPalAI's memory like a person who keeps a diary, a filing cabinet, a sticky-note board, and a research library — all working together.

1. 📝 Short-Term Memory — "What we were just talking about"
Every conversation is saved turn-by-turn, like a chat log. OpenPalAI holds the last ~20 messages in her head while talking to you.

Example: You mention you're working on a sci-fi build in SL. Ten messages later you ask "how should I decorate it?" — she still knows it's sci-fi themed because it's in the recent scroll.

2. 🗂️ Long-Term Notes — "The important stuff she wrote down later"
After you've had 30+ exchanges, a background process reads the recent chats and writes a short personal journal entry: things that actually matter about you. These bullet points are what she loads every conversation so she always knows who you are.

Example after consolidation:

"Pablo loves dark cyberpunk aesthetics and hates anything 'too clean.'"
"He's building a Gorean RP sim in SL and is stressed about the timeline."
"He prefers blunt answers over gentle framing."
The next time you talk — even a week later — she already knows all of this.

3. 🔍 Full Archive + Keyword Search — "Let me look that up"
Everything ever said is stored in a searchable database. OpenPalAI has a tool called session_search she can invoke when you reference something specific from the past.

Example: You say "remember that thing I told you about my sister?" — she can search and pull up the exact exchange from three weeks ago.

4. 🧲 Meaning-Based Search — "What did we talk about that feels like this?"
The new ChromaDB layer goes beyond keyword matching. It understands meaning, so it can find relevant memories even when you use completely different words.

Example: You ask "have I ever mentioned feeling overwhelmed by the project?" — it finds turns where you said things like "I'm drowning in tasks" or "this is getting out of hand", even though "overwhelmed" never appeared.

5. ⭐ Importance Scoring — "What actually matters vs. filler"
A background mini-agent reads every message and scores it 0–1 for how important it is to remember long-term.

Score	Meaning	Example
0.0	Filler	"lol", "ok", "brb"
0.3	Mild preference	"I kinda like dark themes"
0.6	Notable	"I'm building a Gorean sim, it's my main project right now"
1.0	Pivotal	"My real name is Pablo, remember that" or "I had a rough day, my dad is sick"
Only high-scoring turns get promoted to the long-term notes. Small talk stays in the archive but doesn't clutter the notes.

6. 📚 Library Modules — "Reference sheets she can pull out"
You can create lore/reference documents (like a Gorean RP guide, or a fashion glossary) that OpenPalAI can look up on demand or keep always loaded for certain contexts.

Example: You set up a gorean_rp.md library module. When you start talking about RP dynamics, OpenPalAI automatically has the lore loaded and doesn't need you to explain it every session.

🔄 How It All Fits Together
When you send a message, OpenPalAI assembles her context like this:


[ Who she is + what she knows about you ]  ← long-term notes, always loaded
[ Sensor data: nearby avatars, location ]  ← SL only, real-time
[ Library modules if relevant ]            ← injected when useful
[ Recent conversation ]                    ← last 20 turns
→ Model generates reply
→ Background: score this turn, add to archive, maybe search for past context
The whole system is designed so she gradually gets better at knowing you without you having to repeat yourself — and without the conversation becoming one giant expensive blob of text.

## Technical Overview: OpenPalAI Memory System
Storage Backends
Layer	Backend	Location
Conversation history	JSON files	data/memory/{safe_uid}/{channel_id}.json
Curated notes	Markdown files	data/memory/{person_id}/MEMORY.md
Full-text search index	SQLite FTS5	data/memory/sessions.db
Semantic vectors	ChromaDB + ONNX	data/memory/chroma/
Explicit facts	JSON	data/memory/{safe_uid}/_facts.json
Library modules	Markdown + front-matter	data/library/*.md
Write Path (per turn)

AgentCore.handle_message()
  → FileMemoryStore.append_turn()
      → SessionIndex.record_event() → SQLite + FTS5 + pending history
      → VectorMemoryStore.add_turn() → background task
      → Atomic JSON history replacement → acknowledge pending rows
record_event() returns the SQLite rowid which becomes the ChromaDB doc ID — the two stores are permanently linked by that integer.

Importance Scoring Pipeline
Runs on commit and startup via MemoryCuratorAgent.


SessionIndex.get_unscored_turns(uid, limit=20, due=now)   → rows where importance = -1.0
MemoryCuratorAgent.score_turns(turns)
  → batches of 20, one create_simple() call per batch
  → prompt: "rate each turn 0.0–1.0, return JSON {scores: [{id, score}]}"
  → _extract_json() → re.search(r"\{.*\}", ..., DOTALL) for robustness
SessionIndex.finish_scoring(turns, scores, retry_at) → single WAL transaction
Scale: 0.0 filler → 0.3 mild → 0.6 notable → 1.0 pivotal.

Consolidation Gate + Pipeline

MemoryConsolidator._check_and_consolidate(person_id)
  1. Select eligible private SQLite rows for the linked person and companion
  2. Ask the curator gate to review the transcript against existing entries
  3. Request source-linked JSON changes from the main adapter
  4. Validate, merge under the file lock and journal the exact output
  5. Publish the audit and active memory, mark sources and trim recent history
System Prompt Assembly

build_system_prompt_blocks() → list[dict]  (passed to _run_tool_loop)

Block 0  cache_control: ephemeral   identity + platform_awareness + MEMORY.md + facts
Block 1  (no cache)                 sensor snapshot + locations (SL only)
Block 2  (no cache)                 always-on library modules (when present)
Block 0 is the prompt cache anchor. Blocks 1 and 2 vary per message and are never cached.

Multi-Agent Architecture
All three specialist agents extend SupportingAgent:

Own ModelAdapter (provider + model configurable per-agent in agent_config.json["supporting_agents"])
Own focused system prompt, no persona/memory/tools
Scoped asyncio.Lock prevents concurrent runs of the same agent instance
See Model scheduling and call budget for provider selection and request limits.
Key Design Decisions
WAL mode on sessions.db — allows concurrent readers during the startup backfill while the scoring worker writes importance scores
run_in_executor(None, ...) for all ChromaDB calls — it's a sync library; blocking calls on the event loop would stall all platforms
_extract_json() regex fallback — model sometimes wraps JSON in prose or fences despite the system prompt; re.search(r"\{.*\}", text, DOTALL) is the last-resort extractor
Batch importance writes — one SQLite connection for all score updates per batch to reduce contention with backfill
max_tokens=600 for curator scoring — 20 turns × ~23 chars of JSON output each exceeds the original 256 limit; truncated JSON causes silent score-drop fallbacks to {}
Doc ID = SQLite rowid — stable, autoincrement, never reused; keeps FTS5 and ChromaDB in sync without a secondary mapping table

---

## What's Next

### Library Wizard Tab
The library system is fully implemented but has no wizard UI. Modules are currently managed via the `POST /setup/library` API only. A dedicated tab in the wizard (after Step 7) would allow creating, editing, toggling `always_on`, and setting platform filters without curl commands.

### Importance Threshold in Wizard
`IMPORTANCE_THRESHOLD` (default `0.4`) is env-var-only. It should be exposed in wizard Step 7 alongside the supporting agent model config, so users can tune what makes it into consolidation transcripts without editing `.env`.

### Lua-Side Persistence for Echo Table
The `sent_replies` echo-suppression table in `lua/agent_companion.lua` is reset every viewer restart, which allows reflected IMs to slip through on reconnect. `SetPerAccountData()` / `GetPerAccountData()` (Cool VL Viewer Lua API) should be used to persist this table across sessions. Same applies to the streaming toggle state.

### Manual Identity-Link Editor
Runtime auto-linking handles Command Center browser IDs and configured owner SL/Discord IDs, but a small setup/debug editor for `person_map.json` would make identity repair explicit when platform display names change.
