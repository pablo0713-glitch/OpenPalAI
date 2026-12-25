# OpenPalAI memory implementation plan

Baseline `33dca69` · Primary experience [Command Center](interfaces/command_center.py) · **M5b sandbox verified** · Live model evaluation pending

Success means a companion remembers a meaningful exchange after a restart, recognizes a correction, and recalls the right detail in the right conversation. A self-hosted installation must be able to exercise this path with a local model, SQLite and ordinary files. No new hosted dependency, subscription, platform or mandatory per-message model call.

## Working in short sessions

Each unchecked ID below is one proposed commit. Start with the first open ID in document order. Each milestone ends at its last checked ID. **M1a is the first scoring fix. M1e–g deliver the owner's database viewer. M2 covers one owner across accounts and other people encountered in chat.** The R checkpoints move processing off the six-hour schedule. Existing IDs remain stable.

1. Run `git status --short` and `git log -5 --oneline`. Read the relevant ID and its tests. Keep unrelated edits out of the commit.
2. Aim for one focused test and one implementation change. If a step needs more than one subsystem, split it into numbered substeps before starting. Keep partial features disabled until their checks pass.
3. Run the focused tests, then `python -m unittest discover -s tests -p 'test_memory*.py'` once M0a exists. Check the test count. Run `python -m compileall -q core memory interfaces config` and `git diff --check`. Record failures honestly.
4. Check the ID, advance the next checkpoint above and commit the tests, code and checklist together, e.g. `fix(memory): M1a retry invalid curator scores`. Find checkpoints with `git log --oneline --grep='(memory): [MR]'`. Stop here if time is short.
5. If interrupted earlier, leave the ID open. Record the failing command, remaining change and next test under **Handoff**. Resume from the diff and last passing commit. Never commit real conversations, runtime data or credentials.

Use temporary directories and deterministic fake adapters for routine checks. Reserve live model comparisons for milestone boundaries. Keep background retries bounded, report failures in the existing debug Memory Pipeline and avoid logging private content. No time estimate guarantees a session will fit a particular quota.

## M0 · Establish a reproducible baseline

- [x] **M0a** Add `tests/test_memory_archive.py` using `unittest.IsolatedAsyncioTestCase` and a temporary [SessionIndex](memory/session_index.py). Insert synthetic turns for two people and two companions. Reopen SQLite and prove exact search survives restart and excludes the other companion. Keep recent JSON history empty.
- [x] **M0b** Add reusable message fixtures for the three interfaces below. Capture the prompt and tool inputs with a fake model. Verify linked account resolution through [PersonMap](memory/person_map.py), distinct unlinked identities with identical names and separate agent histories. Record current limits and model call counts in test output.

## M1 · Stop losing eligible memories

- [x] **M1a** Fix [curator scoring](core/memory_curator.py). Invalid JSON currently becomes 0.3, below the default 0.4 cutoff. Accept only unique in-batch IDs with finite scores in range. Leave failed or missing rows unscored. Verify failure followed by valid scoring on the next cycle, including a partial response.
- [x] **M1b** In [the scoring loop](memory/consolidator.py), advance through a bounded snapshot by row ID. A failing first batch must neither consume repeated calls in the same cycle nor starve later rows. Publish attempted, accepted and deferred counts. Verify SQLite and vector updates use only accepted IDs.
- [x] **M1c** Replace the gate's 1,200-character preview with bounded chunks of complete rows. Decide and record outcomes only for IDs examined. Split oversized rows with explicit completion tracking. Test a decisive fact at the end of 300 rows and beyond the current 700-character row cutoff. A rejected prefix cannot dismiss it.
- [x] **M1d** Separate last attempted and last successful write times. Record skipped, failed and written outcomes. Advance written IDs only after durable output. Simulate a failed write and restart, verify no duplicate notes on retry and check the 72-hour bypass with a fake clock.

## M1 continued · Inspect memory in the Debug Center

Extend the existing [Memory Pipeline](interfaces/debug_server.py) for the installation owner. Start with one companion and the main person's linked accounts selected. Use the same filters for counts and rows. “Pending notes” currently counts eligible source turns. A draft note may not exist yet.

