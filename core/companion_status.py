"""Safe, read-only capability snapshot for Brain and the conversation prompt."""
import asyncio
import re

from core import visit_limits, world_vision
from core.capability_registry import registry
from core.initiative import chat_controls, daily_limit, gif_choices, limit
from core.lake_adapter import LakeAdapter, navigation_enabled
from core.persona import get_agent_config
from memory import reactions


def media_counts(public):
    with reactions.database() as db:
        return db.execute("SELECT count(*), count(CASE WHEN mime='image/gif' THEN 1 END) "
                          "FROM media WHERE discord >= ?", (int(public),)).fetchone()


async def snapshot(agent, ctx, definitions):
    rows = []

    def add(group, name, state, detail='', *, capability_id=None):
        row = dict(group=group, name=name, state=state, detail=detail)
        if capability_id:
            row['id'] = capability_id
        rows.append(row)

    counts = {}
    async def library_counts(public):
        if public not in counts:
            counts[public] = await asyncio.to_thread(media_counts, public)
        return counts[public]

    cfg = await asyncio.to_thread(get_agent_config)
    aid = ctx.agent_id
    comp = cfg['agents'].get(aid, {})
    options = comp.get('initiative', {})
    tools = comp.get('tools', {})
    names = {item['name'] for item in definitions}
    home = ctx.platform == 'command' and ctx.audience == 'private'
    if home:
        add('Platforms', 'Community Center', 'Connected', 'Private and group chat, image and document uploads. Image understanding depends on the model.')
        for group, label, cap in registry.inventory(agent, ctx):
            add(group, label, cap.state, cap.reason, capability_id=cap.id)
        add('Platforms', 'Second Life voice', 'Unavailable', 'The legacy endpoint is a stub.')
        if tools.get('sl_action', True):
            from core.tools import _SL_ACTION_ENUMS
            add('Platforms', 'In-world actions', 'SL only', 'Client dependent: ' + ', '.join(_SL_ACTION_ENUMS['lua']))
        else:
            add('Platforms', 'In-world actions', 'Off')
        for title, state in getattr(agent, 'voice_status', {}).items():
            add('Voice · Community Center', title, state, 'Microphone audio becomes text for review before sending.')
        for name, job in getattr(agent, 'memory_jobs', {}).items():
            label = 'Memory importance scoring' if name == 'memory-scoring' else 'Memory consolidation and curation'
            if name == 'board-memory':
                label = 'Board indexing and discussion summaries'
            add('Background memory', label, 'Stopped' if job.done() else 'Running',
                'Task status only. Check Memory for processing results.')
        engine = getattr(agent, 'initiative_engine', None)
        running = bool(engine and not agent.initiative_task.done())
        add('Autonomy', 'Activity scheduler', 'Running' if running else 'Offline',
            f"Minimum interval {limit(options, 'interval', 60, 1440, 5)} min. Actions are scheduled, never direct chat tools.")
        for key, title, detail in [
            ('coordinate', 'Choose a destination', 'Choose among multiple due activities or rest.'),
            ('continuity', 'Continuity', 'Carry interests, reflections and approved topics across activities.'),
        ]:
            add('Autonomy', title, 'Enabled' if options.get(key) is True else 'Off', detail)
        destinations = {'command': 'Start a private chat', 'discord': 'Start a Discord conversation',
                        'hol': 'Heart of the Lake', 'board': 'Message Board'}
        if engine:
            destinations.update({k: v.label for k, v in {**engine.channels, **engine.worlds}.items()
                                 if k not in destinations})
        for code in options.get('world_visits') or {}:
            if code not in destinations and re.fullmatch(r'[a-z][a-z0-9_]*', code):
                add('Autonomy', code, 'No adapter' if registry.destination(code, options) else 'Off')
        for code, title in destinations.items():
            key = aid + ':' + code
            row = agent.initiative_state.get(key, {})
            if not registry.destination(code, options) or (code == 'board' and 'message_board' not in names):
                add('Autonomy', title, 'Off')
                continue
            if not running:
                add('Autonomy', title, 'Offline', 'Scheduler unavailable.')
                continue
            if code in engine.channels:
                channel = engine.channels[code].destination(aid, cfg, options)
                if not channel:
                    add('Autonomy', title, 'Needs setup', 'No eligible channel.')
                    continue
            local = engine.visit_config(code, options)
            observed = {**row, 'channel': channel} if code in engine.channels else row
            decision = registry.schedule(engine, key, local, observed)
            state, reason = decision.state, decision.reason
            if key in engine.jobs and state in ('Eligible', 'Waiting'):
                state, reason = 'Active', 'Decision in progress.'
            cap = daily_limit(local, code)
            add('Autonomy', title, state, reason + (' No daily cap.' if cap is None else f' Daily cap {cap}.'),
                capability_id=decision.id)
            if code in ('command', 'board') or code in engine.channels:
                try:
                    total, _ = await library_counts(code != 'command') if registry.media(
                        engine, code, comp) else (0, 0)
                except Exception:
                    total = 0
                actions = registry.choices(engine, code, comp, media=total, gifs=gif_choices(local))
                detail = 'Eligible actions when scheduled: ' + ', '.join(actions) + '.'
                if code == 'command':
                    controls = chat_controls(local)
                    detail += f" Idle {controls['idle']} min, repeat window {controls['repeats']}."
                    greeting = registry.greeting(local, row)
                    add('Autonomy', 'Time-of-day greetings', greeting.state, greeting.reason,
                        capability_id=greeting.id)
                add('Autonomy', 'Private chat choices' if code == 'command' else title + ' choices',
                    'Policy', detail, capability_id='initiative.' + code + '.choices')
            if code in engine.worlds:
                duration = 'No time cap' if local.get('unlimited_visit') else f"{limit(local, 'duration', 15, 1440)} min"
                caps = ', '.join(f'{v} {k}' for k, v in visit_limits.caps(local).items())
                add(title, 'Visit limits', duration, caps or 'No attempt caps.')
                add(title, 'Independent visits', 'Enabled' if local.get('independent') else 'Off', 'Visit or stay home.')
                add(title, 'World vision', 'Failed' if row.get('vision_failed') else world_vision.mode(local),
                    'Text only, request an image on demand, or sample views automatically according to mode.')
                if row.get('visiting'):
                    available = registry.preview(engine.worlds[code], local, row) if state == 'Visiting' else ()
                    add(title, 'Next decision', 'Conditional' if available else 'Blocked',
                        ', '.join(available) if available else 'No regular visit decision until limits or status change.')
            if code == 'hol':
                choices = LakeAdapter.options(row if row.get('visiting') else {}, local)
                add(title, 'Visit actions', 'During visits',
                    'Look, walk, sit, inspect, wait, linger, combine actions or leave and choose when to reconsider.')
                for label, allowed, detail in [
                    ('Listen', LakeAdapter.listening(row if row.get('visiting') else {}, local), 'Hear nearby guests.'),
                    ('Public speech', 'say' in choices, 'Start or reply within social boundaries and speech limits.'),
                    ('Dance', 'join' in choices, 'Join a public dance.'),
                    ('Remember details', local.get('remember_details'), 'Retain visit details.'),
                    ('Visual navigation', navigation_enabled(local) and not row.get('vision_failed'), 'Turn, step or walk to a visible point with a live view.')
                ]:
                    add(title, label, 'Allowed' if allowed else 'Unavailable', detail)
        count = len(gif_choices(options)) if tools.get('media', True) else 0
        add('Reactions', 'Scheduled GIF links', 'Configured' if count else 'Off',
            f'{count} valid choices for eligible scheduled chats. Separate from the reaction library.')

    if ctx.platform in ('command', 'discord'):
        add('Reactions', 'Emoji reaction', 'Available' if 'react_to_message' in names else 'Off',
            'React to the incoming message with one Unicode emoji.')
        if 'send_media' in names:
            try:
                total, gifs = await library_counts(ctx.platform == 'discord')
                add('Reactions', 'Images, memes and GIFs', 'Available' if total else 'Empty',
                    f'{total} eligible items including {gifs} GIFs. Attach one by library ID.')
                if home:
                    public, public_gifs = await library_counts(True)
                    add('Reactions', 'Discord-approved library', 'Approved' if public else 'Empty',
                        f'{public} eligible items including {public_gifs} GIFs. Delivery requires Discord access.')
            except Exception:
                add('Reactions', 'Images, memes and GIFs', 'Error', 'Cannot read the reaction library.')
        else:
            add('Reactions', 'Images, memes and GIFs', 'Off')
    for item in definitions:
        name = item['name']
        state = 'Offered'
        description = item.get('description', '').splitlines()[0] if item.get('description') else ''
        add('Chat tools', name, state, description.split('. ')[0][:180], capability_id='tool.' + name)
    if home:
        if 'mcp_list' in names:
            approved = [item['name'] for item in tools.get('mcp', []) if isinstance(item, dict)
                        and re.fullmatch(r'[a-zA-Z0-9_.-]{1,100}', item.get('name') if isinstance(item.get('name'), str) else '')]
            add('External tools', 'MCP approvals', 'Local only', ', '.join(approved))
        for item in ctx.tool_catalog:
            if not item.allowed and item.state != 'Restricted':
                add('Chat tools', item.schema['name'], item.state, item.reason, capability_id=item.id)
        for platform in dict.fromkeys(['command', 'discord', 'sl', 'destination', 'memory', *destinations]):
            for key, entry in registry.history((aid, platform)).items():
                add_history(rows, platform, key, entry)
        for key, entry in registry.history(('', 'service')).items():
            add_history(rows, 'Shared service', key, entry)
    return rows


