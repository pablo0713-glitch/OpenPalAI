const refreshBoard = (() => {
  const el = key => document.getElementById('board-' + key);
  const editor = el('editor'), form = editor.querySelector('form');
  const title = form.querySelector('input'), body = form.querySelector('textarea');
  const query = el('query'), sort = el('sort'), author = el('author');
  const status = el('status');
  let thread = null, offset = 0, version = 0, timer, previous;
  let attachment, editing;

  function node(tag, text, className = '') {
    const n = document.createElement(tag);
    n.textContent = text;
    n.className = className;
    return n;
  }
  function button(text, click, className = 'ghost-button') {
    const b = node('button', text, className);
    b.type = 'button';
    b.onclick = click;
    return b;
  }
  async function request(payload) {
    const res = await fetch('/command/board', {
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(payload)
    });
    if (!res.ok) throw Error((await res.json().catch(() => ({}))).error || 'Board unavailable');
    return res.json();
  }
  function image(parent, post) {
    if (post.media_id) chatImage(parent, '/command/media/' + post.media_id, 'Reaction media');
    if (post.giphy) {
      chatImage(parent, 'https://media.giphy.com/media/' + post.giphy + '/giphy.gif', 'GIPHY');
      parent.append(node('small','Powered by GIPHY'));
    }
  }
  function preview(value) {
    attachment = {media_id:'', giphy:'', ...value};
    const box = el('preview');
    box.replaceChildren();
    image(box, attachment);
    if (box.childElementCount) box.append(button('Remove', () => preview({})));
  }
  function compose(post) {
    editing = post;
    const root = post ? !post.thread_id : !thread;
    form.querySelector('h3').textContent = (post ? 'Edit ' : 'New ') + (root ? 'thread' : 'reply');
    title.hidden = !root;
    title.required = root;
    title.value = post?.title || '';
    body.value = post?.text || '';
    preview({media_id:post?.media_id || '', giphy:post?.giphy || ''});
    form.querySelector('[role=alert]').textContent = '';
    el('save').textContent = post ? 'Save changes' : root ? 'Create thread' : 'Post reply';
    editor.showModal();
    (root ? title : body).focus();
  }
  el('cancel').onclick = () => editor.close();
  el('new').onclick = () => compose(null);
  el('emoji').onclick = () => pickReaction(true, ({emoji}) => {
    body.setRangeText(emoji, body.selectionStart, body.selectionEnd, 'end');
    body.focus();
  });
  el('gif').onclick = () => pickReaction(false, preview);
  form.onsubmit = async event => {
    event.preventDefault();
    if (el('save').disabled) return;
    el('save').disabled = true;
    try {
      const payload = {text:body.value, ...attachment};
      if (!title.hidden) payload.title = title.value;
      if (editing) await request({...payload, action:'edit', id:editing.id});
      else {
        if (thread) payload.thread_id = thread;
        const result = await request({...payload, action:'create'});
        if (!thread) enter(result.id);
        else {
          reset('newest');
          await load();
        }
      }
      editor.close();
      if (editing) await load();
    } catch (error) {
      form.querySelector('[role=alert]').textContent = error.message;
    } finally {
      el('save').disabled = false;
    }
  };
  async function change(payload) {
    try {
      await request(payload);
      if (payload.action === 'delete' && payload.id === thread) back();
      else await load();
    } catch (error) { status.textContent = error.message; }
  }
  function postCard(post) {
    const card = node('article', '');
    const date = new Date(thread ? post.created : post.activity);
    const stamp = (thread ? '' : 'Active ') + date.toLocaleString();
    const byline = post.name + ' · ' + stamp + (post.updated !== post.created ? ' · Edited' : '');
    const meta = node('div', byline, 'board-meta');
    if (post.resolved) meta.append(' · Resolved');
    if (!thread) {
      card.append(button(post.title, () => enter(post.id), 'board-topic'));
      meta.append(' · ' + post.replies + (post.replies === 1 ? ' reply' : ' replies'));
    } else if (post.title) card.append(node('h3', post.title));
    card.append(meta, node('div', post.text, 'board-body'));
    image(card, post);
    const bar = node('div', '', 'board-bar');
    for (const symbol of new Set(Object.values(post.reactions))) {
      const actors = Object.keys(post.reactions).filter(key => post.reactions[key] === symbol);
      const badge = button(symbol + ' ' + actors.length, () => react(actors.includes('owner') ? '' : symbol));
      badge.title = actors.map(key => key === 'owner' ? 'You' : key.slice(6)).join(', ');
      badge.setAttribute('aria-pressed', String(actors.includes('owner')));
      bar.append(badge);
    }
    function react(emoji) { return change({action:'react', id:post.id, emoji}); }
    bar.append(button('React', () => pickReaction(true, ({emoji}) => react(emoji))));
    if (thread) {
      if (!post.thread_id) bar.append(button(post.resolved ? 'Reopen' : 'Mark resolved',
        () => change({action:'resolve', id:post.id, resolved:!post.resolved})));
      bar.append(button('Edit', () => compose(post)), button('Delete', () => {
        if (confirm(post.thread_id ? 'Delete this reply?' : 'Delete this thread and all its replies?'))
          change({action:'delete', id:post.id});
      }));
    } else bar.append(button('Open thread →', () => enter(post.id)));
    card.append(bar);
    return card;
  }
  function reset(order) {
    query.value = '';
    author.value = 'all';
    sort.value = order;
    offset = 0;
  }
  function enter(id) {
    previous = [query.value, author.value, sort.value, offset];
    thread = id;
    reset('oldest');
    load(true);
  }
  function back() {
    thread = null;
    [query.value, author.value, sort.value, offset] = previous;
    load(true);
  }
  async function load(scroll = false) {
    const current = ++version;
    el('back').hidden = !thread;
    el('heading').textContent = thread ? 'Discussion' : 'All threads';
    el('new').textContent = thread ? 'Reply' : 'New thread';
    query.placeholder = thread ? 'Search replies' : 'Search threads and replies';
    status.textContent = 'Loading…';
    if (scroll) {
      for (const key of ['root','items','pages']) el(key).replaceChildren();
      el('panel').scrollIntoView({block:'start'});
    }
    try {
      const params = {action:'list', sort:sort.value, author:author.value, query:query.value, offset};
      if (thread) params.thread_id = thread;
      const [page, root] = await Promise.all([request(params), thread && request({action:'read',id:thread})]);
      if (current !== version) return;
      if (!page.items.length && offset) {
        offset = 0;
        return load();
      }
      el('root').replaceChildren();
      if (root) el('root').append(postCard(root));
      el('items').replaceChildren(...page.items.map(postCard));
      status.textContent = page.items.length ? '' : query.value || author.value !== 'all' ?
        'No matches. Try another search or author.' : thread ? 'No replies yet.' : 'Start a thread to keep a conversation here.';
      const pages = el('pages');
      pages.replaceChildren();
      if (offset) pages.append(button('← Previous', () => { offset -= 10; load(true); }));
      if (page.next_offset) pages.append(button('Next →', () => { offset = page.next_offset; load(true); }));
    } catch (error) {
      if (current === version) status.textContent = error.message;
    }
  }
  el('back').onclick = back;
  el('refresh').onclick = () => load();
  author.onchange = sort.onchange = () => { offset = 0; load(); };
  query.oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(() => { offset = 0; load(); }, 220);
  };
  return load;
})();