- [x] **M1e** Add a read-only database browser API over sessions.db. Enforce owner access server-side, including direct requests. Expose named columns and parameterized filters for text, session ID, companion, person, platform account, channel, role, date, score and processing state. Use bounded pages with a stable ID tie-breaker. Reject unsupported fields and writes. Test access denial, quoted search terms and pagination during ingestion.
- [x] **M1f** Add a searchable table and row inspector to Debug Center. Make **Unscored** (importance = -1) and **Pending notes** (at or above the configured threshold with no consolidation timestamp) clickable saved queries. Show original speaker, platform, time, stored text, score and source ID. Distinguish below-threshold rows. Test a custom threshold, linked accounts and more than ten matches. Counts must match the full filtered set.
- [x] **M1g** Show why a turn is waiting, its age and next eligible run. Link source IDs to run manifests and generated notes where available. Distinguish skipped runs from written notes and label missing historical evidence as unknown. Refresh without losing the selected row or filters. Verify a turn moves from unscored to pending to written in a synthetic run. Display note text only when generated.

## M2 · One owner, multiple names and safe recall

One Command Center owner can appear as Alex locally, NightGarden in Second Life and River on Discord. The companion should recognize the same person while addressing them by the appropriate name for the current platform. Other people retain separate identities. Linking accounts never authorizes revealing another alias in public.

- [x] **M2i** Extend [PersonMap](memory/person_map.py) with platform-specific preferred names and observed aliases keyed by stable account ID. Retain the original speaker on archived turns. Test Command Center identity, Discord numeric ID and Second Life avatar UUID across renames and restart. Never auto-link on a matching name.
- [x] **M2j.1** Add an owner-only linked accounts view with platform, ID, current name, history count and editable preferred form of address.
- [x] **M2j.2** Preview affected history and require explicit confirmation for linking, conflicts or unlinking. Test that a mistaken link can be reversed without rewriting the archive. Invalidate stale derived context and withhold mixed notes until rebuilt from authorized sources.
- [x] **M2k** Resolve names through the same mapping for prompts, tools, archive filters, STM and vector lookup. Test that an earlier private Command Center fact is available in a linked Discord DM, with the Discord name used. Confirm pre-link vector records become discoverable after linking and unavailable after unlinking. Keep shared contexts restricted as below.

The current [keyword tool](core/tool_handlers/session_search.py) intentionally searches across users of one agent. [Semantic recall](core/tool_handlers/semantic_recall.py) uses an agent and person namespace. The following narrower default is a proposed behavior change. Explain it in release notes before enabling it.

- [x] **M2a** Derive permitted source IDs from trusted interface context, companion and PersonMap. Private conversations may use explicitly linked private accounts. Shared conversations may use only material authorized for that audience. Unknown visibility gets no private recall. Test the matrix below, including legacy rows with ambiguous scope.
- [x] **M2b** Apply those constraints in SQLite before ranking and limiting keyword results. Cover direct tools, proactive lookup and session queries. Fill the first page with another person's matches and prove the permitted result still appears. Never take permissions from model arguments.
- [x] **M2c** Apply the same rules to vector retrieval and neighboring turns. When metadata cannot establish permission, omit those candidates. Verify a linked user's private DM cannot appear in a guild response.
- [x] **M2d** Check recent history, STM, curated files and consolidation inputs against the same policy. Keep private and shared summaries separate. Assert a unique private test phrase is absent from every shared prompt and tool response. Document how existing mixed summaries are withheld pending review.

## R · Process new conversations promptly

[FileMemoryStore](memory/file_store.py) currently starts background indexing tasks. [The consolidation worker](memory/consolidator.py) checks eligibility after scoring and keeps a six-hour recovery sweep. Make committed turns searchable immediately, then let workers enrich them. The six-hour sweep can remain for recovery. Chat should never wait for scoring, embeddings or note generation.

