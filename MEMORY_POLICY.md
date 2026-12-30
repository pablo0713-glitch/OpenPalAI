# Cross-platform memory policy

This policy guides every adapter, including Heart of the Lake. See [configuration and retention](MEMORY_SYSTEM.md#recall-boundaries-and-upgrade-behavior) for current behavior. Older records without reliable labels cannot acquire verified provenance retroactively.

## Adapter contract

An incoming room adapter supplies a stable platform name, authenticated account, companion, external_instance and exact channel_id to MessageContext. The instance and channel together define the audience. Keep external_instance empty for unverified rooms so access fails closed. Use distinct channels for threads. The adapter must verify the sender, recheck the destination and call core.memory_access.trusted immediately before delivering a trusted reply. Never populate identity or permissions from model output.

For a new external platform, its companion platform_bindings entry can specify enabled, owner_id (the verified namespaced account) and trusted_rooms (a list of exact instance and channel pairs). The account must also be linked to the owner. Discord has dedicated Setup controls. A new world registers a VisitAdapter with sanitized action and journal fields. World memory access follows the bound owner chat and continuity controls.

## Who can remember what?

Each companion has its own archive. Decide access from the verified requester **and everyone who can receive the response**. Apply the same rules to spontaneous messages, tool calls and replies.

| Destination | What the companion may use |
| --- | --- |
| Owner’s private Community Center conversation | All retained channel memories for this companion, including other speakers’ contributions, trusted rooms, Lake encounters and reflections, plus owner-private memory |
| Community Center group or ordinary external room | Shared history and lore from that exact room across sessions and speakers |
| Allowlisted room, verified owner speaking | That room’s shared history plus owner-private material authorized for that audience |
| Allowlisted room, another speaker | That room’s shared history only |
| Verified owner DM | Linked owner-private memory and the direct conversation |
| Other direct conversation | That person's own conversation, isolated from the owner and other users |
| Unverified destination | No stored context until the audience can be established |

Root access excludes unrelated private DMs, other companions’ archives and credentials. It includes all retained room conversations the companion participated in, even when the owner was absent. It does not require collecting unseen messages. Keep individual profiles separate from room lore. Attribute statements to the original speaker.

## Trust is explicit and reversible

Start with an empty allowlist. Store grants by companion, platform, instance or server, exact room or thread ID and permitted private sources. Verify the owner by stable account ID. Never infer trust from a display name, an admin role, a room name or a message. A parent grant does not cover new threads. Warn the owner that everyone with access to the room may read replies, including later readers.

Recheck grants and audience before sending. Cancel a pending private reply if either changes. Revocation blocks further use of private material, including cached summaries and stored copies of private-derived replies. It cannot retract previously delivered messages. A trusted room never inherits root access.

## Heart of the Lake

Use the world and stable social space as the room when available. Label each encounter with its visit ID. When no stable space exists, isolate by visit. Keep public speech and observations distinct from personal impressions, intentions and private reflections. The companion can revisit shared lore in the same space. Private Community Center can answer both “What happened?” and “How did you feel?” using the journal and recorded reflections respectively. If only an observation survives, say so. Never infer a remembered feeling from an importance score.

Respect continuity settings, retention and clearing. Resolve records from the continuity store as well as chat search. Keep return keys and other operational secrets out of recall. Autonomous public speech has no verified owner request and uses only public context for that space.

## Source labels throughout the pipeline

| Record | Required provenance |
| --- | --- |
| Message or encounter | Stable event ID, companion, platform, instance, room or world, thread or visit when applicable, audience, speaker ID, role, time and visibility |
| Memory, note, summary, embedding or reflection | Record ID, kind, creation time, creator or model, parent IDs, original source IDs and disclosure restrictions |
| Scoring attempt | Attempt ID, target and source IDs, scorer or model version, rubric version, time, status and raw score when available |
| Importance decision | Target ID, scoring attempt or manual actor, previous and effective value, reason, time and consolidation outcome |

Expose a readable source badge and drill-down to evidence in Memory Pipeline. Distinguish pending, failed, withheld and scored records. Keep rescoring history. Importance affects ranking only. Carry labels through indexing, retries, exports and rebuilds. Mark missing historical provenance as unknown and withhold ambiguous records from automatic recall until verified.

A recap created at home keeps every contributing source. Treat mixed-source summaries as restricted to destinations allowed by **all** inputs. For a narrower audience, regenerate from permitted evidence. Never turn a home recap into a universally shareable owner fact. Invalidate dependent records when sources are cleared or access changes.

## Verification before rollout

1. Alice invents a joke in room A. After restart Bob can recall it in A, but cannot retrieve it in B. Neither can retrieve the owner’s workplace.
2. The owner grants A access to a private fact. Only the verified owner can invoke it there. Revoke access during generation and verify the reply is suppressed.
3. At home, ask about a discussion between Alice and Bob and a Lake visit. Verify speaker, space, timestamp and reflection attribution. Repeat in a group and verify isolation.
4. Trace a scored note to its original events after rescoring and rebuilding the vector index. Clear a source and verify derived content cannot reappear.
5. Repeat access checks across keyword and vector search, adjacent turns, prompt history, notes, short-term summaries, fallback results and proactive messages. Filter before ranking and model exposure.
