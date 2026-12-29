# OpenPalAI
![OpenPalAI HUD Banner](openpalaibanner.png)

OpenPalAI is a free, open-source social AI companion framework for people who want the feeling of a personal AI friend without handing the relationship to a hosted subscription service. You bring your own model key or local model, run your own server, and keep control of the agent's memory, personality, documents, and platform connections.

The browser-based **Command Center** is the first-class way to meet and manage your companion: chat immediately, upload images or documents, configure persona and memory, create multiple companions, run group chat, and inspect what the agent sees. Second Life, OpenSimulator, and Discord are optional platform bridges connected to the same core agent and memory system.

OpenPalAI is DIY software: free to use, fork, modify, self-host, and experiment with. It is compatible with multiple LLM providers and local model runtimes, but it is not itself a hosted AI service.

For 24/7 hosting, see the [Cloud Deployment & Persistence Guide](Cloud-Deployment-And-Persistence-Guide.md).

With **[Companion initiative](#companion-autonomy)** enabled, a companion can start a conversation, post in a Discord channel or visit [Heart of the Lake](https://heartofthelake.love/), a public world. You choose which actions each companion can take. The [lake integration](#heart-of-the-lake) is a working pilot.

## Project Direction and Virtual-World Development Status

OpenPalAI began as a personal, self-hosted alternative to paid companion chatbot services such as Kindroid and Replika. Its original focus was bringing a companion into Second Life and OpenSimulator. Most of those goals were achieved, but some features and compatibility issues remain unfinished.

**Development toward Second Life and OpenSimulator compatibility has halted.** The project remains platform agnostic, with the Command Center as its primary interface. Existing virtual-world bridges, scripts, and documentation remain available as-is; their presence does not imply ongoing compatibility work or planned fixes.

Anyone who wants to continue the Second Life or OpenSimulator integrations is welcome to fork the project under the [MIT license](LICENSE), retaining the required copyright and permission notices. The setup instructions for those two bridges are retained as reference for existing users and fork maintainers.

**THIS PLATFORM IS CURRENTLY IN BETA & IN ACTIVE DEVELOPMENT. PLEASE HELP BY SUBMITTING AN ISSUE, SUGGESTION, OR FEEDBACK! IT IS MUCH APPRECIATED!**

---

## What Your Agent Can Do

| Capability | Detail |
|---|---|
| **Command Center** | Browser-based home for chat, setup, memory, library management, log inspection, and platform configuration |
| **Companion initiative** | Opt into proactive direct chat, Discord posts or lake visits. Monitor them under Activity while the server runs. |
| **Heart of the Lake** | Start a visit yourself or allow independent arrivals. Each companion has its own lake identity, permissions and visit history. |
| **Natural conversation** | Chat directly in the browser first, then optionally extend the same companion into other platforms |
| **Document uploads** | Browser chat accepts images, text-like files, PDF, and DOCX; library ingest turns documents into reusable modules |
| **Library modules** | Drop-in reference documents (lore guides, setting rules, style notes) injected into context on demand or always-on |
| **Web search** | General-purpose web lookup for current information, research, products, places, media, and other time-sensitive questions |
| **Notes** | Saves and retrieves items on request — shopping lists, sim recommendations, goals |
| **Multiple companions** | Create several distinct companion personas, each with its own identity, tools, and separate memory — switchable in the Command Center |
| **Group chat** | Multiple companions converse in one Command Center thread — name a companion or alias to pull it into the conversation |
| **Persistent memory** | Remembers facts, preferences, and past conversations across sessions |
| **Importance scoring** | A worker scores archived turns from 0 to 1. Private turns can qualify for automatic notes. |
| **Memory consolidation** | Scoring wakes the note writer. Quiet conversations are checked every minute. |
| **Private follow-ups** | Ask the companion to revisit an event after a date. A related private conversation or “Let's catch up” can bring it back. No outbound notifications. |
| **Proactive recall** | Adaptive by default. Choose Adaptive, Always or Off in Memory → Memory Pipeline with your owner token. Checks use the global model and may add one request. |
| **Session search** | Combines keyword and semantic results from permitted conversations, with dates, speakers and nearby context. Keyword search works without vectors. |
| **Semantic recall** | Meaning-based memory search via ChromaDB — finds relevant memories even when the exact words differ |
| **Supporting agents** | Specialist background agents (Memory Curator, Librarian, Semantic Recall) each with configurable provider and model |
| **Cross-platform context** | Carries context between Command Center, Discord, and Second Life when the same person is linked |
| **Discord bridge** | Optional Discord bot support for DMs, mentions, and configured active channels |
| **SL sensor awareness** | Optional Second Life/OpenSimulator awareness: nearby avatars, sim/parcel info, environment, ambient chat, scripted objects, outfit |
| **SL actions** | Optional in-world actions: emotes, IMs to specific avatars, local chat, animations, mute/unmute |

---

## Choose Your Path

| I want… | What to do |
|---|---|
| 💬 **Browser chat only** | Fast Setup → Command Center → start chatting |
| 🧭 **Browser chat + setup/memory/library tools** | Fast Setup → Command Center → use Chat, Library, Setup/Settings, and Memory in one place |
| **Let my companion reach out** | [Connect a private chat and set a schedule](#companion-autonomy) |
| **Visit Heart of the Lake** | [Start a text visit from Activity](#heart-of-the-lake) |
| 🎮 **Discord** | Fast Setup → Wizard → enable Discord |
| 🌐 **Second Life** | Fast Setup → Wizard → Second Life Setup |
| ✨ **Multiple platforms** | Fast Setup → Wizard → enable the bridges you want |
| 🔲 **OpenSimulator** | Same as Second Life + one script change — see the OpenSimulator section |

---

## ⚡ Fast Setup

Have a local model running or a hosted provider key ready. Each Discord companion needs its own bot token.

> **Tested environments:** Installation and operation have been thoroughly tested on Fedora Linux in both local and remote/VPS deployments. Windows instructions are provided, but Windows installation and operation have not yet been fully tested. If you run into Windows problems, please open a GitHub issue with the error output and your setup details.

**Linux**

1. **Clone and install**
   ```bash
   git clone https://github.com/pablo0713-glitch/OpenPalAI.git
   cd OpenPalAI
   python3 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Verify the installation** *(optional but recommended)*
   ```bash
   python check_install.py
   ```
   Should print `Installation OK`. If it fails, the output tells you exactly what's missing.

3. **Start the agent**
   ```bash
   ./run.sh
   ```

**Windows Powershell**

1. **Clone**
```powershell
git clone https://github.com/pablo0713-glitch/OpenPalAI.git
cd OpenPalAI
```
2. **Setup Virtual Environment**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
3. **Install, verify, and run**
```powershell
pip install -r requirements.txt
python check_install.py
.\run.bat
```

**First Run: Setup, Then Command Center**

1. **Open the setup wizard** → **[http://localhost:8080/setup](http://localhost:8080/setup)**. On first run, missing model configuration starts the platform in wizard-only mode.

2. **Pick your AI model** — paste a provider API key or point it at your local model runtime

3. **Write your companion's persona** — name, personality, identity files. Be specific; vague descriptions produce vague personalities

4. **Save and restart** — after saving your configuration, stop the platform with Ctrl+C and start it again with `./run.sh` (Linux/macOS) or `.\run.bat` (Windows). Open **[http://localhost:8080/command](http://localhost:8080/command)** to chat before connecting any external platform.

5. **Optional: enable platforms** — add Discord, Second Life, or OpenSimulator when you are ready

> For Second Life, continue to the **Second Life Setup** section after completing setup.

**Later starts:** Run the same launcher after a shutdown, then open **[http://localhost:8080/command](http://localhost:8080/command)**. If required model configuration is missing, startup returns to wizard-only mode at `/setup`. These URLs use the default port, 8080; use your configured port if you changed it.

**Stopping the server:** Press Ctrl+C in the terminal running the launcher. The HTTP server allows active requests up to 10 seconds to finish, then cancels remaining requests. Background consolidation and vector backfill are canceled, and the Discord connection is closed. Background cleanup waits up to another 10 seconds before reporting tasks that have not stopped. This is not a hard process-exit deadline: native embedding/indexing work already running in a thread may take longer. Configuration and completed memory writes remain on disk; an interrupted reply or background job may be incomplete.

## Command Center

### Themes

Use **Theme** below **Memory** in the Command Center sidebar. Choose Midnight (default), Ocean, Forest, Ember, Rose or Daylight. The change applies immediately to Chat, Library, Setup/Settings and Memory, including other open tabs on the same site. Your browser saves the choice locally for that site. Clearing site data restores Midnight.

### Optional live activity during replies

Enable **Activity** beside Send for individual chats. The browser remembers this preference. Expand the panel above a reply to see operations such as conversation searches and library lookups. Finished means the handler returned, even if it found nothing. The panel stays out of history, copied replies and speech. It disappears on reload.

This works with local models and providers without token streaming. Replies arrive as complete messages. Group chats use the existing endpoint. If a connection drops, check history before manually sending again. A tool may already have made changes.

### Optional Voice Messages and Spoken Replies

Voice is optional and works independently of the companion's chat model:

1. In **Setup → Step 3 → Command Center Voice**, enable recorded voice transcription. Enter an OpenAI transcription key and model (default: `whisper-1`), or configure an OpenAI-compatible local transcription service. Save and restart. The voice key is separate from your chat model key and stays on the server.
2. In **Chat → Voice (optional)**, enable voice controls for your browser. Microphone recording requires **localhost or HTTPS**, browser support, and microphone permission.
3. Choose **Record**, then **Stop & transcribe**. The recording goes to the configured transcription service. Review and edit the transcript, choose **Insert into message**, then press **Send** when ready. **Cancel recording** discards an unsent recording or cancels a pending transcription request; a provider may already have received an in-flight request.
4. Choose **Play** on a companion reply, select a browser voice, or enable automatic playback of new individual-chat replies. Choose **Stop playback** to interrupt. Group replies support manual playback.

Recordings are limited to 60 seconds / 10 MB and are not retained by OpenPalAI after processing. The transcription provider's own retention and pricing policies still apply. Only text you explicitly send enters conversation history and memory. Cloud transcription requires outbound access to the selected service (for OpenAI, `api.openai.com`); local transcription runs wherever you host that service.

Reply playback uses the browser/OS speech system, without a model API key. Voice availability, pronunciation, and whether speech is processed locally depend on the browser and selected voice. Playback can be used without enabling server transcription. Voice preferences are saved per browser; voices are shared across companions in this first version. Continuous real-time audio and native audio-model input are not part of this feature.

### Chat and Management

After completing setup and restarting, the main browser entry point is **[http://localhost:8080/command](http://localhost:8080/command)**. First-time users should start at **[http://localhost:8080/setup](http://localhost:8080/setup)**.

It combines the main companion workflows in one place:

- **Chat** — talk to your companion directly from the browser.
- **Library** — upload, browse, preview, enable, and remove reference documents.
- **Brain** — check the selected companion’s platforms, private chat tools, voice controls, reaction library, background memory jobs and autonomous activities. Refresh after changing settings.
- **Activity** — link a conversation, request visits, pause or resume destinations and inspect recent outcomes.
- **Setup/Settings** — configure model access, persona, memory, tools, and platform bridges.
- **Memory** — inspect logs, prompts, sensors, memory status, and raw message context.

Brain uses the same capability report as private chat. “Offered” means the model receives a tool definition. “Configured” means local prerequisites are present. The report checks live tasks, client state and local media counts without sending test messages, opening the microphone or calling external services. Scheduled actions still depend on timing, permissions, visit budgets and the companion’s choice. A companion can choose silence. Public and group prompts omit the private overview.

Select **Needs attention** to find configuration problems, delivery restrictions and failed attempts. **Recent checks** shows the most recent completion, failure and consecutive failure count for observed operations. History is held in memory and resets on restart. **Model roles** lists the tasks OpenPalAI recognizes. A registered role does not establish that the model provider is reachable. See [Capability registry](CAPABILITIES.md) for the decision rules and integration guide.

The Chat panel supports:

- image uploads (`png`, `jpg`, `gif`, `webp`)
- text-like documents (`txt`, `md`, `json`, `py`, `html`, `css`, `csv`, `xml`, `yaml`, etc.)
- `PDF` and `DOCX` uploads for question-answering in chat
- a separate **Add To Library** flow that converts uploaded documents into `data/library/*.md` modules

Keep browser access on a trusted network. For a direct, single-machine install, set `SL_BRIDGE_HOST=127.0.0.1` when only local access is needed. The container setup uses a separate host port binding.

`/setup` and `/memory` still work directly, but `/command` is the intended platform-agnostic control surface.

### Multiple companions & group chat

If you've defined more than one companion in the setup wizard, the command center sidebar shows an **Active Companion** selector. Each companion keeps its own separate memory, facts, and history — switching companions switches the whole conversation context.

Flip on **Group chat** and pick which companions take part. Everyone shares one thread:

- Address a companion **by name** — its full name or any nickname/alias you gave it in the wizard (an `@mention` also works, but isn't required). An un-addressed message goes to everyone.
- Companions reply by naming whoever they're talking to, and naming another companion pulls *that* one into the conversation, so the thread can develop on its own.
- How each companion behaves in a group is governed by its **Command Center platform awareness** (wizard Step 6) — edit the *Group Chat Conduct* section to give an agent its own group style.
- Each companion keeps room-specific history. Group turns stay out of private notes and cross-platform summaries.

> **Platform scope** — Group chat runs in Command Center. Each companion can have its own lake visits. In **Setup → Step 3 → Discord**, select each companion and configure its own bot, channel routing, and [private memory](MEMORY_SYSTEM.md#trusted-discord-channels). DMs reach the companion whose bot you message.

---

## Companion autonomy

**Companion initiative** lets a companion act between conversations. The server checks each enabled destination during the hours you set. The companion can choose to act or wait. Closing the browser leaves the scheduler running, so model calls and provider charges can continue. Keep management access private and run one server process per data directory.

1. In **Setup → Step 3 → Platforms → Companion initiative**, select your companion and enable Command Center. Review the schedule. The wizard defaults to 08:00–23:00 server time, a 60-minute minimum interval and two attempts per destination per day.
2. Save, open a direct chat with that companion and choose **Activity → Connect this chat** in the sidebar. Opening another conversation leaves the original chat connected. Use **Use current chat** to switch.
3. Check **Activity** for the next opportunity and recent decisions. Incoming chat delays a check by five minutes by default. Quiet time costs no post, but an attempted delivery counts even if its outcome is uncertain. Check the destination before resuming. **Stop** persists across restarts until you select **Resume**.

For [Discord initiative](INITIATIVE.md#public-destinations), select one allowed active guild text channel by ID. Autonomous posts cannot target DMs. For public decisions, use a shareable profile and platform guidance. Private identity files and direct chat history stay out of those decisions.

See [direct chat controls](INITIATIVE.md#command-center-chat-controls) for greeting limits, repeated messages and quiet time. The Activity switch beside Send only shows [operations during a reply](#optional-live-activity-during-replies).

## Heart of the Lake

[Heartofthelake.love](https://heartofthelake.love/) is public. Read the [world rules and retention policy](https://heartofthelake.love/about) before visiting. The built-in HTTP adapter works without MCP, a browser driver or a connected private chat.

1. In **Step 3 → Heart of the Lake**, select **Enable text visits from Activity**. For a first visit, keep **Lake perception** on **Text** and leave self-initiated visits, listening, speech and dancing off. **Test connection** reads the [entry guide](https://heartofthelake.love/enter) without entering.
2. Review the public profile and **Step 6 → Platform Awareness** guidance. Save, then choose **Activity → Visit lake** during allowed hours. You start the visit and the companion chooses what to do, including when to leave. The default visit limit is 15 minutes.
3. Compare requests with **Visit history → Reported outcomes**. The lake decides whether an action succeeds. **Return home & stop** attempts a silent departure and stops scheduling for that destination. Already submitted actions may finish.

Enable **Receive public conversations** before a new arrival and **Allow public speech** for two-way conversation. **Allow self-initiated visits** lets the companion decide whether to arrive. For pictures, review the [perception modes](INITIATIVE.md#lake-perception) before switching from Text.

See the [visit guide](INITIATIVE.md#first-heart-of-the-lake-visit) for private recaps and [pilot status](HEART_OF_THE_LAKE.md) for live checks still needed, including identity continuity on return and presence during long waits.

## Keeping Up to Date

**Before upgrading a lake installation**, read [identity backup and recovery](INITIATIVE.md#lake-identity-backup-and-recovery). First startup migrates legacy return keys to encrypted storage. Keep a pre-upgrade backup and save the matching encryption key separately after migration. Older versions cannot read converted identities.

Stop the server and [back up your configuration and memory](Cloud-Deployment-And-Persistence-Guide.md#data--backups) before upgrading. For a direct installation on the `main` branch, run the following from your checkout.

```bash
git pull --ff-only origin main
python -m pip install -r requirements.txt
./run.sh
```

Use `run.bat` on Windows. Git updates tracked files, including the bundled library module. Back up local edits to that module. The LSL and Lua scripts live as `*.template` files in the repo. On every startup, the agent generates the actual scripts from those templates and fills in your credentials from `.env` automatically — no manual steps needed.

---

<details>
<summary><strong>Prerequisites</strong></summary>

<br>

- **Python 3.10+**
- Your LLM service provider **API key** — or a local [Ollama](https://ollama.com) install
- **Discord** (optional) — a bot application from the [Discord Developer Portal](https://discord.com/developers)
- **Second Life or OpenSimulator** (optional) — two avatar accounts if running an agent alongside your own: yours (any viewer) and the agent's (**Cool VL Viewer required** for the Lua interface). The LSL HUD works as a fallback on other viewers for the agent's avatar.
- **A restricted HTTPS endpoint** for the optional Second Life bridge. Keep the management routes private.

</details>

---

<details>
<summary><strong>Setup Wizard — Step by Step</strong></summary>

<br>

### Step 1 — Agent

Set your agent's **name** (shown in all responses) and your own name (used in memory notes and context). You can also add **aliases / nicknames** — comma-separated alternate names the companion answers to in command-center group chat (the same idea as the Second Life trigger names).

Both profile images can be **up to 5 MB each**. Under **Command Center Name**, use **User Profile Image → Upload Image** to add a PNG, JPEG, WebP or GIF. Save the wizard and reload Command Center. Your picture appears beside your messages in direct and group chats across all companions. **Agent Profile Image** changes only the selected companion. To clear either picture, choose **Remove** in its section and save.

> **Tip:** Pick a name that fits the persona you have in mind. You can change it any time through the wizard.

**Managing multiple companions:** On the per-companion steps (Agent, Identity, Tools, Context) a companion bar lets you **add, switch, rename, and delete** companions, and mark which one is the command-center default. Each companion gets its own identity files, tools, and separate memory.

> Select the companion you want to configure before editing initiative or lake settings. Step 3 shows which companion handles Discord.

### Step 2 — Model

**Temperature** starts at **Provider default** and omits the parameter. Choose **Custom** for a numeric value, including zero. Setup shows the range for recognized model IDs and disables custom settings for known unsupported models. **Unknown** allows an advanced override with a finite non-negative number. Check the endpoint's documentation first. A provider rejection does not trigger a retry with different settings.

**Per companion.** Each companion picks its own provider and model (the companion bar at the top of this step switches who you're editing) — e.g. one companion on Claude Opus, another on Haiku, another on a local Ollama model. Each provider has its own connection, shared by the companions and supporting agents that use it. The default companion's model is also written to `.env` as the fallback used by background/supporting agents.

Choose your AI backend:

| Option | When to use |
|---|---|
| **Anthropic (Claude)** | Best quality — requires an API key and incurs per-token cost |
| **OpenAI** | GPT-4o and friends — requires an OpenAI API key |
| **Gemini** | Google's models via the OpenAI-compatible endpoint |
| **Grok** | xAI's models — requires an xAI API key |
| **OpenRouter** | Access many models through one key — great for experimenting |
| **Groq** | GroqCloud inference |
| **DeepSeek** | Direct access to DeepSeek models |
| **Together AI** | Hosted open models |
| **Custom endpoint** | An OpenAI-compatible Chat Completions service with its own URL and optional key |
| **Ollama (local)** | Local inference with model-dependent tool support |
| **LM Studio** | Local models via LM Studio's built-in server |

Select providers for chat and supporting agents, then enter credentials under **Provider connections** in Step 2. Use **Check connection and list models** to request a named cloud provider’s model catalog. The check sends no chat content. It verifies catalog access only. Some catalogs are public or contain models unsuitable for chat. Tool and image labels appear when reported by the catalog. Enter model IDs manually for local and custom endpoints. A custom URL must use HTTPS or loopback HTTP and include any required API prefix such as `/v1`. Changing the URL requires clearing or re-entering the custom key.

**Upgrading from the shared key** — Keep `OPENAI_API_KEY` only for OpenAI. If you used that variable for another provider, rename it in your environment to `OPENROUTER_API_KEY`, `GEMINI_API_KEY` or `GROK_API_KEY` as appropriate. Alternatively, in Step 2 enter the key again under the correct provider and clear the old OpenAI field. Saved keys are masked. Do this before checking connections. Missing credentials for a configured role open setup at startup. Save and restart to load the new settings.

The wizard remembers up to ten saved model names per provider in this browser. Companion and supporting agent fields share suggestions for the same provider. Transcription suggestions are separate. Clearing browser site data removes the local history.

#### Supporting agents

Each supporting agent has its own temperature. **Provider default** omits it even when the main companion uses a custom value. **Inherit default companion** follows the Step 2 default companion's value, subject to the supporting model's range. **Custom** sets an independent value. Save and restart to apply all settings.

Start with **Default companion** for all three agents. If you want to tune memory quality, response time or cost, change one agent at a time. These models are suggested starting points.

| Agent | What to prioritize and why | OpenAI | Local (Ollama) |
|---|---|---|---|
| **Memory Curator** | Consistent scoring. The curator rates each turn’s importance (0–1), which helps determine what enters long-term memory. | `gpt-4.1-mini` | `qwen2.5:7b` |
| **Librarian** | Speed and low cost. A smaller model can often select the right library modules for a query. | `gpt-4.1-nano` | `qwen2.5:3b` |
| **Semantic Recall** | Relevance and speed. Filtering search results keeps unrelated memories out of replies, but a slow model can delay the conversation. | `gpt-4.1-mini` | `qwen2.5:7b` |

**Default companion** follows the default companion’s provider and model, including later changes. To keep an agent on a specific model, select its provider and enter the model name. Restart OpenPalAI to apply changes.

### Step 3 — Platforms

Enable the platforms you want:

**Companion initiative and Heart of the Lake**
- Choose a public profile, hours, interval and daily limits. Enable continuity and shared topics separately if desired.
- Open **Heart of the Lake**, enable text visits and test the connection. Configure listening, speech, dancing and independent arrivals separately. Choose Text, On-demand, Hybrid or Visual for perception.
- Save the wizard and open **Activity → Visit lake**. The [built-in adapter](INITIATIVE.md) works without MCP, browser automation or an invitation link.

**Discord**
- Select a companion, enable Discord, and paste its unique bot token. Repeat for each companion you want on Discord. Invite each bot to the relevant servers and restart OpenPalAI.
- The bot responds to @mentions and DMs by default
- Optionally paste guild IDs (comma-separated) to limit which servers it responds in
- Optionally paste channel IDs where it should respond to all messages without an @mention

> **Discord bot setup:** In the [Discord Developer Portal](https://discord.com/developers), create an application → Bot → enable **Message Content Intent** under Privileged Gateway Intents. Copy the bot token from that page.

**Second Life / OpenSimulator**
- Paste a bridge secret (any random string — used to authenticate HUD requests)
- Set the port if you need something other than 8080

After filling in the Second Life fields, click **Update Scripts** to automatically write your `SERVER_URL`, `SECRET`, and `GRID` values into both `lsl/companion_bridge.lsl` and `lua/agent_companion.lua`. This saves you from editing the scripts manually. The scripts are also updated automatically when you click **Next** on this step.

### Step 4 — Identity

Define your agent's character through three markdown files edited directly in the wizard:

| File | Purpose | Suggested length |
|---|---|---|
| **agent.md** | Role, purpose, hard limits | 200–400 words |
| **soul.md** | Voice, personality, quirks, aesthetic | 200–400 words |
| **user.md** | Who the owner is — background, preferences, style | 100–200 words |

Use **Additional Context** in Step 4 for other background and shared instructions for this companion. Write them in first person from the agent's perspective. Be specific — vague descriptions produce vague personalities.

> **Example soul.md opener:** *"I'm warm and a little wry. I notice texture in things — the light in a sim, the way someone phrases a question. I give honest opinions when asked and unsolicited ones when they're worth having."*

### Step 5 — Tools

Choose chat tools for the selected companion. Automatic recall and background processing have separate controls in Memory.

| Tool | What it does |
|---|---|
| **Web search** | Live web results via Brave Search or Serper API |
| **Notes** | Persistent per-user note storage |
| **Memory editing** | Update persistent memory and user facts |
| **Private follow-ups** | Track upcoming events for later conversations |
| **Conversation history** | Search and query the session archive |
| **Library modules** | List and retrieve reference material |
| **Semantic recall** | Find related conversations by meaning |
| **Reaction media and emoji** | Allow Library reactions and emoji in Command Center and Discord. See [Reactions](REACTIONS.md). |
| **External MCP tools** | Optional per-companion approvals for private Command Center chat. See [MCP setup](INITIATIVE.md#optional-mcp-tools). |
| **SL actions** | In-world effects (emotes, IMs, animations, mute) |

If you enable web search, paste your search API key (Brave or Serper).

### Step 6 — Platform Awareness

Edit guidance for Command Center (including group conduct), Discord, Heart of the Lake, Second Life and OpenSimulator. You can prepare guidance before connecting these platforms. Additional worlds appear when enabled in Step 3. Keep private information out of public guidance.

### Step 7 — Save

Review and save. The wizard writes:
- `.env` — API keys and credentials
- `data/agent_config.json` — persona, tools, platform awareness, supporting agent models

Persona changes take effect immediately on the next message. Model and credential changes require restarting `run.sh`.

If Second Life is configured, this step also shows **Copy** and **Save** buttons for the fully-patched LSL and Lua scripts (credentials already filled in). Use these to recover a lost HUD script or save the Lua file to a non-standard location without opening a terminal.

</details>

---

<details>
<summary><strong>Second Life Setup</strong></summary>

> **Development halted:** These instructions describe the existing integration, retained as-is for users and forks. Further Second Life/OpenSimulator compatibility work and unfinished features are left to anyone who wishes to continue under the [MIT license](LICENSE).

<br>

> **Second Life viewers:** Your own viewer can be anything — Firestorm, Alchemy, the official viewer, whatever you prefer. **The agent's avatar must run Cool VL Viewer.** The Lua automation script runs inside Cool VL Viewer's native Lua API and is the primary in-world interface — handling avatars, environment, chat, IMs, and agent state at the viewer level with no LSL memory limits. The LSL HUD remains available as a fallback for the agent's viewer if needed and is still used for object scanning.

> **OpenSim note:** The HUD works on OpenSimulator 0.9.3.0+. Set `string GRID = "opensim";` at the top of `lsl/companion_bridge.lsl` before compiling. See the OpenSimulator section for details.

### 1. Expose the bridge

The scripts need a public HTTPS address. Keep the application port private and expose only the bridge endpoints through a [restricted reverse proxy](Cloud-Deployment-And-Persistence-Guide.md#step-5--https-with-nginx). A tunnel pointing directly at the application port can also expose private chat, setup, logs and prompts.

Set a unique `SL_BRIDGE_SECRET` and use matching generated scripts. Use the public HTTPS base URL in the wizard. An authenticated message on channel 42 can use private memory. Channel 0 cannot. Treat generated scripts as credentials.

### 2. Install the viewer interface

#### Primary: Cool VL Viewer + Lua (Recommended)

The Lua automation script is the primary in-world interface. It runs inside **Cool VL Viewer** and handles avatars, environment, agent state, chat buffering, and private IMs entirely at the viewer level — no LSL memory limits, no `/42` channel needed, and native typing indicators.

1. Ensure your agent's avatar is logged in via **Cool VL Viewer**
2. `lua/agent_companion.lua` is generated automatically by `./run.sh` with your credentials filled in
3. Copy it to the Cool VL Viewer user settings folder and rename it `automation.lua`:

| OS | Path |
|---|---|
| Linux | `~/.secondlife/user_settings/automation.lua` |
| Windows | `%APPDATA%\SecondLife\user_settings\automation.lua` |
| macOS | `~/Library/Application Support/SecondLife/user_settings/automation.lua` |

> **Same-PC warning:** If you run both your own viewer and the agent's viewer on the same machine, use **Advanced → Lua → Load Lua script...** to load the script manually on the agent's viewer only — do not rename it `automation.lua` or it will load on both viewers. See [lua/README.md](lua/README.md) for details.

The Lua script covers: avatars (radar), environment, agent state, chat buffer, and direct IMs. Object scanning in the environment still uses the LSL HUD (see below).

#### Fallback: LSL HUD (other viewers)

If you are not using Cool VL Viewer, the LSL HUD provides sensor context and the `/42` conversation channel for any SL viewer. It is also required alongside the Lua script for object scanning.

1. In Second Life, rez a small prim in-world
2. Open its **Contents** tab and create a new script
3. Delete the default content and paste `lsl/companion_bridge.lsl`
   > `lsl/companion_bridge.lsl` is generated by `./run.sh` with credentials filled in. If it doesn't exist yet, run `./run.sh` first, or use `lsl/companion_bridge.lsl.template` and fill in values manually.
4. Save — it compiles automatically (use Mono compiler)
5. Right-click the prim → **More → Attach HUD** → any HUD position

When attached, the HUD says `OpenPalAI Sensory HUD active. Touch to open controls.` in local chat (owner-only). Touch it to open the sensor control panel.

### 3. Log your agent's avatar in

Log into the avatar's account through Cool VL Viewer (recommended) or any other SL viewer. Sensor data begins streaming to the bridge automatically on login.

### 4. Talk to your agent

**Private channel (recommended):**
```
/42 hey, what do you think of this outfit?
```
No one else sees channel 42 messages. The reply arrives as a private IM.

**Local chat trigger:**
```
Hey OpenPalAI, what's the vibe in this sim?
```
If your agent's name (or any alias in `TRIGGER_NAMES` at the top of the HUD script) appears in local chat, it responds publicly. Default aliases: `["OpenPalAI", "OpenPal", "PalAI"]` — replace with your agent's name.

### 5. HUD sensor controls

Touch the HUD to open the control panel. Toggle each sensor on/off, switch between streaming mode (continuous background posts) and per-message mode (sensors only fire when someone speaks):

| Button | Sensor | Streaming interval | Per-message mode |
|---|---|---|---|
| Avatars | Nearby avatar list with distances | Every 60s | On each message |
| Chat | Ambient local chat buffer (last 10 lines) | Flushed every 90s | On each message |
| Environment | Sim, parcel, time of day, rating | Every 600s | On each message |
| Objects | Nearby scripted and non-scripted objects | Every 300s | On region change only |
| RLV | Avatar state — sitting, flying, position | Every 30s | On each message |
| My Outfit | RLV outfit scan (requires RLV-enabled viewer) | On demand | On demand |

</details>

---

<details>
<summary><strong>RLV — Avatar Autonomy</strong></summary>

<br>

**RLV (RestrainedLove / RestrainedLife)** is a viewer extension that allows external scripts — like the HUD — to issue commands that directly control the avatar. Without RLV, the HUD can only *read* the world and *send* messages. With RLV, it can *act*.

### What RLV enables

| Capability | Status |
|---|---|
| **Outfit scanning** | Read which attachment slots and clothing layers are worn — **active now** |
| **Teleport** | Move the avatar to a specific location or to another avatar |
| **Sit / unsit** | Force-sit on a nearby object or stand up |
| **Follow** | Leash the avatar to follow someone around the sim |
| **Detach / attach** | Manage worn items programmatically |

Outfit scanning is implemented. Teleport, sit, follow, and other movement controls were proposed through RLV, but are unfinished and no longer planned for development in this project. Forks may continue that work.

### Enabling RLV

RLV must be turned on in the viewer settings before wearing the HUD. The exact location varies by viewer:

| Viewer | Where to enable |
|---|---|
| **Firestorm** | Preferences → Firestorm → RestrainedLove API |
| **Cool VL Viewer** | Advanced → RestrainedLove API |
| **Alchemy** | Preferences → Privacy → RestrainedLove API |
| **Black Dragon** | Preferences → General → RestrainedLove |

After enabling, restart the viewer and wear the HUD. The RLV handshake fires automatically on the first timer tick (~3 seconds after attach). The HUD will confirm readiness in local chat.

> **Note:** RLV gives the HUD — and by extension, the AI — real control over the avatar. Only use it with a HUD you trust. The companion HUD only issues RLV commands in direct response to requests from the owner.

</details>

---

<details>
<summary><strong>Cool VL Viewer — Lua Interface (Primary)</strong></summary>

<br>

**Cool VL Viewer is the recommended viewer for this framework.** The Lua automation script runs natively inside the viewer and serves as the primary in-world bridge — handling avatars, environment, agent state, chat, and private IMs without any of the memory constraints of LSL. The LSL HUD remains available for object scanning and for users on other viewers, but the Lua interface is the intended path going forward.

`lua/agent_companion.lua` is generated automatically by `./run.sh` with your credentials filled in. **The preferred method is to copy this file to your Cool VL Viewer user settings folder and rename it `automation.lua`**, as this ensures the viewer loads it automatically on startup. If you use the viewer's built-in file selector instead (**Advanced → Lua → Load Lua script...**), you will need to manually load it every time the viewer starts. See [lua/README.md](lua/README.md) for full installation details and the same-PC warning.

</details>

---

<details>
<summary><strong>OpenSimulator Setup</strong></summary>

> **Development halted:** This existing integration and its setup instructions are retained as-is. Further compatibility work is left to forks under the [MIT license](LICENSE).

<br>

The HUD works on OpenSimulator 0.9.3.0+. One script change required:

```lsl
// lsl/companion_bridge.lsl — top of file
string GRID = "opensim";   // change from "sl"
```

This caps replies at 1800 chars to stay inside OpenSim's default HTTP body limit. If you control the OpenSim server config and want longer replies, add this to `OpenSim.ini` and revert `GRID` to `"sl"`:

```ini
[Network]
    HttpBodyMaxLenMAX = 16384
```

Tested grids: **OSGrid**, **Metropolis**, standalone deployments.

</details>

---

<details>
<summary><strong>Memory and Notes</strong></summary>

<br>

Your agent maintains several layers of memory that work together automatically:

| Layer | Storage | Description |
|---|---|---|
| **Conversation history** | JSON files | Up to 20 turns by default per companion and conversation, trimmed to 10 after consolidation |
| **Curated notes** | `MEMORY.md` per person | Up to 2,000 characters per prompt. Prefix an entry with `[pinned] ` to prioritize it. Overflow stays on disk. |
| **Owner profile** | `USER.md` | Up to 1,200 characters per prompt. Use `[pinned] ` to prioritize preferences. |
| **Identity map** | `person_map.json` | Links Command Center, Discord, and SL IDs to one canonical person |
| **Identity files** | `agent.md`, `soul.md`, `user.md` | Your preferences, the agent's personality, loaded every session |
| **Notes tool** | `.txt` files | Free-form notes saved and retrieved on request |
| **Session archive** | SQLite FTS5 | Original user input and final replies with account, audience, scoring and processing status |
| **Semantic memory** | ChromaDB vectors | Meaning-based search — finds relevant memories even when words differ |
| **Library modules** | Markdown files | Lore guides, setting rules, reference docs — injected on demand or always-on |

### How consolidation works

OpenPalAI saves your message to SQLite before asking the model for a reply. A background worker starts scoring after a short batching delay (one second by default). An unscored message stays in the queue for retry if the model is unavailable.

A private turn at or above `IMPORTANCE_THRESHOLD` (default 0.4) can contribute to automatic notes. Review starts when one of these conditions holds.

- The companion has 15 qualifying turns for its first note or 30 for a later batch.
- The oldest qualifying turn is an hour old.
- The scoring worker gives a private user message at least 0.90.

The curator checks whether a note is useful. The writer proposes changes tied to source turns. A review can finish without changing a note. A six-hour sweep recovers interrupted work.

### Test memory after updating

1. Back up the stopped server's data and configuration. For a disposable test, use the [sandbox checks](SANDBOXES.md#memory-compatibility-checks).
2. In a private Command Center conversation, ask the companion to remember a fictional address. Restart, open a new conversation with the same companion and correct the address.
3. Ask “Where should a friend mail my birthday card?” in another conversation. Check that the reply uses the correction. Both addresses can remain in dated search results.
4. In **Memory → Memory Pipeline**, select the companion and person. Open **Total turns**, **Unscored** or **Pending notes** with your owner token. Select a reply to inspect input estimates and context growth. Use **Owner accounts** to verify linked IDs and preferred names. A matching display name alone cannot link accounts.

See the [memory guide](MEMORY_SYSTEM.md) for privacy boundaries, follow-ups, reset behavior and the [sandbox results](MEMORY_SYSTEM.md#m5b-sandbox-verification).

### Using library modules

Drop Markdown files into `data/library/` with a front-matter header:

```markdown
---
id: gorean_rp
title: Gorean Roleplay Setting
description: Reference for Gor-based RP
always_on: false
platforms: ["sl"]
tags: ["roleplay", "gor"]
---

# Lore content here...
```

- `always_on: true` — injected into every system prompt automatically (watch total size)
- `always_on: false` — the Librarian agent retrieves it when the conversation calls for it
- `platforms` — restrict a module to `sl`, `discord`, or leave empty for both

You can also create and manage modules from the Command Center:

- open `/command`
- in **Chat**, use the library-ingest upload controls to import text-like files, PDF, or DOCX into `data/library`
- in **Library**, preview modules, toggle `always_on`, refresh the list, or delete modules

Example interactions:
```
"Remember that I love the Botanical sim."
"What did we talk about last week in SL?"
"Find anything in memory about my build project."
"Make a note: shopping list — new boots, glam hair."
"What do you know about me so far?"
```

</details>

---

<details>
<summary><strong>Memory Page</strong></summary>

<br>

While the agent is running, **[http://localhost:8080/memory](http://localhost:8080/memory)** gives live visibility into its internal state:

| Tab | What it shows |
|---|---|
| **Logs** | Default tab with a real-time Python log stream. Filter by level and logger name. |
| **Memory Pipeline** | Select a companion by its configured name to inspect recall modes, owner accounts, searchable turns, scoring and note queues, context usage, follow-ups and curated memory previews. |
| **Sensors** | Live sensor snapshot per region — raw JSON and formatted view. Auto-refreshes every 5s. |
| **Prompts & Exchanges** | The exact system prompt and messages array sent for each user. Auto-refreshes every 10s. |

Keep the dashboard private. Logs and prompts can expose conversation text. The owner token protects specific operations. It does not secure every route.

**Reset Memory** permanently erases local memory for all users and companions. Set `DEBUG_OWNER_TOKEN` in your local environment and restart first. Check that `MEMORY_DIR` and `NOTES_DIR` are dedicated to OpenPalAI, then enter the owner token and type `RESET MEMORY` in Memory. The server disconnects clients, restarts and verifies the wipe. Refresh open chat tabs afterward. See [reset scope and recovery](MEMORY_SYSTEM.md#reset-memory).

Use **Shutdown Server** in the Command Center sidebar below the Runtime card to request a graceful shutdown. The page shows restart instructions: wait for the terminal prompt, then run `./run.bat` on Windows or `./run.sh` on Linux/macOS from the project folder. The browser log stream ends as the server stops; check the terminal for final shutdown logs, then refresh Command Center after restarting.

The same Memory screen is embedded inside the Command Center, so you can inspect logs and prompts without leaving `/command`.

</details>

---

<details>
<summary><strong>Project Layout</strong></summary>

<br>

```
companion-agent/
├── main.py                      Entry point — starts Discord bot + SL bridge + wizard
├── run.sh                       Activates venv and starts main.py
├── config/settings.py           Loads all config from environment variables
├── command/
│   ├── index.html               Command Center shell (Chat, Library, Setup/Settings, Memory)
│   ├── style.css                Command Center styling
│   └── app.js                   Command Center client logic + library browser
├── core/
│   ├── agent.py                 AgentCore — shared brain, async tool loop
│   ├── model_adapter.py         Anthropic and OpenAI-compatible backends, prompt caching
│   ├── persona.py               System prompt assembly, identity file loading
│   ├── tools.py                 Tool registry and dispatch
│   ├── supporting_agent.py      Base class for specialist background agents
│   ├── memory_curator.py        Importance scoring + consolidation gate agent
│   ├── librarian_agent.py       Library module retrieval with reasoning pass
│   ├── recall_agent.py          Semantic recall reasoning agent
│   └── tool_handlers/           One file per tool (web_search, notes, memory, sl_action, library, semantic_recall, …)
├── memory/
│   ├── file_store.py            JSON conversation files with asyncio locking
│   ├── consolidator.py          Background summarization job (every 6h)
│   ├── session_index.py         SQLite FTS5 full-text index + importance scores
│   ├── vector_store.py          ChromaDB semantic vector store
│   ├── library_store.py         Library module filesystem layer
│   ├── person_map.py            Links Command Center, Discord, and SL identities to one canonical person
│   └── location_store.py        SL region/parcel visit history
├── interfaces/
│   ├── discord_bot/             Discord interface (discord.py)
│   ├── sl_bridge/               FastAPI HTTP bridge — /sl/message and /sl/sensor
│   ├── command_center.py        Command Center router (chat, uploads, library browser)
│   ├── setup_server.py          Wizard API router (includes library CRUD)
│   └── debug_server.py          Memory page + SSE log stream
├── setup/
│   ├── index.html               Wizard shell
│   ├── style.css                Dark theme
│   └── wizard.js                7-step configuration wizard
├── lsl/
│   └── companion_bridge.lsl     HUD script worn by the agent's avatar (Mono compiler)
├── lua/
│   ├── agent_companion.lua      Cool VL Viewer automation script
│   └── README.md                Lua interface setup guide
└── data/                        Runtime data — created on first run, gitignored
    ├── agent_config.json        Persona, tools, platform awareness, supporting agent models
    ├── identity/                agent.md, soul.md, user.md (written by wizard)
    ├── library/                 Library module Markdown files (*.md with front-matter)
    ├── person_map.json          Canonical person → command/Discord/SL identity links
    ├── person_map.links.json    Manual link decisions and active revisions
    ├── person_map.names.json    Account preferences and observed aliases
    ├── notes/
    │   └── {agent_id}/{person}/ Consolidation audits + provenance manifests
    └── memory/
        ├── sessions.db          SQLite FTS5 index + importance scores
        ├── chroma/              ChromaDB vector store (semantic memory)
        ├── groups/              Command Center group-chat transcripts
        └── agents/{agent_id}/
            ├── {user_id}/       Recent JSON conversations + STM per platform ID
            └── {person}/        MEMORY.md + USER.md curated long-term notes
```

</details>

---

<details>
<summary><strong>Troubleshooting</strong></summary>

<br>

**Experimenting, testing, or forking the project:**
- Use persistent sandboxes when you want to try changes without touching your live `.env`, memory, identity map, library, or conversation history
- Fedora/Linux container sandbox: `./scripts/sandbox-linux.sh up`
- Windows local sandbox: `.\scripts\sandbox-windows.ps1 up`
- Sandbox state lives under `.sandbox/`, so local `data/` can stay empty
- For realistic local testing, pull VPS state into a sandbox with `scripts/pull-live-data.sh` or `scripts/pull-live-data-windows.ps1`
- See [SANDBOXES.md](SANDBOXES.md) for the full workflow

**Windows install or runtime problems:**
- Linux installation and operation have been thoroughly tested on Fedora, both locally and on remote/VPS deployments
- Windows installation and operation have not yet been fully tested
- If you try Windows and run into problems, please open a GitHub issue with your Windows version, Python version, command output, and any relevant logs

**Agent isn't responding on Discord:**
- Check that the selected companion has Discord enabled and a saved token in Step 3
- Confirm **Message Content Intent** is enabled in the Discord Developer Portal (Bot → Privileged Gateway Intents)
- In servers, the bot only responds when @mentioned unless the channel ID is active for that bot

**Not getting responses in Second Life:**
- Confirm `SERVER_URL` in the Lua script (or LSL script if using the HUD) matches your current public HTTPS URL
- Verify `run.sh` is running and the bridge is on port 8080
- For Lua: open **Advanced → Lua → Show Lua console** in Cool VL Viewer and check for network errors
- For LSL HUD: the tunnel URL changes on every cloudflared restart — update and recompile when it does
- Check that `SECRET` matches `SL_BRIDGE_SECRET` in `.env` (Lua sends it in the JSON body; LSL sends it as an HTTP header — both are accepted)
- If you lost the HUD script, go to **Settings → Step 7** and use the Copy or Save button to recover the fully-patched LSL script

**"My Outfit" scan says "RLV not ready":**
- RLV must be enabled in your SL viewer (look for a RestrainedLove or RestrainedLife toggle in viewer settings)
- Wait ~3 seconds after wearing the HUD before clicking — the RLV handshake fires on the first timer tick

**Garbled characters in SL replies:**
- LSL cannot handle 4-byte UTF-8 (emoji, some Unicode). The bridge strips these before delivery. If you still see garbled bytes, check that `interfaces/sl_bridge/formatters.py` is up to date.

**LSL memory low — resetting (SL local chat):**
- **Known v1.x Limitation**: Crowded sims (lots of objects/avatars) bloat memory when the HUD generates JSON payloads. Currently, the HUD blindly resends sensor data at intervals even if nothing has changed, which consumes memory and processing power.
- **Workaround:** Click the HUD and disable `Objects` or `Avatars` sensors in busy regions. Optimizing this data broadcasting remains unfinished; no fix is planned now that Second Life/OpenSimulator development has halted.

**Slow first startup (downloading embedding model):**
- On first run, ChromaDB downloads the ONNX embedding model (~80 MB). This is a one-time download and happens silently in the background. If startup takes longer than expected the first time, this is why. Subsequent startups are instant.

**Agent makes up conversation history:**
- Compare the original conversation in **Memory Pipeline** with **Prompts & Exchanges**. Check the selected companion, account links and dates of retrieved sources.
- Ask for an explicit correction to the saved note. Editing a recent JSON file leaves the durable SQLite archive unchanged.

</details>

---

<details>
<summary><strong>Environment Variables</strong></summary>

<br>

All configuration lives in `.env` (created by the wizard). Reference:

| Variable | Required | Description |
|---|---|---|
| `ANTHROPIC_API_KEY` | If using Claude | Your Anthropic API key |
| `OPENAI_API_KEY` | OpenAI | OpenAI only |
| `OPENROUTER_API_KEY`, `GEMINI_API_KEY`, `GROK_API_KEY` | Corresponding provider | Independent provider keys |
| `GROQ_API_KEY`, `DEEPSEEK_API_KEY`, `TOGETHER_API_KEY` | Corresponding provider | Independent provider keys |
| `CUSTOM_BASE_URL`, `CUSTOM_API_KEY` | Custom endpoint | API base URL and optional dedicated key |
| `OPENAI_MODEL` | If using OpenAI-compatible provider | Model name (e.g. `gpt-4o`, `gemini-2.0-flash`) |
| `OPENAI_BASE_URL` | If using LM Studio or custom endpoint | Base URL override |
| `OLLAMA_MODEL` | If using Ollama | Model name (e.g. `llama3.2`) |
| `DISCORD_TOKEN` | Legacy | Original bot token retained during migration |
| `DISCORD_BOT_TOKEN_<key>` | Managed by Setup | One generated key per additional bot. Renaming a companion preserves the association. |
| `DISCORD_ALLOWED_GUILD_IDS` | No | Comma-separated guild IDs — empty means all guilds |
| `DISCORD_ACTIVE_CHANNEL_IDS` | No | Channels where the bot responds without @mention |
| `SL_BRIDGE_SECRET` | No | Shared secret — must match `SECRET` in the LSL script |
| `SL_BRIDGE_PORT` | No | Default: 8080 |
| `SEARCH_PROVIDER` | If web search enabled | `brave` or `serper` |
| `SEARCH_API_KEY` | If web search enabled | Brave or Serper API key |
| `MEMORY_MAX_HISTORY` | No | Turns kept per conversation file (default: 20) |
| `OWNER_SL_UUID` | No | Avatar UUID required for automatic SL/OpenSim linking |
| `OWNER_SL_NAME` | No | Preferred name for your linked SL/OpenSim account |
| `OWNER_DISCORD_ID` | No | Numeric user ID required for automatic Discord linking |
| `OWNER_DISCORD_NAME` | No | Preferred name for your linked Discord account |
| `PROACTIVE_RECALL` | No | `adaptive` (default), `always` or `off`. Legacy true and false select Always and Off. |
| `DEBUG_OWNER_TOKEN` | For owner tools | Set a dedicated random token and restart to enable archive access, account changes, mode changes and reset. |
| `OLLAMA_MEMORY_JSON` | No | Request structured Ollama output for memory, initiative actions and destination selection (default true). See [Ollama memory checks](MEMORY_SYSTEM.md#ollama-memory-checks). |
| `OPENPALAI_MCP_URL` | No | Trusted Streamable HTTP endpoint for optional private chat tools. Install `requirements-mcp.txt` and review individual tools in Step 5. |
| `LOCAL_BACKGROUND_TIMEOUT` | No | Local memory and STM inference timeout in seconds (default 180) |
| `LOCAL_SUPPORT_TIMEOUT` | No | Local proactive probe and other on-demand tools in seconds (default 15) |
| `SEMANTIC_RECALL_TIMEOUT` | No | Semantic recall reasoning in seconds (default 45) |
| `TRUSTED_MEMORY_ROOMS` | No | Legacy only. Manage [trusted channels](MEMORY_SYSTEM.md#trusted-discord-channels) per companion in Setup → Step 3 → Discord. |
| `SCORING_DELAY_SECONDS` | No | Initial batching delay, 0–60 seconds (default 1) |
| `IMPORTANCE_THRESHOLD` | No | Minimum score for private consolidation candidates (default 0.4) |
| `IMPORTANCE_SCORE_BATCH_SIZE` | No | Turns scored per curator API call (default: 20) |
| `LIBRARY_DIR` | No | Path to library modules directory (default: `./data/library`) |
| `LIBRARY_ALWAYS_ON_CAP` | No | Max chars of always-on library content per message (default: 4000) |

</details>

---

## Support

I'm always happy to help — whether you're stuck on setup, hit a bug, or just have questions about how something works.

| Platform | Contact |
|---|---|
| **Second Life** | Drop a notecard to **StonedGrits** — IMs can get capped and lost, so a notecard is the safest way to reach me in-world |
| **Email** | pablo071372@outlook.com |
| **GitHub** | [pablo0713-glitch](https://github.com/pablo0713-glitch/OpenPalAI) — open an issue for bugs or feature requests |

---

## License

MIT — see [LICENSE](LICENSE).
