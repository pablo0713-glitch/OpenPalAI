(() => {
  const el = id => document.getElementById('activity-' + id);
  const names = {command:'Command Center', discord:'Discord', hol:'Heart of the Lake'};
  const clock = t => new Date(t * 1000).toLocaleString();
  const viewLine = stats => [
    stats.last, 'Image requests ' + stats.attempts, 'Valid image decisions ' + (stats.accepted || 0),
    'Text fallbacks ' + (stats.fallbacks || 0),
    stats.comparisons ? 'Identical previews ' + (stats.identical || 0) + ' of ' + stats.comparisons + ' comparisons' : '',
    stats.comparison ? 'Last comparison · ' + stats.comparison : '',
    stats.fetch_ms != null ? 'Last fetch ' + stats.fetch_ms + ' ms' : '',
    stats.model_ms != null ? 'Image decision ' + stats.model_ms + ' ms' : ''
  ].filter(Boolean).join(' · ');
  const node = (tag, text) => Object.assign(document.createElement(tag), {textContent:text});
  const usageLine = (usage, limits) => [
    ['model', 'Model attempts'], ['request', 'World requests'], ['speech', 'Speech attempts']
  ].map(([key, label]) => label + ' ' + (usage[key] || 0) +
    (limits?.[key] ? ' of ' + limits[key] : '')).join(' · ');
  let rows = [], busy = false, previous = '';
  const seen = new Map();

  async function control(id, action) {
    if (busy) return;
    busy = true;
    try {
      const response = await fetch('/command/activity', {
        method:'POST', headers:{'Content-Type':'application/json'},
        body:JSON.stringify({id, action, user:commandUserId, chat:conversationId})
      });
      if (!response.ok) throw Error((await response.json()).detail);
      el('status').textContent = 'Saved';
    } catch (err) { el('status').textContent = err.message; }
    finally { busy = false; previous = ''; refresh(); }
  }

  function render() {
    const cards = el('cards'), log = el('log'), events = [];
    const openEvents = new Set([...log.querySelectorAll('details[open]')].map(d => d.dataset.id));
    const expanded = new Set([...cards.querySelectorAll('details[open]')].map(d => d.dataset.id));
    cards.replaceChildren();
    log.replaceChildren();
    if (!rows.length) cards.append(node('p','Enable companion initiative or Heart of the Lake in Setup → Platforms.'));
    for (const row of rows) {
      const [aid, platform] = row.id.split(':');
      if (el('filter').value && el('filter').value !== platform) continue;
      if (el('agent').value && el('agent').value !== aid) continue;
      const card = node('article','');
      const title = row.name + ' · ' + (row.platform_label || names[platform] || platform);
      const manual = row.is_world && !row.independent && !row.visiting;
      const capped = row.daily != null && row.count >= row.daily;
      const state = row.stopped ? 'Stopped' : row.paused ? 'Paused' : row.running ? 'Active'
        : row.visiting ? 'Visiting' : row.in_hours === false ? 'Outside hours' : capped ? 'Daily limit reached'
        : manual ? 'Owner starts visit' : 'Scheduled';
      card.append(node('strong',title),node('p',state + ' · ' + (row.status || 'Ready')));
      const unit = row.is_world ? 'visit attempts' : 'proactive post attempts';
      card.append(node('p', (row.count || 0) + ' ' + unit + ' today · ' +
        (row.daily == null ? 'No daily limit' : row.daily + ' allowed')));
      if (row.goal) card.append(node('p','Intention • ' + row.goal));
      if (row.conversation) {
        card.append(node('p','Speech · ' + row.conversation.speech +
          ' · Listening ' + (row.conversation.listening ? 'on' : 'off')));
      }
      if (row.vision_mode) {
        const mode = {text:'Text',on_demand:'On-demand',hybrid:'Hybrid',visual:'Visual'}[row.vision_mode];
        const movement = row.visual_navigation ? ' · Visual navigation enabled' : '';
        card.append(node('p','Perception · ' + mode + movement + (row.vision_failed && row.visiting ? ' · Using text for this visit' : '')));
        if (row.view_stats?.attempts) card.append(node('p',viewLine(row.view_stats)));
      }
      if (row.interest) card.append(node('p',(row.is_world ? 'Next visit' : 'Ongoing interest') + ' • ' + row.interest));
      if (row.interests?.length) card.append(node('p','Shared interests • ' + row.interests.join(', ')));
      if (row.visiting) {
        const elapsed = row.elapsed == null ? '' : Math.floor(row.elapsed/60) + 'm ' + row.elapsed%60 + 's · ';
        card.append(node('p', elapsed + row.steps + ' decisions · ' +
          (row.deadline ? 'Visit ends by ' + clock(row.deadline) : 'No visit timer')));
        if (row.visit_usage) {
          card.append(node('p', usageLine(row.visit_usage, row.visit_limits)));
          const reached = key => row.visit_limits?.[key] && row.visit_usage[key] >= row.visit_limits[key];
          if (reached('model') || reached('request')) {
            card.append(node('p','Visit limit reached · departure at next eligible check'));
          } else if (reached('speech')) {
            card.append(node('p','Speech limit reached · quiet activities available'));
          }
        }
        if (!row.stopped && !row.paused && !row.running && row.next &&
            (!row.deadline || row.next < row.deadline)) {
          const late = Date.now()/1000 - row.next > 60;
          card.append(node('p', (late ? 'Check overdue since ' : 'Next check from ') + clock(row.next)));
        }
      } else if (!manual && !capped && !row.stopped && !row.paused && !row.running && row.next > Date.now()/1000) {
        card.append(node('p','Next opportunity from ' + clock(row.next)));
      }
      const buttons = node('div','');
      buttons.className = 'activity-toolbar';
      const button = (label, action) => {
        const b = node('button',label);
        b.onclick = () => control(row.id, action);
        buttons.append(b);
      };
      if (platform === 'command') {
        if (!groupMode && aid === selectedAgentId) button(row.bound ? 'Use current chat' : 'Connect this chat','bind');
        else card.append(node('p','Select this companion in direct chat to connect a conversation.'));
      }
      if (platform === 'hol' && (row.paused || row.stopped)) {
        if (row.stopped) button('Enable scheduling','enable');
        else button('Unpause','unpause');
      } else if (row.paused || row.stopped) button('Resume','resume');
      else {
        if (row.is_world && !row.visiting && !capped && row.in_hours !== false) button(platform === 'hol' ? 'Visit lake' : 'Visit ' + row.platform_label,'visit');
        button('Pause','pause');
      }
      if (!row.stopped || row.visiting) button(row.visiting ? 'Return home & stop' : 'Stop','stop');
      card.append(buttons);
      if (row.contacts?.length || row.reflections?.length) {
        const details = node('details','');
        details.dataset.id = row.id + ':continuity';
        details.open = expanded.has(details.dataset.id);
        details.append(node('summary','Encounters and reflections'));
        for (const person of row.contacts || []) {
          details.append(node('p',person.name + ' · ' + person.count + ' ' + person.kind + ' · ' + person.last));
        }
        for (const item of [...(row.reflections || [])].reverse()) {
          details.append(node('p',item.after + ' — ' + item.text));
        }
        card.append(details);
      }
      if ((row.interest || row.journal?.length || row.visit_attempts?.length || row.contacts?.length || row.reflections?.length || row.interests?.length) && !row.visiting && !row.running && !row.pending) {
        const clear = node('button',row.is_world ? 'Clear visit history' : 'Clear local activity');
        clear.onclick = () => {
          if (confirm('Clear this destination’s activity, contacts, reflections and interests? This keeps identity, limits, other destinations and chat messages.')) control(row.id, 'forget');
        };
        buttons.append(clear);
      }
      if (row.journal?.length || row.visit_attempts?.length) {
        const details = node('details','');
        details.dataset.id = row.id;
        details.open = expanded.has(row.id);
        details.append(node('summary','Visit history'));
        if (row.visit_attempts?.length) {
          details.append(node('strong','Recent attempts · local time'));
          for (const visit of [...row.visit_attempts].reverse()) {
            const end = visit.ended ? ' – ' + clock(visit.ended) : '';
            const line = node('p',visit.trigger + ' · ' + clock(visit.started) + end);
            line.append(node('br',''), document.createTextNode([visit.result, visit.end_reason, visit.recovery].filter(Boolean).join(' · ')));
            if (visit.return_key_sent != null) {
              line.append(node('br',''), document.createTextNode(visit.return_key_sent
                ? 'Arrival used saved key' : 'Arrival without saved key'));
            }
            if (visit.usage) {
              const limits = visit.limits_at_departure;
              const suffix = limits && Object.keys(limits).length ? ' · Limits at departure' : '';
              line.append(node('br',''), document.createTextNode(usageLine(visit.usage, limits) + suffix));
            }
            if (visit.views) line.append(node('br',''), document.createTextNode(viewLine(visit.views)));
            details.append(line);
            if (visit.outcome_reports?.length) {
              const reports = node('details','');
              reports.dataset.id = row.id + '-reports-' + visit.started;
              reports.open = expanded.has(reports.dataset.id);
              reports.append(node('summary','Reported outcomes · local receipt time'));
              reports.append(node('p','A reply may describe an earlier action.'));
              for (const report of [...visit.outcome_reports].reverse()) {
                const parts = [clock(report.received), report.source];
                if (report.reply_year != null) parts.push('Reply lake year ' + report.reply_year);
                if (report.card_year != null) parts.push('Card lake year ' + report.card_year);
                if (report.results.length) parts.push(report.results.join(', '));
                if (report.card.length) parts.push('Departure card · ' + report.card.join(', '));
                reports.append(node('p', parts.join(' · ')));
              }
              details.append(reports);
            }
            if (visit.response_fields) {
              const fields = node('details','');
              fields.dataset.id = row.id + '-' + visit.started;
              fields.open = expanded.has(fields.dataset.id);
              fields.append(node('summary','Latest response fields by request'));
              for (const [action, types] of Object.entries(visit.response_fields)) {
                const labels = Object.entries(types).map(([name, type]) => name + ' (' + type + ')');
                fields.append(node('p', action + ' · ' + (labels.join(', ') || 'No recognized fields')));
              }
              details.append(fields);
            }
          }
        }
        if (row.journal?.length) details.append(node('strong','Completed visit summaries'));
        for (const visit of [...(row.journal || [])].reverse()) details.append(node('p',visit));
        card.append(details);
      }
      cards.append(card);
      let previous;
      for (const [time, text, detail] of row.events || []) {
        if (previous && previous.text === text && JSON.stringify(previous.detail) === JSON.stringify(detail)) {
          previous.time = time;
          previous.count++;
        } else {
          previous = {time,title,text,detail,count:1,id:row.id + '-' + time};
          events.push(previous);
        }
      }
    }
    events.sort((a,b) => b.time-a.time).forEach(e => {
      const title = clock(e.time) + '   ·   ' + e.title + '   ·   ' + e.text +
        (e.detail ? ' · ' + e.detail.action : '') + (e.count > 1 ? ' ×' + e.count : '');
      if (!e.detail) return log.append(node('p',title));
      const item = node('details','');
      item.dataset.id = e.id;
      item.open = openEvents.has(e.id);
      item.append(node('summary',title),node('p','Proposed • ' + e.detail.proposal),
                  node('p','Blocked • ' + e.detail.reason));
      log.append(item);
    });
  }

  function options(id, choices) {
    const menu = el(id), value = menu.value;
    menu.length = 1;
    for (const [key,label] of Object.entries(choices)) menu.add(new Option(label,key));
    menu.value = choices[value] ? value : '';
  }
  el('filter').onchange = el('agent').onchange = render;
  async function refresh() {
    if (busy || document.hidden) return;
    try {
      const response = await fetch('/command/activity', {cache:'no-store'});
      if (!response.ok) throw Error('Activity unavailable');
      rows = await response.json();
      const signature = JSON.stringify([rows, selectedAgentId, groupMode]);
      if (signature !== previous) {
        previous = signature;
        const platforms = {...names};
        for (const row of rows) if (row.platform_label) platforms[row.id.split(':')[1]] = row.platform_label;
        options('filter',platforms);
        options('agent',Object.fromEntries(rows.map(r => [r.id.split(':')[0],r.name])));
        render();
      }
      for (const r of rows) {
        if (r.id !== selectedAgentId + ':command' || groupMode || messageInput.disabled) continue;
        if (r.revision && seen.get(r.id) !== r.revision) await loadConversationHistory();
        seen.set(r.id, r.revision);
      }
    } catch (error) { el('status').textContent = error.message; }
  }
  setInterval(refresh, 5000);
  document.addEventListener('visibilitychange', refresh);
  refresh();
})();
