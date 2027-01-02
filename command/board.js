const refreshBoard = (() => {
  const el = key => document.getElementById('board-' + key);
  const editor = el('editor'), form = editor.querySelector('form');
  const query = el('query'), sort = el('sort'), author = el('author');
  const status = el('status');
  let offset = 0, version = 0, timer;
  const expanded = new Map();
  const drafts = new Map();
  const template = form.cloneNode(true);

  function node(tag, text, className = '') {
    const n = document.createElement(tag);
    n.textContent = text;
    n.className = className;
    return n;
  }
  function messageBody(post) {
    const body = node('div', post.text, 'board-body');
    // Only the server-rendered Markdown field may contain markup.
    if (post.html) body.innerHTML = post.html;
    const videos = new Set();
    const links = [...body.querySelectorAll('a')].map(a => a.href);
    const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const text = walker.currentNode;
      if (!text.parentElement.closest('a,code,pre')) {
        links.push(...(text.data.match(/https?:\/\/[^\s<>"']+/gi) || []));
      }
    }
    for (const link of links) {
      let url;
      try { url = new URL(link.replace(/[.,!?)]+$/, '')); } catch { continue; }
      const host = url.hostname.replace(/^(www|m)\./, '');
      let id;
      if (host === 'youtu.be') id = url.pathname.slice(1);
      if (host === 'youtube.com') id = url.pathname === '/watch' ? url.searchParams.get('v') :
        url.pathname.match(/^\/(?:shorts|embed|live)\/([^/]+)/)?.[1];
      if (!/^[\w-]{11}$/.test(id || '') || videos.has(id)) continue;
      videos.add(id);
      const play = button('▶  Load YouTube video', () => {
        const frame = node('iframe', '', 'board-video');
        frame.title = 'YouTube video';
        frame.allowFullscreen = true;
        frame.referrerPolicy = 'strict-origin-when-cross-origin';
        frame.src = 'https://www.youtube-nocookie.com/embed/' + id;
        play.replaceWith(frame);
      }, 'board-file');
      body.append(play);
      if (videos.size === 5) break;
    }
    return body;
  }
  function button(text, click, className = 'ghost-button') {
    const b = node('button', text, className);
    b.type = 'button';
    b.onclick = click;
    return b;
  }
  async function request(payload, files = [], remove = []) {
    let body = JSON.stringify(payload), headers = {'Content-Type':'application/json'};
    const upload = files.length || remove.length;
    if (upload) {
      body = new FormData();
      body.append('payload', JSON.stringify(payload));
      body.append('remove', JSON.stringify(remove));
      files.forEach(file => body.append('files', file));
      headers = {'X-Board-Upload':'1'};
    }
    const res = await fetch('/command/board' + (upload ? '/files' : ''), {method:'POST', headers, body});
    if (!res.ok) {
      const error = await res.json().catch(() => ({}));
      throw Error(error.error || error.detail || 'Board unavailable');
    }
    return res.json();
  }
  function image(parent, post) {
    for (const file of post.files || []) {
      const link = node('a', '', 'board-file');
      link.href = '/command/board/files/' + file.id;
      if (file.mime.startsWith('image/')) {
        const img = node('img', '');
        img.alt = file.name;
        img.loading = 'lazy';
        img.src = link.href;
        link.target = '_blank';
        link.rel = 'noopener';
        link.className = 'board-photo';
        link.append(img);
      } else {
        link.download = file.name;
        link.append('↓ ', file.name, node('small', Math.ceil(file.size / 1024) + ' KiB'));
      }
      parent.append(link);
    }
    if (post.media_id) chatImage(parent, '/command/media/' + post.media_id, 'Reaction media');
    if (post.giphy) {
      chatImage(parent, 'https://media.giphy.com/media/' + post.giphy + '/giphy.gif', 'GIPHY');
      parent.append(node('small','Powered by GIPHY'));
    }
  }
  function context(source, open) {
    if (!source.id) return node('small', 'Original message deleted', 'board-meta');
    const details = node('details', '', 'board-source');
    details.open = open;
    details.append(node('summary', 'In reply to ' + source.name), messageBody(source));
    image(details, source);
    return details;
  }
  function compose(post, target, host, refresh = load, quoted = false) {
    const inline = !!target;
    const draft = inline ? template.cloneNode(true) : form;
    const field = key => draft.querySelector('[id="board-' + key + '"]');
    const save = field('save'), box = field('preview'), cancel = field('cancel');
    const title = draft.querySelector('input'), body = draft.querySelector('textarea');
    const alert = draft.querySelector('[role=alert]');
    const root = !inline && !post?.thread_id;
    const picker = field('files'), picks = field('picks');
    const files = [...(post?.files || [])], remove = [];
    function showFiles() {
      picks.replaceChildren();
      files.forEach((file, index) => {
        const chip = button(file.name + '  ×', () => {
          if (file.id) remove.push(file.id);
          files.splice(index, 1);
          showFiles();
        }, 'board-file');
        chip.title = 'Remove ' + file.name;
        picks.append(chip);
      });
    }
    field('attach').onclick = () => picker.click();
    picker.value = '';
    picker.onchange = () => {
      const selected = Array.from(picker.files);
      picker.value = '';
      if (files.length + selected.length > 5 || selected.some(f => !f.size || f.size > 5242880)) {
        alert.textContent = 'Choose up to five nonempty files, 5 MiB each.';
        return;
      }
      alert.textContent = '';
      files.push(...selected);
      showFiles();
    };
    showFiles();
    let attachment;
    function preview(value) {
      attachment = {media_id:'', giphy:'', ...value};
      box.replaceChildren();
      image(box, attachment);
      if (box.childElementCount) box.append(button('Remove', () => preview({})));
    }
    function close() {
      if (inline) {
        drafts.delete(target.id);
        draft.remove();
      }
      else editor.close();
    }
    cancel.onclick = close;
    field('emoji').onclick = () => pickReaction(true, ({emoji}) => {
      body.setRangeText(emoji, body.selectionStart, body.selectionEnd, 'end');
      body.focus();
    });
    field('gif').onclick = () => pickReaction(false, preview);
    title.hidden = !root;
    title.required = root;
    title.value = post?.title || '';
    body.value = post?.text || '';
    preview({media_id:post?.media_id || '', giphy:post?.giphy || ''});
    alert.textContent = '';
    save.textContent = post ? 'Save changes' : root ? 'Create thread' : 'Post reply';
    const heading = draft.querySelector('h3');
    heading.textContent = post ? 'Edit ' + (root ? 'thread' : 'reply') : 'New thread';
    const quote = node('input', '');
    if (inline) {
      draft.querySelectorAll('[id]').forEach(n => n.removeAttribute('id'));
      draft.className = 'board-draft';
      heading.replaceWith(context(target, true));
      quote.type = 'checkbox';
      quote.checked = quoted;
      const label = node('label', '');
      label.append(quote, ' Quote message in reply');
      body.before(label);
      body.rows = 4;
      drafts.set(target.id, {draft, refresh, thread:target.thread_id || target.id});
      host.after(draft);
    } else editor.showModal();
    (root ? title : body).focus();
    draft.onsubmit = async event => {
      event.preventDefault();
      if (save.disabled) return;
      save.disabled = cancel.disabled = true;
      try {
        const payload = {text:body.value, ...attachment};
        if (root) payload.title = title.value;
        if (inline) Object.assign(payload, {thread_id:target.thread_id || target.id,
          reply_to:target.id, quote:quote.checked});
        const result = await request(post ? {...payload, action:'edit', id:post.id} :
          {...payload, action:'create'}, files.filter(f => !f.id), remove);
        const update = inline ? drafts.get(target.id)?.refresh : refresh;
        close();
        if (!post && root) {
          reset('newest');
          expanded.set(result.id, {offset:0, sort:'oldest'});
          load(true);
        } else if (update) update(inline);
      } catch (error) {
        alert.textContent = error.message;
      } finally {
        save.disabled = cancel.disabled = false;
      }
    };
  }
  el('new').onclick = () => compose();
  function threadCard(summary) {
    const card = node('article', '');
    const id = summary.id;
    let sequence = 0;
    function toggle() {
      if (expanded.has(id)) {
        expanded.delete(id);
        sequence++;
        render(summary);
      } else {
        expanded.set(id, {offset:0, sort:'oldest'});
        refresh();
      }
    }
    async function refresh(afterReply = false) {
      const state = expanded.get(id);
      if (!state) return load();
      if (afterReply) Object.assign(state, {offset:0, sort:'newest', query:'', author:'all'});
      const ticket = ++sequence;
      card.setAttribute('aria-busy', 'true');
      try {
        const [root, page] = await Promise.all([request({action:'read', id}),
          request({action:'list', thread_id:id, ...state})]);
        if (ticket !== sequence) return;
        if (!page.items.length && state.offset) {
          state.offset = 0;
          return refresh();
        }
        summary = {...summary, ...root, html:root.preview_html ?? root.html,
          text:root.text.length > 220 ? root.text.slice(0,220) + '…' : root.text};
        render(root, page);
      } catch (error) {
        if (ticket === sequence) {
          status.textContent = error.message;
          if (!card.classList.contains('expanded')) expanded.delete(id);
        }
      } finally {
        if (ticket === sequence || !expanded.has(id)) card.removeAttribute('aria-busy');
      }
    }
    function render(root, page) {
      card.replaceChildren();
      card.classList.toggle('expanded', !!page);
      const topic = button(root.title, toggle, 'board-topic');
      topic.setAttribute('aria-expanded', String(!!page));
      card.append(topic);
      message(card, root, !!page);
      if (!page) return;
      const state = expanded.get(id);
      const controls = node('form', '', 'board-bar');
      for (const [key, original] of Object.entries({query, author, sort})) {
        const input = original.cloneNode(true);
        input.removeAttribute('id');
        input.value = state[key] ?? (key === 'author' ? 'all' : '');
        if (key === 'query') {
          input.placeholder = 'Search replies';
          input.setAttribute('aria-label', input.placeholder);
        } else input.onchange = () => controls.requestSubmit();
        input.name = key;
        controls.append(input);
      }
      controls.onsubmit = event => {
        event.preventDefault();
        Object.assign(state, Object.fromEntries(new FormData(controls)), {offset:0});
        refresh();
      };
      controls.append(button('Search', () => controls.requestSubmit()));
      card.append(controls);
      if (!page.items.length) card.append(node('p', root.replies ? 'No matching replies.' : 'No replies yet.', 'board-meta'));
      for (const reply of page.items) {
        const item = node('div', '', 'board-reply');
        message(item, reply, true);
        card.append(item);
      }
      const pages = node('div', '', 'board-bar');
      function go(offset) {
        state.offset = offset;
        refresh().then(() => card.scrollIntoView({block:'start'}));
      }
      if (state.offset) pages.append(button('← Previous replies', () => go(state.offset - 10)));
      if (page.next_offset) pages.append(button('Next replies →', () => go(page.next_offset)));
      card.append(pages);
    }
    async function change(payload) {
      try {
        await request(payload);
        if (payload.action === 'delete') {
          for (const [key, entry] of drafts) {
            if (key === payload.id || entry.thread === payload.id) drafts.delete(key);
          }
        }
        if (payload.action === 'delete' && payload.id === id) {
          expanded.delete(id);
          load();
        } else refresh();
      } catch (error) { status.textContent = error.message; }
    }
    function message(container, post, open) {
      const stamp = open ? post.created : post.activity;
      const meta = node('div', post.name + ' · ' + (open ? '' : 'Active ') +
        new Date(stamp).toLocaleString(), 'board-meta');
      if (post.updated !== post.created) meta.append(' · Edited');
      if (post.resolved) meta.append(' · Resolved');
      if (!post.thread_id) meta.append(' · ' + post.replies + (post.replies === 1 ? ' reply' : ' replies'));
      container.append(meta);
      if (post.source) container.append(context(post.source, !!post.source.quoted));
      container.append(messageBody(post));
      image(container, post);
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
      if (open) {
        function reply(quoted) {
          const existing = bar.nextElementSibling;
          if (existing?.matches('.board-draft')) {
            existing.querySelector('[type=checkbox]').checked = quoted;
            existing.querySelector('textarea').focus();
          } else compose(null, post, bar, refresh, quoted);
        }
        bar.append(button('Reply', () => reply(false)), button('Quote', () => reply(true)));
        if (!post.thread_id) bar.append(button(post.resolved ? 'Reopen' : 'Mark resolved',
          () => change({action:'resolve', id:post.id, resolved:!post.resolved})));
        if (post.actor !== 'platform') bar.append(button('Edit', () => compose(post, null, null, refresh)), button('Delete', () => {
          if (confirm(post.thread_id ? 'Delete this reply?' : 'Delete this thread and all its replies?'))
            change({action:'delete', id:post.id});
        }));
      }
      if (!post.thread_id) {
        const toggleButton = button(open ? 'Collapse thread' : 'Open thread', toggle);
        toggleButton.setAttribute('aria-expanded', String(open));
        bar.append(toggleButton);
      }
      container.append(bar);
      const entry = drafts.get(post.id);
      if (open && entry) {
        entry.refresh = refresh;
        entry.draft.querySelector('details').replaceWith(context(post, true));
        container.append(entry.draft);
      }
    }
    render(summary);
    if (expanded.has(id)) refresh();
    return card;
  }
  function reset(order) {
    query.value = '';
    author.value = 'all';
    sort.value = order;
    offset = 0;
  }
  async function load(scroll = false) {
    const current = ++version;
    status.textContent = 'Loading…';
    if (scroll) el('panel').scrollIntoView({block:'start'});
    try {
      const page = await request({action:'list', sort:sort.value, author:author.value, query:query.value, offset});
      if (current !== version) return;
      if (!page.items.length && offset) {
        offset = 0;
        return load();
      }
      el('items').replaceChildren(...page.items.map(threadCard));
      status.textContent = page.items.length ? '' : query.value || author.value !== 'all' ?
        'No matches. Try another search or author.' : 'Start a thread to keep a conversation here.';
      const pages = el('pages');
      pages.replaceChildren();
      if (offset) pages.append(button('← Previous', () => { offset -= 10; load(true); }));
      if (page.next_offset) pages.append(button('Next →', () => { offset = page.next_offset; load(true); }));
    } catch (error) {
      if (current === version) status.textContent = error.message;
    }
  }
  el('refresh').onclick = () => load();
  author.onchange = sort.onchange = () => { offset = 0; load(); };
  query.oninput = () => {
    clearTimeout(timer);
    timer = setTimeout(() => { offset = 0; load(); }, 220);
  };
  return load;
})();
