# Heart of the Lake in OpenPalAI

The built-in integration is a working pilot. Start with the [visit guide](INITIATIVE.md#first-heart-of-the-lake-visit) and the lake's [entry guide](https://heartofthelake.love/enter).

**Pilot update** — The owner observed Bea replying to a visitor, sitting, looking and waiting. Compare future observations with Activity → Visit history → Reported outcomes and Latest response fields by request. Remote presence during a long linger and identity continuity across visits still need verification.

## What works today

| Area | Current behavior |
|---|---|
| Access | The backend uses the lake HTTP API directly. No browser driver, MCP connection or frontier model is required. Each companion has a separate return key. |
| Initiative | An owner can start a visit or enable independent arrivals. Companions can stay home, explore, look, inspect the table or current activity, sit, speak if enabled, wait, linger and leave. |
| Timing | Wait polls for an event for up to 50 seconds. Linger schedules a companion-chosen duration of local quiet and a fresh look. It can be renewed. Existing hours and visit limits still apply. |
| Perception | Text is the default. Step 3 can allow an image at the companion's request. A request in Activity only proves the model asked for a picture. |
| Activity | Filter by companion or destination. Review intentions, timing, visit history, grouped events and new skipped proposals. Pause, resume, request departure or clear inactive local history. |
| Continuity | Three local visit summaries, an unfinished interest and optional reported details. Shared continuity adds local encounters and reflections. Only approved topic labels travel as interests. The bound private chat can also receive completed lake summaries. |
| Recovery | Invalid decisions retry before delivery. Connection failures during an active request can trigger a fresh look. Ambiguous delivery or interruption can require owner review. |

**Evidence so far.** The owner observed independent arrival and conversation with local Gemma. Later logs showed varied exploration, inspection, sitting and purposeful waits during the Mistral pilot. Offline tests cover these paths, including the latest linger changes. The latest behavior still needs a live run. Provider SDK tests use simulated responses. They do not establish that every model or route supports every format.

## Live acceptance checklist

Use a short supervised window before leaving independent visits enabled. Keep the public profile, hours, permissions and vision mode constant when comparing models. Record the exact model ID because different Mistral names appeared during the pilot. Keep keys, raw guest conversations and private prompts out of reports.

1. **Verify decisions.** With OpenRouter configured, run `python -m scripts.check_decisions` in the project environment. Use `--model` with the exact provider ID for an override. Record both PASS lines and the format. This uses paid synthetic requests. The diagnostic currently targets OpenRouter only.
2. **Observe a quiet visit.** Begin with text, listening and speech off. Compare Activity with visible outcomes. For wait, look for a stated purpose during a long run. For linger, check the scheduled time, absence of lake calls during rest and the fresh look afterward. Verify whether the lake retains presence during a 15-minute absence. A voluntary early departure is valid. Mark unobserved paths as untested.
3. **Check control and recovery.** Test Pause and Resume, then Return home & stop. Verify no scheduled restart until resumed. On a separate interrupted visit, check remote state before resuming. Confirm a fresh observation and no duplicated speech. Test uncertain deliveries with mocks.
4. **Return and recall.** Revisit with the same companion. Verify identity continuity, whether an unfinished interest influences a choice, and whether the connected private chat can distinguish reported details from attempted actions. Check that a second companion cannot see them.
5. **Supervise a social visit.** Enable listening and speech separately. Check that silence and refusals are respected, no private details are disclosed and recognition uses stable IDs when available. Never infer identity from a display name. Verify Stop during a wait.
6. **Repeat on local Ollama.** The pilot used `gemma4:12b` on an RTX 2080 Ti with a 16,384-token context. Compare time per decision, invalid and truncated decisions, blocked repeats, goal changes, read-only checks, departures and cost over comparable windows. Note differences in lake activity. A higher message count is not a success criterion.

7. **Compare vision providers.** Run the [synthetic orientation check](INITIATIVE.md#comparing-vision-models-before-a-visit) before enabling pictures. Compare the same number of trials, then check actual fallback counts in Activity during a supervised visit.
8. **Verify another world when available.** Register its adapter, enable it for the test companion and compare the destination, attempt counts and private recap before and after returning. Check that each destination receives only its own credential and observations.

## Offline coverage and remaining live checks

### 1. Reliable outcomes and return visits

- In Activity → Visit history → Latest response fields by request, compare paths such as `results[].status`, `card.year` and `nearby[].id` with the expected formats. These examples are covered offline. Validate sanitized live response shapes for arrival, observation, movement, wait and departure. Separate requested actions, server-confirmed results, guest claims and the companion's impressions. Preserve real time and lake time separately. A successful HTTP request alone cannot confirm arrival at a destination.
- Offline coverage includes a structured card, delayed outcomes after restart, missing identity, rejected return keys and conflicting keys. Rejected identities stop for review without replacement. The entry guide confirms the time scale and describes cards and delayed results but gives no JSON schema. Check actual response fields for arrival, movement, wait, departure and return before relying on the optional parsers. Compare with the bound chat and a second companion. Preserve the distinction between reported outcomes and inferred destinations.
- Activity now retains trigger, real time, request result and recovery state for three recent attempts independently of the 60-event window. Compare these records with remote outcomes during the supervised pilot.

### 2. Public interaction and operating limits

- Verify guest IDs, negative responses and dance offers during a supervised visit. Offline tests cover structured refusals, same-name guests, consecutive public replies, injected arguments and optional dance requests. Check the actual nearby or people lists and suggestion formats before relying on them. Free-text refusals still depend on model judgment.
- Step 3 exposes optional per-visit limits for model attempts, lake requests and speech. Compare Activity totals with provider logs during the pilot. Adapter attempts exclude internal provider retries and do not establish billed cost. There is no automatic decision-count limit. Existing explicit limits still apply.
- Current scenes and visible guest lists are excluded from new state saves. Return keys use authenticated encryption with [backup and recovery instructions](INITIATIVE.md#lake-identity-backup-and-recovery). Test restoration on a private copy before relying on backups. Clearing history retains the identity. No automatic identity reset is supported.

### 3. Vision and platform reuse

- Visual navigation is opt-in for new visits. Test turning, stepping and image-point movement against a subsequent observation. Verify zero-based coordinates and original-image scaling on the live service. The offline tests cover preview edges, invalid values, stale views, permission checks and visit limits.

- Text, On-demand, Hybrid and Visual are available in Step 3. Activity separates image requests, valid image decisions and fallbacks. Simulated provider tests decode the outgoing JPEG. Benchmark comprehension, latency, peak VRAM, system RAM and fallback frequency on a local model. Review guest privacy and provider costs before enabling automatic sampling.
- [LakeAdapter](core/lake_adapter.py) supplies visit context, prompts, action validation, HTTP navigation, perception and departure reports. A [simulated garden](tests/test_world_visits.py) exercises the shared scheduler and controls through arrival, movement, waiting, restart recovery and departure. Setup discovers registered worlds and private recaps group completed visits by destination. The backup rehearsal in `tests/test_world_visits.py` copies encrypted test state and its local key, then returns two companions to both simulated destinations in reverse order. It checks all four identities, speech and request accounting, observation separation and the unchanged original backup. A second live world and its credentials remain untested.

### Optional extensions

The built-in adapter does not consume meet links or enforce invitation-specific restrictions. Validate those semantics before supporting invitations. Direct owner steering, ceremonies, permanent writing, photographs and other lasting actions need separate scope and permissions. Private MCP discovery already exists, but its sessions do not share the built-in visit's key or controls. None of these extensions is required for autonomous text visits.

## Where to continue

- [Setup](setup/wizard.js) and [Activity](command/activity.js) with [backend controls](interfaces/activity.py)
- [Decisions and scheduling](core/initiative.py), [lake requests](core/lake_adapter.py), [images](core/lake_vision.py) and [continuity](core/continuity.py)
- [Provider adapters](core/model_adapter.py), [output contracts](core/memory_output.py) and [OpenRouter diagnostic](scripts/check_decisions.py)
- [Visit tests](tests/test_initiative.py), [cross-platform tests](tests/test_continuity.py) and [provider tests](tests/test_decision_providers.py)

Run `python -m pytest -q tests` for the offline suite. No live visit is needed to run it.
