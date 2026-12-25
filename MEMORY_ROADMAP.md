# OpenPalAI memory implementation plan

Baseline `33dca69` · Primary experience [Command Center](interfaces/command_center.py) · Next checkpoint **M0a**

Success means a companion remembers a meaningful exchange after a restart, recognizes a correction, and recalls the right detail in the right conversation. A self-hosted installation must be able to exercise this path with a local model, SQLite and ordinary files. No new hosted dependency, subscription, platform or mandatory per-message model call.

## Working in short sessions

Each unchecked ID below is one proposed commit. Start with the first open ID in order. Each milestone ends at its last checked ID. **M1a is the first useful fix. M2 is the first multi-user release candidate.** Later improvements can ship separately.

1. Run `git status --short` and `git log -5 --oneline`. Read the relevant ID and its tests. Keep unrelated edits out of the commit.
2. Aim for one focused test and one implementation change. If a step needs more than one subsystem, split it into numbered substeps before starting. Keep partial features disabled until their checks pass.
3. Run the focused tests, then `python -m unittest discover -s tests -p 'test_memory*.py'` once M0a exists. Check the test count. Run `python -m compileall -q core memory interfaces config` and `git diff --check`. Record failures honestly.
4. Check the ID, advance the next checkpoint above and commit the tests, code and checklist together, e.g. `fix(memory): M1a retry invalid curator scores`. Find checkpoints with `git log --oneline --grep='(memory): M'`. Stop here if time is short.
5. If interrupted earlier, leave the ID open. Record the failing command, remaining change and next test under **Handoff**. Resume from the diff and last passing commit. Never commit real conversations, runtime data or credentials.

Use temporary directories and deterministic fake adapters for routine checks. Reserve live model comparisons for milestone boundaries. Keep background retries bounded, report failures in the existing debug Memory Pipeline and avoid logging private content. No time estimate guarantees a session will fit a particular quota.

## M0 · Establish a reproducible baseline

- [ ] **M0a** Add `tests/test_memory_archive.py` using `unittest.IsolatedAsyncioTestCase` and a temporary [SessionIndex](memory/session_index.py). Insert synthetic turns for two people and two companions. Reopen SQLite and prove exact search survives restart and excludes the other companion. Keep recent JSON history empty.
- [ ] **M0b** Add reusable message fixtures for the three interfaces below. Capture the prompt and tool inputs with a fake model. Verify linked account resolution through [PersonMap](memory/person_map.py), distinct unlinked identities with identical names and separate agent histories. Record current limits and model call counts in test output.

## M1 · Stop losing eligible memories

- [ ] **M1a** Fix [curator scoring](core/memory_curator.py). Invalid JSON currently becomes 0.3, below the default 0.4 cutoff. Accept only unique in-batch IDs with finite scores in range. Leave failed or missing rows unscored. Verify failure followed by valid scoring on the next cycle, including a partial response.
- [ ] **M1b** In [the scoring loop](memory/consolidator.py), advance through a bounded snapshot by row ID. A failing first batch must neither consume repeated calls in the same cycle nor starve later rows. Publish attempted, accepted and deferred counts. Verify SQLite and vector updates use only accepted IDs.
- [ ] **M1c** Replace the gate's 1,200-character preview with bounded chunks of complete rows. Decide and record outcomes only for IDs examined. Split oversized rows with explicit completion tracking. Test a decisive fact at the end of 300 rows and beyond the current 700-character row cutoff. A rejected prefix cannot dismiss it.
- [ ] **M1d** Separate last attempted and last successful write times. Record skipped, failed and written outcomes. Advance written IDs only after durable output. Simulate a failed write and restart, verify no duplicate notes on retry and check the 72-hour bypass with a fake clock.

## M2 · Make recall safe for the audience

The current [keyword tool](core/tool_handlers/session_search.py) intentionally searches across users of one agent. [Semantic recall](core/tool_handlers/semantic_recall.py) uses an agent and person namespace. The following narrower default is a proposed behavior change. Explain it in release notes before enabling it.

- [ ] **M2a** Derive permitted source IDs from trusted interface context, companion and PersonMap. Private conversations may use explicitly linked private accounts. Shared conversations may use only material authorized for that audience. Unknown visibility gets no private recall. Test the matrix below, including legacy rows with ambiguous scope.
- [ ] **M2b** Apply those constraints in SQLite before ranking and limiting keyword results. Cover direct tools, proactive lookup and session queries. Fill the first page with another person's matches and prove the permitted result still appears. Never take permissions from model arguments.
- [ ] **M2c** Apply the same rules to vector retrieval and neighboring turns. When metadata cannot establish permission, omit those candidates. Verify a linked user's private DM cannot appear in a guild response.
- [ ] **M2d** Check recent history, STM, curated files and consolidation inputs against the same policy. Keep private and shared summaries separate. Assert a unique private test phrase is absent from every shared prompt and tool response. Document how existing mixed summaries are withheld pending review.

