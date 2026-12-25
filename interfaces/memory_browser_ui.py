"""Archive dialog embedded in the Debug Center."""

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
      <label>Platform<input name="platform" placeholder="command, discord or sl"></label>
      <label>Account ID<input name="user_id"></label><label>Channel ID<input name="channel_id"></label>
      <label>Role<input name="role" placeholder="user or assistant"></label>
      <label>From UTC<input type="date" name="start"></label><label>Through UTC<input type="date" name="end"></label>
      <label>Minimum score<input type="number" min="0" max="1" step="any" name="minimum"></label>
      <label>Maximum score<input type="number" min="0" max="1" step="any" name="maximum"></label>
    </details>
  </form>
  <div class="line"><span id="archive-msg" role="status"></span>
    <button id="archive-refresh">Refresh</button><button id="archive-prev">Previous</button><button id="archive-next">Next</button>
  </div>
  <div style="max-height:40vh;overflow:auto">
    <table><thead><tr><th>ID</th><th>Time</th><th>Platform</th><th>Speaker</th><th>Text</th><th>Score</th><th>State</th></tr></thead>
    <tbody id="archive-rows"></tbody></table>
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
  async function inspect(row, tr) {
    const version = ++inspection;
    selected = row.id;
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
      el('detail').textContent = (tr ? '' : 'Selected turn outside current results\n') +
        ['#'+row.id, row.timestamp, row.platform, row.user_id, row.channel_id,
         row.display_name, row.role, row.audience || 'unknown audience', labels[row.state]].join(' · ') + '\n\n' + row.content;
      const age = Math.floor((Date.now()-Date.parse(row.timestamp))/1000);
      const lines = ['','', Number.isFinite(age) ? 'Received '+fmtAge(Math.max(0,age)) : 'Age unknown'];
      if (row.state === 'pending' || row.state === 'unscored') {
        if (row.state === 'unscored') lines.push('Waiting for importance scoring.');
        else if (h.required) {
          const ready = h.pending >= h.required || h.aged;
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
        const outcomes = {consolidated:'Written',skipped_by_curator_gate:'Skipped by curator',failed:'Failed'};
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
          row.importance === -1 ? '—' : row.importance,labels[row.state]]) tr.insertCell().textContent = value;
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
    el('next').onclick = null;
  };
  return state => {
    scope = {person:document.getElementById('sess-user').value, agent_id:document.getElementById('sess-agent').value};
    el('title').textContent = 'Memory archive · '+scope.person+' / '+scope.agent_id;
    form.reset(); form.elements.state.value = state;
    dialog.showModal(); search();
  };
})();
</script>
"""
