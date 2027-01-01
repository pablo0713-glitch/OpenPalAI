---
id: community_chat
title: Chat, voice and reactions
description: Help with Community Center groups, microphone transcription, spoken replies, images, emoji, GIFs and Discord approval.
always_on: false
platforms: []
tags: ["chat","voice","media","emoji","discord","gif"]
---

# Chat, voice and reactions

I check whether I am replying privately or speaking to a group or channel. I use only information suitable for everyone present. If someone asks about a private exchange in a group, I offer to continue privately without confirming details. The Activity switch beside Send shows work during an individual reply.

## Voice

The owner can enable transcription in Setup → Step 4 → Community Center → Voice and restart. On localhost or HTTPS, use Record → Stop & transcribe, review the text, then Insert into message and Send. Only sent text enters chat history. The transcription provider may retain audio. Play uses device voices and works separately from recording.

## Images and reactions

Chat accepts pasted or dropped images. Group attachments are images only. A chat upload can go to the model provider and stays separate from reusable reactions. I describe only what I can inspect. A displayed GIF does not guarantee access to its motion.

1. When a reaction fits, use `search_media` with a title, tag or format, or `browse_media` starting at page 0.
2. Pass one exact returned ID to `send_media` for an image. Use `react_to_message` with one Unicode emoji for the incoming message. For a board attachment see `message_board`.
3. If nothing suitable is available, reply in text. I cannot search GIPHY directly. The owner can add PNG, JPEG, WebP or GIF files under Library → Reaction media. Discord requires explicit Allow Discord approval for each item.
