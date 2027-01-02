# Memory System — Complete Reference

[Cross-platform memory policy](MEMORY_POLICY.md) defines the target access rules and source labels for all adapters.

This document covers every memory layer in the companion agent: what it stores, how it works, how to configure it, and how to test it.

---

## Reset Memory

**Permanent deletion for every person, platform and companion.** Use a single server per data directory. Check the configured memory and notes paths before confirming. The server removes all contents of both directories, including SQLite, FTS, sidecars, vectors, group chats, recent histories, STM, curated profiles, explicit notes, usage statistics, processing journals, retries, locations and avatars. It removes `person_map.json`, `person_map.names.json` and `person_map.links.json` in the active data directory. Manual links and preferred names must be set up again. Configured owner IDs may link again on the next chat.

Companion identity files, setup, environment settings and the library remain. This is application-level deletion. It cannot erase external platform history, provider records, browser copies, logs, other sandboxes or backups.

1. In Memory select **Reset Memory**, read the warning, enter the configured owner token and type `RESET MEMORY`.
2. The server saves a pending reset marker, stops accepting connections and drains workers. The replacement process erases data before opening any stores. A scheduled reset is irreversible from the UI. Closing the browser leaves it scheduled.
3. Wait for the matching restart confirmation. Reload other open clients to discard stale chat displays. If the restart fails, check server output. A deletion failure keeps `.pending-memory-reset.json` in the data directory and blocks normal startup. Correct permissions or restore the original configured paths and restart to retry. Never point reset at a shared folder.

## Inspect archived turns

Set `DEBUG_OWNER_TOKEN` in your local `.env` to a unique random value and restart OpenPalAI. Generate a value locally with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. Leave the setting blank to disable the archive API. The token protects the archive and owner account endpoints. Keep the existing Memory and setup services private. Use localhost or a trusted HTTPS connection.

1. Open `/memory` and select **Memory Pipeline**, the companion and the person.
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

## Message Board

The board is shared across companions. The `message_board` tool and automatic
discussion context are limited to private Community Center chats. Each companion
gets activity flags for up to six topics, including new threads, unread counts,
@mentions, participation and resolution. A full tool read marks that version of
the post seen for that companion. Previews leave it unread. Edits make it
unread again for other readers. These indicators do not contain post text.

When proactive recall is enabled and the archive is available, requests that
qualify for recall can include up to three related excerpts, with post IDs,
thread IDs, author identifiers, dates and any curated notes. The board uses
its own cosine collection in Chroma and falls back to keyword matching.
Every match is checked against the current SQLite revision. Board evidence
marks the resulting chat reply as home-only under the existing memory policy.
Disabling proactive recall leaves activity indicators and explicit tools
available. Disabling `tools.message_board` also removes those and prevents
scheduled participation for that companion.

The **board-memory** job checks for changes every 30 seconds after completing
each batch. It indexes existing and new text in overlapping chunks. Images
and reactions are excluded. The configured memory curator receives bounded
excerpts from the opening post and up to twelve recent replies, at most four
threads per batch. This can incur provider charges independently of chat or
initiative. It may return up to four observations with source post IDs, or
none. Check Brain for job status. Failures are logged and retried.

Digests and read state live with the board in `board/board.sqlite`. New replies,
edits and deletions invalidate the thread digest in the same transaction.
The next indexing batch replaces or purges obsolete vectors. A missing vector
collection is rebuilt from retained posts at startup. A chat memory reset
retains board data. Deleting a post does not rewrite previously delivered chat
messages, backups, provider records or independently saved personal notes.

## Private companion journal

The `journal` tool is enabled by default in private chats for registered companions with an explicit
agent ID. In **Setup → Step 4 → Community Center → Private journal**, clear **Enable private journal** for the
selected companion and save to disable access without deleting entries. This sets
`tools.journal` to `false`. The same companion uses one journal across people and
platforms. The runtime selects the journal from the active companion ID.
Reusing that ID also reuses its journal.

Example tool inputs (replace the placeholder with an ID from create or list)

```json
{"action":"create","text":"I want to revisit the garden idea.","markers":["favorite","idea"]}
{"action":"list","markers":["idea"],"query":"garden","sort":"updated","limit":5}
{"action":"read","id":"<id>"}
{"action":"edit","id":"<id>","markers":["important"]}
{"action":"delete","id":"<id>"}
```

List returns 160-character previews, UTC timestamps and a nullable `next_offset`.
Pass it as `offset` with the same filters for another page. Sort by `newest`
(default), `oldest` or most recently `updated`. Creation date filters use
`since` (inclusive) and `before` (exclusive) in YYYY-MM-DD format.
Edits preserve omitted fields. An empty marker list clears bookmarks.

Each companion has a separate plaintext SQLite file under
`OPENPALAI_DATA_DIR/journals/` named by its hex-encoded UTF-8 ID. Protect
this directory and its backups. Entries stay outside session search, vector
memory and consolidation. Journal calls and results go to the configured model
and intermediate turns are omitted from the debug exchange. The model receives
instructions to keep entries private, but a participant could influence it.
Final chat replies remain visible and stored as usual. Avoid storing secrets.

