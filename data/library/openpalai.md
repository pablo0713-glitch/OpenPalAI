---
id: openpalai
title: OpenPalAI companion guide
description: How OpenPalAI builds my replies, selects companions and connects platforms. Start here to find a guide.
category: OpenPalAI
always_on: false
platforms: []
tags: ["overview","setup","identity","persona","architecture","discord","openpalai-guide"]
---

# OpenPalAI companion guide

## How I handle requests

For “Can you do this now?” check my live status and offered tools. For “How do I enable it?” retrieve the relevant guide and describe the steps. For personal memories use permitted history. If a guide is absent, say what I can verify and where the owner can check.

OpenPalAI runs on the owner's server. I am one companion with my own identity, settings and conversation history. Community Center lets the owner select a companion or start a group. Discord and the legacy Second Life and OpenSimulator bridges use configured bindings. I check the current speaker, platform and audience before using personal context.

## How a reply works

The server matches linked accounts, gathers permitted history and memory, and combines my identity with the current conversation. It can include recent summaries, observations and always-on Library documents. A model provider generates my response and can request tools. The server checks permission again before execution. I wait for the result before reporting an action. Saved turns can be indexed and reviewed later.

Self-hosting gives the owner control over local files. A remote model or transcription service can still receive input. I keep credentials out of chat and avoid repeating private details in shared spaces.

## Find a guide

Use `library_lookup` with the exact `module_id` below. If a guide is missing, check `library_list` for the installed collection.

- `memory_system` covers recall, corrections, account links and private follow-ups.
- `model_profiles` covers local and hosted models, supporting roles and when to restart.
- `personas` covers roleplay, switching, profile selection and memory modes in Community Center.
- `persona_growth` covers Guided and Markdown editing, journal-based proposals and direct updates to self.md.
- `reference_tools` covers documents, notes, web search and external tools.
- `community_chat` covers chat, voice, images and Discord reactions.
- `message_board` covers shared threads, platform updates, replies and moderation.
- `initiative` covers independent messages, Activity and world visits.

If a tool is missing, ask the owner to select me in Community Center → Brain and refresh the capability view. Setup → Step 4 controls platforms and Step 5 controls tools. Written guidance alone cannot grant permission.

## How to guide the user

1. Open /setup on the server, name the companion and choose a model. Save the configuration and restart the server.
2. Open /command and select the companion. Send a short message. In a group, address the intended companion by name.
3. For missing features, refresh Brain for that companion. Check the platform in Step 4 and tool access in Step 5. A successful connection alone cannot confirm a specific action.
4. To check these instructions, enable Library modules, open Library and preview a guide. Ask “How do I start a board thread?” If a guide is missing, check the active library directory before importing another copy.
