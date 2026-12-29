"""Safe, read-only capability snapshot for Brain and the conversation prompt."""
import asyncio
from importlib.util import find_spec
import time
import re
from datetime import date

from core import continuity, visit_limits, world_vision
from core.initiative import awake, chat_controls, daily_limit, gif_choices, limit
from core.lake_adapter import LakeAdapter, navigation_enabled
from core.persona import get_agent_config, resolve_platform_agent_id
from memory import reactions


def media_counts(public):
    with reactions.database() as db:
        return db.execute("SELECT count(*), count(CASE WHEN mime='image/gif' THEN 1 END) "
                          "FROM media WHERE discord >= ?", (int(public),)).fetchone()


def schedule(engine, key, options, row):
    """Mirror due() without resetting counters or creating a destination."""
    code = key.split(':', 1)[1]
    if row.get('status', '').startswith('Identity locked'):
        return 'Locked', 'Restore the initiative encryption key and restart.'
    if row.get('stopped') or row.get('paused'):
        return 'Paused', 'Check Activity to resume or recover this destination.'
    if code == 'command' and not row.get('target'):
        return 'Needs link', 'Link a private chat in Activity.'
    world = code in engine.worlds
    if row.get('connect_failures') and row.get('refresh_world'):
        return 'Recovering', 'A world request failed. Waiting for a fresh observation.'
    if row.get('visiting'):
        remaining = visit_limits.remaining(row, options)
        detail = ', '.join(f'{v} {k}' for k, v in remaining.items())
        return 'Visiting', ('Remaining attempts: ' + detail if detail else 'No attempt caps.')
    if world and not (options.get('independent') or row.get('visit')):
        return 'On request', 'Request a visit in Activity.'
    cap = daily_limit(options, code)
    if cap is not None and row.get('day') == str(date.today()) and row.get('count', 0) >= cap:
        return 'Waiting', 'Daily limit reached.'
    if not awake(options):
        return 'Waiting', 'Outside active hours.'
    if key in engine.jobs:
        return 'Active', 'Decision in progress.'
    if (code == 'command' or row.get('channel')) and engine.chatting(key, options, row):
        return 'Waiting', 'Recent conversation.'
    if row.get('next', 0) > time.time():
        return 'Waiting', 'Next check in about %d min.' % (1 + (row['next'] - time.time()) // 60)
    return 'Eligible', 'Scheduler can consider this destination.'


async def snapshot(agent, ctx, definitions):
    rows = []

    def add(group, name, state, detail=''):
        rows.append(dict(group=group, name=name, state=state, detail=detail))

    cfg = await asyncio.to_thread(get_agent_config)
    aid = ctx.agent_id
    comp = cfg['agents'].get(aid, {})
    options = comp.get('initiative', {})
    tools = comp.get('tools', {})
    names = {item['name'] for item in definitions}
    home = ctx.platform == 'command' and ctx.audience == 'private'
    if home:
        add('Platforms', 'Command Center', 'Connected', 'Private and group chat, image and document uploads. Image understanding depends on the model.')
        bot = getattr(agent, 'discord_clients', {})
        client = bot.get(aid) or bot.get(None)
        discord = ('Off' if not resolve_platform_agent_id('discord', aid, cfg=cfg) else
                   'No client' if not client else 'Connected' if client.is_ready() else 'Disconnected')
        if client and getattr(client, 'agent_id', None):
            from config.discord_bots import binding
            if client.connection != binding(comp):
                discord = 'Restart required'
        add('Platforms', 'Discord', discord, 'Connection only. Channel access depends on routing and permissions.')
        for code, title in [('sl', 'Second Life'), ('opensim', 'OpenSimulator')]:
            enabled = comp.get('platform_bindings', {}).get(code, {}).get('enabled')
            add('Platforms', title, 'Unverified' if enabled else 'Off' if enabled is False else 'Unknown',
                'Legacy bridge. In-world actions require an SL context and enabled actions.')
        if tools.get('sl_action', True):
            from core.tools import _SL_ACTION_ENUMS
            add('Platforms', 'In-world actions', 'SL only', 'Client dependent: ' + ', '.join(_SL_ACTION_ENUMS['lua']))
        else:
            add('Platforms', 'In-world actions', 'Off')
        for title, state in getattr(agent, 'voice_status', {}).items():
            add('Voice · Command Center', title, state, 'Microphone audio becomes text for review before sending.')
        for title, status in [('Browser recording', ctx.browser_recording), ('Spoken replies', ctx.browser_speech)]:
            add('Voice · Command Center', title, status, 'Browser feature. Device permission and installed voices may vary.')
        for name, job in getattr(agent, 'memory_jobs', {}).items():
            label = 'Memory importance scoring' if name == 'memory-scoring' else 'Memory consolidation and curation'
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
                        'hol': 'Heart of the Lake'}
        if engine:
            destinations.update({k: v.label for k, v in {**engine.channels, **engine.worlds}.items()
                                 if k not in destinations})
        for code in options.get('world_visits') or {}:
            if code not in destinations and re.fullmatch(r'[a-z][a-z0-9_]*', code):
                add('Autonomy', code, 'No adapter' if continuity.destination_enabled(options, code) else 'Off')
        for code, title in destinations.items():
            key = aid + ':' + code
            row = agent.initiative_state.get(key, {})
            if not continuity.destination_enabled(options, code):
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
                if code == 'discord' and discord == 'Connected':
                    channel_id = int(channel.removeprefix('discord_'))
                    if channel_id not in client._settings.discord_active_channel_ids or not client.get_channel(channel_id):
                        add('Autonomy', title, 'Needs setup', 'Channel inactive or unavailable to the bot.')
                        continue
            if code == 'discord' and discord != 'Connected':
                add('Autonomy', title, discord, 'Check the Discord client.')
                continue
            local = engine.visit_config(code, options)
            state, reason = schedule(engine, key, local, row)
            cap = daily_limit(local, code)
            add('Autonomy', title, state, reason + (' No daily cap.' if cap is None else f' Daily cap {cap}.'))
            if code in engine.channels:
                add('Autonomy', title + ' choices', 'Policy',
                    'Post publicly or rest.' + (' Choose approved media or GIF links when available.'
                                               if engine.channels[code].media and tools.get('media', True) else ''))
            if code == 'command':
                controls = chat_controls(local)
                quiet = controls['quiet']
                choice = 'pass' if quiet == 0 else 'choose rest duration' if quiet < 0 else f'rest {quiet} min'
                add('Autonomy', 'Private chat choices', 'Policy',
                    f"Post or {choice}. Idle {controls['idle']} min, greeting cap {controls['greetings'] or 'off'}, repeat window {controls['repeats']}.")
            if code in engine.worlds:
                duration = 'No time cap' if local.get('unlimited_visit') else f"{limit(local, 'duration', 15, 1440)} min"
                caps = ', '.join(f'{v} {k}' for k, v in visit_limits.caps(local).items())
                add(title, 'Visit limits', duration, caps or 'No attempt caps.')
                add(title, 'Independent visits', 'Enabled' if local.get('independent') else 'Off', 'Visit or stay home.')
                add(title, 'World vision', 'Failed' if row.get('vision_failed') else world_vision.mode(local),
                    'Text only, request an image on demand, or sample views automatically according to mode.')
            if code == 'hol':
                choices = LakeAdapter.options(row if row.get('visiting') else {}, local)
                add(title, 'Visit actions', 'During visits',
                    'Look, walk, sit, inspect, wait, linger, combine actions or leave and choose when to reconsider.')
                if row.get('visiting'):
                    # plan() increments counters. Preview only on a detached copy.
                    preview = {**row, 'view_stats': dict(row.get('view_stats', {}))}
                    view = world_vision.plan(local, preview)
                    available = list(choices)
                    remaining = visit_limits.remaining(row, local)
                    if view == 'sample' and remaining.get('request') == 1:
                        available = ['leave', 'linger']
                    if view == 'offer':
                        available.append('see')
                    if remaining.get('model') == 0 or remaining.get('request') == 0 or state != 'Visiting':
                        available = []
                    add(title, 'Next decision', 'Conditional' if available else 'Blocked',
                        ', '.join(available) if available else 'No regular visit decision until limits or status change.')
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
                total, gifs = await asyncio.to_thread(media_counts, ctx.platform == 'discord')
                add('Reactions', 'Images, memes and GIFs', 'Available' if total else 'Empty',
                    f'{total} eligible items including {gifs} GIFs. Attach one by library ID.')
                if home:
                    public, public_gifs = await asyncio.to_thread(media_counts, True)
                    add('Reactions', 'Discord-approved library', 'Approved' if public else 'Empty',
                        f'{public} eligible items including {public_gifs} GIFs. Delivery requires Discord access.')
            except Exception:
                add('Reactions', 'Images, memes and GIFs', 'Error', 'Cannot read the reaction library.')
        else:
            add('Reactions', 'Images, memes and GIFs', 'Off')
    for item in definitions:
        name = item['name']
        state = 'Offered'
        if name == 'web_search':
            settings = agent._settings
            state = ('Configured' if getattr(settings, 'search_api_key', '') and
                     settings.search_provider in ('brave', 'serper') else 'Needs setup')
        if name.startswith('mcp_'):
            from core.tool_handlers.remote import endpoint
            try:
                endpoint()
                state = 'Configured' if find_spec('mcp') else 'Missing MCP package'
            except ValueError:
                state = 'Needs setup'
        description = item.get('description', '').splitlines()[0] if item.get('description') else ''
        add('Chat tools', name, state, description.split('. ')[0][:180])
    if home:
        if 'mcp_list' in names:
            approved = [item['name'] for item in tools.get('mcp', []) if isinstance(item, dict)
                        and re.fullmatch(r'[a-zA-Z0-9_.-]{1,100}', item.get('name') if isinstance(item.get('name'), str) else '')]
            add('External tools', 'MCP approvals', 'Local only', ', '.join(approved))
        for key, label in [('web_search', 'Web search'), ('note_write', 'Notes'),
                           ('session_search', 'Archive search and follow-ups'), ('semantic_recall', 'Semantic recall'),
                           ('library_list', 'Library'), ('mcp_list', 'Approved external tools')]:
            if key not in names:
                add('Chat tools', label, 'Unavailable', 'Disabled or missing a required service or approval.')
    return rows


def prompt(ctx, rows):
    lines = [f'## Current capabilities in {ctx.platform}',
             'Use only supplied tools here. Scheduled actions run separately. Configuration does not prove success. '
             'Use this snapshot over conflicting capability claims. Do not disclose private settings.']
    for row in rows:
        if row['group'] == 'External tools':
            continue  # Only mcp_list can verify current remote schemas.
        if row['group'] == 'Chat tools' and row['state'] == 'Offered':
            continue  # Already supplied as schemas.
        detail = row['detail'] if row['group'] != 'Chat tools' else ''
        lines.append(f"{row['group']} / {row['name']}: {row['state']} {detail}")
    return '\n'.join(lines)
