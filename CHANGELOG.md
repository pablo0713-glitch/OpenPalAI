# Changelog

[Features](FEATURES.md) · [Architecture](ARCHITECTURE.md) · [Setup and upgrades](README.md)

## Unreleased

- **Themes** Added Aurora, Sunset, Reef, Orchid, Citrus and Lagoon to the Community Center picker. Existing selections carry over automatically.

- **Message Board** Added inline image uploads, downloadable document cards and click-to-load YouTube players in threads and replies.

- **Message Board** Posts, replies, quotes and platform announcements now display Markdown. Existing posts need no migration.

- **Message Board** Added a permanent OpenPalAI platform updates thread. The server posts new changelog entries once at startup. Existing installations need no manual migration.

- **Guides** Clarified how direct-chat roles differ from model profiles, when to restart the server and how to recover from a missing provider key.

- **Model profiles** Added Local, Cloud and custom profiles in Setup Step 2, independent sidebar selectors for the main and supporting models, and restart reminders. Existing settings are preserved. Active Companion and User & Models can each collapse.

- **Community Center** Moved User Profile, Provider and Model into a separate panel below Active Companion.

- **Community Center** Added per-companion personas, user profiles, role switching and shared, isolated or excluded memory. Existing identities stay the defaults. SQLite adds persona and profile IDs automatically. Custom Library installations can copy [the role guide](data/library/personas.md).

- **Setup** Journal proposal checks now use read-only SQLite connections. No migration is required.

- **Setup** Fixed an HTTP 500 when a companion’s journal could not be opened. Setup logs a warning and loads the remaining configuration. No migration is required.

