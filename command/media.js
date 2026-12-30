function setChatFiles(files) {
  const data = new DataTransfer();
  for (const file of files) data.items.add(file);
  fileInput.files = data.files;
  renderAttachmentList();
}

function chatImage(parent, src, name) {
  const image = new Image();
  image.className = 'chat-image';
  image.alt = name;
  image.referrerPolicy = 'no-referrer';
  image.tabIndex = 0;
  image.setAttribute('role', 'button');
  image.onclick = () => {
    const box = document.getElementById('media-lightbox');
    box.querySelector('img').src = src;
    box.showModal();
  };
  image.onkeydown = event => {
    if (event.key === 'Enter' || event.key === ' ') image.click();
  };
  image.onerror = () => image.replaceWith(document.createTextNode('Image unavailable'));
  image.src = src;
  parent.append(image);
}

function previewImage(parent, file) {
  if (!/^image\/(png|jpeg|gif|webp)$/.test(file.type)) return false;
  const reader = new FileReader();
  reader.onload = () => chatImage(parent, reader.result, file.name);
  reader.readAsDataURL(file);
  return true;
}

function renderRichMessage(body, role, text, gifs, images) {
  for (const part of text.split(/(\n\n)/)) {
    const local = part.match(/^\[\[media:([a-f0-9]{32})\]\]$/);
    const reaction = part.match(/^\[\[reaction:([^\]\n]{1,32})\]\]$/);
    const online = part.match(/^\[\[giphy:([a-zA-Z0-9]+)\]\]$/);
    if (local && role === 'agent') chatImage(body, '/command/media/' + local[1], 'Shared reaction');
    else if (online && role === 'user') {
      chatImage(body, 'https://media.giphy.com/media/' + online[1] + '/giphy.gif', 'GIPHY');
      body.append('Powered by GIPHY');
    } else if (reaction && role === 'agent') {
      const badge = document.createElement('span');
      badge.className = 'reaction-badge';
      badge.textContent = reaction[1];
      (chatStream.lastElementChild || body).append(badge);
    } else if (role === 'agent' && gifs.includes(part)) chatImage(body, part, 'Shared GIF');
    else body.append(part);
  }
  for (const image of images) {
    if (image.type === 'base64' && /^image\/(png|jpeg|gif|webp)$/.test(image.media_type)) {
      chatImage(body, 'data:' + image.media_type + ';base64,' + image.data, 'Uploaded image');
    }
  }
}

