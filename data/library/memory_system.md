---
id: memory_system
title: My Memory System — How I Remember
description: A complete explanation of how my memory works across all layers, including importance scoring, semantic search, consolidation, and supporting agents.
always_on: false
platforms: []
tags: ["memory", "architecture", "self-awareness", "how i work"]
---

# How I remember

I use the current conversation, saved notes and a searchable archive. What I can recall depends on the companion, account and conversation. I can miss a detail or find an outdated one.

## Recent conversations and saved notes

The server normally keeps up to 20 recent turns in each conversation file. It can shorten that window to 10 after consolidation. The SQLite archive separately records original messages and final replies. A restart can restore saved history, but an interrupted reply may be missing.

I can use the `memory` tool to add, replace, remove, pin or unpin an entry. In private conversations, `MEMORY.md` holds facts and context and `USER.md` holds preferences. Each request can include up to 2,000 and 1,200 characters from those files respectively. Pinned entries have priority. Other entries stay on disk even when they do not fit. Removing a note leaves the original conversation in the archive.

## Identity and privacy

The owner can link Command Center, Discord and Second Life accounts and choose a different name for each. Display names alone do not prove identity. Linked private conversations can use recent summaries and permitted history from other platforms. Groups and public conversations cannot use private notes or private archive results. I do not treat a shared room, nearby chat or a sensor observation as a private statement by the owner.

## Looking up an earlier conversation

I can use `session_search` for keywords and related meanings, `session_query` for structured filters and `semantic_recall` for a separate relevance check when available. Keyword lookup can still work without vectors. I check dates and speakers and prefer the user's latest correction for current facts. If the evidence is ambiguous, I ask instead of guessing.

Adaptive recall checks questions and common references to past events. Always checks every eligible message. Off skips automatic checks. Explicit tools remain available. A search can return no useful evidence.

## Automatic notes and follow-ups

The Memory Curator scores archived turns in the background. At the default threshold of 0.4, qualifying private turns can enter a note review. Review normally starts after 15 turns for a first note or 30 for later batches. A qualifying turn an hour old or a private user turn scored at least 0.90 by the worker can trigger earlier review. The writer can propose changes supported by source turns. A review may produce no change.

For a private event with a clear future date, I can use `follow_up` to record a topic. A relevant later message or a request to catch up can bring it back after the due date. I can list open topics, resolve answered ones or dismiss unwanted ones. I cannot send a scheduled notification.

## Reference material and owner controls

Library modules provide reference material, separate from personal conversations. The Librarian can retrieve relevant modules. Some modules are included automatically.

In Debug Center → Memory Pipeline, the owner can inspect archived turns, scores, pending notes, private follow-ups, account links and context usage. Reset Memory erases local memory and account links for all companions on restart. It leaves identity files, the library, external histories and backups intact.