## Persona memory and group chat follow-up

See [Personas and User Profiles](data/library/personas.md) for the user and agent guide.
Community Center direct chat applies a successful persona switch at the next turn.
The browser reloads the destination history. The direct `/persona` command bypasses storage. Model-directed requests follow the source role’s input retention policy.
Shared turns retain the agent ID. Isolated turns use the scope
`{agent_id}__persona__{persona_id}`. Excluded turns bypass memory reads and writes.
Profile IDs identify roles within that scope and do not create a separate memory boundary.

**Open limitation for future work** — Group chat uses one transcript for all participants.
An isolated reply could enter another companion’s prompt and archive. An excluded
reply could persist in group history. The group endpoint therefore rejects any group
with a non-shared default persona, and the switch tool is unavailable in groups.

Before enabling private group personas, define which participants can see each turn,
how that visibility survives replay, and whether a reply derived from a private turn
can be saved. Test switching mid-session, reopening group history, direct recall,
text and vector search, STM and consolidation with mixed memory modes. Verify that
excluded content leaves no transcript or archive entries and that isolated content
is inaccessible outside the originating persona.

## Overview

| Source | What reaches a reply |
|---|---|
| Recent history | Recent turns from the current companion and conversation, up to 20 by default |
| Curated Markdown | Whole entries selected for this request, up to 2,000 characters from `MEMORY.md` and 1,200 from `USER.md` |
| Identity map | Determines which accounts can share private history and summaries |
| Short-term bridge | Up to ten recent summaries per linked account, in private conversations |
| SQLite and ChromaDB | Permitted dated evidence found by keyword or semantic search |
| Follow-ups | At most one relevant due topic on an incoming private message |
| Library | On-demand reference material and optional always-on modules within a shared 4,000-character default budget |

The scoring and consolidation workers run independently of chat. The archive can contain turns that never become curated notes.

## Layer 1 — Conversation Files (FileMemoryStore)

### What it stores

Recent conversation turns per `(user_id, channel_id)` pair as JSON files on disk.

```
data/memory/agents/{agent_id}/{history_key}/{channel_id}.json
```

Each file is a `ConversationFile` with a `turns` array of `{"role": "user"|"assistant", "content": …}` objects. The history key reflects the account, audience and current identity revision. Intermediate tool exchanges are excluded from new history.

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
# List recent history sizes in a sandbox using the default data path
python - <<'PY'
import json
from pathlib import Path
for path in Path("data/memory/agents").glob("*/*/*.json"):
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "turns" in data:
        print(len(data["turns"]), path)
PY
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

Each request selects complete entries for Block 0. Pinned entries get first choice in file order. When space is tight, remaining entries rank by shared words of four or more characters with the current message, newest first on ties. Entries that do not fit are skipped and remain on disk. The Memory screen shows saved size and a default preview without a query.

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

No env vars control these files directly. The caps (2,000 / 1,200 chars) are hardcoded in `memory/curated.py`. Wizard Step 3 (Companion Identity) writes `persona.md` and `self.md`, and Step 1 (User Settings) writes `user.md` — those are the persona files injected before MEMORY.md in Block 0, not to be confused with USER.md which is the agent-maintained owner profile.

### Testing

```bash
# View current curated memory for the owner
cat data/memory/agents/{agent_id}/{CommunityCenterName}/MEMORY.md
cat data/memory/agents/{agent_id}/{CommunityCenterName}/USER.md

# Check entry count
python3 -c "
text = open('data/memory/agents/{agent_id}/{CommunityCenterName}/MEMORY.md').read()
print('Entries:', sum(bool(item.strip()) for item in text.split(chr(0xa7))))
print('Saved characters:', len(text))
"
```

To trigger an in-session write, send a message like: "Remember that I prefer casual language" — the agent should call the `memory` tool with `action: add`.

---

## Layer 3 — Session Index (FTS5 full-text search)

### What it stores

The server records accepted user input and successful final replies in SQLite with an FTS5 index at the following path.
```
data/memory/sessions.db
```

Inspect the installed schema with `sqlite3 -readonly data/memory/sessions.db '.schema sessions'`. In addition to turn content, the table includes companion, user, channel, platform, speaker, timestamp, audience, revision, delivery and replay fields, scoring and consolidation status, retry information and chat usage. Older databases acquire additional columns during startup. The `followups` table stores private topics separately.

The `sessions_fts` virtual table (FTS5) covers `content` and `display_name`. An `AFTER INSERT` trigger keeps FTS in sync.

### How it works

**Write path.** After the rate-limit check, the agent saves the original user input before model generation. A failed reply leaves the input searchable. Only a successful final answer produces an assistant event. SQLite stores each turn, its FTS entry, unscored status and pending history payload in one transaction. A database error propagates to the interface.

