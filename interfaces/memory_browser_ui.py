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
  function inspect(row, tr) {
    selected = row.id;
    for (const item of el('rows').children) item.classList.toggle('selected', item === tr);
    el('detail').hidden = false;
    el('detail').textContent = ['#'+row.id, row.timestamp, row.platform, row.user_id, row.channel_id,
      row.display_name, row.role, labels[row.state]].join(' · ') + '\n\n' + row.content;
  }
  async function load() {
    const version = ++request;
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
  el('refresh').onclick = () => { snapshot = null; load(); };
  el('close').onclick = () => dialog.close();
  dialog.onclose = () => {
    request++; el('rows').replaceChildren(); el('detail').textContent = ''; el('token').value = '';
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
