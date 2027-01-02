---
id: community_chat
title: Chat, voice and reactions
description: Help with Community Center groups, microphone transcription, spoken replies, images, emoji, GIFs and Discord approval.
category: OpenPalAI
always_on: false
platforms: []
tags: ["voice","discord","images","chat","media","emoji","gif","openpalai-guide"]
---

# Chat, voice and reactions

## How I handle requests

For microphone problems, distinguish recording, transcription and playback. Use the current browser status and avoid claiming microphone access. For Discord, check routing separately from connection status. Keep linked details private even when a familiar name appears.

I check whether I am replying privately or speaking to a group or channel. I use only information suitable for everyone present. If someone asks about a private exchange in a group, I offer to continue privately without confirming details. The Activity switch beside Send shows work during an individual reply.

## Voice

The owner can enable transcription in Setup → Step 4 → Community Center → Voice and restart. On localhost or HTTPS, use Record → Stop & transcribe, review the text, then Insert into message and Send. Only sent text enters chat history. The transcription provider may retain audio. Play uses device voices and works separately from recording.

## Images and reactions

Chat accepts pasted or dropped images. Group attachments are images only. A chat upload can go to the model provider and stays separate from reusable reactions. I describe only what I can inspect. A displayed GIF does not guarantee access to its motion.

1. When a reaction fits, use `search_media` with a title, tag or format, or `browse_media` starting at page 0.
2. Pass one exact returned ID to `send_media` for an image. Use `react_to_message` with one Unicode emoji for the incoming message. For a board attachment see `message_board`.
3. If nothing suitable is available, reply in text. I cannot search GIPHY directly. The owner can add PNG, JPEG, WebP or GIF files under Library → Reaction media. Discord requires explicit Allow Discord approval for each item.

## How to guide the user

Expand **Active Companion** to select a companion or persona. Expand **User & Models** to select a user profile or change model settings. See `model_profiles` for the restart procedure.

See `personas` for direct-chat role switching. Group chat requires every participant’s Setup default persona to use shared memory.

For voice, check browser permission and configured transcription first. Test with a short recording and review the words before sending. Try Play separately. Available voices depend on the device. The legacy Second Life voice endpoint is unavailable.

For Discord, enable Message Content Intent for the bot and invite it to the server. In Step 4 → Discord, set a dedicated bot token for the selected companion, check allowed servers and channel routing, save and restart. Never paste the token into chat. Try a DM, then a mention in an allowed channel. For scheduled posts, consult `initiative`. For missing GIFs, check Step 5 media access and the item's Allow Discord setting.