**Replay.** Each Community Center send gets a new request ID, including an intentional Resend. Discord supplies its message ID. A bridge without a stable delivery ID receives a fresh server-generated ID per request. Only clients reusing the same ID can deduplicate a transport retry. IDs are scoped to the account, companion, channel and audience, with distinct user and assistant events. A completed chat retry returns stored text without running tools again. A failed attempt can retry generation. This cannot guarantee exactly-once external tool side effects when a process exits during generation.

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
sqlite3 -readonly data/memory/sessions.db "PRAGMA table_info(sessions);"

# Score distribution
sqlite3 -readonly data/memory/sessions.db "
SELECT 
  COUNT(*) as total,
  COUNT(CASE WHEN importance = -1.0 THEN 1 END) as unscored,
  COUNT(CASE WHEN importance >= 0.4 AND audience = 'private' THEN 1 END) as private_at_default_threshold,
  ROUND(AVG(CASE WHEN importance != -1.0 THEN importance END), 2) as avg_score
FROM sessions;
"

# Highest-importance turns
sqlite3 -readonly data/memory/sessions.db "
SELECT importance, display_name, substr(content, 1, 80)
FROM sessions
WHERE importance >= 0.9
ORDER BY importance DESC
LIMIT 10;
"

# Test FTS5 search
sqlite3 -readonly data/memory/sessions.db "
SELECT s.display_name, s.platform, s.timestamp,
       snippet(sessions_fts, 0, '[', ']', '...', 15) AS match
FROM sessions_fts
JOIN sessions s ON s.id = sessions_fts.rowid
WHERE sessions_fts MATCH 'mesh body'
LIMIT 5;
"

# Inspect retry delays without running another curator.
sqlite3 -readonly data/memory/sessions.db "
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

Collections use the companion and person namespace. The same row can also exist in a linked account's earlier collection. A document's ID is the SQLite session ID as a string. Metadata includes the companion, account, audience, channel, platform, role, timestamp, display name and score.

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
| `IMPORTANCE_THRESHOLD` | `0.4` | Threshold for private consolidation. Semantic searches apply a score filter only when explicitly supplied. |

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
# Run with the project dependencies, including ChromaDB.
python -m unittest discover -s tests -p 'test_memory_vectors.py' -v
python -m unittest discover -s tests -p 'test_memory_audience.py' -v
```

The vector tests use fixed embeddings. Check for skips when ChromaDB is unavailable. The audience tests also cover fallback to keyword search. These fixtures do not measure real embedding quality.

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
| `always_on` | bool | If `true`, included in the optional library block on every message for this platform |
| `platforms` | list | `["sl"]`, `["discord"]`, or `["sl", "discord"]` — empty = all platforms |
| `tags` | list | Keywords for search |

### How it works

**Always-on injection** uses the configured character limit (default 4,000) on each platform. Matching modules are considered in filename order. The server counts the whole uncached block including formatting and skips oversized modules while trying later ones. In Library, select a platform to check included and skipped IDs. Adjust the limit under Setup → Step 2 and restart.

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

Use **Community Center → Library** to manage modules. The API and file examples below are for a disposable sandbox. The sample delete removes the module with that ID.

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

# Verify library injection during SL message (check Memory panel)
# Navigate to http://localhost:8080/memory → Prompts tab → select a user
# Look for 'library_context_chars' in the metadata section
```

---

## Layer 6 — Identity Map (PersonMap)

### What it stores

`data/person_map.json` links platform-specific storage IDs to one canonical person. The canonical owner identity is the setup wizard's **Community Center Name**.

```json
{
  "Pablo": [
    "command_user_<browser-id>",
    "discord_<snowflake>",
    "sl_<uuid>"
  ]
}
```

Community Center browser IDs (`command_user_*`) resolve to the canonical owner automatically. SL/OpenSim and Discord identities are keyed by stable platform IDs (`sl_<uuid>` and `discord_<id>`). Automatic linking requires a matching OWNER_SL_UUID or OWNER_DISCORD_ID. OWNER_SL_NAME and OWNER_DISCORD_NAME are optional forms of address for linked owner accounts. An account-specific preference takes precedence. Names cannot establish ownership. Existing links remain intact, including links created by older name matching. Review them before relying on cross-platform privacy.

Open **Memory → Memory Pipeline → Owner accounts**, enter the same archive token and select **Load accounts**. Review the ID and turn count across companions. Save a preferred name to apply it on the next message. Clear it to restore the configured or most recently observed name. Saving a name never changes account links.

The neighboring person_map.names.json file stores the preferred name and up to 20 recent distinct display names per account. Archived turns retain their original speaker. Use **Preview link** or **Preview unlink** to inspect the platform ID, current identity, affected accounts and dates by companion. Confirm a transfer from another person separately. Previews expire after five minutes and become invalid if the account history changes. Finish any active chats or consolidation before confirming.

**Back up `person_map.links.json` alongside `person_map.json` and `person_map.names.json`.** The links file holds manual overrides and the active memory directories. Removing it can restore old automatic links and mixed context. A manual unlink keeps the account independent even when its ID remains configured. To reverse a transfer, unlink it from the owner first. It becomes independent and is not automatically returned to the former person.