document.addEventListener('DOMContentLoaded', () => {
  const id = key => document.getElementById(key);
  const picker = id('reaction-picker'), search = id('picker-search'), results = id('picker-results');
  const note = id('picker-note'), group = id('emoji-group'), tone = id('emoji-tone');
  const library = id('library-media-results'), feedback = id('media-feedback');
  const button = (label, click) => {
    const b = document.createElement('button');
    b.type = 'button';
    b.textContent = label;
    b.onclick = click;
    return b;
  };
  function attach(files) {
    const valid = Array.from(files).filter(f => /^image\/(gif|png|webp|jpeg)$/.test(f.type) && f.size <= 5242880);
    if (valid.length !== files.length) sendStatus.textContent = 'Use JPEG, PNG, GIF or WebP up to 5 MiB';
    setChatFiles([...fileInput.files, ...valid]);
  }
  id('image-picker').onclick = () => id('image-input').click();
  id('image-input').onchange = e => { attach(e.target.files); e.target.value = ''; };
  messageInput.addEventListener('paste', e => {
    if (e.clipboardData.files.length) { e.preventDefault(); attach(e.clipboardData.files); }
  });
  const panel = id('chat-panel');
  panel.ondragover = e => e.preventDefault();
  panel.ondrop = e => { e.preventDefault(); attach(e.dataTransfer.files); };

  let emojiMode = false, symbols, apiKey = '';
  let recent = [];
  try { recent = JSON.parse(localStorage.getItem('pal-recent-emoji') || '[]'); } catch {}
  const groups = {
    All: null, Recent: null, Faces: /face|smile|laugh|cry|wink|grin|kiss/,
    Hearts: /heart|love/, Hands: /hand|thumb|finger|clap|wave|fist|palm/,
    Animals: /dog|cat|bird|monkey|fox|bear|frog|fish|horse|mouse|rabbit|panda|tiger/,
    Food: /food|cake|pizza|fruit|apple|coffee|tea|bread|burger|chocolate/,
    Flags: /flag|country/
  };
  for (const key of Object.keys(groups)) group.add(new Option(key,key));
  ['Default tone','🏻','🏼','🏽','🏾','🏿'].forEach((s,i) => tone.add(new Option(s,i ? s : '')));
  let onPick;
  const insert = (text, selection = {emoji:text}) => {
    if (onPick) {
      picker.close();
      onPick(selection);
      return;
    }
    messageInput.setRangeText(text, messageInput.selectionStart, messageInput.selectionEnd, 'end');
    picker.close();
    messageInput.focus();
    messageInput.dispatchEvent(new Event('input'));
  };
  async function emojiList() {
    symbols ||= await (await fetch('/command/emoji')).json();
    if (!emojiMode) return;
    const q = search.value.toLowerCase();
    const matches = symbols.filter(([s,name,aliases]) => {
      const words = (name + ' ' + aliases).toLowerCase();
      if (!words.includes(q) && s !== q) return false;
      if (group.value === 'Flags') return /[🇦-🇿]|🏴|🏳/u.test(s);
      if (group.value === 'Recent') return recent.includes(s);
      if (groups[group.value] && !groups[group.value].test(words)) return false;
      if (/[🏻-🏿]/u.test(s)) return !!tone.value && s.includes(tone.value);
      return !tone.value || !symbolsWithTone.has(s.replace(/\uFE0F/g,''));
    });
    if (group.value === 'Recent') matches.sort((a,b) => recent.indexOf(a[0]) - recent.indexOf(b[0]));
    results.replaceChildren();
    note.textContent = matches.length ? 'Choose an emoji to insert it into your message.' : 'No matching emoji';
    let offset = 0;
    function more() {
      for (const [s,name] of matches.slice(offset,offset+120)) {
        const b = button(s, () => {
          recent = [s,...recent.filter(item => item !== s)].slice(0,32);
          localStorage.setItem('pal-recent-emoji', JSON.stringify(recent));
          insert(s);
        });
        b.title = name;
        results.append(b);
      }
      offset += 120;
      if (offset < matches.length) results.append(button('More', e => { e.target.remove(); more(); }));
    }
    more();
  }
  const symbolsWithTone = new Set(Array.from('👍👎👏👋👌🙏🤝🤞🤟✌🤘🤙👈👉👆👇💪🫶'));
  function card(target, src, title, click) {
    const b = button('', click);
    const img = new Image();
    img.loading = 'lazy';
    img.referrerPolicy = 'no-referrer';
    img.alt = title;
    img.src = src;
    b.append(img, title);
    target.append(b);
    return b;
  }
  async function list(target, q, offset=0) {
    const admin = target === library;
    const status = admin ? feedback : note;
    const version = target.dataset.version = String(Number(target.dataset.version || 0) + 1);
    try {
      const response = await fetch('/command/media?q=' + encodeURIComponent(q) + '&offset=' + offset);
      if (!response.ok) throw Error('Could not load reactions');
      const rows = await response.json();
      if (target.dataset.version !== version || (!admin && emojiMode)) return;
      if (!offset) target.replaceChildren();
      status.textContent = rows.length || offset ? (admin ? 'Click an image for a larger view.' : 'Choose an image, then add a caption or send it alone.') : 'No matches. Add GIFs or images under Library → Reaction media.';
      for (const item of rows) {
        const url = '/command/media/' + item.id;
        const tile = document.createElement('div');
        const b = card(tile, url, item.title, async () => {
          if (admin) {
            const box = id('media-lightbox');
            box.querySelector('img').src = url;
            box.showModal();
            return;
          }
          try {
            if (onPick) {
              picker.close();
              onPick({media_id:item.id});
              return;
            }
            const res = await fetch(url);
            if (!res.ok) throw Error();
            const blob = await res.blob();
            attach([new File([blob],item.title + '.' + item.mime.split('/')[1],{type:item.mime})]);
            picker.close();
            messageInput.focus();
          } catch { note.textContent = 'Image unavailable'; }
        });
        b.title = item.tags;
        if (admin) {
          const tags = document.createElement('p');
          tags.textContent = (item.discord ? 'Discord + chat' : 'Chat only') + ' · ' + item.tags;
          tile.append(tags, button('Delete', async () => {
            if (!confirm('Remove this reaction? Companion references in history will no longer display.')) return;
            const res = await fetch(url,{method:'DELETE'});
            if (res.ok) refreshLibrary();
            else feedback.textContent = 'Delete failed';
          }));
        }
        target.append(tile);
      }
      if (rows.length === 100) target.append(button('More', e => {e.target.remove(); list(target,q,offset+100);}));
    } catch (error) { status.textContent = error.message; }
  }
  const refreshLibrary = () => list(library,id('library-media-search').value);
  id('library-media-search').oninput = refreshLibrary;
  for (const tab of ['knowledge','reactions']) id(tab+'-tab').onclick = () => {
    const media = tab === 'reactions';
    document.querySelector('.library-layout').hidden = media;
    id('media-library').hidden = !media;
    id('knowledge-tab').setAttribute('aria-pressed',String(!media));
    id('reactions-tab').setAttribute('aria-pressed',String(media));
    if (media) refreshLibrary();
  };
  id('media-upload').onsubmit = async e => {
    e.preventDefault();
    const form = e.target;
    try {
      const res = await fetch('/command/media',{method:'POST',body:new FormData(form)});
      if (!res.ok) throw Error((await res.json()).detail || 'Upload failed');
      form.reset();
      id('library-media-search').value = '';
      refreshLibrary();
    } catch (err) { feedback.textContent = err.message; }
  };
  function update() {
    if (emojiMode) emojiList().catch(() => note.textContent = 'Emoji catalog unavailable');
    else list(results, search.value);
  }
  function open(emoji, callback=null) {
    onPick = callback;
    emojiMode = emoji;
    search.value = '';
    results.replaceChildren();
    results.className = emoji ? 'emoji-grid' : 'media-grid';
    id('picker-title').textContent = emoji ? 'Emoji' : 'GIFs & memes';
    group.hidden = tone.hidden = !emoji;
    id('online-search').hidden = emoji;
    picker.showModal();
    search.focus();
    update();
  }
  id('picker-close').onclick = () => picker.close();
  window.pickReaction = open;
  id('emoji-picker').onclick = () => open(true);
  id('gif-picker').onclick = () => open(false);
  search.oninput = group.onchange = tone.onchange = update;
  id('online-search').onclick = async () => {
    if (!search.value.trim()) { note.textContent = 'Enter a search first.'; return; }
    apiKey ||= prompt('Optional GIPHY API key for this tab. Your query goes to GIPHY. Shared GIFs load from GIPHY on each view.');
    if (!apiKey) return;
    const params = new URLSearchParams({api_key:apiKey,q:search.value,rating:'g',limit:'18'});
    const version = results.dataset.version = String(Number(results.dataset.version || 0) + 1);
    try {
      const res = await fetch('https://api.giphy.com/v1/gifs/search?' + params,{referrerPolicy:'no-referrer'});
      if (!res.ok) throw Error();
      const data = await res.json();
      if (results.dataset.version !== version || emojiMode) return;
      note.textContent = 'Powered by GIPHY · Select to insert a hosted GIF';
      results.replaceChildren();
      for (const gif of data.data) {
        if (!/^[a-zA-Z0-9]+$/.test(gif.id)) continue;
        card(results,gif.images.fixed_width.url,gif.title,() =>
          insert('\n\n[[giphy:' + gif.id + ']]\n\n', {giphy:gif.id}));
      }
    } catch { apiKey = ''; note.textContent = 'GIPHY search failed. Check your API key and connection.'; }
  };
});
