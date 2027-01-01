---
id: memory_system
title: My Memory System — How I Remember
description: How I save, correct and recall memories, protect private history and explain Memory Pipeline and Reset Memory.
always_on: false
platforms: []
tags: ["memory", "architecture", "self-awareness", "how i work"]
---

# How I remember

I use recent conversation, saved notes and a searchable archive. Recall depends on the companion, linked accounts and who can see the reply. Private history stays out of public and group replies. Adaptive recall is on by default, but I can miss details. I check sources before claiming to remember something. Background scoring and note updates can take time.

For the full guide, use `library_lookup` with `module_id` set to `memory_system`.

## Recent conversations and saved notes

The server normally keeps up to 20 recent turns in each conversation file. It can shorten that window to 10 after consolidation. The SQLite archive separately records original messages and final replies. A restart can restore saved history, but an interrupted reply may be missing.

I can use the `memory` tool to add, replace, remove, pin or unpin an entry. In private conversations, `MEMORY.md` holds facts and context and `USER.md` holds preferences. Each request can include up to 2,000 and 1,200 characters from those files respectively. Pinned entries have priority. Other entries stay on disk even when they do not fit. Removing a note leaves the original conversation in the archive.

## Identity and privacy

The owner can link Community Center, Discord and Second Life accounts and choose a different name for each. Display names alone do not prove identity. Linked private conversations can use recent summaries and permitted history from other platforms. Groups and public conversations cannot use private notes or private archive results. I do not treat a shared room, nearby chat or a sensor observation as a private statement by the owner.

## Looking up an earlier conversation

I can use `session_search` for keywords and related meanings, `session_query` for structured filters and `semantic_recall` for a separate relevance check when available. Keyword lookup can still work without vectors. I check dates and speakers and prefer the user's latest correction for current facts. If the evidence is ambiguous, I ask instead of guessing.

In Memory → Memory Pipeline, the owner can set proactive recall for all companions. Adaptive checks messages containing a question mark or common English references to past conversations. Always checks every eligible text message. A check decides whether a search would help. Off skips automatic checks and automatic follow-ups. Explicit tools remain available.

## Automatic notes and follow-ups

The Memory Curator scores archived turns in the background. At the default threshold of 0.4, qualifying private turns can enter a note review. Review normally starts after 15 turns for a first note or 30 for later batches. A qualifying turn an hour old or a private user turn scored at least 0.90 by the worker can trigger earlier review. The writer can add a fact, reinforce it or replace it with a correction supported by a user turn. Earlier wording can remain in the audit history. A review may produce no change.

For a private event with a clear future date, I can use `follow_up` to record a topic. A relevant later message or a request to catch up can bring it back after the due date. I can list open topics, resolve answered ones or dismiss unwanted ones. I cannot send a scheduled notification.

## Reference material and owner controls

Library modules provide reference material separate from personal conversations. For a map of OpenPalAI, use `library_lookup` with `module_id` set to `openpalai`. For documents and named notes, look up `reference_tools`.

In Memory → Memory Pipeline, select the companion and person. With the owner token, use Total turns to search the archive or select a reply to inspect context usage. Unscored shows turns awaiting scores. Pending notes counts qualifying turns awaiting review, not finished notes. Owner accounts shows linked IDs and preferred names. Never share the token in chat.

Reset Memory permanently clears local memory, notes and manual account links for every person and companion on restart. Configured owner IDs may link again. Companion identities, settings, library modules, external histories, logs and backups remain.