When an account leaves a person, OpenPalAI starts fresh summaries, conversation history and short-term context for that group and the departing account. Old files are preserved on disk and SQLite turns keep their original account IDs. The revised group uses user-authored archive sources for recall and automatic consolidation, since an assistant reply can quote someone else. This restriction also applies to future archived replies until source tracking is available. The viewer labels excluded scored replies **Withheld**. Old summaries are not automatically rebuilt.

### Recall boundaries and upgrade behavior

Private Community Center chats, Discord DMs and direct Second Life IMs can recall private turns for the same companion and linked accounts. The bundled SL bridge clients use channel 42 for IM replies. Set a unique SL_BRIDGE_SECRET on the server and client to enable private bridge recall. Public channel 0, unrecognized clients and bridges without a configured secret cannot access private conversation memory. The bridge reply format is unchanged.

Discord guild conversations and Community Center groups use their own history, memory and note files per account, companion and room. Searches include other speakers in that exact room. The linked owner’s private Community Center can search retained room conversations across this companion’s Discord servers and Community Center groups. Other users’ DMs and unknown audiences stay excluded.

#### Trusted Discord channels

In **Setup → Step 4 → Discord**, select the companion by name and enter your Discord user ID. Under **Memory & privacy**, turn on **Allow private memory in trusted channels**. Paste a channel ID in each row and save. To copy an ID, enable Developer Mode in Discord and right-click the channel. Threads require their own entries. Restart after changing the bot connection or owner ID.

Everyone who can read a trusted channel can see posted answers. Only the verified owner can invoke linked private history and curated memory there. Trust does not change which companion responds, which servers are allowed, or when mentions are required.

Remove a row and save to revoke access. Turning the setting off and saving clears this companion’s list. Revocation cannot retract messages already delivered. New companions start with no trusted channels. Renaming preserves permissions.

Setup imports legacy `TRUSTED_MEMORY_ROOMS` entries for companions without a saved preference. Once saved, the companion’s `discord_memory` setting in `agent_config.json` takes precedence, including an explicit off setting.

#### Routing and sharing

Each companion has its own Discord bot. In **Setup → Step 4**, select a companion and set its token, allowed servers, active channels, trusted channels, and optional independent posting destination. **Channels handled by** limits even mentions to the listed channels or threads. Leave it empty to allow mentions throughout permitted servers. DMs go directly to the addressed companion. The verified owner ID is shared.

Bots can share a channel. A plain message can get replies from every bot active there. Mention a specific bot to address it individually. Trust is separate for each companion, and everyone with channel access can read its replies.

Existing shared-bot installations keep their old routing until you save Setup. Setup assigns the existing token to the previously selected Discord companion. Review channel lists and provide separate tokens for the others before saving. Restart OpenPalAI to apply the new connections.

#### World memory and highlights

Enable Companion continuity and the desired world in Step 4. Bind the companion to a private Community Center chat in Activity and enable Community Center initiative for that binding. This gives that chat access to world search. Review retention before enabling. Import covers journals and impressions still held by the local installation. An import timestamp does not establish when an experience occurred. Imported records are excluded from recent highlights.

Search Memory Pipeline under the owner and filter by platform `hol` for Heart of the Lake. The channel field identifies the visit. A request describes an attempted action. Observations come from reported details when detail retention is enabled. Encounter labels require listening, stable participant data and detail retention. Reflections are subjective. The archive excludes raw guest dialogue, images and return keys. Scoring creates a visit note from up to six significant records, with links to the contributing rows. World notes stay outside the linked personal profile.

With proactive recall enabled, the owner’s private chat may receive up to three previously unpresented highlights from the last 24 hours above or at the configured importance threshold. The companion decides whether to mention them. Independent messages also require the existing schedule and permission. Turning proactive recall off leaves explicit search available.

Activity → Clear history removes the world’s indexed records and visit notes. Traced Community Center replies derived from those records are withdrawn from model recall and recent model context. Original delivered messages may still exist in the archive viewer, backups and remote systems. A withdrawal rotates the companion’s home-only note directory to keep earlier derived notes out of new context. Other home-only notes in that directory may also become unavailable. Clear before disabling a world. Disabling collection alone leaves existing records stored.

#### Provenance

In Memory Pipeline, select a turn to inspect its event ID, scorer, score changes and consolidation run. Older rows may lack provenance. New tool notes have a sibling .source.json file. Consolidation manifests include source labels and the note model.

Mixed-source responses use the home audience. Their source references are recorded in the archive. Later responses in that conversation inherit this restriction conservatively. Use a fresh private chat for information you want to share across linked private accounts. Only private exchanges generate cross-platform short-term summaries or enter automatic private consolidation. The Memory screen labels scored shared and unknown turns **Withheld**. The companion's identity user.md is included only for private owner chats. Keep persona.md, self.md, shared library entries and general companion instructions suitable for all audiences.