- [x] **R1** Give incoming messages and replies stable, separate event IDs. Persist accepted user input even when reply generation fails. Commit SQLite rows and durable pending work together before acknowledging storage. Recover from cancellation between JSON and SQLite writes. Test a crash, replay and two identical intentional messages. Each event must appear once and be searchable before scoring.
- [x] **R2** Wake an in-process worker after commit. Use SQLite as the durable backlog, with bounded batches, fair scheduling across people, retry delays and startup recovery. Keep vectors and STM independent of curator failures. Test dropped notifications, a burst of messages, shutdown and restart. No separate queue service required.
- [x] **R3** Review [supporting agents](core/supporting_agent.py) and the STM, curator, consolidation, semantic recall and librarian call sites. Record provider selection, latency, failure handling and calls per turn. Test a slow local model and simulated rate limits. Prioritize chat, cap concurrency, honor retry delays and prevent background work from monopolizing the model. Preserve the raw authorized recall fallback.
- [x] **R4** Run scoring after a short configurable batching delay. Trigger consolidation on eligibility instead of waiting for the sweep. Recheck low-volume conversations on a timer even if nobody speaks again. Use M3d for the single-event fast path. Test concurrent explicit saves and worker retries for duplicate notes.
- [x] **R5** Extend the viewer with stage timestamps, backlog depth, oldest wait, retry count, next attempt and sanitized errors. Measure p50 and p95 from acceptance to searchable, scoring start, score saved and note written. Initial idle sandbox targets are searchable within one second and scoring started within five seconds for 95% of turns. Report actual model completion times separately. Compare chat latency with workers enabled and disabled. Record hardware, model and missed targets.

### R5 sandbox measurements

Run `python -m scripts.benchmark_memory` from the repository root with project dependencies installed. This offline test uses disposable directories, AgentCore, file history, SQLite FTS and synthetic chat, scoring and note adapters. The curator gate always approves. Prompt fixtures, no vectors and no STM isolate the scoring and consolidation workers. Three bursts of 15 Command Center exchanges per condition include 1.5-second idle gaps. The enabled run has two seconds to drain. Hardware was a Linux x86-64 cloud VM reporting AMD EPYC 9V74, a two-CPU quota, 8 GiB memory limit and Python 3.12.14.

| Measurement in milliseconds | Samples | p50 | p95 |
|---|---:|---:|---:|
| Accepted to searchable, both roles | 90 | 1.34 | 2.54 |
| Accepted to scoring start | 90 | 734.40 | 975.94 |
| Accepted to score saved | 90 | 789.72 | 1027.90 |
| Accepted to note written | 80 | 1037.31 | 2782.58 |
| Chat with workers off | 45 | 33.86 | 37.31 |
| Chat with workers on | 45 | 34.63 | 37.69 |
| Simulated chat call, workers on | 45 | 25.24 | 25.44 |
| Simulated scoring call | 6 | 50.22 | 50.25 |
| Simulated note writer | 3 | 75.56 | 75.93 |