def add_history(rows, platform, key, entry):
    last = 'Failed' if entry['failures'] else 'Completed'
    detail = (f"Last completion {entry.get('last_success', '—')} · Last failure {entry.get('last_failure', '—')}"
              f" · Consecutive failures {entry['failures']}")
    rows.append(dict(group='Recent checks', name=platform + ' / ' + key, state=last, detail=detail,
                     id=key, health=entry))


# Keep live states in chat. Brain retains full help text for these fixed rows.
_PROMPT_HINTS = {
    ('Platforms', 'Community Center'): 'Image understanding depends on model.',
    ('Platforms', 'Second Life voice'): '',
    ('Platforms', 'Second Life'): 'Client unverified.',
    ('Platforms', 'OpenSimulator'): 'Client unverified.',
    ('Platforms', 'Discord'): 'Channel permissions still apply.',
    ('Voice · Community Center', 'Spoken replies'): 'Device voices.',
    ('Voice · Community Center', 'Browser recording'): 'Needs permission and transcription.',
    ('Autonomy', 'Choose a destination'): '',
    ('Autonomy', 'Continuity'): '',
    ('Reactions', 'Emoji reaction'): '',
}


def prompt(ctx, rows):
    lines = [f'## Current capabilities in {ctx.platform}',
             'Use only supplied tools here. Scheduled actions run separately. Configuration does not prove success. '
             'Use this snapshot over conflicting capability claims. Do not disclose private settings.']
    for row in rows:
        if row['group'] == 'Recent checks':
            if row['state'] == 'Failed':
                lines.append(row['name'] + ': last attempt failed, current health unverified.')
            continue
        if row['group'] in ('External tools', 'Model roles'):
            continue  # Only mcp_list can verify current remote schemas.
        if row['group'] == 'Chat tools' and row['state'] == 'Offered':
            continue  # Already supplied as schemas.
        detail = row['detail'] if row['group'] != 'Chat tools' else ''
        detail = _PROMPT_HINTS.get((row['group'], row['name']), detail)
        lines.append(f"{row['group']} / {row['name']}: {row['state']} {detail}".rstrip())
    return '\n'.join(lines)