On upgrade, the sessions database gains an audience column. Existing Community Center command_chat_ rows are recognizable as private. Older rows without reliable visibility remain available in the archive viewer, outside chat recall. Startup backfill can add the corresponding audience to existing vectors. Semantic recall checks current account IDs, companion and audience in each applicable collection, including pre-link collections. Duplicate session IDs occupy one result.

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
# Check linked account handling with synthetic fixtures
python -m unittest discover -s tests -p 'test_memory_identity.py'
```

To check real summaries, send a private Discord message and let the summary call finish. In a linked private Community Center chat, inspect **Prompts & Exchanges** for the Discord summary. A failed or preempted summary can leave the bridge empty even when the archive contains the original turn.

---

## Memory Consolidation Pipeline

### Overview

**Scoring** runs in a single background task. A new SQLite commit wakes the idle worker, which waits `SCORING_DELAY_SECONDS` (one second by default) to group nearby turns. It checks SQLite on startup and every five seconds while idle to recover missed notifications. Each round serves one batch of up to 20 turns per canonical person, starting with their oldest eligible account and companion. Other linked accounts share that slot. Failed or missing scores stay unscored with a per-turn retry deadline in `score_after`. Restart preserves this delay. Cancellation before the score transaction commits leaves the batch available for replay. A model call can repeat after interruption.

Vector indexing and short-term summaries run independently. A late vector write checks SQLite for scores saved during embedding.

**Conversation context during scoring.** Each request uses one companion, platform account, channel, audience and history revision. This can produce smaller batches when conversations interleave. Numbered turns are the scoring targets. At a batch boundary or gap, the worker looks back up to three turns in the same conversation, including already scored turns. It includes at most 200 characters per neighbor and 1,200 additional characters across the request. The scorer sees earlier target turns directly. Unknown audiences receive no extra neighbors. After an account reassignment, assistant turns are kept separate from user updates.

The curator prompt treats assistant guesses as speculation. A short confirmation can therefore be scored against the user's earlier interview discussion. The score stays on the reporting turn. Context-only neighbors have no scoring IDs, and results outside the target set are discarded. Note generation still uses the eligible source rows.

**Note consolidation** checks the affected companion and linked person after qualifying scores commit. A separate loop checks pending private turns at startup and every minute, even when nobody sends a message. The six-hour recovery sweep also checks known people for interrupted writes.

Consolidation is driven by durable `sessions.db` rows, not by trimmed JSON conversation files. The JSON files are short working history; `sessions.db` is the source of truth for long-term memory graduation.

A batch is eligible at **15** qualifying private turns for the first memory or **30** thereafter. Smaller batches qualify when the oldest eligible message is **one hour** old, measured from its original timestamp. A single qualifying private user turn also triggers early review when the scoring worker records a score of **0.90 or higher**. A legacy score without a recorded scoring time, an assistant reply or a group message cannot trigger early review. The usual curator gate and writer validation still apply.

A malformed gate decision defers the entire batch, including when the last successful consolidation was over 72 hours ago. Only a valid boolean decision can reach the existing gate policy. Missing scores and failed note batches are eligible again after 1, 2, 4, 8 and then 15 minutes on repeated failures. Longer provider cooldowns take precedence. Note batches use the highest retry count of their sources. A pending deadline can delay the next review for that companion and person. Actual processing also depends on polling, chat priority and available inference capacity.

Each consolidation check allows eight gate and writer calls combined across all people and companions. Scoring runs separately. Busy targets rotate between checks. Unfinished rows stay pending in SQLite. For oversized turns the worker reuses completed fragments only while the inputs and memory snapshot match. Restarting discards partial results and retries the whole pending turn. Saved retry deadlines survive restart.

Explicit edits and automatic notes share a per-file lock within the server process. Model generation happens outside the lock. On commit, the writer merges the latest file and matches added entries ignoring case and whitespace differences. A pending recovery journal blocks explicit memory edits until replay or manual review. Similar wording can still produce distinct entries.

For private conversations, `MemoryCuratorAgent` scores turns and decides whether a batch merits review. `MemoryConsolidator` asks the main model to propose changes, validates the evidence and commits the result. The framework guides conversational recall and explicit edits. It does not control background scoring or [access permissions](MEMORY_POLICY.md).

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
   → updates existing Chroma metadata when available. SQLite remains authoritative.
        ↓
4. get_unconsolidated_high_importance_turns(user_ids, threshold)
   → permitted private rows for this companion and linked person
   → importance >= IMPORTANCE_THRESHOLD and consolidated_at = ''
        ↓
5. curator.should_consolidate(transcript, existing_memory)
   → lightweight gate: {"consolidate": true|false}
   → a valid skip proceeds to step 9 unless the gate bypass applies
        ↓
6. main model proposes add, reinforce or supersede with source IDs
        ↓
7. validate proposed changes and recheck targets under the file lock
8. for accepted changes, write the audit note and update MEMORY.md
9. mark processed rows with consolidated_at and consolidation_run_id
10. record the outcome and source IDs in consolidation_runs.jsonl
11. trim recent conversation files to the configured history limit
```

Audit notes and the run manifest live under `{notes_dir}/{agent_id}/{person_id}/`. A completed review can record a skip or no change without writing a new memory. Failed or deferred work remains eligible for retry.

### Current facts and corrections

