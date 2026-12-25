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
      <option value="processed">Processed</option>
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
<script>
const openArchive = (() => {
  const el = id => document.getElementById('archive-' + id);
  const dialog = document.getElementById('archive'), form = el('form');
  let scope, filters, snapshot, selected, request = 0, pages = [];
  const labels = {pending:'Pending notes', unscored:'Unscored', below:'Below threshold', processed:'Processed'};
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
         row.display_name, row.role, labels[row.state]].join(' · ') + '\n\n' + row.content;
      const age = Math.floor((Date.now()-Date.parse(row.timestamp))/1000);
      const lines = ['','', Number.isFinite(age) ? 'Received '+fmtAge(Math.max(0,age)) : 'Age unknown'];
      if (row.state === 'pending' || row.state === 'unscored') {
        if (row.state === 'unscored') lines.push('Waiting for importance scoring.');
        else if (h.required) lines.push(h.pending+' of '+h.required+' eligible turns · '+
          (h.pending >= h.required ? 'ready for the next check' : 'waiting for more qualifying turns'));
        const next = Date.parse(h.next_check);
        lines.push('Estimated next check · '+(!Number.isFinite(next) ? 'unknown' :
          next <= Date.now() ? 'due or in progress' : new Date(next).toLocaleString()));
      } else if (row.state === 'below') lines.push('Below the configured threshold of '+data.threshold+'.');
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
