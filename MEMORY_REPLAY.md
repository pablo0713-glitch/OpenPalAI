# M5a · Offline memory replay

Run `python -m scripts.replay_memory` from the repository root with the project dependencies and baseline commit `33dca69` available locally. The command prints per-case JSON and exits unsuccessfully on a current regression. It extracts only the baseline Python package directories to temporary storage. The current-only regression tests also work without Git history.

## Recorded results

The first two runs produced identical JSON. Each configuration replayed the same 13 inputs against 11 synthetic archive turns. Current runtime code was at `a42134e`.

| Measure | Baseline | Adaptive with vector fixtures | Adaptive without vectors |
|---|---:|---:|---:|
| Expected source in first five | 5/6 | 6/6 | 5/6 |
| Unrelated prompts with false recall | 0/2 | 0/2 | 0/2 |
| Current question showing old fact alone | 0/1 | 0/1 | 0/1 |
| Restricted evidence in privacy cases | 4/5 | 0/5 | 0/5 |
| Scripted chat calls | 25 | 14 | 14 |
| Scripted probe calls | 0 | 11 | 11 |
| Simulated vector namespace lookups | 0 | 40 | 0 |
| Total input characters | 156,447 | 105,223 | 105,013 |
| Largest single input in characters | 7,839 | 8,697 | 8,697 |
| Paid requests | 0 | 0 | 0 |

The baseline exposed private markers to the model in a Community Center group, Discord guild, Second Life public channel and another account's search. Companion isolation passed in every configuration. These findings concern synthetic model inputs only.

Both keyword paths found the exact name, two linked-platform topics and both dated address facts. Only the supplied semantic match connected “flat tire” to “bicycle has a puncture.” Without vectors the expected fallback is to abstain on this query. Both address questions returned Oak Street first and the later Pine Street correction second. The stale-only check passes because the correction was present. Choosing the right answer remains a live-model check for M5b.

## Interpretation

Each case reopens real SQLite with empty recent history, a fixed system prompt and real tool definitions. Distinct markers identify sources across both renderers. The harness checks all requests for leaks and the last chat request for ranking. It supplies scripted queries through the default probe when invoked, otherwise through an explicit search tool round. Small talk requests no search. The replay excludes background summarization, scoring and note generation. Network attempts fail the worker.

Both default paths made 25 simulated model calls. Adaptive replaced 11 full chat calls with smaller probes. Aggregate input fell about 33%, while peak input grew about 11%. Sizes count compact JSON characters for messages, system text, tools and tool choice, excluding media and transport. They do not establish token costs or latency. Real embeddings, query selection, answer quality and live platforms were outside this replay.