The writer receives the companion’s current `MEMORY.md` entries, a bounded transcript and the allowed session IDs with speaker roles. Each entry has an ID derived from its text. Reordering entries leaves IDs stable. Editing the text changes its ID. A legacy flat file is available only to the default companion.

| Proposal | Required evidence | Result |
|---|---|---|
| Add | New text and source IDs | Appends a fact. An exact match becomes reinforcement. |
| Reinforce | Existing entry ID and source IDs | Records fresh evidence and keeps one active copy. |
| Supersede | Existing entry ID, replacement text and source IDs including a user turn | Replaces the active fact. The dated audit note preserves the earlier wording and cites the correction. |

The model must return a JSON object with a `changes` array. An empty array records **No supported change**. Malformed JSON, unknown IDs, conflicting proposals and unsafe text defer the entire batch. The writer cannot target another batch's turns or modify `USER.md`. A concurrent edit that removes or changes a target invalidates the proposal. Each proposed entry must fit the 2,000-character memory prompt budget.

Open **Memory → Memory Pipeline → Total turns** and select a processed source to read its dated audit note. The manifest also records actions, entry IDs and source IDs. Prepared updates replay from the journal without another model call. Validation checks structure and attribution. The model still decides whether the cited statements support a correction or describe the same fact.

### Configuration

