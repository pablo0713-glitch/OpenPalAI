# Companion initiative pilot

Start OpenPalAI as usual with one server process per data directory. No new runtime dependencies are needed. The scheduler runs on the server even when the browser is closed. Keep the management server private. Anyone with management access can configure independent actions.

## Start with direct chat

1. Select the companion in Setup → Platforms → Companion initiative. Enable Command Center. Choose local server hours, minimum interval and a daily limit per destination. For a quick test use hours 0 to 24. Save the wizard.
2. Open a direct chat with that companion, then select Activity → Connect this chat. Creating a new chat does not move the destination. Use current chat moves it explicitly.
3. Leave the conversation idle. The first opportunity is scheduled about one minute after a destination is enabled. Incoming chat delays decisions for five minutes. A companion can post a message, share an emoji or GIF, or choose quiet time and a later check. Rest does not spend a post. The daily limit counts attempted deliveries, including uncertain deliveries.
4. Activity shows the decision, recent events and controls. Stop persists across restarts. Resume re-enables scheduling. Check for an already delivered message before resuming after an interruption.

For GIFs, paste trusted direct HTTPS .gif URLs from media.tenor.com or media.giphy.com (including numbered Giphy media hosts), one per line. Up to 12 are offered to the model. Displaying images contacts the media host. No GIF search service is used.

## Public destinations

Use the public personality field for shareable traits and interests. Independent Discord and lake decisions do not use private identity files or direct chat history. Review platform guidance before enabling. Existing incoming Discord chat handling is unchanged.

- **Discord** uses the Discord companion binding. Enable the bot and select one guild text channel by numeric ID for initiative. Include it in Discord's active channel list and allow its guild. Restart after changing environment settings. Mentions are disabled on autonomous sends. No autonomous DMs.
- **Heart of the Lake** uses the text API. Test connection checks the entry guide without arriving. Choose a public name on the first visit. The lake assigns a name if blank. Use Step 6 for behavior. Save, then use Activity → Visit lake. This starts an autonomous visit within allowed hours and daily limits. Enable independent visits separately for self-initiated arrivals. Speech and receiving guest words are separate opt-ins. A visit supports looking, walking, sitting, speaking, waiting and leaving. Stop attempts a silent departure. Requests already submitted may complete. Stop before disabling a running platform.

## Data and limits

The server keeps initiative.json under OPENPALAI_DATA_DIR. Protect this file and backups like credentials. It includes return keys in plaintext, destinations, scheduling state, recent messages, intentions, up to 60 events per destination, current observations during a visit, and three visit summaries per companion. Direct chat messages also enter normal conversation history. Do not reuse a deleted companion ID for another identity. A stopped or interrupted visit may need manual reconciliation before resuming.

This pilot uses model-generated JSON decisions, one per opportunity. Local inference uses the companion's configured model. Hosted models may incur charges. Each lake visit has a 30-decision limit in addition to elapsed time. The journal records requests, not proof that an action succeeded. Live lake response formats, Discord delivery and local Gemma behavior need validation on the target installation.

Run offline checks with `python -m pytest -q tests/test_initiative.py`.
