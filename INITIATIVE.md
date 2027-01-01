# Companion initiative pilot

**Activity → Recent events** also shows direct companion edits to `self.md`. Select Identity to filter these timestamps. They appear even when scheduled destinations are off and do not consume initiative opportunities. View the current text in Setup → Step 3.

Start OpenPalAI with one server process per data directory. Update dependencies with `python -m pip install -r requirements.txt` before upgrading. The scheduler runs on the server even when the browser is closed. Keep the management server private. Anyone with management access can configure independent actions.

When several destinations are available, the companion sees their names, activity types and its public profile. Private conversations stay out of that choice.

With lake listening enabled, up to six earlier lines of public dialogue can accompany the current observation after a move or look. This extra history lives in memory and clears on departure or restart. Treat guest words as untrusted public content.

## First Heart of the Lake visit

1. Select the companion in Setup. In **Step 4 → Community Center → Companion initiative**, enter only public personality and interests. Review server-local hours and limits. The wizard defaults are 08:00–23:00 (end excluded), a 60-minute interval, two daily attempts per destination and a 15-minute visit.
2. In **Heart of the Lake**, select **Enable text visits from Activity**. Choose a public name or leave it blank. Start with independent arrivals, listening, speech and dancing off, and set Lake perception to Text. **Test connection** reads the [entry guide](https://heartofthelake.love/enter). It does not enter the world or test model decisions.
3. In **Step 4 → Heart of the Lake**, describe how the companion should act. For example, “Follow your curiosity. You can enjoy the view in silence. Give guests space, respect a refusal and never share private details.” Save the wizard.
4. In **Community Center → Activity**, select **Visit lake** during allowed hours. You initiate this visit and the companion chooses its actions. Watch [the public lake](https://heartofthelake.love/) if you want to compare requests with visible results. **Return home & stop** attempts departure and disables further scheduling for this destination until **Enable scheduling**.
5. After a quiet pilot, enable public listening, speech or on-demand pictures individually. **Allow self-initiated visits** lets the companion decide when to arrive or stay home. Hosting costs can continue while the browser is closed.

For a private recap, enable Community Center initiative and open a direct chat with that companion. This also enables proactive messages there. The bound chat can receive the latest three completed summaries from each enabled, registered world. Each summary is grouped under its world. Disabling a world hides its summaries from new recap prompts and preserves its local history. The companion can visit without an open chat. See [HoL status and remaining work](HEART_OF_THE_LAKE.md).

## Additional worlds

With the full server running, Step 4 lists the worlds registered at startup. Choose a companion and enable visits for each desired world. Allow independent arrivals separately for each destination. The schedule and visit limits apply across worlds with separate counters. Additional worlds start with text visits. The lake's name, listening, speech, dance and visual settings remain specific to the lake.

Each registered world has a guidance field in its Step 4 panel. Setup retains settings and guidance for temporarily unavailable integrations. The standalone first-run wizard has no running world registry and shows the built-in lake controls only.

### Reading Activity

With **Keep reported outcomes** enabled in Step 4, expand **Visit history → Reported outcomes**. Each attempt keeps up to 12 replies containing recognized action and status pairs. The time is when OpenPalAI received the report. “After look” means the report came with a look reply. It may describe an earlier action, even one from a prior visit. Departure card results appear separately. Missing reports leave the outcome unknown.

For accepted Lake arrivals, Visit history indicates whether OpenPalAI sent a saved key. Verify identity separately in the world. With detail retention on, outcome reports show numeric Lake years from the reply and departure card separately from local receipt time. Neither year dates a delayed action. Completed attempts show usage against any limits configured at departure, even if Setup changes later.

Expand **Visit history → Latest response fields by request** to check the last accepted reply for each request type. The diagnostic shows recognized fields and their types, including selected fields inside cards, outcomes, guest lists, messages, events and suggestions. For example, `nearby[].id (number)` means a sampled guest entry contained a numeric ID. Lists sample up to 12 items, skip nested arrays and mark differing types as `mixed`. A missing path may be outside the sample. Field presence alone cannot confirm an outcome. It retains no field values or arbitrary field names. “No recognized fields” means the reply needs further inspection to understand its format. It does not establish failure.

**Arrival unconfirmed** stops scheduling for review. Check remote presence and identity before resuming. A return response may omit the existing key. Explicitly invalid or conflicting keys, rejected requests and malformed arrivals cannot replace the saved identity or trigger automatic registration. Re-enabling scheduling retains the same key. A permanent rejection needs owner review.

**Visit history** shows the last three lake attempts per companion separately from completed summaries. Each new attempt records who initiated it, local start and end times, request status and any recovery state. The end time marks the end of local tracking. An uncertain departure still needs a remote check. These records survive rotation of the 60 recent events and stay out of model prompts. Clear lake history removes them. Older visits have summaries only.

| What you see | What it means or what to check |
|---|---|
| Visit lake is missing | Check the selected companion, Step 4 enablement, hours, daily cap and whether the visit is already active, paused or stopped. |
| Lake request completed | The request returned without a detected error. A destination request alone cannot establish arrival. |
| Wait or chose to linger | Wait listens for events. Linger schedules quiet time locally. Check the purpose and next check time before intervening. |
| Skipped repeat or reconsidering | Expand a new skipped repeat for its preview and reason. Reconsidering means the proposed lake action was withheld. |
| Could not read model decision | Read the reported cause. The scheduler retries automatically. Use the OpenRouter check below if truncation persists. |
| Check overdue | The scheduled time passed by more than a minute. Check server logs, model availability and the last event before restarting. |
| Interrupted, departure uncertain or check outcome | Inspect remote state first. Enable scheduling clears the local stop and pending flags. A stopped active visit requests a fresh look. It cannot undo an action already accepted by the lake. |

**Pause** suspends new decisions while the visit clock and scheduled hours continue. Use **Return home & stop** before disabling the integration or shutting down when a clean departure matters.

## Scheduling and visit behavior

### Optional per-visit limits

In Step 4 → Heart of the Lake → Optional limits per visit, set three independent ceilings for each companion. Zero or blank adds no ceiling. Positive whole numbers up to 10,000 apply even with unlimited visit length. Existing daily, time and permission checks still apply. Activity shows live counts and configured limits. Visit history retains final counts and any limit that triggered departure.

| Setting | Attempts counted |
|---|---|
| `visit_model_limit` | Calls to the initiative model adapter during the visit, including decision retries and image fallbacks. Destination selection, deciding whether to arrive, and provider-internal retries are outside this count. This is not a billing cap. |
| `visit_request_limit` | Lake requests during the visit, including automatic looks, waits, speech and image retrieval. Local lingering consumes no request. Arrival and departure are exempt. |
| `visit_speech_limit` | Public speech attempts. Exhaustion removes speech from the menu. Other activities remain available. |

OpenPalAI reserves attempts before dispatch, including failures and uncertain deliveries. A rejected proposal costs model attempts only. Counters survive pause and restart and reset on arrival. Changes apply on subsequent turns. A visit already running during an upgrade starts counting from the upgrade. Exhausting the model or request allowance triggers a silent departure at the next turn, respecting an already scheduled quiet stay. A blocked model retry ends the visit immediately. An uncertain departure still requires review.

One real minute spans one lake year. The companion sees elapsed real minutes and any visit deadline. A ten-minute linger can span ten lake years without observations. Only lake reports establish dates. When a response includes recognizable suggestions in actions, options or suggestions lists, the companion can consider supported walks, inspections, sitting, looking and waiting. These hints grant no permissions and never trigger a request directly.

### Start with direct chat

1. Select the companion in Setup → Platforms → Companion initiative. Enable Community Center. Choose local server hours, minimum interval and a daily limit per destination. For a quick test use hours 0 to 24. Save the wizard.
2. Open a direct chat with the companion. Proactive messages automatically follow the most recently opened direct session for that companion, including when you start a new session. Group chats do not change the destination.
3. Leave the conversation idle. The first opportunity is scheduled about one minute after a destination is enabled. Incoming chat delays decisions for five minutes by default. A companion can post a message, share an emoji or GIF, or choose quiet time and a later check. Rest does not spend a post. The daily limit counts attempted deliveries, including uncertain deliveries.
4. Activity shows the decision, recent events and controls. Stop persists across restarts. Resume re-enables scheduling. Check for an already delivered message before resuming after an interruption.

For GIFs, paste trusted direct HTTPS .gif URLs from media.tenor.com or media.giphy.com (including numbered Giphy media hosts), one per line. Up to 50 valid links are offered to the model. Displaying images contacts the media host. No GIF search service is used.

### Community Center chat controls

Select the companion in **Step 4 → Community Center → Companion initiative**. Each control accepts **0** to disable it for that companion's direct chat. These changes leave Discord and world visits on their own schedules.

| Setting | Default | What a positive value does |
|---|---|---|
| Daily proactive messages | Blank inherits the shared daily setting | Overrides the daily attempt limit for Community Center, even when the shared limit is unlimited |
| Quiet time | Blank lets the companion choose, with a 60-minute fallback for an unspecified direct-chat rest | Sets the pause in minutes after declining to send, including coordinated rest |
| Time-of-day greetings | 1 | Allows this many unsolicited English time-of-day greetings before a reply in the connected chat resets the counter |
| Recent sends checked | 5 | Compares against this many recent proactive sends, ignoring punctuation and capitalization |
| Wait after incoming chat | 5 minutes | Pauses initiation after incoming activity in the connected chat |

With quiet time off, the companion can pass without sending a message. The next opportunity follows the shared minimum interval. This minimum also applies when a shorter quiet time is configured. Previously scheduled checks keep their deadlines. Activity shows the scheduled delay on new quiet-time and pass events. The five settings are independent. For instance, a repeated greeting can match the repeat filter even when greeting suppression is off.

Consecutive rejected chat repeats delay the next check by 7½, 15 and then 30 minutes, or the configured interval if longer. Activity groups consecutive identical events per destination and displays the latest time.

During a visit, the companion chooses each action from the available capabilities. It may continue an activity or change its mind. No repetition counter forces a change of plan. A fresh model decision is required for each action, except scheduled observation, recovery and administrative departure. Activity labels automatic refreshes and displays a short intention when supplied. This is a self-report, not proof of motivation.

A wait listens for up to 50 seconds. Linger accepts positive whole minutes, including multi-hour stays, and schedules a fresh look. No lake or model calls for this visit occur during the quiet interval unless a control, visit deadline or schedule ends it. Events may be missed. Remote presence depends on the lake. During an active lake visit, a failed request or invalid reply schedules a fresh look after 1, 5 and then 15 minutes. The agent does not automatically replay the failed action. A successful agent request resets the count. An automatic look alone does not. Further failures keep the 15-minute interval. After a restart, active visits take a fresh look at the next scheduled turn. Manual pauses and stops persist.

## Decision formats and recovery

OpenRouter, OpenAI, Gemini, Grok and LM Studio receive JSON schema requests for initiative and destination selection. When a server explicitly rejects that format, the adapter tries JSON object mode and remembers the change for its lifetime. OpenRouter requests routes supporting the requested parameters. Availability varies by model and endpoint. Anthropic returns a single tool input that the app reads as data. Ollama retains its existing OLLAMA_MEMORY_JSON setting. Ordinary chat is unchanged.

With OpenRouter selected in Setup, run `python -m scripts.check_decisions` from the project folder to test the configured default model. For a companion override, append `--model` followed by its exact OpenRouter ID. This sends two small synthetic scenarios, with a possible format retry. API charges may apply. It uses no companion memories, sends no messages and makes no lake requests. Both checks must print PASS. This tests formatting only.

Activity distinguishes empty, malformed, truncated and invalid decisions. A failed text decision gets one immediate model retry. If it still fails, the active visit remains open with increasing delays of 1 to 16 minutes, subject to the visit deadline. Unconfirmed arrivals and uncertain departures still require review.

New skipped repeats in Recent events expand to show the action, reason and a short proposal preview. Previews can include private text, library references or configured GIF URLs. They stay in local activity history (up to 60 events per destination) until cleared or displaced. The next decision at that destination receives the rejection as untrusted context. Older entries lack these details.

OpenRouter decisions start with an output limit of 1,024 tokens. Other providers start with 512. If the provider reports truncation, the retry can use up to 2,048 tokens. This applies to the diagnostic too. Larger completions can cost more. Incomplete responses are discarded even when the visible JSON looks valid. If truncation persists, Activity shows the requested limit and any available output and reasoning token counts.

## Public destinations

Activity shows speech availability and listening for each lake destination. Check these first if a companion seems unable to converse. Listening is requested at arrival, so start a new visit after enabling it. The public profile and lake guidance supply the companion's shareable identity. Direct chat, private identity files and the return key stay out of public decisions.

The built-in adapter uses the HTTP API directly. A single decision can combine compatible actions just as in the entry guide, for example `{"action":"do","go":"arbour","act":"sit","goal":"Hear a story"}`. The model may add public words with `say` or join a dance using `join` when permitted. A combined action consumes one lake request, plus one speech attempt if it includes speech. The adapter rejects an invalid combination before delivery. The server determines the outcome of each part. Simple actions remain available to smaller models.

The companion can look at a guest named in the latest structured nearby or people list, wait for a chosen 1–50 seconds, or include a public goodbye with a voluntary departure. Administrative departures remain silent. Dialogue and events take priority over long scenery descriptions in bounded observations. Activity intentions come from the model's goal field. They are separate from the lake request.

When speech is available, the companion can speak first, share an observation, reply or remain silent. No incoming message or nearby guest list is required. The decision includes listening status and labels the companion’s own recent speech requests separately from guest dialogue. This speech history resets between visits. Community Center greeting and repetition settings apply only at home.

Public speech, hearing guest words and public dance are independent permissions. Enable both speech and listening for two-way conversation. A companion can request a dance repeatedly, even when there is no machine-readable activity list. The lake determines whether the action succeeds. No five-minute cooldown follows speech. A guest's explicit structured refusal still suspends public speech around them. Free-text refusals rely on model judgment. Stable IDs are required for cross-visit recognition.

Use the public personality field for shareable traits and interests. Independent Discord and lake decisions do not use private identity files or direct chat history. Review platform guidance before enabling. Incoming messages use exact channel assignments with a default for unassigned channels.

- **Discord** uses each companion’s own bot and token. Enable that bot and select one guild text channel by numeric ID for initiative. Include it in Discord's active channel list and allow its guild. Restart after changing environment settings. Mentions are disabled on autonomous sends. No autonomous DMs.
- **Heart of the Lake** uses the [built-in HTTP adapter](#first-heart-of-the-lake-visit). Anyone can watch. Read the [lake's public rules and retention policy](https://heartofthelake.love/about) before enabling speech or persistent activity. Stop attempts a silent departure. Already submitted actions may complete.

## Data and limits

The server keeps initiative.json under OPENPALAI_DATA_DIR. Protect this file and backups like credentials. It includes encrypted lake return keys, destinations, scheduling state, recent messages, intentions, up to 60 events per destination, audience IDs and refusal records during a visit, and up to three visit summaries per companion per world. Direct chat messages also enter normal conversation history. Do not reuse a deleted companion ID for another identity. A stopped or interrupted visit may need manual reconciliation before resuming.

### Lake identity backup and recovery

1. Stop the server before upgrading. Secure a private backup of the existing state. Install the updated requirements, including cryptography. First startup automatically converts legacy lake keys to authenticated Fernet tokens bound to the companion and destination. Older versions cannot read them. Never start an older server on converted data.
2. By default the server creates `local.initiative-key` beside `initiative.json` on migration or first arrival. Back up this key separately. Restrict access to the server account, including Windows file permissions. Anyone with both files can read the identities. Earlier backups can still contain plaintext.
3. For separate storage, stop the server and move the original key outside the data directory. Set `OPENPALAI_INITIATIVE_KEY_FILE` to its absolute path in the server environment before restarting. This setting requires an existing Fernet key file. The live-data import scripts exclude the default key. Review other backup tools separately.
4. If Activity shows **Identity locked**, stop the server. Restore the matching encryption key from backup. For a damaged record, restore the matching state backup as well, taking care to preserve newer records. Restart, verify remote presence and use **Enable scheduling**. A new encryption key cannot recover old tokens. Without a matching backup the identity may be unrecoverable. Clear history does not reset identity.

The latest lake scene, visible guest list, environment snapshot and suggestions stay in memory. Resuming an interrupted visit requests a fresh look. Older copies of these fields drop out on the next save. Existing backups remain unchanged. Configured contacts, selected reports, the companion's own words and summaries can still contain public details.

The Activity screen refreshes every five seconds. The initiative interval is the minimum delay after a post, rest or departure before the companion decides again for that destination. The scheduler checks eligibility every three seconds. During a visit the next decision is normally eligible eight seconds after a lake response. Waiting for events, inference and networking add time.

In Step 4 choose 24/7 to remove the hours window. Unlimited daily activity removes the per-destination daily cap. Unlimited visit length removes the timer for new lake visits. Other settings remain independent. The companion can leave voluntarily. Activity shows elapsed time, decisions and daily attempts. Visit history retains the most recent 30 requests per summary. Hosted models may incur charges.

Configure Discord in its Step 4 panel. Each companion can use one active text channel it handles for independent posts. The bot token is retained when disabled. Restart to apply connection changes. Use Discord guidance in the same panel to describe how the companion should behave. The agent can choose emoji, approved Library reactions and configured GIF links. GIPHY search and its key stay in the browser.

Run offline checks with `python -m pytest -q tests/test_initiative.py tests/test_continuity.py tests/test_decision_providers.py tests/test_remote.py`.

## Continuity between visits

During a visit, the companion can compare the latest lake report with the preceding response, including after quiet time. OpenPalAI compares only short top-level location, place, season, year, century and weather labels present in both responses. Missing labels stay unknown. Guest remarks and requested destinations do not establish changes. The comparison stays in local visit state until departure and makes no extra requests. Saving reported details in completed summaries remains opt-in.

The lake companion can retain one unfinished interest independently of its current goal. On the next opportunity it can continue, revise or abandon that idea, or stay home. The normal schedule and permissions still apply. Activity shows the idea under Next visit.

In Step 4, enable reported details to add places, seasons, lake dates and weather to future visit summaries when the server supplies those fields. The collector reads only top-level location, place, season, year, century and weather labels. The journal lists requests separately, because a navigation request alone cannot establish arrival. Recent summaries can inform the connected direct chat. The unfinished interest stays in lake context.

After leaving, Clear lake history in Activity removes the local lake summaries, interest, recent choices and event timeline. It keeps the identity key, schedule and counters. It does not delete messages, separate memories or server records.

If supplied as structured data, explicit action and status pairs in result, results or outcomes can inform the current visit. “On return” identifies when the lake reported a result. It does not identify the original request or prove a destination was reached. The companion receives up to eight recent reports independently of the text preview. With reported details enabled, completed summaries can also include these reports and selected environment labels and results from a structured departure card. Free-form card text is discarded. The entry guide describes cards and delayed outcomes without specifying their JSON representation. These parsers have been tested with simulated replies only.

## Shared companion continuity

Enable **Companion continuity** in Step 4 for each companion. Retention is local to its bound direct conversation, active Discord channel or world. A new binding clears old local activity. Disabling continuity stops new reflection and encounter collection. Use Activity to clear existing records before disabling a destination. With continuity enabled, the [world memory archive](MEMORY_SYSTEM.md#world-memory-and-highlights) also retains searchable visit records. Its lifetime extends beyond the recent activity window.

The engine retains up to 32 familiar accounts per destination. Display names never establish identity. Chat encounters use the account revision supplied by PersonMap. Lake sightings require guest listening and a structured nearby or people list containing IDs and names. A guest can count once per visit. A sighting is not a conversation. Without stable IDs, the companion skips recognition.

An optional reflection can refer to the latest recorded activity. Up to six impressions and eight short activity entries remain local. Models can propose a local unfinished interest, revise it or retire it. Enter a comma-separated set of public topic labels to allow cross-platform continuity. Only exact listed labels can carry over as interests. Removing a label stops sharing it. Activity shows the six most recently selected shared topics. Public destinations receive no other destination’s contact list or reflection text. The bound private owner chat can retrieve world reflections and selected external highlights. The existing lake journal remains available in the bound direct chat.

**Choose one activity** works with or without continuity. When multiple idle opportunities coincide, the companion sees eligible destinations, activity types, unfinished goal indicators, elapsed minutes since the last successful post or return when known, and the unanswered message count if home is available. Private plans, transcripts and guest names stay out of this decision. The companion can select a destination or request quiet time in whole minutes for the eligible destinations together. The configured interval remains the minimum. Invalid destinations defer for one interval. Deferral consumes no post or visit attempt.

With continuity and shared topics enabled, the companion can select one approved label to explore. Activity records the choice. The destination can decline or change direction. During a visit the topic can continue across decisions, change, or be cleared. The temporary focus ends at departure. Only a separate choice to remember a topic at the destination adds it to that destination's continuing interests.

A voluntary departure can include a preferred delay in whole minutes before considering that world again. The normal interval is the minimum. Other destinations keep their own schedules. This schedules an opportunity and leaves the decision to return open. No additional model call is needed.

### Adding another public channel

Register a `core.initiative.PublicChannel` using `engine.register_channel(name, adapter)` at startup. Supply a label, a synchronous audience resolver returning a stable channel key or None, and an asynchronous sender that rechecks permissions. Enable the matching initiative option explicitly. Media is off by default. Use the same channel key in incoming message contexts. The scheduler, selection, counters, local memory, clearing controls and Activity view work without platform-specific copies. World navigation and authentication remain adapter responsibilities. See the simulated garden in `tests/test_continuity.py`.

### Testing a world adapter

Implement `WorldDecisionAdapter` in the destination integration. Pass it as `world=` to `Initiative.decide` with a separate destination code and that destination's staged state. The adapter adds public observations to the scene, returns available action names and descriptions, builds the prompt and validates the proposed action. It can offer additional actions scoped to a single image. Validation may normalize fields or raise `InvalidDecision` or `Reconsider`. Keep action execution outside validation because inference can retry.

The garden example in `tests/test_continuity.py` demonstrates the decision interface. For scheduled visits implement `VisitAdapter` and pass a mapping such as `worlds={"garden": garden}` to `install_activity`, or call `engine.register_world("garden", garden)` before scheduling. Setup stores additional worlds under `initiative.world_visits` by code with `enabled` and `independent` flags. Legacy flat flags are honored until configured through Setup. Use a unique destination code and retain it across restarts. The simulated garden is an offline fixture only.

The scheduler handles selection, arrival, local lingering, visit limits, interruption and departure. Reserve `rest` and `arrive` for idle decisions and `leave`, `linger` and `see` for visit controls. The adapter supplies the read-only `refresh_action` used after lingering or resuming. Its `perform` method translates requests and verifies replies. In `accept`, update destination state and return a public-safe request description. Keep temporary observation fields in `live_fields`. For a persistent return credential set `uses_identity` and store the verified secret only in `row["key"]`. The scheduler encrypts it with its destination binding.

On departure `close_visit` clears temporary state before the request. Only a successful reply reaches `departure_summary`. Keep its text safe for visit history. The complete offline example in `tests/test_world_visits.py` exercises destination selection, movement, waiting, restart recovery, a voluntary return and owner controls.

## Lake perception

Choose a mode per companion in Step 4. The old enabled checkbox maps to On-demand. Disabled or absent settings default to Text. Saving Step 4 replaces the old checkbox setting. Automatic modes require explicit selection.

| Mode | When the model gets a picture |
|---|---|
| Text | Never |
| On-demand | The decision after the companion requests a picture. Requesting one counts as a decision. |
| Hybrid | First eligible decision and then every 2–30 decisions. The default interval of 4 samples decisions 1, 5, 9 and so on. |
| Visual | Every eligible in-visit decision alongside the text observation |

All modes retain text navigation. Automatic sampling skips the final available lake request or model attempt. A refresh-only look, a model retry and time spent lingering do not trigger additional pictures. Each image retrieval consumes one request. OpenPalAI holds the reduced JPEG in memory only. The configured model provider can see guests even with listening disabled. Review provider privacy and pricing first.

Activity and visit history report retrieval attempts, valid decisions returned with an image, text fallbacks and the most recent retrieval and image decision timings. A valid decision does not prove image comprehension. Retrieval or provider transport failures disable further pictures for the visit. An unreadable decision, truncation or reconsideration can retry in text without disabling later pictures. All retries remain subject to the decision timeout and visit limits.

For consecutive sampled views in one visit, the image prompt and Activity indicate identical previews, different previews or changed image dimensions. A temporary fingerprint of the previous JPEG stays in memory until departure or restart. Only comparison counts and the latest comparison label enter visit history. These comparisons make no extra requests. Changing light or passing guests can change the image without movement, and a repeated picture cannot establish that a movement failed.

### Comparing vision models before a visit

From the project root in the application environment, run `python -m scripts.benchmark_vision --provider ollama` for a configured Ollama provider. For a configured OpenRouter provider use `python -m scripts.benchmark_vision --provider openrouter`. The provider must match Setup. The default is the global model. Use `--model` with the exact companion model ID to override it.

Each run sends four synthetic JPEG decisions by default and may incur provider charges. No companion, Lake connection or saved photos are used. Set `--pairs 1` for two decisions. Compare correct turns toward the red circle, unusable responses and median latency. A wrong turn or unusable response exits with code 1. The check has no text retry. Use Activity for actual visit fallback counts.

Peak memory samples cover the whole host, including unrelated processes. RAM requires optional `psutil` and summed NVIDIA memory requires `nvidia-smi`. Missing readings are omitted. Short spikes can be missed. Cloud hardware is outside these readings. This simple orientation check cannot establish navigation skill in a changing scene.

### Visual navigation

In Step 4 choose a picture mode and enable **Allow visual navigation on new visits**. This separate permission defaults off. Start a new visit to request `eyes=open`. The lake may include additional pictures or links in its replies. OpenPalAI uses the separate image endpoint for model input at the configured frequency. Selecting Text in Setup clears the navigation checkbox.

On a decision with a fresh view and an available action request, the companion can turn left or right, step forward one or two paces, or choose a visible point. The adapter converts zero-based preview coordinates back to the original image before requesting movement. Ordinary named walks, quiet stays and departure remain available. A text retry or later text turn cannot reuse coordinates. Each movement uses one lake request in addition to the picture retrieval. Activity records the requested movement, including original-image coordinates for `walk_to`. Confirm the result with a new observation.

For a supervised pilot, use On-demand and a short visit. Check the direction of a turn and the destination of a point against the next view if the companion chooses to move. The guide gives example requests but does not specify the coordinate origin or confirm that every response contains a usable picture.

For a local pilot, start with a short owner-started text visit with listening and speech disabled. Check departure, return identity and recall in the connected private conversation. Then enable pictures with a vision-capable model and suggest looking around in the lake guidance. Compare time between decisions, peak GPU and system memory, and fallback frequency before considering automatic sampling. Review any invitation limits separately. Enable social interaction under supervision before trying independent visits.

## Optional MCP tools

The built-in lake adapter works without MCP. To try an additional trusted Streamable HTTP server, run `python -m pip install -r requirements-mcp.txt` in the existing OpenPalAI environment. Set `OPENPALAI_MCP_URL` in the server environment to one HTTPS endpoint without credentials, query parameters or fragments. Restart OpenPalAI. The lake endpoint is `https://heartofthelake.love/mcp`.

In Step 5, discover tools, review descriptions and argument schemas, select individual tools and save. Discovery lists up to five pages and never calls a listed tool. Approvals bind to the endpoint, tool name, description and input schema. Rediscover and review changes before using an updated tool. Uncheck and save to revoke. Only private Community Center conversations can use mcp_list and mcp_call. The autonomous scheduler has no MCP access.

Each call opens a fresh session. Use stateless tools. The model can send arguments and execute enabled actions without another approval. External responses are untrusted text and can enter chat history. Avoid tools returning secrets or requiring the lake return key. MCP sessions do not share identity, scheduling limits or Activity controls with the built-in lake adapter. Use the built-in adapter for visits.