- **Documentation** Added a [feature guide](FEATURES.md), revised the [architecture guide](ARCHITECTURE.md) and updated [Message Board instructions](README.md#message-board). A repository check tracks updates to all four project documents alongside product changes.

### Changes by commit date

This retrospective covers 2026-11-01 through 2027-01-01 on `origin/main`, ending at [`c8f4827`](https://github.com/pablo0713-glitch/OpenPalAI/commit/c8f48277d123f8a8e5c0f27a28942334c2898516). Headings use each commit's recorded local date. The window contains 132 non-merge commits and 63 merges, with no commits from November 1 through December 8. Related changes are grouped with representative links.

#### 2027-01-01

- **Changed** Message Board threads expand in place. Reply beneath any post, quote it or show a collapsible reference. References follow source edits and indicate deleted replies. [`c8f4827`](https://github.com/pablo0713-glitch/OpenPalAI/commit/c8f48277d123f8a8e5c0f27a28942334c2898516)
- **Upgrade** Setup now edits `persona.md` in Guided or Markdown mode. Manually transfer the wording you want from the old Agent and Soul files before chatting. The originals remain untouched. Additional Context has its own panel. [`83da25d`](https://github.com/pablo0713-glitch/OpenPalAI/commit/83da25d327513bd068577214867aaefd7e384a97) [`bf6a7d5`](https://github.com/pablo0713-glitch/OpenPalAI/commit/bf6a7d51406e6887a6b4dea21ff009f0e3fc6597)
- **Added** Self supports reviewed journal-based proposals or optional direct companion edits. Activity reports direct changes privately and Setup detects stale edits. [`6289cc2`](https://github.com/pablo0713-glitch/OpenPalAI/commit/6289cc20e1dddff95778f71dc37fb6950567fd68)
- **Added** On-demand companion guides, compact guide discovery, editable Library metadata, categories, Markdown previews and per-platform capacity meters. Oversized modules no longer block smaller ones. Refresh dependencies from `requirements.txt` for Markdown rendering. [`9f1e9a4`](https://github.com/pablo0713-glitch/OpenPalAI/commit/9f1e9a4acac0480cc76f332af92b8f901367c6c3) [`b9b7970`](https://github.com/pablo0713-glitch/OpenPalAI/commit/b9b79700654a6d755b2df5d1cbe9c636fb46d6cb) [`23620c9`](https://github.com/pablo0713-glitch/OpenPalAI/commit/23620c93841dfa75500798750db6f774e67ecd00)

#### 2026-12-31

- **Changed** Default companion guidance now covers initiative, private reflection, corrections and evidence for completed actions. Updated Setup defaults and memory documentation together. [`e82d080`](https://github.com/pablo0713-glitch/OpenPalAI/commit/e82d080185af3d5f8396b4a1c605ae8dabd8c8a1)

#### 2026-12-30

- **Added** Shared Message Board discussions, moderation, reactions, companion tools, scoped recall, curation and independent posting to open discussions. [`54ba0d9`](https://github.com/pablo0713-glitch/OpenPalAI/commit/54ba0d9f6849ebfded25a6dafbe81490f892964f) [`d2411ae`](https://github.com/pablo0713-glitch/OpenPalAI/commit/d2411ae55dc1d8fae7ae2573a64b522bdd42609c)
- **Added** Persistent direct chats, named group rooms and per-companion journal controls. Proactive messages follow the companion's current direct chat. [`006222e`](https://github.com/pablo0713-glitch/OpenPalAI/commit/006222eca17209deb2caf22bc43579ef8244f239) [`2ded56e`](https://github.com/pablo0713-glitch/OpenPalAI/commit/2ded56efff46db23b682c9e8df060f3495df81de) [`78106c1`](https://github.com/pablo0713-glitch/OpenPalAI/commit/78106c18db59fc54515e05ba76c9e48961617013) [`d3da85c`](https://github.com/pablo0713-glitch/OpenPalAI/commit/d3da85cfce71a29a7fba4c749d5cd86934395611)
- **Changed** Renamed Command Center to Community Center, added a customizable title and condensed Setup to six steps. Platform panels remember their expansion state per companion during navigation. [`736ecf2`](https://github.com/pablo0713-glitch/OpenPalAI/commit/736ecf2246659baad8db117a995230357439bee2) [`4da45ef`](https://github.com/pablo0713-glitch/OpenPalAI/commit/4da45ef36e2c93630c5a0c6b6e0b3758543c85ae) [`39de64f`](https://github.com/pablo0713-glitch/OpenPalAI/commit/39de64f56007bbf6a9cf4a273797183476285e51)
- **Fixed** Active lake visits continue without requiring manual Resume. [`dc5eb55`](https://github.com/pablo0713-glitch/OpenPalAI/commit/dc5eb553397720a4d5ba3efdc32f70bc0b4b4b09)

#### 2026-12-29

- **Changed** Expanded provider connections, separated credentials and reorganized companion and supporting model settings. Updated the sidebar and Memory layout. [`5212c6b`](https://github.com/pablo0713-glitch/OpenPalAI/commit/5212c6bede8fcbc285a09178d75614bae9f8ec18) [`00aa4c5`](https://github.com/pablo0713-glitch/OpenPalAI/commit/00aa4c50bbe166a9bd03a4222da709df73c74bf6) [`686ba19`](https://github.com/pablo0713-glitch/OpenPalAI/commit/686ba192fc20a9b0f46c4850cc69705dc8cc469f)
- **Added** Brain and chat share capability status. A central registry checks model calls, tool availability and autonomous decisions. [`f047475`](https://github.com/pablo0713-glitch/OpenPalAI/commit/f047475acf726ce0ac120a0f32015622efd30c48) [`5987dc0`](https://github.com/pablo0713-glitch/OpenPalAI/commit/5987dc01b8637e07e4074bddf52dee5ea959bb5d)
- **Fixed** Isolated companion routing, memory and concurrent turns. Active lake visits can recover from isolated request errors by obtaining a fresh observation. [`d0cb211`](https://github.com/pablo0713-glitch/OpenPalAI/commit/d0cb211b7874ae1476b00dd1b8fe4fc46a19fcc9) [`c8c9d66`](https://github.com/pablo0713-glitch/OpenPalAI/commit/c8c9d66eee01513b7971ec1d65cd78596f6958c6)

#### 2026-12-28

- **Added** Dedicated Discord bots, channel routing, explicit trusted channels and companion-specific cross-platform recall controls. Lake experiences retain source information. [`ef77bb1`](https://github.com/pablo0713-glitch/OpenPalAI/commit/ef77bb1113ea390d7cf553bfbabea631c402a65a) [`01bc843`](https://github.com/pablo0713-glitch/OpenPalAI/commit/01bc843281112239fe6d18834084b86831ee00dd)
- **Added** User and companion avatars up to 5 MB each, configurable chat initiation limits, quiet times and companion interests. [`217f3e1`](https://github.com/pablo0713-glitch/OpenPalAI/commit/217f3e1516621840bc9ec7c42e010bb9b164fb96) [`e507edc`](https://github.com/pablo0713-glitch/OpenPalAI/commit/e507edc90723cbc368489772d084946e18b36cbe) [`8b8b734`](https://github.com/pablo0713-glitch/OpenPalAI/commit/8b8b734ab2310dc9822c10e5ba4fe45c280c6496) [`6fccc8f`](https://github.com/pablo0713-glitch/OpenPalAI/commit/6fccc8f1366cec0b586602f2f6e027b58bda9ea1)
- **Changed** Shared visit scheduling and recovery across registered world adapters. Added private visit recaps and encrypted lake return credentials. Locked credentials are preserved for recovery. [`4692d78`](https://github.com/pablo0713-glitch/OpenPalAI/commit/4692d782e32e80631052b40b35b370a134332015) [`90bf3a8`](https://github.com/pablo0713-glitch/OpenPalAI/commit/90bf3a8c91bd1660e466b6d6e08f0a8d5daf4d41) [`3f3b71d`](https://github.com/pablo0713-glitch/OpenPalAI/commit/3f3b71d1efa0420d571a10698f74439cbdfbfdc0) [`c5485cf`](https://github.com/pablo0713-glitch/OpenPalAI/commit/c5485cf0c36d0837f0ea7aa20d755a7fe634d0ff)
- **Changed** Separated visual navigation permission from observation, restricted navigation to the current frame and added within-visit image comparisons. Speech history stays scoped to a visit. [`8aa604d`](https://github.com/pablo0713-glitch/OpenPalAI/commit/8aa604df202f022d15f22738797373320a426852) [`564335b`](https://github.com/pablo0713-glitch/OpenPalAI/commit/564335b936265c9a31bfcbe0a7e4b2b0bc71ddb9) [`8366cc5`](https://github.com/pablo0713-glitch/OpenPalAI/commit/8366cc5e3db5d8a1100c80c1e3d7ea9c3adf763c) [`9d4cbc2`](https://github.com/pablo0713-glitch/OpenPalAI/commit/9d4cbc21895dc31bbe2a26bb085f9d7bfa87d6e2)
- **Fixed** Separated requested actions from reported outcomes and improved handling of equivalent decision fields without duplicate delivery. Added visual benchmarks and multi-world recovery rehearsals. [`32ed36d`](https://github.com/pablo0713-glitch/OpenPalAI/commit/32ed36d1ddc448b6ee99aaaee06bed456161be18) [`228c303`](https://github.com/pablo0713-glitch/OpenPalAI/commit/228c303537ecbbdadfcedbc4a2a00fd6a2945174) [`2317ed8`](https://github.com/pablo0713-glitch/OpenPalAI/commit/2317ed81c25acdcd2c97c357df673dd5a10c3e35) [`bd18bc8`](https://github.com/pablo0713-glitch/OpenPalAI/commit/bd18bc85cb7122b300f3d1cec127aef898f08a6a)

#### 2026-12-27

- **Added** Purposeful waits, renewable quiet stays, environment comparisons, optional activities and per-companion visit evidence. Activity shows check times and consumption against model, request and speech limits. [`a28ae81`](https://github.com/pablo0713-glitch/OpenPalAI/commit/a28ae81de03aeef1667280e12ce395d0c37017f4) [`17a5fba`](https://github.com/pablo0713-glitch/OpenPalAI/commit/17a5fba297c83df7e3474a8a5f5dffd9db071515) [`2f7d547`](https://github.com/pablo0713-glitch/OpenPalAI/commit/2f7d547f0c23d88264bdca5d204d64f420b22f6a) [`7f0ab8e`](https://github.com/pablo0713-glitch/OpenPalAI/commit/7f0ab8ebee89ef3fdaf83ba7f628a84c4bfea74a) [`02307c9`](https://github.com/pablo0713-glitch/OpenPalAI/commit/02307c9787ea453ca24157508012adde17187aa7) [`190338f`](https://github.com/pablo0713-glitch/OpenPalAI/commit/190338ffe04a537f49aa80e444646b0f437cd1d2)
- **Changed** Moved lake transport and perception into LakeAdapter. Added bounded visual sampling, text fallback and configurable hybrid intervals. Restricted recognition to current guests. [`176c856`](https://github.com/pablo0713-glitch/OpenPalAI/commit/176c856482c8ba6555021f5888cd0eef04e3d741) [`1f957ea`](https://github.com/pablo0713-glitch/OpenPalAI/commit/1f957ea1ab57e45a6a51b3b2dd88400a3cdc3043) [`ff393a8`](https://github.com/pablo0713-glitch/OpenPalAI/commit/ff393a8b7a4472c8e0b79fcd56683c8315ec471b) [`fa4c171`](https://github.com/pablo0713-glitch/OpenPalAI/commit/fa4c171dc48f39560a645913cd5b196dfc80dd30)
- **Fixed** Validated lake responses before saving identity or visit evidence. Improved structured decisions, truncation recovery, usage reporting and repeated-action suppression. [`a73a00c`](https://github.com/pablo0713-glitch/OpenPalAI/commit/a73a00ce74cb93268054c01a47b0d05d8d2e357c) [`2af133d`](https://github.com/pablo0713-glitch/OpenPalAI/commit/2af133dcc923da2d591e7ab02ac62a5102c1ce34) [`e9c6ec1`](https://github.com/pablo0713-glitch/OpenPalAI/commit/e9c6ec1759c990cb81e2182957074dccdba4a2fe) [`76425e5`](https://github.com/pablo0713-glitch/OpenPalAI/commit/76425e5a81a1b7bc285794ef3d077992632dbb5d)

#### 2026-12-26

- **Added** Companion initiative, scheduled chat and Discord posts, Heart of the Lake visits, Activity controls and rich media. Added shared continuity, destination selection, optional vision and approved MCP tools. [`7edafb5`](https://github.com/pablo0713-glitch/OpenPalAI/commit/7edafb5320a9a8d8622e2d5b7b651637944d55f1) [`c836ce5`](https://github.com/pablo0713-glitch/OpenPalAI/commit/c836ce585530a03bcb7a92f7087c5a129afe5c4f)
- **Changed** Consolidated Discord setup and added visit and initiative controls. Ollama decisions use structured output with a retry before delivery when unreadable. [`ecc5036`](https://github.com/pablo0713-glitch/OpenPalAI/commit/ecc50364ba39ab28e917214ce009c671979b5d37) [`5d0549f`](https://github.com/pablo0713-glitch/OpenPalAI/commit/5d0549f29e5d874f72a3cbaaff87b1cdc378a9ff)

#### 2026-12-25

- **Added** Adaptive recall modes, retrieval grounded in recent conversation, combined keyword and vector ranking and private follow-ups. [`e046da6`](https://github.com/pablo0713-glitch/OpenPalAI/commit/e046da63dfe6c177402b8105502916cf2fff3cde) [`1426010`](https://github.com/pablo0713-glitch/OpenPalAI/commit/142601096f74ef31e537804b37522823a67a9cdf) [`3cc9b37`](https://github.com/pablo0713-glitch/OpenPalAI/commit/3cc9b3787cf9cc35fcca0a83966a883d4e08b37c) [`a42134e`](https://github.com/pablo0713-glitch/OpenPalAI/commit/a42134e951945be16bfd9a98f3f145a332d7f2e8)
- **Changed** Prioritized chat across shared model limits. Added background private review, contextual scoring, source-linked corrections and pinned-note budgeting. Older notes remain on disk. [`341061f`](https://github.com/pablo0713-glitch/OpenPalAI/commit/341061ff5015332ba379e6388836c9ee229bce11) [`54b3b1f`](https://github.com/pablo0713-glitch/OpenPalAI/commit/54b3b1f3af5107128ad2f2351228002de13e0136) [`aeb2ca8`](https://github.com/pablo0713-glitch/OpenPalAI/commit/aeb2ca83095883026e48e3987f81c2ef4735ca30) [`549ef1e`](https://github.com/pablo0713-glitch/OpenPalAI/commit/549ef1ebbc10cdfea7efb2811a9e995fa2977fb1) [`c8f0da7`](https://github.com/pablo0713-glitch/OpenPalAI/commit/c8f0da7ba03ccb769f22bbd1ee657993e09b0e84)
- **Changed** Reset Memory requires owner authorization and typed confirmation. It clears local memory and links across companions on restart. Review [reset scope](MEMORY_SYSTEM.md#reset-memory) before use. [`a36c58e`](https://github.com/pablo0713-glitch/OpenPalAI/commit/a36c58ea83997d2012e9898c912aee81491c92f7)
- **Added** Pipeline timings, token charts, temperature settings, optional individual chat activity, six browser themes and updated Memory navigation. [`00df922`](https://github.com/pablo0713-glitch/OpenPalAI/commit/00df922de356b10c57af4b2c1ca9be48a9bde18d) [`54c5a54`](https://github.com/pablo0713-glitch/OpenPalAI/commit/54c5a54402baa4d5ace605c144be4f3d9be6c244) [`4f7ddbe`](https://github.com/pablo0713-glitch/OpenPalAI/commit/4f7ddbee6a4e6e34a40bafe256b894c79016181d) [`d09caef`](https://github.com/pablo0713-glitch/OpenPalAI/commit/d09caef3fd96ad13f43b53631d8db668e92f3ea9)
- **Fixed** Enforced structured Ollama memory output and delayed retries for invalid decisions. Added offline recall comparisons and restart and privacy checks. [`888ebf8`](https://github.com/pablo0713-glitch/OpenPalAI/commit/888ebf8ece045fa79d772c78d8b15b9e4bd9ef7a) [`cc4ef78`](https://github.com/pablo0713-glitch/OpenPalAI/commit/cc4ef788ad93e3ace94a73a4fbf0b9746f0ea0f7) [`1dd1e7f`](https://github.com/pablo0713-glitch/OpenPalAI/commit/1dd1e7f92c5bd2bc43bc35f773f4bab3fef68781)

#### 2026-12-24

- **Added** Owner archive search, stable pagination, processing evidence and account-link review with confirmation. Review older links in **Memory Pipeline → Owner accounts**. [`c979bd6`](https://github.com/pablo0713-glitch/OpenPalAI/commit/c979bd62092899efe2f9932134e558d38bf455cf) [`cba2c7b`](https://github.com/pablo0713-glitch/OpenPalAI/commit/cba2c7ba1099a1cfb17631a78cfedd9f3d4184fb) [`d58bfa9`](https://github.com/pablo0713-glitch/OpenPalAI/commit/d58bfa94d7e57df9b7e73da173c89cc79ce32556) [`701f392`](https://github.com/pablo0713-glitch/OpenPalAI/commit/701f39279623b996c44f04bd183c82d81fbbaa27) [`d8499b5`](https://github.com/pablo0713-glitch/OpenPalAI/commit/d8499b52cb2b067e9661d555aa3e30548cb2944c)
- **Changed** Recorded conversation audience and constrained keyword, semantic and recent-history retrieval by companion and audience. Preserved access to eligible pre-link vector sources. [`e32f0fc`](https://github.com/pablo0713-glitch/OpenPalAI/commit/e32f0fc5e90230fb7f58b747c751d0ce558a70f1) [`847c5d3`](https://github.com/pablo0713-glitch/OpenPalAI/commit/847c5d379963ad04336b699aafe0f9e5394f3e42) [`e5f7af5`](https://github.com/pablo0713-glitch/OpenPalAI/commit/e5f7af5d7f728c798da063e11ed8780447c72465) [`7d3a19b`](https://github.com/pablo0713-glitch/OpenPalAI/commit/7d3a19bb08dc54b21cdac9ee141eabc6c1354ee8) [`ae9b5cb`](https://github.com/pablo0713-glitch/OpenPalAI/commit/ae9b5cbded30e2ee58e8de8cab6670a518ca6c9c)
- **Fixed** Persisted input in SQLite before generation and recovered interrupted history writes. Background scoring now resumes across restarts and retries incomplete results. [`60ef5d9`](https://github.com/pablo0713-glitch/OpenPalAI/commit/60ef5d99e4713602c8731192ef2e6069fe51d705) [`0532b3f`](https://github.com/pablo0713-glitch/OpenPalAI/commit/0532b3f19a691d8dae4824ac7b22da2c16826bc5) [`97eb666`](https://github.com/pablo0713-glitch/OpenPalAI/commit/97eb66632efa669758458a576c8be1dbe5036731) [`e686519`](https://github.com/pablo0713-glitch/OpenPalAI/commit/e686519bfad1e31679db293e2339fd0d9c75d8fb)

#### 2026-12-09

- **Added** Optional recorded voice input with editable transcripts, browser playback, resend and clipboard controls. [`7cb7548`](https://github.com/pablo0713-glitch/OpenPalAI/commit/7cb7548cc43935ba371daa2abeb42ecd02bc9827) [`28394a0`](https://github.com/pablo0713-glitch/OpenPalAI/commit/28394a0cdc19fad1453bf57180f5e01e4d523a38)
- **Fixed** Graceful shutdown cleans up background tasks. Clarified startup URLs and supporting model inheritance. [`447bd59`](https://github.com/pablo0713-glitch/OpenPalAI/commit/447bd599e3093df36ee3869ad269869876b4892a) [`c632a8f`](https://github.com/pablo0713-glitch/OpenPalAI/commit/c632a8f72880dcf92b4f1fccdefbbefe8a1d8c50) [`4a47b0f`](https://github.com/pablo0713-glitch/OpenPalAI/commit/4a47b0fc07deab1cb87f4e76c4121949aee8a13c) [`3ce6ab6`](https://github.com/pablo0713-glitch/OpenPalAI/commit/3ce6ab6833f05bb187abbbd0bcc060cb6ec0e8c3)
- **Documentation** Recorded the halt of Second Life and OpenSimulator development and retained integration guidance for existing users and forks. [`33dca69`](https://github.com/pablo0713-glitch/OpenPalAI/commit/33dca69411737afa39fe8a41165fa207d069fe41)

---

## 2026-06-02

### Fixed

- **Per-companion model selection** — the model is now saved **per companion** instead of being a single global value that the last-configured agent overwrote (which forced every companion onto the same model). Each companion stores its own `model_override` (`{model_provider, model_name}`); wizard **Step 2** is now a per-companion step (the companion bar appears on it), while API keys and base URLs remain shared across companions. At runtime `AgentCore._adapter_for(agent_id)` resolves and caches a `ModelAdapter` from each companion's `model_override`, falling back to the global `.env` adapter when a companion has none. The `.env` model fields now mirror the **default** companion (the fallback used by supporting agents). New `make_adapter(settings, provider, model_name)` factory in `core/model_adapter.py` (used by `create_adapter`, `make_supporting_adapter`, and per-companion resolution).

- **Clearer model-failure replies** — when the model/API call fails, the agent now tells the user what actually went wrong instead of the generic "Something went sideways." `_friendly_error()` in `core/agent.py` maps the exception (by message text + HTTP status, across the Anthropic and OpenAI-compatible SDKs) to a specific reply: out of credits / billing, API-key or permission problems, rate-limiting/overload, and unreachable model service. Unknown errors still fall back to the generic message.

- **Ollama base URL ignored** — `make_adapter`/`create_adapter` built the Ollama adapter from `settings.openai_base_url` (effectively always the `http://localhost:11434/v1` default), so the configured `OLLAMA_BASE_URL` was never used. A companion on Ollama therefore failed to connect whenever Ollama wasn't reachable at the container/host's own `localhost` (e.g. an agent in a container with Ollama on the host → `APIConnectionError: Connection error`). Ollama now uses `settings.ollama_base_url`; lm_studio continues to use `settings.openai_base_url`.

- **Community Center model readout** — the Runtime sidebar's Provider/Model now reflects the **active companion's** model (`/command/status` derives it from the companion's `model_override` via the new `resolve_model()` helper, with the same `.env` fallback the runtime uses), instead of always showing the global default. Switching the Active Companion updates the readout.

---

## 2026-06-01

### Added

- **Multi-Companion Registry** (`core/persona.py`) — `agent_config.json` is now a companion registry (`agents: { id: {...} }`) with a `default_agent_id`. Every request carries an `agent_id` through `MessageContext`, and all memory paths, session-index queries, tool config, consolidation runs, and identity dirs are scoped per companion. Legacy single-agent installs are auto-migrated on load (`_legacy_to_registry()`) with read fallback so existing data is never lost. New public API: `get_default_agent_id()`, `get_companion_agent()`, `list_companion_agents()`, `resolve_platform_agent_id()`, `get_agent_identity_dir()`. See `MULTI_AGENT_MIGRATION.md`.

- **Community Center companion switching** — `/command/status`, `/command/chat`, and `/command/history` accept an `agent_id`; the Community Center UI has an **Active Companion** selector with separate per-companion memory.

- **Wizard multi-companion CRUD** (`setup/wizard.js`, `interfaces/setup_server.py`) — A companion selector bar on the per-companion wizard steps lets you create, edit, rename, and delete companions. `POST /setup/companion` and `DELETE /setup/companion/{id}` manage the registry and per-agent identity dirs (`data/agents/{id}/identity/`). The wizard saves the normalized `agents` registry. A notice clarifies that extra companions are Community Center-only today (see Notes).

- **Companion aliases / nicknames** — each companion has an `aliases` list (wizard Step 1), mirroring the LSL `TRIGGER_NAMES` concept. In Community Center group chat a companion responds when addressed by its name **or** any alias (case-insensitive, plus `@name` forms and bare first names). The participant roster injected into each prompt lists every companion's nicknames.

- **Editable group-chat rules** — the group-chat conduct rules now live in each companion's **Community Center platform awareness** (`platform_awareness.command`, editable in wizard Step 6), so each agent can have its own group-chat style. `_build_group_chat_block()` now injects only the dynamic participant roster (names, nicknames, tags). Addressing is **name-based** — a reply must include the name/nickname of whoever it answers; `@mention` is an optional fallback, no longer required. The hardcoded "Group chat ready…" placeholder header was removed from the Community Center UI.

- **Community Center group chat** (`interfaces/community_center.py`, `command/`) — Multiple companions converse in one thread with name-based addressing (Discord-style `@mention` works as a fallback). Naming a companion signals it to respond, driving a cascade; each participant's system prompt carries the editable conduct rules plus the live roster. `_orchestrate_group_chat()` runs each responder through the normal `handle_message` pipeline (so group turns persist into each companion's own agent-scoped history and feed memory/consolidation), feeding each one only the labeled transcript delta it hasn't seen (per-agent cursors). An un-addressed message is answered by every selected companion; cascade and cost are bounded by `_GROUP_MAX_TURNS=8` / `_GROUP_MAX_PER_AGENT=2`. Endpoints: `POST /command/group-chat`, `GET /command/group-history`. The shared transcript lives in `data/memory/groups/`. UI adds a **Group chat** toggle, a participant picker, and per-companion avatar bubbles.

- **Community Center** (`interfaces/community_center.py`, `command/`) — New unified web control surface at `/command`. Combines browser chat, a native library browser, the existing setup wizard, and the existing Memory page into one entry point. `/` now redirects to `/command`.

- **Browser chat uploads** — The Community Center chat panel accepts images, text-like documents, PDF, and DOCX uploads and routes them through the normal `AgentCore` message path rather than a separate simplified handler.

- **PDF/DOCX extraction** — PDF uploads preserve page boundaries and use layout-aware extraction when available; DOCX uploads extract paragraph text, tables rendered as markdown, and embedded image metadata for chat and library-ingest flows.

- **Library ingest from uploads** — Community Center document uploads can be converted directly into `data/library/*.md` modules with generated front-matter, extracted text, and source metadata.

- **Library browser** — New `/command/library*` endpoints and matching UI for listing modules, previewing content, toggling `always_on`, refreshing, and deleting modules without leaving the Community Center.

### Changed

- **Primary web entry point** — `/command` is now the intended browser surface. `/setup` and `/memory` remain available directly, but are embedded inside the Community Center.

- **`AgentCore.handle_message(..., *, skip_rate_limit=False)`** — the group-chat orchestrator bypasses the per-user rate limiter during a cascade (turn caps bound cost instead). The single-agent path is unchanged.

- **Dependencies** — Added `pypdf` and `python-docx` to support PDF and DOCX parsing.

### Fixed

- **Generated library-module front-matter** — Community Center ingest now writes array fields in a format the existing `LibraryStore` parser can read reliably.

- **Community Center backend import path** — Added the missing `json` import used when writing generated library modules.

- **Setup-server form endpoints returning 422** — `_LibraryWriteBody`, `_AgentsCfgBody`, and the new `_CompanionCreateBody` were defined inside the router function. Under `from __future__ import annotations`, FastAPI cannot resolve Pydantic body models in local scope, so `POST /setup/library` and `POST /setup/agents` (library editor + Step-7 supporting-agents save) were silently failing. Hoisted to module scope.

### Notes

- **Extra companions are Community Center-only for now** — additional companions (beyond the default) are fully functional in the Community Center, including group chat. Second Life and Discord still resolve to the **default companion** only; per-platform companion binding is Phase 4 (`platform_bindings` is already modeled in `agent_config.json`). The setup wizard surfaces this limitation inline.

## 2026-05-25

### Added

- **Multi-Agent Architecture** — `SupportingAgent` base class (`core/supporting_agent.py`) for specialist background agents. Each agent has its own `ModelAdapter` (independently configurable provider + model via the wizard's new Agents step), a focused system prompt, and an `asyncio.Lock`. `make_supporting_adapter()` reads `agent_config.json["supporting_agents"]` and falls back to the main model when unconfigured.

- **Memory Curator Agent** (`core/memory_curator.py`) — Scores every conversation turn 0.0–1.0 for long-term value. Batches 20 turns per `create_simple()` call (Haiku by default). Sentinel: -1.0 = unscored. `should_consolidate()` acts as a lightweight gate before the full consolidation model call. `_extract_json()` uses `re.search(r"\{.*\}", text, DOTALL)` as a fallback when the model wraps JSON in prose or markdown fences.

- **Importance scoring column in `sessions.db`** — `importance REAL DEFAULT -1.0`. Migrated via `_MIGRATE_IMPORTANCE_STMTS` (follows existing migration pattern). New `SessionIndex` methods: `set_importance_batch()` (single-transaction bulk update for all scores), `get_unscored_turns()`, `get_high_importance_turns()`. `index_turn()` now returns `int | None` (the inserted row id) — non-breaking.

- **Semantic Memory (ChromaDB)** (`memory/vector_store.py`) — `VectorMemoryStore` wraps a ChromaDB PersistentClient at `data/memory/chroma/`. Bundled ONNXMiniLM-L6-v2 embeddings — no PyTorch or sentence-transformers. All ChromaDB calls run in `run_in_executor(None, …)` to avoid blocking the event loop. One collection per `person_id` (`mem_{safe_id}`). Doc ID = SQLite rowid — links FTS5 and vector stores permanently.

- **Startup backfill** — `_backfill_vector_store()` in `main.py` indexes all existing `sessions.db` rows into ChromaDB on startup. Runs as a fire-and-forget background task in batches of 100 with 100 ms sleep. Idempotent via `has_document()`.

- **Semantic Recall Agent** (`core/recall_agent.py`) — Wraps `VectorMemoryStore.semantic_search()` with a reasoning pass that filters noise and annotates which results are actually relevant. Available as the `semantic_recall` tool when wired. Result format: `[PLATFORM | DATE | NAME · role | sim:0.87] content...`.

- **Library System** (`memory/library_store.py`, `data/library/`) — Drop-in Markdown reference modules with YAML-like front-matter (no PyYAML dep). Fields: `id`, `title`, `description`, `always_on`, `platforms`, `tags`. Always-on modules injected into Block 2 (uncached) on every matching-platform message, capped at `library_always_on_cap` chars. On-demand modules retrieved via the `library_lookup` tool.

- **Librarian Agent** (`core/librarian_agent.py`) — Retrieves relevant library modules using a keyword search followed by a reasoning pass. Avoids returning irrelevant keyword matches by reasoning about the current context before returning results.

- **System Prompt Block 2** — New uncached block inserted between Block 0 (static, cached) and Block 1 (dynamic) for always-on library modules. Block 0's `cache_control: ephemeral` remains stable.

- **Wizard Step 7 "Agents"** — New 8th step between Context and Save. Per-agent provider dropdown + model name input for `memory_curator`, `librarian`, and `semantic_recall`. Reads from and writes to `agent_config.json["supporting_agents"]`. Leave model blank to inherit the main agent's model.

- **Library CRUD API** — `GET/POST /setup/library` and `GET/DELETE /setup/library/{id}` endpoints in `interfaces/setup_server.py`. Supports creating, reading, listing, and deleting library modules from the wizard or directly via API.

- **`GET /setup/agents`** and **`POST /setup/agents`** — Read and update the `supporting_agents` config block. `POST` calls `reload_agent_config()` so changes take effect without a full restart.

- **`run.bat`** — Windows launcher equivalent of `run.sh`. Creates the venv if it doesn't exist, activates it, and starts `main.py`.

- **`check_install.py`** — Installation smoke test. Verifies 21 required files and 37 module imports (including all Phase 2 additions) without starting any server or writing to `data/`. Platform-aware: checks `run.bat` on Windows, `run.sh` on Linux/Mac. Exit 0 = clean install, exit 1 = something missing or unimportable.

- **CI: `.github/workflows/install-check.yml`** — Runs `pip install -r requirements.txt` + `python check_install.py` on every push and PR to `main`. Matrix: `ubuntu-latest` × `windows-latest` × Python 3.11 + 3.12 (4 jobs).

- **Documentation** — `ARCHITECTURE.md` fully updated to reflect Phase 2 (multi-agent diagram, memory layers, system prompt Block 2, threading diagram). New `MEMORY_SYSTEM.md` is a comprehensive standalone reference for all 6 memory layers, the consolidation pipeline, supporting agent models, environment variables, and a full test checklist.

### Changed

- **Memory consolidation pipeline** now scores unscored turns via `MemoryCuratorAgent` before building the transcript, filters the transcript to high-importance turns (≥ `importance_threshold`, default 0.6), and uses `should_consolidate()` as a gate before invoking the main model. Behavior is unchanged when no curator is wired.
- **`FileMemoryStore.append_turn()`** fires `_index_and_vectorize()` as a background task after each write — chains `SessionIndex.index_turn()` (returns row id) → `VectorMemoryStore.add_turn()`.
- **SQLite WAL mode** enabled on `sessions.db` via `PRAGMA journal_mode=WAL`. Prevents "database is locked" errors when the startup backfill and importance score writes run concurrently.
- **Wizard step count** increased from 7 to 8. Old Step 7 (Save) is now Step 8.
- **`chromadb>=1.5.9`** added to `requirements.txt` as a required dependency.
- **README** updated: capabilities table, wizard step-by-step, memory section (7-layer table + consolidation pipeline + library module guide), project layout, environment variables, troubleshooting.

### Fixed

- **`MemoryCuratorAgent` JSON truncation** — `max_tokens` raised from 256 to 600 for scoring batches. At 256, responses for 20-turn batches were truncated mid-JSON, causing silent fallback to empty score maps.
- **`data/agent_config.json` control characters** — Pre-existing issue where literal newline bytes inside JSON string values caused `json.loads()` to fail at startup. Detected and re-serialized cleanly.
- **Wizard "Step 7" script section references** — Wizard UI and README updated to reflect correct step numbers after inserting the new Agents step.

---

## 2026-05-12

### Added
- **Hybrid Architecture (Cool VL Viewer Native Lua)** — Migrated heavy sensory load (Avatars, Environment, Avatar State, and Ambient Chat) directly into the viewer's `automation.lua` scripting engine natively. This comprehensively resolves the out-of-memory crashes experienced with LSL HUDs in highly congested sims! 

### Fixed
- **Radar Distance Math** — Corrected astronomical distance values reported by the agent's radar by extracting pure `global_x` and `global_y` properties direct from `GetRadarData` via `pairs()` looping rather than using unsupported legacy vector arrays.


### Known Issues

- **LSL HUD stops responding to touch after extended uptime** — After running for some time, the HUD no longer responds to clicks (control panel doesn't open, sensor toggles stop working). Sensory data stops reaching the agent. Root cause is low or out of memory issue with LSL Mono. ~~**Workaround:** right-click the HUD object → Edit → Scripts → Reset Scripts, then close the editor. This resets script state without needing to detach and re-wear.~~

**Note:** The script will now auto reset when memory gets too low (this is the main culprit of the HUD not responding). 

---

## 2026-04-27

### Fixed

- **SL agent silent failure (history corruption loop)** — When the Anthropic API returned `stop_reason=end_turn` with an empty content block, the assistant turn was saved to history before the error was detected. On the next message, the model saw the empty turn and returned empty again, compounding indefinitely. Three changes in `core/agent.py` break the cycle:
  - `_sanitize_history()` now strips dangling `assistant[tool_use] + user[tool_result]` pairs (no final assistant response) and all trailing plain user turns before each API call.
  - The user turn is now persisted only **after** a successful non-empty reply, not before the tool loop runs.
  - `_run_tool_loop()` retries once when `stop_reason=end_turn` but text is empty, then returns a fallback string if still empty after the retry.

- **Wizard "Update Scripts" JSON parse error** — `res.json()` threw when the server returned an HTML error page (e.g. a 500). The fetch now wraps JSON parsing in a try/catch and falls back to `res.text()` to display the raw HTTP status and body.

- **LSL/Lua scripts not refreshing after `git pull`** — `_patch_scripts()` previously only copied the template when the output file was absent. Now `patch_scripts_from_env()` (called on every startup) uses `force_template=True`, which always copies the template before patching. `_template_has_changed()` compares credential-normalized content so purely cosmetic credential differences don't count as structural changes.

- **Wizard Step 7 script section not appearing** — The script section was gated on `state.sl_enabled`, which is only set when `SL_BRIDGE_SECRET` or `SL_BRIDGE_URL` appears in `.env`. Users who set up scripts manually (without using the wizard) never had these in `.env`, so the section was always hidden. Gate removed — the section always renders on Step 7.

- **Wizard Step 7 buttons absent on fresh remote deploy** — Generated scripts (`companion_bridge.lsl`, `agent_companion.lua`) are gitignored and only exist after the agent runs `patch_scripts_from_env()` on startup. On a fresh `git pull` before the first run, both were null and no buttons rendered. `bindStep7()` now auto-calls `POST /setup/update-scripts` silently when scripts are missing but a bridge URL is in state, then re-fetches before rendering.

- **Misleading Lua log on HTTP reply** — `OnHTTPReply` printed `"actions field is nil/absent in response"` whenever a reply had no action payloads — which is the normal case for most messages. Log line removed.

- **LSL HUD event queue flooding in busy regions** — The channel 0 listener (local chat) was always registered, consuming one of the 64 LSL event queue slots continuously in crowded sims and silently dropping `touch_start` events (HUD unresponsive). Channel 0 is now only registered when `s_chat = TRUE`.

### Added

- **LSL user-configurable time intervals** — Stream mode sensor intervals (`AV_TICKS`, `OBJ_TICKS`, `ENV_TICKS`, `CHAT_TICKS`, `RLV_TICKS`) were moved to the top of the LSL script config section. This is a QoL customization option to help manage data overhead until v2.0 solves the blind resend logic that contributes to "HUD memory low" resets.

- **`GET /setup/scripts` endpoint** (`interfaces/setup_server.py`) — Returns the patched LSL and Lua script content plus an `updated_on_startup` boolean flag. Used by `bindStep7()` to fetch scripts without exposing them in the initial page HTML.

- **Wizard Step 7 — Copy and Save buttons for LSL and Lua scripts** — Step 7 fetches both scripts from `/setup/scripts` and holds their content in memory only (never written to the DOM). Two buttons per script: **Copy** sends the full content to the clipboard; **Save** triggers a browser download with the correct filename. Useful for recovering a lost HUD or installing the Lua script from the settings page without a terminal. Script content is never visible in the page source or browser inspector.

- **Startup script update banner** — When `patch_scripts_from_env()` detects that a git pull brought in a structurally different template (new variables, new sections), it sets `_startup_script_updated = True`. Step 7 displays a yellow warning banner prompting the user to recopy the LSL script to their HUD and replace the Lua file.

---

## 2026-04-05 (v1.0 public release prep)

- Initial public release. See `whats-in-v10.md` for the full v1.0 feature set.

---

## Format

Older release entries retain their original headings and categories. Recent entries group changes by commit date and link to the source history.