## M3 · Maintain current facts without erasing history

- [ ] **M3a** Add an episode fixture for “I got it!” after an interview discussion. Provide bounded, permitted neighboring turns to the scorer, including across batch boundaries. Distinguish user statements from assistant speculation. Verify the event remains attributable to the original user turn.
- [ ] **M3b** Pass existing entries to the writer. Start with add, reinforce and supersede proposals referencing stable source IDs. Validate proposals and retain existing content scanning. Replaying an event adds nothing. A job change leaves one current job and a dated historical source.
- [ ] **M3c** Separate the prompt budget from durable storage. Preserve editable MEMORY.md and USER.md, explicit replacements and removals. Test that pinned preferences survive overflow, removed entries stay removed and an oversized note cannot empty active memory. Keep current budget defaults until measured on local models.
- [ ] **M3d** Let a verified high-priority event or an aged pending batch qualify below the current 15/30 row minimum. Bound calls per cycle and deduplicate against explicit saves. With a fake clock, show one important event becomes available after restart without 29 more qualifying turns.

## M4 · Improve recall in ordinary conversation

- [ ] **M4a** Give the optional [proactive probe](core/agent.py) bounded recent context. Test “How did it go last time?” with two possible topics. Keep the default off. Empty results add no text, and retrieved snippets never become new user-authored archive rows.
- [ ] **M4b** Combine permitted FTS and vector results by source ID using rank fusion. Expand only selected neighbors within a prompt budget. Preserve dates and speakers. Test exact names, paraphrases, duplicate hits, historical questions, current corrections and no-match abstention. Repeat with vectors unavailable.
- [ ] **M4c** Add an unresolved topic with a due date and resolution state. Surface it only in an appropriate later conversation. Test early, due, resolved and dismissed cases. Do not introduce outbound messages or a scheduler.

## M5 · Validate and publish

- [ ] **M5a** Replay the same synthetic conversations before and after changes. Report expected source hits in the top five, false recalls on unrelated prompts, stale current facts, private disclosures, calls and prompt size. Require all deterministic cases to pass, zero unauthorized disclosures and zero paid calls in the offline suite. Report model-dependent outcomes separately.
- [ ] **M5b** Run a sandbox Command Center session through save, restart, correction and indirect recall. Recheck the interface matrix. Record tested versions and distinguish simulated checks from live checks. Update [MEMORY_SYSTEM.md](MEMORY_SYSTEM.md), configuration examples and debug guidance with measured defaults and known limits.

## Compatibility checks for each affected milestone

| Surface | Required scenario | Passing result |
| --- | --- | --- |
| Command Center | Private chat, new conversation, restart, group chat, companion switch | Correct current fact follows the intended person and companion. Private content stays out of shared prompts. |
| [Discord](interfaces/discord_bot/bot.py) | Linked DM, guild mention, unrelated user, long reply | Authorized continuity in DM, no private spill into guild, existing reply chunking preserved. |
| [Second Life](interfaces/sl_bridge/server.py) | Replay existing bridge payloads with avatar UUID, display-name change, channel, region and sensor context | Identity survives rename. Transient sensor observations do not become user facts. Preserve reply caps, action limits and response schema. Treat ambiguous channels conservatively. |

Second Life remains in maintenance mode. Its bridge applies `cap_reply` after the shared agent returns. Discord chunks outgoing text. The 2,000-character memory cap and curator truncation are shared implementation choices. Their historical origin is uncertain. Keep transport limits at the interfaces and size shared memory from Command Center measurements. No new bridge features or integrations are planned.

## Data safety and rollback

Before any storage change, snapshot a sandbox database and Markdown files. Prefer additive schema changes and dry-run imports. Test upgrades twice for idempotence and open the upgraded copy with the previous version. Preserve session IDs and user edits. Rebuild derived vectors from SQLite when needed. Disable new ranking or writing independently on regression, retaining audience restrictions. Never automatically rescore every historical 0.3 row because genuine scores and old failures are indistinguishable.

## Handoff

Planning only. No implementation checkpoints completed. Begin with M0a. For a short first session, stop after the archive test passes and is committed.