| Env var | Default | Description |
|---|---|---|
| `IMPORTANCE_THRESHOLD` | `0.4` | Min score for transcript inclusion |
| `IMPORTANCE_SCORE_BATCH_SIZE` | `20` | Turns per curator call, clamped to 1–20 |
| `OLLAMA_MEMORY_JSON` | `true` | Ollama schema requests and supported thinking controls for scoring, gate and writer |
| `LOCAL_BACKGROUND_TIMEOUT` | `180` | Local scoring, gate, writer and STM timeout in seconds, clamped to 1–600 |
| `LOCAL_SUPPORT_TIMEOUT` | `15` | Local probes and other on-demand tools, clamped to 1–600 seconds |
| `SEMANTIC_RECALL_TIMEOUT` | `45` | Semantic recall reasoning only, clamped to 1–600 seconds |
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
# Use disposable fixtures. These tests leave personal archive scores untouched.
python -m unittest discover -s tests -p 'test_memory_realtime.py'
python -m unittest discover -s tests -p 'test_memory_consolidation.py'
python -m unittest discover -s tests -p 'test_memory_proposals.py'
```

The root `.last_consolidation` records the recovery sweep. Check individual source rows and the run manifest to verify an actual note write.

---

## Supporting Agent Models

Each background agent uses its own `ModelAdapter`. Configure via the wizard Step 2 ("Supporting Agents") or directly in `data/agent_config.json`:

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
| Consolidation | `memory_curator` gate and global writer | 1 gate per transcript part and 1 writer per part if approved | Invalid gate decisions defer the batch without calling the writer. Interruption or cooldown defers the batch. Failed writes leave sources pending |
| Semantic recall | `semantic_recall` | 1 per tool lookup with candidates | Returns only the already authorized raw candidates |
| Library | `librarian` | 1 per keyword lookup with hits, 0 for direct reads | Returns up to three keyword hits |

### Ollama memory checks

The Ollama adapter requests separate JSON schemas for `curator`, `curator_gate` and `consolidation`. For model names `qwen3.5` and `gemma4` with optional tags, those requests also set `reasoning_effort="none"`. Regular chat, proactive probes and other tasks keep their existing behavior. A complete JSON code fence is accepted for gate and writer responses. Writer validation still checks every action, source ID, target and proposed entry before committing the batch.

In **Memory → Logs**, check the task name, finish reason and visible character count. A length finish or empty visible reply defers the affected work. A scheduler success means the call returned, while the curator accepted count and the note history show whether the output passed validation. **Memory → Memory Pipeline → Unscored** and **Pending notes** show retry details after owner authentication. Response text and private reasoning are excluded from the new diagnostics.

For older endpoints that reject structured requests, set `OLLAMA_MEMORY_JSON=false` and restart to omit both extra parameters. Validation and backoff remain active. The app never silently retries with a different request format. Changing local timeouts requires a restart too.

### Private follow-ups

Try “My exhibition ends on June 4, 2030. Ask how it went the next time we talk about the exhibition after June 5.” The companion can use the `follow_up` tool to add a short topic with a future date. Date-only values begin at midnight UTC. Precise timestamps require an explicit offset. The model decides when to call the tool. It can list the first 20 open topics in due order, resolve an answered topic or dismiss a cancelled or unwanted one. An identical topic and date cannot reopen a closed record.

Adaptive and Always check for due follow-ups locally on incoming private messages. The check uses matching topic words of four or more characters or an English catch-up cue such as “Let's catch up.” It adds at most one topic to the model's context. Off suppresses automatic checks. No scheduler runs and no message is sent on the due date. The same companion can follow up in a linked private chat. A change to the person's memory revision isolates earlier topics.

In the owner-authenticated Memory archive, **Private follow-ups** shows up to 50 topics for the selected person and companion, independent of the turn filters. **Offered to model** means a reply was recorded with the topic in context. The model may have chosen to leave it out of the reply. It remains open until resolved or dismissed, but is automatically offered only once. A five-minute reservation prevents concurrent chats from presenting it together and expires after an interrupted reply. Reset Memory removes the `followups` table with the rest of `sessions.db`.

### Proactive recall

**Companion initiative** has a separate schedule and [continuity store](INITIATIVE.md#shared-companion-continuity). Proactive recall controls context retrieval during conversation. To manage autonomous visits, use Steps 3 and 6 of Setup and the Activity screen. Clear lake history in Activity removes local visit history while retaining the return key. Chat transcripts, other memory stores, backup copies and records held by the lake have separate lifecycles.

In **Memory → Memory Pipeline**, choose a mode and enter the owner token to save it for all companions. Changes apply immediately and update `PROACTIVE_RECALL` in the configured environment file. An externally supplied environment variable takes precedence on startup.

- **Adaptive** (default) checks questions with question marks and common English references to prior conversations. Other messages skip the probe.
- **Always** checks each eligible text message. Legacy `true` selects this mode.
- **Off** disables automatic checks. Legacy `false` selects this mode. Explicit memory tools remain available.

A check sends the global adapter up to four recent turns from the same conversation (last 300 text characters each) and the first 400 characters of the current message. The probe can use that context to resolve questions such as “How did it go last time?” If the topic is unclear, it is instructed to skip search.

A search uses the existing account, audience and companion filters and excludes the current user event. Up to five primary matches and nearby context supply at most 2,000 characters of historical evidence for this reply. Empty searches and probe failures leave the message unchanged. The archive and recent conversation files retain the original user input.

For a successful private exchange without tools or a probe, expect one chat call and one STM call. The two saved turns may share a scoring batch or land in separate batches. Scoring and consolidation run outside the exchange. At INFO level, sum `calls` by random `turn` in `core.model_scheduler` logs to count requests attributed to an exchange, including its STM task. Independent batches use `turn=-`. Each record reports provider, model, task, scheduler wait and inference duration in milliseconds, and outcome. These timings exclude specialist lock waits and retrieval. No prompt or platform identifier is included in these records.

Limits apply per endpoint in one server process. Hosted endpoints allow three requests with at most one background request. Ollama and LM Studio allow one. Chat, probes and on-demand tools take priority over queued background work. On a shared local endpoint, they cancel the in-flight background inference request. A local server may continue computing after its client disconnects. Busy conversations can delay scoring and skip STM summaries.

Semantic recall reasoning defaults to 45 seconds locally and on hosted endpoints. Other probes and on-demand tools default to 15 seconds. Background calls default to 180 seconds locally and 90 seconds on hosted endpoints. The scheduler starts timing after queue admission. The inference budget includes any loading time inside the request. Chat uses the client timeout. SDK automatic retries are disabled. HTTP 429 starts a shared cooldown of 60 seconds unless the provider specifies a delay. HTTP 503 with a retry header also starts a cooldown. The scheduler accepts `retry-after-ms`, seconds or an HTTP date. Requests during cooldown fail immediately without contacting the endpoint. SQLite retains scoring and note retry deadlines across restart. The in-process provider cooldown ends on restart.

---

## Environment Variables Reference

| Variable | Default | Description |
|---|---|---|
| `PROACTIVE_RECALL` | `adaptive` | Automatic checks for questions and memory cues. Also accepts `always` and `off`. |
| `DEBUG_OWNER_TOKEN` | unset | Required for the archive viewer, mode changes, account tools and full reset |
| `OLLAMA_MEMORY_JSON` | `true` | Ollama schema requests and supported thinking controls for scoring, gate and writer |
| `LOCAL_BACKGROUND_TIMEOUT` | `180` | Local scoring, gate, writer and STM timeout in seconds, clamped to 1–600 |
| `LOCAL_SUPPORT_TIMEOUT` | `15` | Local probes and other on-demand tools, clamped to 1–600 seconds |
| `SEMANTIC_RECALL_TIMEOUT` | `45` | Semantic recall reasoning only, clamped to 1–600 seconds |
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
| Community Center | A tool call saved Oak Street. After restart, the history endpoint returned the original exchange and a fresh conversation saw the saved fact. A replacement tool call changed it to Pine Street. After another restart, “Where should a friend mail my birthday card?” produced a prompt with only Pine Street in curated memory and both dated sources in retrieval. Neither the two-companion group nor the other companion received the addresses. |
| Memory | The authenticated archive returned the three original user messages and estimated chat input peaks of 2,112, 2,135 and 2,176 tokens for save, correction and recall. The exchanges used two, two and one main chat calls respectively. |
| Discord | The message handler received simulated events. A linked DM saw the correction. A guild mention and an unrelated DM with the same name received neither address. The 4,100-character reply arrived intact across chunks of at most 2,000 characters. |
| Second Life | Authenticated LSL and Lua channel 42 payloads kept the same identity across a display-name change. Channel 0 withheld the private facts. The bridge capped 4,500 characters and six queued actions at 4,000 and five. The synthetic region appeared in context and stayed out of user-authored rows and the saved note. |

**Reading the measurements.** Open Memory → Memory Pipeline, choose the companion and person, then open Total turns with the owner token. Select a reply and inspect Peak input and the context chart. A tilde marks estimates. Enter the model's context capacity to see input as a fraction of that window. Peak input covers the largest main chat request for the reply. It excludes separate probe and background calls. These measurements used the default 20-turn recent history setting and Adaptive recall. Each phase used a new conversation, so the three peaks are not a growth curve for one long chat.

**What remains unverified.** The script controls tool calls and the probe query. It uses keyword search, skips STM generation and runs without background workers. The [offline replay](MEMORY_REPLAY.md) separately exercises simulated vector matches. No browser rendering, live Discord connection, in-world Second Life delivery or live model answer was verified here.

A loopback HTTP fixture verified the optional adapter request with openai 3.76.1, including the corrected system context and both historical sources. The fixture returned a scripted answer.

For a local answer check, start Ollama on loopback port 11434 and run `python -m scripts.check_memory_session --ollama MODEL_NAME` with an installed local model. Only the final synthetic question and assembled context go through the local adapter. The script prints the answer and checks for Pine without Oak. Review the wording manually if it mentions both addresses. This check tests answer selection with the supplied evidence. Independent model decisions to save, edit and search still need a real chat.

## Full Test Checklist

### Startup verification

```bash
./run.sh 2>&1 | grep -E "(INFO|WARNING|ERROR)" | grep -v "PyNaCl\|davey"
```

Look for the server listening on its configured port. Migrations appear only when needed. If unscored rows exist, monitor the Memory Pipeline and the curator's attempted, accepted and deferred counts. An empty queue does not require a scoring log.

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
sqlite3 -readonly data/memory/sessions.db "
SELECT 
  COUNT(*) as total,
  COUNT(CASE WHEN importance = -1.0 THEN 1 END) as unscored,
  COUNT(CASE WHEN importance >= 0.4 AND audience = 'private' THEN 1 END) as private_at_default_threshold
FROM sessions;"
```

