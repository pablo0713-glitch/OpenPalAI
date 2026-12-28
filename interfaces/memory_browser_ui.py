"""Archive dialog embedded in the Memory screen."""

BROWSER = r"""
<style>
#archive {margin:auto;width:min(1150px,96vw);max-height:92vh;background:var(--bg);color:var(--text);
  border:1px solid var(--border);border-radius:12px;padding:18px;color-scheme:dark}
#archive::backdrop {background:#060612bf}
#archive .line,#archive form {display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
#archive h2 {font-size:16px;margin-right:auto}
#archive input,#archive button {font:inherit;color:inherit;background:var(--surface2);border:1px solid var(--border);padding:7px;border-radius:5px}
#archive input {min-width:0;width:150px}
#archive [name=q] {flex:1;min-width:160px}
#archive button,.sess-grid button {cursor:pointer}
#archive button:hover,.sess-grid button:hover {border-color:var(--accent)}
#archive button:disabled {opacity:.5;cursor:default}
#archive button[type=submit] {background:var(--accent-hover);color:white}
#archive details {width:100%}
#archive summary {cursor:pointer;color:var(--info);margin-bottom:8px}
#archive label {display:inline-grid;gap:4px;font-size:11px;color:var(--dim);margin:4px}
#archive table {width:100%;border-collapse:collapse;font-size:12px;text-align:left}
#archive td,#archive th {padding:8px;border-bottom:1px solid var(--border);max-width:270px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#archive th {position:sticky;top:0;background:var(--surface2);color:var(--dim)}
#archive tbody tr {cursor:pointer}
#archive tr:hover,#archive tr.selected {background:var(--surface2)}
#archive pre {white-space:pre-wrap;overflow-wrap:anywhere;max-height:30vh;overflow:auto;line-height:1.6;padding:12px;background:var(--surface)}
#archive-pipeline,#archive-trend {padding:10px 12px;background:var(--surface);line-height:1.6}
#archive-bars {display:flex;align-items:end;height:76px;gap:3px;border-bottom:1px solid var(--border)}
#archive-bars button {flex:1;min-width:3px;max-width:38px;padding:0;border:none;border-radius:3px 3px 0 0;background:var(--info)}
#archive-bars button.estimate {background:var(--dim)}
#archive-bars button:hover,#archive-bars button:focus,#archive-bars button.current {background:var(--accent)}
#archive-msg {margin-right:auto;color:var(--dim)}
.sess-grid button {text-align:left;font:inherit}
</style>
<dialog id="archive" aria-labelledby="archive-title">
  <div class="line"><h2 id="archive-title">Memory archive</h2>
    <input id="archive-token" type="password" placeholder="Owner token" aria-label="Owner token" autocomplete="off">
    <button id="archive-close">Close</button>
  </div>
  <form id="archive-form">
    <input type="text" name="q" aria-label="Search text" placeholder="Search stored conversation text">
    <select name="state" aria-label="Processing state">
      <option value="">All turns</option><option value="unscored">Unscored</option>
      <option value="pending">Pending notes</option><option value="below">Below threshold</option>
      <option value="processed">Processed</option><option value="withheld">Withheld</option>
    </select>
    <button type="submit">Search</button><button type="button" id="archive-reset">Clear filters</button>
    <details><summary>More filters</summary>
      <label>Source ID<input type="number" min="1" name="id"></label>
      <label>Platform<input name="platform" placeholder="command, discord, hol or sl"></label>
      <label>Account ID<input name="user_id"></label><label>Channel ID<input name="channel_id"></label>
      <label>Role<input name="role" placeholder="user, assistant, reflection…"></label>
      <label>From UTC<input type="date" name="start"></label><label>Through UTC<input type="date" name="end"></label>
      <label>Minimum score<input type="number" min="0" max="1" step="any" name="minimum"></label>
      <label>Maximum score<input type="number" min="0" max="1" step="any" name="maximum"></label>
    </details>
  </form>
  <div class="line"><span id="archive-msg" role="status"></span>
    <button id="archive-refresh">Refresh</button><button id="archive-prev">Previous</button><button id="archive-next">Next</button>
  </div>
  <div id="archive-pipeline" hidden>
    <div id="archive-queue"></div>
    <details><summary>Private follow-ups · selected person and companion · up to 50</summary>
      <div id="archive-followups" style="max-height:20vh;overflow:auto"></div>
    </details>
    <details><summary>Processing latency · latest 500 matches</summary>
      <table><thead><tr><th>From acceptance to</th><th>Measured</th><th>p50</th><th>p95</th></tr></thead>
      <tbody id="archive-latency"></tbody></table>
    </details>
  </div>
  <div style="max-height:32vh;overflow:auto">
    <table><thead><tr><th>ID</th><th>Time</th><th>Platform</th><th>Speaker</th><th>Text</th><th>Score</th><th>State</th><th>Peak input</th></tr></thead>
    <tbody id="archive-rows"></tbody></table>
  </div>
  <div id="archive-trend" hidden>
    <div class="line"><strong>Chat context · peak input tokens per reply</strong>
      <label>Model window <input id="archive-cap" type="number" min="1" placeholder="Optional token limit"></label>
    </div>
    <div id="archive-bars"></div>
    <div id="archive-point" aria-live="polite"></div>
    <div id="archive-totals"></div>
    <small>Latest 30 replies in this conversation, oldest first. ~ indicates a text estimate. Media tokens are excluded from estimates. Totals include repeated prompts across chat tool rounds. Background and specialist calls are excluded.</small>
  </div>
  <pre id="archive-detail" hidden></pre>
</dialog>
<style>
#accounts {margin:auto;width:min(740px,94vw);background:var(--bg);color:var(--text);border:1px solid var(--border);
 border-radius:12px;padding:20px;color-scheme:dark}
#accounts::backdrop {background:#060612bf}
#accounts h2 {font-size:16px;margin-bottom:12px}
#accounts p {margin:10px 0;color:var(--dim)}
#accounts form {display:flex;gap:8px;flex-wrap:wrap;align-items:center}
#accounts input,#accounts button {background:var(--surface2);border:1px solid var(--border);padding:8px;border-radius:6px;color:var(--text)}
#accounts button {cursor:pointer}
#accounts button:hover {border-color:var(--accent)}
#account-list form {margin-top:10px;background:var(--surface);padding:12px;border-radius:8px}
#account-list span {flex:1;min-width:180px;white-space:pre-line;overflow-wrap:anywhere;line-height:1.6}
</style>
<dialog id="accounts" aria-labelledby="accounts-title">
  <button type="button" style="float:right" onclick="this.closest('dialog').close()">Close</button>
  <h2 id="accounts-title">Owner accounts</h2>
  <p>Names apply across companions. Leave a preferred name blank to use the configured or observed name.</p>
  <form id="account-login">
    <input type="password" autocomplete="off" aria-label="Owner token" placeholder="Owner token" required>
    <button>Load accounts</button>
  </form>
  <p role="status" id="account-status"></p>
  <section id="account-review" hidden style="padding:14px;border:1px solid var(--warning);border-radius:8px">
    <h3>Review account change</h3>
    <p style="white-space:pre-line;overflow-wrap:anywhere"></p>
    <label><input type="checkbox"> I confirm moving this account from its current person.</label>
    <div style="margin-top:12px"><button type="button">Cancel</button> <button type="button"></button></div>
  </section>
  <div id="account-list"></div>
</dialog>
<script>
(() => {
  const dialog = document.getElementById('accounts');
  const login = document.getElementById('account-login');
  const token = login.querySelector('input');
  const list = document.getElementById('account-list');
  const status = document.getElementById('account-status');
  let session = 0;
  const review = document.getElementById('account-review');
  const conflict = review.querySelector('input');
  const [cancel, confirmChange] = review.querySelectorAll('button');
  cancel.onclick = clearReview;
  function clearReview() {
    review.hidden = true;
    review.querySelector('p').textContent = '';
    confirmChange.onclick = null;
    conflict.checked = false;
  }
  async function api(body, link=false) {
    const response = await fetch('/debug/sessions/accounts'+(link ? '/link' : body ? '/preference' : ''), {
      method:link ? 'POST' : body ? 'PUT' : 'GET', cache:'no-store',
      headers:{Authorization:'Bearer '+token.value.trim(), 'Content-Type':'application/json'},
      body:body ? JSON.stringify(body) : undefined
    });
    const data = await response.json();
    if (!response.ok) throw Error(typeof data.detail === 'string' ? data.detail : 'Check the preferred name.');
    return data;
  }
  function actionButton(account, version, action) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = action === 'link' ? 'Preview link' : 'Preview unlink';
    button.onclick = async () => {
      clearReview();
      const body = {user_id:account.user_id,action};
      try {
        const result = await api(body,true);
        if (version !== session) return;
        clearReview();
        conflict.parentElement.hidden = !result.conflict;
        confirmChange.textContent = action === 'link' ? 'Confirm link' : 'Confirm unlink';
        review.querySelector('p').textContent = [
          result.user_id+' · '+(result.current || 'Independent')+' → '+(action === 'link' ? result.owner : 'Independent'),
          ...result.history.map(h => h.agent_id+' · '+h.turns+' turns · '+h.first_seen.slice(0,10)+' to '+h.last_seen.slice(0,10)),
          'Affected accounts · '+result.affected.join(', '),
          'Original turns stay in the archive. Manual choices override automatic linking.',
          action === 'link' ? 'Verify this ID. The account will gain access to owner memories.' : 'This account will become independent.',
          result.current ? 'Leaving a person starts fresh context for that group and the departing account. Old summaries and assistant recall are withheld.' :
            'The link applies across companions.'
        ].join('\n');
        review.hidden = false;
        review.scrollIntoView({block:'nearest'});
        confirmChange.onclick = async () => {
          if (result.conflict && !conflict.checked) {
            status.textContent = 'Confirm the existing account conflict first.';
            return;
          }
          confirmChange.disabled = true;
          try {
            await api({...body,preview:result.preview,confirm:true,confirm_conflict:conflict.checked},true);
            if (version === session) login.requestSubmit();
            refreshSessionUsers();
          } catch(err) {
            if (version === session) { clearReview(); status.textContent = err.message; }
          } finally { confirmChange.disabled = false; }
        };
      } catch(err) { if (version === session) status.textContent = err.message; }
    };
    return button;
  }
  function render(account, version) {
    const form = document.createElement('form');
    const label = document.createElement('span');
    label.textContent = account.platform+' · '+(account.current || 'Name not observed')+' · '+account.turns+' turns'
      + '\n'+account.user_id;
    const name = document.createElement('input');
    name.setAttribute('aria-label','Preferred name for '+account.user_id);
    name.placeholder = account.fallback || 'Preferred name';
    name.maxLength = 128;
    name.value = account.preferred;
    const save = document.createElement('button');
    save.textContent = 'Save name';
    form.append(label,name,save);
    if (['discord','sl'].includes(account.platform)) form.append(actionButton(account,version,'unlink'));
    form.onsubmit = async event => {
      event.preventDefault();
      save.disabled = true;
      try {
        const result = await api({user_id:account.user_id,preferred:name.value});
        if (session !== version) return;
        name.value = result.preferred;
        status.textContent = 'Saved for '+account.user_id+'. Applies to the next message.';
      } catch (err) {
        if (session === version) status.textContent = err.message;
      } finally { save.disabled = false; }
    };
    list.append(form);
  }
  function clear() {
    session++;
    clearReview();
    status.textContent = '';
    list.replaceChildren();
  }
  dialog.onclose = () => { clear(); token.value = ''; };
  token.oninput = clear;
  login.onsubmit = async event => {
    event.preventDefault();
    clear();
    const version = session;
    try {
      const data = await api();
      if (version !== session) return;
      status.textContent = data.owner+' · '+data.accounts.length+' linked accounts · counts across all companions';
      data.accounts.forEach(account => render(account,version));
      if (data.candidates.length) {
        const heading = document.createElement('p');
        heading.textContent = 'Other Discord and Second Life accounts';
        list.append(heading);
        for (const account of data.candidates) {
          const row = document.createElement('form');
          const label = document.createElement('span');
          label.textContent = [account.user_id,account.current,account.turns+' turns'].filter(Boolean).join(' · ');
          row.append(label,actionButton(account,version,'link'));
          list.append(row);
        }
      }
    } catch (err) {
      if (session === version) status.textContent = err.message;
    }
  };
})();
const openArchive = (() => {
  const el = id => document.getElementById('archive-' + id);
  const dialog = document.getElementById('archive'), form = el('form');
  let scope, filters, snapshot, selected, request = 0, pages = [];
  const labels = {pending:'Pending notes', unscored:'Unscored', below:'Below threshold', processed:'Processed', withheld:'Withheld'};
  let inspection = 0;
  const tokens = (n,estimated) => (estimated?'~':'')+n.toLocaleString();
  const stamp = t => t ? new Date(t*1000).toISOString() : '—';
  const duration = n => n == null ? '—' : n < 1000 ? n+' ms' : n < 60000 ? (n/1000).toFixed(2)+' s' : (n/60000).toFixed(1)+' min';
  function pipeline(data) {
    const q = data.backlog;
    const topics = el('followups');
    topics.textContent = data.followups.length ? '' : 'No follow-ups recorded.';
    for (const item of data.followups) {
      const line = document.createElement('div');
      line.textContent = '#'+item.id+' · '+stamp(item.due)+' · '+item.state+
        (item.shown ? ' · offered to model '+stamp(item.shown) : '')+' · '+item.topic;
      topics.appendChild(line);
    }
    const oldest = t => t ? ' (oldest '+fmtAge(Math.max(0,Math.floor(Date.now()/1000-t)))+')' : '';
    el('queue').textContent = 'Matching turns · '+q.unscored+' unscored'+oldest(q.oldest_score)+
      ' · '+q.pending+' pending notes'+oldest(q.oldest_note)+' · Select a turn to see context growth';
    el('latency').replaceChildren();
    for(const [key,name] of Object.entries({searchable_at:'Searchable',scoring_started:'Scoring started',score_saved:'Score saved',note_written:'Note written'})){
      const stats = data.latency[key], tr = el('latency').insertRow();
      for(const value of [name, stats.n, duration(stats.p50), duration(stats.p95)]) tr.insertCell().textContent=value;
    }
    el('pipeline').hidden=false;
  }
  function trend(points,id) {
    el('bars').replaceChildren();
    el('trend').hidden=!points.length;
    if(!points.length) return;
    const max = Math.max(1,...points.map(p=>p.peak));
    const sum = k => tokens(points.reduce((s,p)=>s+p[k],0),points.some(p=>p[k==='input'?'estimated_in':'estimated_out']));
    el('totals').textContent = points.length+' replies · '+sum('input')+' input · '+sum('output')+' output tokens in total';
    const describe = p => '#'+p.id+' · '+(p.model||'Chat')+' · peak '+tokens(p.peak,p.estimated_in)+
      ' · '+p.calls+' calls · '+tokens(p.input,p.estimated_in)+' in / '+tokens(p.output,p.estimated_out)+' out';
    function show(p) {
      const limit = el('cap').valueAsNumber;
      el('point').textContent = describe(p)+(limit>0?' · '+(100*p.peak/limit).toFixed(1)+'% of entered window (input only)':'');
    }
    const current = points.find(p=>p.id===id) || points.at(-1);
    el('cap').oninput=()=>show(current);
    for(const p of points){
      const bar=document.createElement('button');
      bar.title=describe(p);
      bar.setAttribute('aria-label',bar.title);
      bar.style.height=Math.max(3,100*p.peak/max)+'%';
      bar.classList.toggle('estimate',p.estimated_in);
      bar.classList.toggle('current',current===p);
      bar.onmouseenter=bar.onfocus=()=>show(p);
      bar.onmouseleave=bar.onblur=()=>show(current);
      bar.onclick=()=>inspect({id:p.id},null);
      el('bars').append(bar);
    }
    show(current);
  }
  async function inspect(row, tr) {
    const version = ++inspection;
    selected = row.id;
    el('trend').hidden=true;
    for (const item of el('rows').children) item.classList.toggle('selected', item === tr);
    el('detail').hidden = false;
    el('detail').scrollTop = 0;
    el('detail').textContent = 'Loading source #'+row.id+'…';
    try {
      const params = new URLSearchParams({...scope,id:row.id});
      const res = await fetch('/debug/sessions/rows?'+params, {
        headers: {Authorization:'Bearer '+el('token').value.trim()}, cache:'no-store'
      });
      const data = await res.json();
      if (version !== inspection) return;
      const h = data.history;
      if (!h) throw Error();
      row = data.rows[0];
      trend(data.conversation,row.id);
      el('detail').textContent = (tr ? '' : 'Selected turn outside current results\n') +
        ['#'+row.id, row.timestamp, row.platform, row.user_id, row.channel_id,
         row.display_name, row.role, row.audience || 'unknown audience', labels[row.state]].join(' · ') + '\n\n' + row.content;
      const age = Math.floor((Date.now()-Date.parse(row.timestamp))/1000);
      const lines = ['','', Number.isFinite(age) ? 'Received '+fmtAge(Math.max(0,age)) : 'Age unknown'];
      if(row.usage) {
        const u=row.usage;
        lines.push('Chat · '+u.calls+' calls · '+tokens(u.input,u.estimated_in)+' input · '+tokens(u.output,u.estimated_out)+' output · peak input '+tokens(u.peak,u.estimated_in));
        lines.push('Chat provider time · '+duration(u.provider_ms)+' across all chat rounds');
      }
      lines.push('UTC · accepted '+stamp(row.accepted_at)+' · searchable '+stamp(row.searchable_at),
        'Scoring started '+stamp(row.scoring_started)+' · saved '+stamp(row.score_saved),
        'Note started '+stamp(row.note_started)+' · written '+stamp(row.note_written),
        'Deferred attempts · scoring '+row.score_retries+' · notes '+row.note_retries);
      lines.push('Source · '+row.agent_id+' · '+(row.event_id || 'legacy #'+row.id));
      for(const score of JSON.parse(row.score_history || '[]')) {
        lines.push(stamp(score.at)+' · '+score.source+' · '+(score.error || 'importance '+score.value));
      }
      if(row.evidence) for(const [id,scope] of Object.entries(JSON.parse(row.evidence))) {
        lines.push('Derived from · '+scope+' · '+id);
      }
      if(row.digest) lines.push('Visit memory · '+row.digest);
      if(row.consolidation_run_id) lines.push('Note run · '+row.consolidation_run_id);
      if(row.stage_error) lines.push(row.stage_error+' · retry eligible '+stamp(row.note_after||row.score_after));
      if (row.state === 'pending' || row.state === 'unscored') {
        if (row.state === 'unscored') lines.push('Waiting for importance scoring.');
        else if (h.required) {
          const ready = h.pending >= h.required || h.aged || h.priority;
          if (h.priority) lines.push('High-priority user turn qualifies this batch early.');
          lines.push(h.pending+' pending · '+h.required+' for a full batch');
          lines.push(ready ? 'Eligible for consolidation' :
            (h.age_due ? 'Eligible by '+new Date(h.age_due).toLocaleString() : 'Waiting for more qualifying turns'));
          lines.push('Checked after scoring and every '+h.check_seconds+' seconds while idle.');
        }
      } else if (row.state === 'below') lines.push('Below the configured threshold of '+data.threshold+'.');
      if (row.state === 'withheld') lines.push(row.audience === 'private' ?
        'Assistant sources withheld after a change of account ownership.' :
        'Shared or unknown audience. Excluded from private notes.');
      if (h.run) {
        const outcomes = {consolidated:'Written',no_change:'No supported change',skipped_by_curator_gate:'Skipped by curator',failed:'Failed'};
        lines.push((outcomes[h.outcome] || 'Unknown')+' · run '+h.run+' · '+h.timestamp,
          'Source IDs · '+h.sources.join(', '));
        if (h.notes) lines.push('','Generated batch notes',h.notes);
        else if (h.outcome === 'consolidated') lines.push('Note text unavailable.');
      } else if (row.state === 'processed') lines.push('Run outcome unknown · no matching history.');
      el('detail').textContent += lines.join('\n');
    } catch {
      if (version === inspection) el('detail').textContent = '\nHistory unavailable.';
    }
  }
  async function load() {
    const version = ++request;
    inspection++;
    const params = new URLSearchParams({...scope,...filters});
    if (snapshot) params.set('snapshot', snapshot);
    if (pages.length) params.set('before', pages.at(-1));
    el('prev').disabled = el('next').disabled = true;
    el('rows').replaceChildren();
    el('trend').hidden=el('pipeline').hidden=true;
    el('detail').hidden = true;
    el('msg').textContent = 'Loading…';
    try {
      const response = await fetch('/debug/sessions/rows?' + params, {
        headers: {Authorization:'Bearer '+el('token').value.trim()}, cache:'no-store'
      });
      const data = await response.json();
      if (request !== version) return;
      if (!response.ok) throw Error(data.detail || 'Archive unavailable');
      snapshot = data.snapshot;
      pipeline(data);
      el('msg').textContent = data.total+' matches · page '+(pages.length+1)+' · threshold '+data.threshold;
      el('prev').disabled = !pages.length;
      el('next').disabled = !data.more;
      el('next').onclick = () => { pages.push(data.rows.at(-1).id); load(); };
      if (selected && !data.rows.some(row => row.id === selected)) {
        inspect({id:selected}, null);
      }
      for (const row of data.rows) {
        const tr = el('rows').insertRow();
        const button = document.createElement('button');
        button.textContent = '#'+row.id;
        tr.insertCell().append(button);
        for (const value of [row.timestamp,row.platform,row.display_name || row.role,row.content,
          row.importance === -1 ? '—' : row.importance,labels[row.state],row.usage ? tokens(row.usage.peak,row.usage.estimated_in) : '—']) tr.insertCell().textContent = value;
        tr.onclick = () => inspect(row,tr);
        if (selected === row.id) inspect(row,tr);
      }
    } catch (err) {
      if (version === request) el('msg').textContent = err.message;
    }
  }
  function search() {
    filters = Object.fromEntries([...new FormData(form)].filter(([,v]) => v !== ''));
    pages = []; snapshot = selected = null; load();
  }
  form.onsubmit = event => { event.preventDefault(); search(); };
  el('token').onkeydown = e => { if(e.key === 'Enter') search(); };
  el('prev').onclick = () => { pages.pop(); load(); };
  el('reset').onclick = () => { form.reset(); search(); };
  el('refresh').onclick = () => { snapshot = null; load(); loadSessions(); };
  el('close').onclick = () => dialog.close();
  dialog.onclose = () => {
    request++; inspection++; el('rows').replaceChildren(); el('detail').textContent = ''; el('token').value = '';
    el('next').onclick = el('cap').oninput = null;
    el('cap').value='';
    for(const key of ['queue','latency','bars','point','totals']) el(key).replaceChildren();
  };
  return state => {
    scope = {person:document.getElementById('sess-user').value, agent_id:document.getElementById('sess-agent').value};
    el('title').textContent = 'Memory archive · '+scope.person+' / '+document.getElementById('sess-agent').selectedOptions[0].textContent;
    form.reset(); form.elements.state.value = state;
    dialog.showModal(); search();
  };
})();
</script>
"""