No turns missed the one-second searchable or five-second scoring-start targets in the enabled run. User-only p95 was 2.23 ms to searchable and 1005.82 ms to scoring start. Ten qualifying turns remained pending below the next batch threshold. Their eventual write time is unknown. Chat p95 increased by 0.38 ms in this single comparison. The simulated delays were 25, 50 and 75 ms. Live model speed and contention remain unmeasured. The [Debug Center](MEMORY_SYSTEM.md#chat-token-usage-and-context-growth) reports actual chat provider time and token usage separately from pipeline latency.

- [x] **R6** Require owner confirmation for a full local reset. Restart before erasing stores, pending work and account maps. Test late writes, recovery, invalid paths and preservation of configuration. See [reset scope](MEMORY_SYSTEM.md#reset-memory).

## M3 · Maintain current facts without erasing history

- [x] **M3a** Add an episode fixture for “I got it!” after an interview discussion. Provide bounded, permitted neighboring turns to the scorer, including across batch boundaries. Distinguish user statements from assistant speculation. Verify the event remains attributable to the original user turn.
- [x] **M3b** Pass existing entries to the writer. Start with add, reinforce and supersede proposals referencing stable source IDs. Validate proposals and retain existing content scanning. Replaying an event adds nothing. A job change leaves one current job and a dated historical source.
- [x] **M3c** Separate the prompt budget from durable storage. Preserve editable MEMORY.md and USER.md, explicit replacements and removals. Test that pinned preferences survive overflow, removed entries stay removed and an oversized note cannot empty active memory. Keep current budget defaults until measured on local models.
- [x] **M3d** Let a verified high-priority event or an aged pending batch qualify below the current 15/30 row minimum. Bound calls per cycle and deduplicate against explicit saves. With a fake clock, show one important event becomes available after restart without 29 more qualifying turns.

## M4 · Improve recall in ordinary conversation

- [x] **M4a** Give the optional [proactive probe](core/agent.py) bounded recent context. Test “How did it go last time?” with two possible topics. The original opt-in default was superseded by the mode selector below. Empty results add no text, and retrieved snippets never become new user-authored archive rows.
- [x] **Recall modes** Default to Adaptive. Allow owners to switch to Always or Off in Debug Center → Memory Pipeline. Preserve existing boolean preferences.
- [x] **M4b** Combine permitted FTS and vector results by source ID using rank fusion. Expand only selected neighbors within a prompt budget. Preserve dates and speakers. Test exact names, paraphrases, duplicate hits, historical questions, current corrections and no-match abstention. Repeat with vectors unavailable.
- [x] **M4c** Add an unresolved topic with a due date and resolution state. Surface it only in an appropriate later conversation. Test early, due, resolved and dismissed cases. Do not introduce outbound messages or a scheduler.

## M5 · Validate and publish

- [x] **M5a** [Offline results](MEMORY_REPLAY.md) Replay the same synthetic conversations before and after changes. Report expected source hits in the top five, false recalls on unrelated prompts, stale current facts, private disclosures, calls and prompt size. Require all deterministic cases to pass, zero unauthorized disclosures and zero paid calls in the offline suite. Report model-dependent outcomes separately.
- [x] **M5b** [Sandbox results and limits](MEMORY_SYSTEM.md#m5b-sandbox-verification). Run a sandbox Command Center session through save, restart, correction and indirect recall. Recheck the interface matrix. Record tested versions and distinguish simulated checks from live checks. Update [MEMORY_SYSTEM.md](MEMORY_SYSTEM.md), configuration examples and debug guidance with measured defaults and known limits.

## Compatibility checks for each affected milestone

| Surface | Required scenario | Passing result |
| --- | --- | --- |
| Command Center | Private chat, new conversation, restart, group chat, companion switch | Correct current fact follows the intended person and companion. Private content stays out of shared prompts. |
| [Discord](interfaces/discord_bot/bot.py) | Linked DM, guild mention, unrelated user, long reply | Authorized continuity in DM, no private spill into guild, existing reply chunking preserved. |
| [Second Life](interfaces/sl_bridge/server.py) | Replay existing bridge payloads with avatar UUID, display-name change, channel, region and sensor context | Identity survives rename. Transient sensor observations do not become user facts. Preserve reply caps, action limits and response schema. Treat ambiguous channels conservatively. |

Second Life remains in maintenance mode. Its bridge applies `cap_reply` after the shared agent returns. Discord chunks outgoing text. The 2,000-character memory prompt budget and curator truncation are shared implementation choices. Their historical origin is uncertain. Keep transport limits at the interfaces and size shared memory from Command Center measurements. No new bridge features or integrations are planned.

## Data safety and rollback

Before any storage change, snapshot a sandbox database and Markdown files. Prefer additive schema changes and dry-run imports. Test upgrades twice for idempotence and open the upgraded copy with the previous version. Preserve session IDs and user edits. Rebuild derived vectors from SQLite when needed. Disable new ranking or writing independently on regression, retaining audience restrictions. Never automatically rescore every historical 0.3 row because genuine scores and old failures are indistinguishable.

## Handoff

Last verified checkpoint **M5b** (scripted sandbox). Both dated sources and the corrected current fact reached the prompt. Live answer selection remains unverified. Use the optional local Ollama check in the sandbox instructions. Private follow-ups live in sessions.db and are offered once on a relevant inbound turn after the due date. Adaptive recall is enabled by default. Session search and proactive checks combine keyword and vector ranks with SQLite permission checks. The proactive probe uses up to four recent turns and excludes the current archive event. The writer requires source-linked JSON changes. Durable Markdown retains complete entries, with pins prioritized within the existing prompt budgets. M3a provides context to the scorer. The writer still receives eligible source turns only. R4 covers hour-old private turns and exact entry deduplication. M3d adds early review for private user turns scored at least 0.90 by the worker and limits consolidation to eight gate and writer calls per cycle. SQLite sessions with `importance = -1` form the durable scoring backlog. Manual overrides and fresh context paths live in person_map.links.json. Preserve the account restrictions on archive queries. Revised groups currently withhold all archived assistant replies. Add source-aware recovery before relaxing this guard.