The query uses the default threshold. Adjust it for your installation. Unscored rows may be awaiting a batch or retry. The Memory screen shows the queue and the latest processing evidence.

### Library module

1. Create a test module:
```bash
curl -s -X POST http://localhost:8080/setup/library \
  -H 'Content-Type: application/json' \
  -d '{"filename":"test_module.md","content":"---\nid: test_module\ntitle: Test Module\ndescription: A test reference module\nalways_on: false\nplatforms: []\ntags: [\"test\"]\n---\n\n# Test Content\nThis is a test library module."}'
```

2. Ask the agent: "Can you look up the test module in the library?"

Expected: agent calls `library_list` to discover the module, then `library_lookup` with `module_id: test_module` to retrieve it.

3. Enable always-on for the test module. Inspect **Prompts & Exchanges** on the next eligible message. Look for the content itself, since optional blocks can change positions.

### Consolidation end-to-end

1. Use a [sandbox](SANDBOXES.md) with a configured scoring model. Send a private message about a fictional preference.
2. Inspect the source in **Memory Pipeline**. Check its score, audience and eligibility by count, age or priority.
3. Review the outcome after processing. A gate skip or no supported change can leave Markdown untouched. Failed batches retain their sources for retry.
4. For a successful change, compare the source IDs in the run manifest with the dated note and the active `MEMORY.md`. Recent history can shrink to ten turns while the archive remains searchable.

### Curated memory write (memory tool)

Send from Discord: "Please remember that I prefer verbose technical explanations."

Expected: agent calls `memory` tool with `action: add, store: user, text: Prefers verbose technical explanations`.

Verify: `cat data/memory/agents/{agent_id}/{CommunityCenterName}/USER.md`

### Memory panel verification

Open **Memory → Prompts & Exchanges** and inspect the selected companion's assembled prompt. Use **Memory Pipeline → Total turns** to check original text, linked accounts, source status and per-reply token estimates. Keep the dashboard private.

---

## Data Flow Diagram

```text
Incoming message → resolve companion, account and audience
                 → commit original input, FTS entry and pending history to SQLite
                 → update recent JSON history
                 → select curated notes and permitted context
                 → optional probe, scoped search and due private follow-up
                 → main model and tools → save final assistant reply

Archive commits → score eligible work → review qualifying private turns
                → validate source-linked changes → merge Markdown and write audit

Independent work → vector indexing and recovery, private exchange summaries
```

## How to explain memory to a user

The recent conversation helps with immediate context. Curated notes can bring a preference into a fresh chat. The searchable archive can recover an older detail, including a previous value that has since changed. A model can still misinterpret the evidence. If a correction seems lost, check which facts reached the prompt and which dates appear in the search results.

The [bundled library module](data/library/memory_system.md) provides an on-demand explanation for companions. The [architecture guide](ARCHITECTURE.md#memory) describes the implementation. The [roadmap](MEMORY_ROADMAP.md) tracks completed work and remaining live validation.
