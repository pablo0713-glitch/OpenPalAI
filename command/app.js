const panelTitle = document.getElementById('panel-title');
const navLinks = Array.from(document.querySelectorAll('.nav-link'));
const panels = Array.from(document.querySelectorAll('.panel'));
const openStandalone = document.getElementById('open-standalone');
const newSessionButton = document.getElementById('new-session');
const filePickerButton = document.getElementById('file-picker-button');
const sendButton = document.getElementById('send-button');
const sendButtonEnabledInput = document.getElementById('send-button-enabled');
const sendStatus = document.getElementById('send-status');
const messageInput = document.getElementById('message-input');
const copyInputButton = document.getElementById('copy-input-button');
const pasteInputButton = document.getElementById('paste-input-button');
const fileInput = document.getElementById('file-input');
const attachmentList = document.getElementById('attachment-list');
const libraryTitleInput = document.getElementById('library-title');
const libraryTagsInput = document.getElementById('library-tags');
const libraryPlatformsInput = document.getElementById('library-platforms');
const libraryAlwaysOnInput = document.getElementById('library-always-on');
const libraryFileInput = document.getElementById('library-file-input');
const libraryPickerButton = document.getElementById('library-picker-button');
const libraryAttachmentList = document.getElementById('library-attachment-list');
const libraryUploadButton = document.getElementById('library-upload-button');
const libraryStatus = document.getElementById('library-status');
const libraryRefreshButton = document.getElementById('library-refresh-button');
const libraryList = document.getElementById('library-list');
const libraryDetailTitle = document.getElementById('library-detail-title');
const libraryMeta = document.getElementById('library-meta');
const libraryPreview = document.getElementById('library-preview');
const libraryDetailAlwaysOn = document.getElementById('library-detail-always-on');
const librarySaveButton = document.getElementById('library-save-button');
const libraryDeleteButton = document.getElementById('library-delete-button');
const libraryBrowserStatus = document.getElementById('library-browser-status');
const chatStream = document.getElementById('chat-stream');
const agentSelector = document.getElementById('agent-selector');
const roomList = document.getElementById('chat-rooms');
const addGroup = document.getElementById('add-group');
const roomDialog = document.getElementById('room-dialog');
const roomName = document.getElementById('room-name');
const groupMembersContainer = document.getElementById('group-members');
const runtimeProfile = document.getElementById('runtime-profile');
const runtimeProfileImage = document.getElementById('runtime-profile-image');
const providerName = document.getElementById('provider-name');
const modelName = document.getElementById('model-name');
const uploadNote = document.getElementById('upload-note');

const sessionKey = 'openpalai-command-session';
const userKey = 'openpalai-command-user';
const agentKey = 'openpalai-command-agent';
const preferencesKey = 'openpalai-command-preferences';
const groupModeKey = 'openpalai-command-group-mode';
const groupMembersKey = 'openpalai-command-group-members';
const legacyCommandPrefix = ['tri', 'xxie'].join('');
const legacyStorageKeys = {
  [sessionKey]: `${legacyCommandPrefix}-command-session`,
  [userKey]: `${legacyCommandPrefix}-command-user`,
  [agentKey]: `${legacyCommandPrefix}-command-agent`,
  [preferencesKey]: `${legacyCommandPrefix}-command-preferences`,
  [groupModeKey]: `${legacyCommandPrefix}-command-group-mode`,
  [groupMembersKey]: `${legacyCommandPrefix}-command-group-members`,
};
const originalSession = getStoredValue(sessionKey) || createSessionId();
let conversationId = originalSession;
let commandUserId = getStoredValue(userKey) || createBrowserUserId();
let selectedAgentId = getStoredValue(agentKey) || '';
let groupMode = getStoredValue(groupModeKey) === '1';
const roomsKey = 'openpalai-command-rooms';
const rooms = loadRooms();
let groupRoom = rooms.groups.find(room => room.id === rooms.activeGroup) || rooms.groups[0];
let groupMembers = new Set();
const drafts = new Map();
let defaultAgentId = '';
let libraryModules = [];
let libraryCapacity = {};
const libraryScope = document.getElementById('library-scope');
const categoryFilter = document.getElementById('library-filter');
const libraryFields = document.getElementById('library-fields');
const metadataKeys = ['title', 'category', 'description', 'tags', 'platforms'];
const platformNames = new Map([['command','Community Center'], ['sl','Second Life / OpenSim'], ['discord','Discord']]);
libraryScope.addEventListener('change', renderLibraryList);
categoryFilter.addEventListener('change', renderLibraryList);
libraryFields.addEventListener('input', () => { librarySaveButton.disabled = !selectedLibraryId; });
let selectedLibraryId = '';
let commandPreferences = loadPreferences();
let availableAgents = [];
let agentIdentity = {
  id: '',
  name: 'Agent',
  communityCenterName: 'Community Center',
  profileImage: '',
  userProfileImage: '',
};
localStorage.setItem(sessionKey, conversationId);
localStorage.setItem(userKey, commandUserId);

sendButtonEnabledInput.checked = commandPreferences.sendButtonEnabled;
applySendButtonPreference();

for (const link of navLinks) {
  link.addEventListener('click', () => setPanel(link.dataset.panel || 'chat-panel'));
}

newSessionButton.addEventListener('click', () => {
  window.commandVoice?.reset();
  conversationId = createSessionId();
  if (groupMode) groupRoom.session = conversationId;
  else rooms.direct[selectedAgentId] = conversationId;
  saveRooms();
  void loadConversationHistory();
  sendStatus.textContent = 'New session ready';
});

fileInput.addEventListener('change', renderAttachmentList);
libraryFileInput.addEventListener('change', renderLibraryAttachmentList);
filePickerButton.addEventListener('click', () => fileInput.click());
libraryPickerButton.addEventListener('click', () => libraryFileInput.click());
sendButtonEnabledInput.addEventListener('change', () => {
  commandPreferences.sendButtonEnabled = sendButtonEnabledInput.checked;
  persistPreferences();
  applySendButtonPreference();
});
libraryRefreshButton.addEventListener('click', () => {
  void loadLibraryModules();
});
libraryDetailAlwaysOn.addEventListener('change', () => {
  librarySaveButton.disabled = !selectedLibraryId;
});
const roleSelectors = {
  persona: document.getElementById('persona-selector'),
  profile: document.getElementById('profile-selector'),
};

for (const panel of document.querySelectorAll('details.status-card')) {
  const key = 'openpalai-' + panel.id + '-collapsed';
  panel.open = localStorage.getItem(key) !== '1';
  panel.addEventListener('toggle', () => localStorage.setItem(key, panel.open ? '0' : '1'));
}

const modelSelectors = {
  main: document.getElementById('main-model-profile'),
  supporting: document.getElementById('supporting-model-profile'),
};
let savingProfile = false;

function modelNotice(text) {
  const notice = document.getElementById('model-notice');
  notice.textContent = text;
  notice.hidden = !text;
}

function renderModelProfiles(data) {
  for (const [kind, select] of Object.entries(modelSelectors)) {
    const book = kind === 'main' ? data.model_profiles : data.supporting_profiles;
    select.replaceChildren();
    if (book) {
      for (const [id, entry] of Object.entries(book.items)) {
        const option = new Option(entry.name, id);
        option.title = Object.entries(entry.models).map(([role, spec]) =>
          role.replaceAll('_', ' ') + ' · ' + (spec.model_name || 'Default companion')).join('\n');
        select.add(option);
      }
      select.value = book.selected;
      select.onchange = () => changeModelProfile(kind, select.value, book.selected);
    }
    select.disabled = !book || savingProfile || messageInput.disabled;
  }
}

async function changeModelProfile(kind, id, previous) {
  if (id === previous || savingProfile) return;
  const agentId = selectedAgentId;
  savingProfile = true;
  setSendBusy(true);
  modelNotice('Saving profile…');
  try {
    const response = await fetch('/setup/model-profile', {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({agent_id: agentId, kind, profile_id: id}),
    });
    const data = await readJsonResponse(response);
    if (!response.ok || !data.ok) throw new Error(data.error || 'Could not switch profiles.');
    document.querySelector('#setup-panel iframe').contentWindow.postMessage(
      {type: 'model-selected', agentId, kind, id}, location.origin);
    const refreshed = await loadStatus(agentId, false);
    modelNotice((refreshed ? 'Profile saved. ' : 'Profile saved. Refresh to see the selection. ') +
      'Restart the server to apply all model changes.');
  } catch (error) {
    modelSelectors[kind].value = previous;
    modelNotice(error.message);
  } finally {
    savingProfile = false;
    setSendBusy(false);
  }
}

function renderRoles() {
  for (const field of document.querySelectorAll('[data-direct-role]')) field.hidden = groupMode;
  const agent = availableAgents.find(a => a.id === selectedAgentId);
  if (!agent) return;
  for (const [kind, select] of Object.entries(roleSelectors)) {
    const key = agentKey + ':' + agent.id + ':' + kind;
    const choices = {default: 'Default', ...agent[kind + 's']};
    select.replaceChildren(...Object.entries(choices).map(([id, name]) => {
      const mode = kind === 'persona' && agent.persona_modes?.[id];
      return new Option(mode && mode !== 'shared' ? name + ' · ' + mode : name, id);
    }));
    const saved = localStorage.getItem(key);
    select.value = Object.hasOwn(choices, saved) ? saved : agent[kind + '_id'] || 'default';
    select.onchange = () => {
      localStorage.setItem(key, select.value);
      void loadConversationHistory();
    };
  }
}

window.addEventListener('message', async event => {
  if (event.origin !== location.origin || event.data !== 'community-settings-saved'
      || event.source !== document.querySelector('#setup-panel iframe').contentWindow) return;
  await loadStatus();
  renderRoles();
  await loadConversationHistory();
});

agentSelector.addEventListener('change', () => openRoom(agentSelector.value));
addGroup.onclick = () => editGroupName();
document.getElementById('room-cancel').onclick = () => roomDialog.close();
roomName.oninput = () => roomName.setCustomValidity('');

messageInput.addEventListener('keydown', (event) => {
  if (event.isComposing) {
    return;
  }
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    void sendMessage();
  }
});

sendButton.addEventListener('click', () => void sendMessage());
copyInputButton.addEventListener('click', () => void copyChatText(messageInput.value));
pasteInputButton.addEventListener('click', () => void pasteChatText());
libraryUploadButton.addEventListener('click', uploadLibraryFiles);
librarySaveButton.addEventListener('click', saveSelectedLibraryModule);
libraryDeleteButton.addEventListener('click', deleteSelectedLibraryModule);

let statusVersion = 0;
let historyVersion = 0;
let centerTitle = 'Community Center';
void initializeCommunityCenter();

async function initializeCommunityCenter() {
  setSendBusy(true);
  if (!await loadStatus()) {
    sendStatus.textContent = 'Companions unavailable. Reload to try again.';
    return;
  }
  activateRoom();
  await loadConversationHistory();
  setSendBusy(false);
  void loadLibraryModules();
  renderAttachmentList();
  renderLibraryAttachmentList();
}

async function loadStatus(requested = selectedAgentId, allowFallback = true) {
  const version = ++statusVersion;
  try {
    const params = new URLSearchParams();
    if (requested) {
      params.set('agent_id', requested);
    }
    const response = await fetch(`/command/status?${params.toString()}`);
    const data = await readJsonResponse(response);
    if (version !== statusVersion) return;
    if (response.status === 409 && requested && allowFallback) {
      localStorage.removeItem(agentKey);
      sendStatus.textContent = 'Previous companion unavailable. Check the selected companion.';
      return loadStatus('', false);
    }
    if (!response.ok) throw new Error(data.error);
    centerTitle = data.community_center_title || 'Community Center';
    for (const label of document.querySelectorAll('[data-center-title]')) label.textContent = centerTitle;
    document.title = `${panelTitle.textContent} · ${centerTitle}`;
    availableAgents = Array.isArray(data.agents) ? data.agents : [];
    selectedAgentId = data.agent_id || data.default_agent_id || selectedAgentId || '';
    if (selectedAgentId) {
      localStorage.setItem(agentKey, selectedAgentId);
    }
    agentIdentity = {
      id: selectedAgentId,
      name: data.agent_name || 'Agent',
      communityCenterName: data.community_center_name || 'Community Center',
      profileImage: data.agent_profile_image || '',
      userProfileImage: data.user_profile_image || '',
    };
    defaultAgentId = availableAgents.some(a => a.id === data.default_agent_id)
      ? data.default_agent_id : availableAgents[0]?.id || selectedAgentId;
    renderRuntimeProfile();
    providerName.textContent = data.model_provider || '—';
    modelName.textContent = data.model_name || '—';
    renderModelProfiles(data);
    const maxMb = Math.round((data.uploads?.max_upload_bytes || 0) / (1024 * 1024));
    uploadNote.textContent = `Uploads: images, text-like docs, PDF, and DOCX, up to ${maxMb || 5} MB each`;
    return true;
  } catch {
    if (!availableAgents.length) agentSelector.replaceChildren(new Option('Status unavailable', ''));
    return false;
  }
}

async function loadConversationHistory({refreshOnly = false} = {}) {
  const version = ++historyVersion;
  if (groupMode) {
    return loadGroupHistory(version);
  }
  chatStream.innerHTML = '';
  try {
    const params = new URLSearchParams({
      conversation_id: conversationId,
      command_user_id: commandUserId,
      agent_id: selectedAgentId,
      persona_id: roleSelectors.persona.value,
      profile_id: roleSelectors.profile.value,
    });
    const response = await fetch(`/command/history?${params.toString()}`, {
      method: refreshOnly ? 'GET' : 'POST',
    });
    const data = await readJsonResponse(response);
    if (version !== historyVersion) return;
    if (!response.ok || !data.ok) {
      throw new Error(data.error || 'Failed to load conversation history');
    }
    const messages = Array.isArray(data.messages) ? data.messages : [];
    if (!messages.length) {
      appendMessage('agent', `${data.agent_name || agentIdentity.name} is ready. Use this panel for direct chat, and switch tabs when you need Setup/Settings or Memory.`);
      return;
    }
    for (const message of messages) {
      appendMessage(message.role === 'user' ? 'user' : 'agent', message.text || '', [], null, data.gif_choices, message.images);
    }
  } catch {
    if (version !== historyVersion) return;
    appendMessage('agent', `${agentIdentity.name} is ready. Use this panel for direct chat, and switch tabs when you need Setup/Settings or Memory.`);
  }
}

function setPanel(panelId) {
  for (const link of navLinks) {
    link.classList.toggle('active', link.dataset.panel === panelId);
  }
  for (const panel of panels) {
    panel.classList.toggle('active', panel.id === panelId);
  }

  const active = navLinks.find((link) => link.dataset.panel === panelId);
  const chat = panelId === 'chat-panel';
  const label = chat ? (groupMode ? groupRoom.name : agentIdentity.name) : active?.textContent?.trim();
  newSessionButton.hidden = !chat;
  groupMembersContainer.classList.toggle('hidden', !chat || !groupMode);
  for (const button of roomList.querySelectorAll('.room-open')) {
    if (chat && button.dataset.room === activeRoomKey()) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  }
  const title = `OpenPalAI - ${label}`;
  panelTitle.textContent = title;
  document.title = `${title} · ${centerTitle}`;

  if (panelId === 'brain-panel') void loadBrain();
  if (panelId === 'board-panel') void refreshBoard();
  if (panelId === 'setup-panel') {
    openStandalone.href = '/setup';
  } else if (panelId === 'memory-panel') {
    openStandalone.href = '/memory';
  } else {
    openStandalone.href = '/command';
  }
}

function getStoredValue(key) {
  const value = localStorage.getItem(key);
  if (value !== null) {
    return value;
  }
  const legacyKey = legacyStorageKeys[key];
  const legacyValue = legacyKey ? localStorage.getItem(legacyKey) : null;
  if (legacyValue !== null) {
    localStorage.setItem(key, legacyValue);
  }
  return legacyValue;
}

function renderAttachmentList() {
  renderFileList(fileInput, attachmentList);
}

function renderLibraryAttachmentList() {
  renderFileList(libraryFileInput, libraryAttachmentList);
}

const activityToggle = document.getElementById('activity-enabled');
activityToggle.checked = localStorage.getItem('command.activity') === 'on';
activityToggle.addEventListener('change', () => {
  localStorage.setItem('command.activity', activityToggle.checked ? 'on' : 'off');
});

async function readActivity(response) {
  const panel = document.createElement('details');
  panel.className = 'chat-activity';
  const summary = document.createElement('summary');
  summary.textContent = 'Activity · Connecting…';
  panel.append(summary);
  chatStream.append(panel);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  let active;
  let count = 0;
  let finished = false;
  try {
    while (true) {
      const {value, done} = await reader.read();
      if (done) throw new Error('Stream interrupted. Check history before resending.');
      buffer += value;
      const lines = buffer.split('\n');
      buffer = lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event.type === 'error') throw new Error(event.error);
        if (event.type === 'final') {
          finished = true;
          summary.textContent = `Activity · ${count} tool ${count === 1 ? 'call' : 'calls'}`;
          return event;
        }
        if (event.type === 'started') {
          summary.textContent = 'Activity · Request started';
        } else if (event.type === 'tool_started') {
          count++;
          active = document.createElement('div');
          active.textContent = event.label + '…';
          panel.append(active);
          summary.textContent = 'Activity · ' + active.textContent;
        } else if (active && ['tool_completed', 'tool_failed'].includes(event.type)) {
          active.textContent = event.label + (event.type === 'tool_failed' ? ' · Failed' : ' · Finished');
          summary.textContent = 'Activity · Waiting for reply…';
          active = null;
        }
        chatStream.scrollTop = chatStream.scrollHeight;
      }
    }
  } finally {
    if (!finished) summary.textContent = 'Activity · Interrupted';
    reader.releaseLock();
  }
}

async function sendMessage(resend = null) {
  if (messageInput.disabled || !selectedAgentId) return;
  ++historyVersion;
  if (groupMode) {
    await sendGroupMessage(resend);
    return;
  }
  const text = resend ? resend.text : messageInput.value.trim();
  const files = resend ? resend.files : Array.from(fileInput.files || []);
  if (!text && !files.length) {
    sendStatus.textContent = 'Add a message or an attachment';
    return;
  }

  appendMessage('user', text || buildAttachmentPrompt(files), files);

  const formData = new FormData();
  formData.append('message', text);
  formData.append('request_id', globalThis.crypto?.randomUUID?.() || createSessionId() + createSessionId());
  formData.append('conversation_id', conversationId);
  formData.append('command_user_id', commandUserId);
  formData.append('display_name', agentIdentity.communityCenterName || 'Community Center');
  formData.append('agent_id', selectedAgentId);
  formData.append('persona_id', roleSelectors.persona.value);
  formData.append('profile_id', roleSelectors.profile.value);
  for (const [key, value] of Object.entries(browserVoiceState())) formData.append(key, value);
  for (const file of files) {
    formData.append('files', file);
  }

  if (!resend) {
    messageInput.value = '';
    fileInput.value = '';
    renderAttachmentList();
  }
  setSendBusy(true);
  sendStatus.textContent = 'Sending…';

  try {
    const live = activityToggle.checked;
    const response = await fetch(live ? '/command/chat/stream' : '/command/chat', {
      method: 'POST',
      body: formData,
    });
    const data = live && response.ok ? await readActivity(response) : await readJsonResponse(response);
    if (!response.ok || !data.ok) {
      throw new Error(data.error || 'Request failed');
    }
    if (data.agent_id && data.agent_id !== selectedAgentId) {
      throw new Error('Unexpected companion response. Reload the conversation.');
    }
    if (data.agent_name) {
      agentIdentity.name = data.agent_name;
      const current = availableAgents.find(agent => agent.id === selectedAgentId);
      if (current && current.agent_name !== data.agent_name) {
        current.agent_name = data.agent_name;
        renderAgentSelector();
      }
    }
    if (typeof data.agent_profile_image === 'string') {
      agentIdentity.profileImage = data.agent_profile_image;
      renderRuntimeProfile();
    }
    if (data.next_persona_id) {
      localStorage.setItem(agentKey + ':' + selectedAgentId + ':persona', data.next_persona_id);
      renderRoles();
      await loadConversationHistory();
    }
    appendMessage('agent', data.reply || '(no reply)');
    if (data.reply) window.commandVoice?.autoSpeak(data.reply);
    sendStatus.textContent = data.rate_limited ? 'Rate limited' : 'Ready';
  } catch (error) {
    appendMessage('agent', `Request failed: ${error.message}`);
    sendStatus.textContent = 'Request failed';
  } finally {
    setSendBusy(false);
    chatStream.scrollTop = chatStream.scrollHeight;
  }
}

async function sendGroupMessage(resend = null) {
  const text = resend ? resend.text : messageInput.value.trim();
  const files = resend ? resend.files : Array.from(fileInput.files);
  if (files.some(file => !file.type.startsWith('image/'))) {
    sendStatus.textContent = 'Group chat only accepts images';
    return;
  }
  if (!text && !files.length) {
    sendStatus.textContent = 'Add a message';
    return;
  }
  const ids = [...groupMembers];
  if (!ids.length) {
    sendStatus.textContent = 'Pick at least one companion for the group';
    return;
  }

  appendMessage('user', text, files);

  const formData = new FormData();
  formData.append('message', text);
  formData.append('request_id', globalThis.crypto?.randomUUID?.() || createSessionId() + createSessionId());
  formData.append('conversation_id', conversationId);
  formData.append('command_user_id', commandUserId);
  formData.append('display_name', agentIdentity.communityCenterName || 'Community Center');
  formData.append('agent_ids', ids.join(','));
  for (const file of files) formData.append('files', file);
  if (!resend) {
    fileInput.value = '';
    renderAttachmentList();
    messageInput.value = '';
  }
  setSendBusy(true);
  sendStatus.textContent = 'Companions are talking…';

  try {
    const response = await fetch('/command/group-chat', { method: 'POST', body: formData });
    const data = await readJsonResponse(response);
    if (!response.ok || !data.ok) {
      throw new Error(data.error || 'Request failed');
    }
    const replies = Array.isArray(data.replies) ? data.replies : [];
    if (!replies.length) {
      appendMessage('agent', '(no companion responded — try naming one directly)', [], { name: 'Group', avatar: '' });
    }
    for (const reply of replies) {
      appendMessage('agent', reply.text || '(no reply)', [], {
        name: reply.agent_name,
        avatar: reply.agent_profile_image || '',
      });
    }
    sendStatus.textContent = 'Ready';
  } catch (error) {
    appendMessage('agent', `Request failed: ${error.message}`, [], { name: 'Group', avatar: '' });
    sendStatus.textContent = 'Request failed';
  } finally {
    setSendBusy(false);
    chatStream.scrollTop = chatStream.scrollHeight;
  }
}

async function loadGroupHistory(version) {
  chatStream.innerHTML = '';
  try {
    const params = new URLSearchParams({
      conversation_id: conversationId,
      command_user_id: commandUserId,
    });
    const response = await fetch(`/command/group-history?${params.toString()}`);
    const data = await readJsonResponse(response);
    if (version !== historyVersion) return;
    if (!response.ok || !data.ok) {
      throw new Error(data.error || 'Failed to load group history');
    }
    const messages = Array.isArray(data.messages) ? data.messages : [];
    for (const message of messages) {
      if (message.role === 'user') {
        appendMessage('user', message.text || '', [], null, [], message.images);
      } else {
        appendMessage('agent', message.text || '', [], {
          name: message.name || 'Agent',
          avatar: message.agent_profile_image || '',
        });
      }
    }
  } catch {
    /* leave the stream empty — group conduct lives in each companion's prompt, not a header */
  }
}

function loadRooms() {
  try {
    const saved = JSON.parse(localStorage.getItem(roomsKey));
    if (saved?.groups?.length && saved.direct) return saved;
  } catch {}
  // Previous releases shared one session ID across agent-scoped direct histories
  // and a separately scoped group transcript. Keep all of those histories reachable.
  let members;
  try { members = JSON.parse(getStoredValue(groupMembersKey)); } catch {}
  return {
    direct: {},
    groups: [{id:'default', name:'Group chat', session:originalSession,
              members:Array.isArray(members) ? members : null}],
  };
}

function saveRooms() {
  rooms.activeGroup = groupRoom.id;
  localStorage.setItem(roomsKey, JSON.stringify(rooms));
  localStorage.setItem(groupModeKey, groupMode ? '1' : '0');
}

function activeRoomKey() {
  return groupMode ? 'group:' + groupRoom.id : 'direct:' + selectedAgentId;
}

function renderRooms() {
  roomList.replaceChildren();
  function row(name, agentId, group) {
    const entry = document.createElement('div');
    entry.className = 'room-row';
    const open = document.createElement('button');
    open.className = 'room-open';
    open.dataset.room = group ? 'group:' + group.id : 'direct:' + agentId;
    open.title = name;
    const icon = document.createElement('span');
    icon.className = 'room-type';
    icon.setAttribute('aria-hidden', 'true');
    icon.textContent = group ? '#' : '@';
    open.append(icon, name);
    open.onclick = () => openRoom(agentId, group);
    entry.append(open);
    if (group) {
      const rename = document.createElement('button');
      rename.className = 'room-rename';
      rename.title = 'Rename ' + name;
      rename.setAttribute('aria-label', rename.title);
      rename.textContent = '✎';
      rename.onclick = () => editGroupName(group);
      entry.append(rename);
    }
    roomList.append(entry);
  }
  const primary = availableAgents.find(a => a.id === defaultAgentId);
  if (primary) row(primary.agent_name, primary.id);
  row(rooms.groups[0].name, null, rooms.groups[0]);
  for (const agent of availableAgents) {
    if (agent !== primary && Object.hasOwn(rooms.direct, agent.id)) row(agent.agent_name, agent.id);
  }
  for (const group of rooms.groups.slice(1)) row(group.name, null, group);
}

function activateRoom(showChat = false) {
  if (selectedAgentId && !Object.hasOwn(rooms.direct, selectedAgentId)) {
    rooms.direct[selectedAgentId] = originalSession;
  }
  conversationId = groupMode ? groupRoom.session : rooms.direct[selectedAgentId] || originalSession;
  saveRooms();
  renderRooms();
  renderAgentSelector();
  renderGroupMembers();
  messageInput.placeholder = groupMode
    ? 'Message the group. Name a companion to address it directly, or just talk to everyone.'
    : 'Talk to the agent, or attach an image/document and ask a question about it.';
  if (showChat || document.getElementById('chat-panel').classList.contains('active')) setPanel('chat-panel');
}

async function openRoom(agentId, group = null) {
  if (messageInput.disabled) return;
  document.getElementById('chat-menu').open = true;
  if (groupMode ? group === groupRoom : agentId === selectedAgentId) {
    setPanel('chat-panel');
    return;
  }
  drafts.set(activeRoomKey(), {text:messageInput.value, files:Array.from(fileInput.files)});
  window.commandVoice?.reset();
  setSendBusy(true);
  ++historyVersion;
  try {
    if (!group && !await loadStatus(agentId, false)) {
      renderAgentSelector();
      sendStatus.textContent = 'Could not open this companion. Try again or reload.';
      return;
    }
    groupMode = Boolean(group);
    if (group) groupRoom = group;
    activateRoom(true);
    const draft = drafts.get(activeRoomKey());
    messageInput.value = draft?.text || '';
    setChatFiles(draft?.files || []);
    sendStatus.textContent = 'Ready';
    await loadConversationHistory();
  } finally {
    setSendBusy(false);
  }
}

function editGroupName(group = null) {
  document.getElementById('room-dialog-title').textContent = group ? 'Rename group room' : 'New group room';
  document.getElementById('room-submit').textContent = group ? 'Save name' : 'Create room';
  roomName.value = group?.name || '';
  roomName.setCustomValidity('');
  roomDialog.querySelector('form').onsubmit = event => {
    event.preventDefault();
    const name = roomName.value.trim();
    if (!name || rooms.groups.some(g => g !== group && g.name.toLowerCase() === name.toLowerCase())) {
      roomName.setCustomValidity(name ? 'That group name is already in use.' : 'Enter a room name.');
      roomName.reportValidity();
      return;
    }
    roomDialog.close();
    if (group) {
      group.name = name;
      saveRooms();
      renderRooms();
      if (document.getElementById('chat-panel').classList.contains('active')) setPanel('chat-panel');
    } else {
      const id = globalThis.crypto?.randomUUID?.() || createSessionId() + createSessionId();
      const created = {id, name, session:id, members:null};
      rooms.groups.push(created);
      void openRoom(null, created);
    }
  };
  roomDialog.showModal();
  roomName.select();
}

function renderGroupMembers() {
  if (!groupMembersContainer) {
    return;
  }
  groupMembers = new Set(availableAgents.filter(a => a.enabled && (!groupRoom.members ||
    groupRoom.members.includes(a.id))).map(a => a.id));
  if (!groupRoom.members && availableAgents.length) persistGroupMembers();
  const heading = document.createElement('strong');
  heading.className = 'eyebrow';
  heading.textContent = 'Group participants';
  groupMembersContainer.replaceChildren(heading);
  for (const agent of availableAgents) {
    const label = document.createElement('label');
    label.className = 'checkbox-row compact-checkbox group-member';
    const checkbox = document.createElement('input');
    checkbox.type = 'checkbox';
    checkbox.checked = groupMembers.has(agent.id);
    checkbox.disabled = !agent.enabled;
    checkbox.addEventListener('change', () => {
      if (checkbox.checked) {
        groupMembers.add(agent.id);
      } else {
        groupMembers.delete(agent.id);
      }
      persistGroupMembers();
    });
    const span = document.createElement('span');
    span.textContent = agent.is_default ? `${agent.agent_name} (default)` : agent.agent_name;
    label.appendChild(checkbox);
    label.appendChild(span);
    groupMembersContainer.appendChild(label);
  }
  groupMembersContainer.classList.toggle('hidden', !groupMode || !document.querySelector('#chat-panel.active'));
}

function persistGroupMembers() {
  groupRoom.members = [...groupMembers];
  saveRooms();
}

function renderAgentSelector() {
  if (!agentSelector) {
    return;
  }
  renderRoles();
  agentSelector.replaceChildren();
  if (groupMode) agentSelector.append(new Option('Open a direct chat…', ''));
  for (const agent of availableAgents) {
    const option = document.createElement('option');
    option.value = agent.id;
    option.textContent = agent.agent_name;
    if (!agent.enabled) {
      option.disabled = true;
    }
    agentSelector.appendChild(option);
  }
  agentSelector.value = groupMode ? '' : selectedAgentId;
  if (groupMode) agentSelector.options[0].disabled = true;
}

function confirmCapacity(data) {
  return confirm([data.error, ...data.capacity_warning, '', 'Continue anyway? Skipped modules remain available on demand.'].join('\n'));
}

function renderLibraryFilters() {
  const scope = libraryScope.value || 'command';
  libraryScope.replaceChildren(...Object.keys(libraryCapacity).map(p => new Option(platformNames.get(p) || p, p)));
  if (libraryCapacity[scope]) libraryScope.value = scope;
  const categories = [...new Set(libraryModules.map(m => m.category || 'Uncategorized'))].sort();
  const filter = categoryFilter.value;
  categoryFilter.replaceChildren(new Option('All categories', ''), ...categories.map(c => new Option(c,c)));
  if (categories.includes(filter)) categoryFilter.value = filter;
  document.getElementById('library-categories').replaceChildren(
    ...categories.filter(c => c !== 'Uncategorized').map(c => new Option(c,c)));
}

function renderLibraryBudget() {
  const plan = libraryCapacity[libraryScope.value];
  if (!plan) return;
  const meter = document.getElementById('library-meter');
  meter.max = plan.cap || 1;
  meter.value = plan.used;
  const percent = plan.cap ? Math.floor(100 * plan.used / plan.cap) : 0;
  document.getElementById('library-usage').textContent =
    `${plan.used.toLocaleString()} / ${plan.cap.toLocaleString()} characters (${percent}%)`;
  const warnings = [];
  if (!plan.cap) warnings.push('Automatic inclusion is disabled.');
  else if (percent >= 80) warnings.push(percent === 100 ? 'Limit reached.' : 'Approaching the limit.');
  if (plan.skipped.length) warnings.push('Skipped for space — ' + plan.skipped.join(', '));
  const other = Object.keys(libraryCapacity).filter(p => p !== libraryScope.value && libraryCapacity[p].skipped.length);
  if (other.length) warnings.push('Check skipped modules on ' + other.map(p => platformNames.get(p) || p).join(', ') + '.');
  document.getElementById('library-warning').textContent = warnings.join(' ');
}

async function uploadLibraryFiles() {
  const files = Array.from(libraryFileInput.files || []);
  if (!files.length) {
    libraryStatus.textContent = 'Choose one or more documents';
    return;
  }

  const formData = new FormData();
  formData.append('title', libraryTitleInput.value.trim());
  formData.append('category', document.getElementById('library-category').value.trim());
  formData.append('description', document.getElementById('library-description').value.trim());
  formData.append('tags', libraryTagsInput.value.trim());
  formData.append('platforms', libraryPlatformsInput.value.trim());
  formData.append('always_on', libraryAlwaysOnInput.checked ? 'true' : 'false');
  for (const file of files) {
    formData.append('files', file);
  }

  libraryUploadButton.disabled = true;
  libraryStatus.textContent = 'Importing…';

  try {
    const send = () => fetch('/command/library-upload', {method: 'POST', body: formData});
    let data = await readJsonResponse(await send());
    if (data.capacity_warning) {
      if (!confirmCapacity(data)) {
        libraryStatus.textContent = 'Import canceled';
        return;
      }
      formData.set('confirm_capacity', 'true');
      data = await readJsonResponse(await send());
    }
    if (!data.ok) {
      throw new Error(data.error || 'Library upload failed');
    }

    const created = Array.isArray(data.created) ? data.created : [];
    const summary = created.length === 1
      ? `Added ${created[0].filename} to data/library`
      : `Added ${created.length} modules to data/library`;
    appendMessage('agent', summary);
    libraryStatus.textContent = summary;
    libraryFileInput.value = '';
    if (created.length) {
      libraryTitleInput.value = '';
      document.getElementById('library-description').value = '';
    }
    renderLibraryAttachmentList();
    categoryFilter.value = '';
    void loadLibraryModules(created[0]?.id);
  } catch (error) {
    libraryStatus.textContent = error.message;
  } finally {
    libraryUploadButton.disabled = false;
  }
}

async function loadLibraryModules(selectedId = selectedLibraryId) {
  libraryBrowserStatus.textContent = 'Loading library…';
  try {
    const response = await fetch('/command/library');
    const data = await readJsonResponse(response);
    if (!response.ok || !data.ok) {
      throw new Error(data.error || 'Failed to load library');
    }
    libraryModules = Array.isArray(data.modules) ? data.modules : [];
    libraryCapacity = data.capacity || {};
    renderLibraryFilters();
    renderLibraryList();
    if (selectedId && libraryModules.some((module) => module.id === selectedId)) {
      await selectLibraryModule(selectedId);
    } else {
      clearLibraryDetail();
    }
    libraryBrowserStatus.textContent = 'Ready';
  } catch (error) {
    libraryBrowserStatus.textContent = error.message;
  }
}

function renderLibraryList() {
  renderLibraryBudget();
  libraryList.innerHTML = '';
  if (!libraryModules.length) {
    const empty = document.createElement('div');
    empty.className = 'library-empty';
    empty.textContent = 'No library modules yet.';
    libraryList.appendChild(empty);
    return;
  }

  for (const module of libraryModules) {
    const category = module.category || 'Uncategorized';
    if (categoryFilter.value && category !== categoryFilter.value) continue;
    const button = document.createElement('button');
    button.className = 'library-item';
    button.classList.toggle('active', module.id === selectedLibraryId);
    button.addEventListener('click', () => {
      void selectLibraryModule(module.id);
    });

    const title = document.createElement('strong');
    title.textContent = module.title;
    button.appendChild(title);

    const meta = document.createElement('span');
    const plan = libraryCapacity[libraryScope.value];
    const state = !module.always_on ? 'On demand' : plan?.included.includes(module.id) ? 'Always-on · Included'
      : plan?.skipped.includes(module.id) ? 'Always-on · Skipped for space' : 'Always-on · Other platform';
    if (module.id === selectedLibraryId) document.getElementById('library-inclusion').textContent = state;
    meta.textContent = `${category} · ${module.char_count} chars · ${state}`;
    button.appendChild(meta);

    libraryList.appendChild(button);
  }
}

async function selectLibraryModule(moduleId) {
  selectedLibraryId = moduleId;
  librarySaveButton.disabled = libraryDeleteButton.disabled = libraryDetailAlwaysOn.disabled = true;
  libraryFields.classList.add('hidden');
  renderLibraryList();
  libraryBrowserStatus.textContent = 'Loading module…';

  try {
    const response = await fetch(`/command/library/${encodeURIComponent(moduleId)}`);
    const data = await readJsonResponse(response);
    if (!response.ok || !data.ok) {
      throw new Error(data.error || 'Failed to load module');
    }

    if (selectedLibraryId !== moduleId) return;
    const module = data.module;
    libraryDetailTitle.textContent = module.title;
    libraryMeta.innerHTML = '';
    for (const line of [
      `ID: ${module.id}`,
      `File: ${module.filename}`,
    ]) {
      const row = document.createElement('span');
      row.textContent = line;
      libraryMeta.appendChild(row);
    }
    for (const field of metadataKeys) {
      const value = module[field];
      document.getElementById('edit-' + field).value = Array.isArray(value) ? value.join(', ') : value || '';
    }
    libraryFields.classList.remove('hidden');
    // Server-rendered CommonMark with raw HTML and image loading disabled.
    libraryPreview.innerHTML = module.html || '(empty module)';
    libraryDetailAlwaysOn.checked = Boolean(module.always_on);
    libraryDetailAlwaysOn.disabled = false;
    librarySaveButton.disabled = true;
    libraryDeleteButton.disabled = false;
    libraryBrowserStatus.textContent = 'Ready';
  } catch (error) {
    if (selectedLibraryId === moduleId) clearLibraryDetail(error.message);
  }
}

async function saveSelectedLibraryModule() {
  if (!selectedLibraryId) {
    return;
  }
  librarySaveButton.disabled = true;
  libraryBrowserStatus.textContent = 'Saving…';
  try {
    const id = selectedLibraryId;
    const edits = {always_on: libraryDetailAlwaysOn.checked};
    for (const field of metadataKeys) {
      const value = document.getElementById('edit-' + field).value.trim();
      edits[field] = ['tags','platforms'].includes(field) ? value.split(',').map(s => s.trim()).filter(Boolean) : value;
    }
    const send = () => fetch(`/command/library/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(edits),
    });
    let data = await readJsonResponse(await send());
    if (data.capacity_warning) {
      if (!confirmCapacity(data)) {
        librarySaveButton.disabled = false;
        libraryBrowserStatus.textContent = 'Changes not saved';
        return;
      }
      edits.confirm_capacity = true;
      data = await readJsonResponse(await send());
    }
    if (!data.ok) {
      throw new Error(data.error || 'Save failed');
    }
    if (categoryFilter.value && categoryFilter.value !== edits.category) categoryFilter.value = '';
    await loadLibraryModules(selectedLibraryId);
    libraryBrowserStatus.textContent = 'Saved';
  } catch (error) {
    librarySaveButton.disabled = false;
    libraryBrowserStatus.textContent = error.message;
  }
}

async function deleteSelectedLibraryModule() {
  if (!selectedLibraryId) {
    return;
  }
  libraryDeleteButton.disabled = true;
  libraryBrowserStatus.textContent = 'Deleting…';
  try {
    const response = await fetch(`/command/library/${encodeURIComponent(selectedLibraryId)}`, {
      method: 'DELETE',
    });
    const data = await readJsonResponse(response);
    if (!response.ok || !data.ok) {
      throw new Error(data.error || 'Delete failed');
    }
    const deletedId = selectedLibraryId;
    clearLibraryDetail();
    selectedLibraryId = '';
    await loadLibraryModules('');
    libraryBrowserStatus.textContent = `Deleted ${deletedId}`;
  } catch (error) {
    libraryDeleteButton.disabled = false;
    libraryBrowserStatus.textContent = error.message;
  }
}

function clearLibraryDetail(status = 'Ready') {
  libraryFields.classList.add('hidden');
  selectedLibraryId = '';
  renderLibraryList();
  libraryDetailTitle.textContent = 'Select a module';
  document.getElementById('library-inclusion').textContent = '';
  libraryMeta.innerHTML = '';
  libraryPreview.textContent = 'No module selected.';
  libraryDetailAlwaysOn.checked = false;
  libraryDetailAlwaysOn.disabled = true;
  librarySaveButton.disabled = true;
  libraryDeleteButton.disabled = true;
  libraryBrowserStatus.textContent = status;
}

async function copyChatText(text) {
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(text);
    } else {
      // Older browsers and HTTP installations may lack the Clipboard API.
      const focused = document.activeElement;
      const selection = [messageInput.selectionStart, messageInput.selectionEnd];
      const field = document.createElement('textarea');
      field.value = text;
      field.style.position = 'fixed';
      field.style.opacity = '0';
      document.body.appendChild(field);
      try {
        field.select();
        if (!document.execCommand('copy')) throw new Error('Copy unavailable');
      } finally {
        field.remove();
        if (focused) focused.focus();
        messageInput.setSelectionRange(...selection);
      }
    }
    sendStatus.textContent = 'Text copied';
  } catch {
    sendStatus.textContent = 'Could not copy. Select the text and use Ctrl+C or Cmd+C.';
  }
}

async function pasteChatText() {
  if (messageInput.disabled) return;
  const start = messageInput.selectionStart;
  const end = messageInput.selectionEnd;
  const draft = messageInput.value;
  const room = activeRoomKey();
  try {
    const text = await navigator.clipboard.readText();
    if (messageInput.disabled || messageInput.value !== draft || room !== activeRoomKey()) {
      sendStatus.textContent = 'Input changed. Click Paste again.';
      return;
    }
    messageInput.setRangeText(text, start, end, 'end');
    messageInput.focus();
    messageInput.dispatchEvent(new Event('input', { bubbles: true }));
    sendStatus.textContent = 'Text pasted';
  } catch {
    messageInput.focus();
    sendStatus.textContent = 'Clipboard access unavailable. Use Ctrl+V or Cmd+V to paste.';
  }
}

function appendMessage(role, text, files = [], meta = null, gifChoices = [], images = []) {
  const article = document.createElement('article');
  article.className = `message ${role}`;

  const header = document.createElement('div');
  header.className = 'message-header';

  const displayName = role === 'user'
    ? (agentIdentity.communityCenterName || 'Community Center')
    : (meta && meta.name ? meta.name : agentIdentity.name);
  const avatarSrc = role === 'agent'
    ? (meta ? meta.avatar : agentIdentity.profileImage)
    : agentIdentity.userProfileImage;

  if (avatarSrc) {
    const avatar = document.createElement('img');
    avatar.className = 'message-avatar';
    avatar.src = avatarSrc;
    avatar.alt = `${displayName} profile image`;
    header.appendChild(avatar);
  }

  const title = document.createElement('p');
  title.className = 'message-role';
  title.textContent = displayName;
  header.appendChild(title);
  const actions = document.createElement('div');
  actions.className = 'message-actions';
  const copy = document.createElement('button');
  copy.type = 'button';
  copy.className = 'ghost-button message-action';
  copy.textContent = '⧉ Copy';
  copy.title = 'Copy message text';
  copy.setAttribute('aria-label', 'Copy message text');
  copy.addEventListener('click', () => void copyChatText(text));
  actions.appendChild(copy);
  if (role === 'user') {
    const resend = document.createElement('button');
    resend.type = 'button';
    resend.className = 'ghost-button message-action resend-message';
    resend.textContent = '↻ Resend';
    resend.title = 'Send again as a new entry in the current chat';
    resend.setAttribute('aria-label', 'Resend message as a new chat entry');
    resend.disabled = messageInput.disabled;
    resend.addEventListener('click', () => void sendMessage({ text, files: [...files] }));
    actions.appendChild(resend);
  }
  header.appendChild(actions);
  article.appendChild(header);

  const body = document.createElement('div');
  body.className = 'message-body';
  renderRichMessage(body, role, text, gifChoices, images);
  article.appendChild(body);
  if (role === 'agent') window.commandVoice?.addReplyControl(actions, text);

  if (files.length) {
    const fileRow = document.createElement('div');
    fileRow.className = 'attachment-list';
    for (const file of files) {
      if (previewImage(fileRow, file)) continue;
      const chip = document.createElement('span');
      chip.className = 'attachment-chip';
      chip.textContent = file.name;
      fileRow.appendChild(chip);
    }
    article.appendChild(fileRow);
  }

  chatStream.appendChild(article);
  chatStream.scrollTop = chatStream.scrollHeight;
}

function buildAttachmentPrompt(files) {
  if (!files.length) {
    return '';
  }
  return `Uploaded ${files.length} attachment${files.length === 1 ? '' : 's'}.`;
}

async function readJsonResponse(response) {
  const text = await response.text();
  if (!text) {
    return {};
  }
  try {
    return JSON.parse(text);
  } catch {
    const compact = text.replace(/\s+/g, ' ').trim();
    throw new Error(compact ? compact.slice(0, 240) : `HTTP ${response.status}`);
  }
}

function renderFileList(input, target) {
  const files = Array.from(input.files || []);
  target.innerHTML = '';
  if (!files.length) {
    return;
  }

  for (const file of files) {
    const chip = document.createElement('span');
    chip.className = 'attachment-chip';
    if (input === fileInput) previewImage(chip, file);
    chip.append(file.name);
    if (input === fileInput) {
      const remove = document.createElement('button');
      remove.textContent = '×';
      remove.setAttribute('aria-label', 'Remove ' + file.name);
      remove.onclick = () => setChatFiles(files.filter(item => item !== file));
      chip.append(remove);
    }
    target.appendChild(chip);
  }
}

function createSessionId() {
  return Math.random().toString(36).slice(2, 10);
}

function loadPreferences() {
  try {
    const raw = getStoredValue(preferencesKey);
    if (!raw) {
      return {
        sendButtonEnabled: true,
      };
    }
    const parsed = JSON.parse(raw);
    return {
      sendButtonEnabled: parsed.sendButtonEnabled !== false,
    };
  } catch {
    return {
      sendButtonEnabled: true,
    };
  }
}

function persistPreferences() {
  localStorage.setItem(preferencesKey, JSON.stringify(commandPreferences));
}

function applySendButtonPreference() {
  sendButton.disabled = !sendButtonEnabledInput.checked;
}

function setSendBusy(isBusy) {
  sendButton.disabled = isBusy || !sendButtonEnabledInput.checked;
  agentSelector.disabled = isBusy;
  for (const select of Object.values(modelSelectors)) select.disabled = isBusy || !select.options.length;
  for (const select of Object.values(roleSelectors)) select.disabled = isBusy;
  addGroup.disabled = isBusy;
  for (const button of roomList.querySelectorAll('button')) button.disabled = isBusy;
  newSessionButton.disabled = isBusy;
  messageInput.disabled = isBusy;
  fileInput.disabled = isBusy;
  filePickerButton.disabled = isBusy;
  pasteInputButton.disabled = isBusy;
  for (const button of chatStream.querySelectorAll('.resend-message')) {
    button.disabled = isBusy;
  }
}

function renderRuntimeProfile() {
  const hasProfileImage = Boolean(agentIdentity.profileImage);
  runtimeProfile.classList.toggle('hidden', !hasProfileImage);
  if (hasProfileImage) {
    runtimeProfileImage.src = agentIdentity.profileImage;
  } else {
    runtimeProfileImage.removeAttribute('src');
  }
}

function createBrowserUserId() {
  return Math.random().toString(36).slice(2, 12);
}

document.getElementById('shutdown-button').addEventListener('click', async event => {
  const button = event.currentTarget;
  if (button.disabled || !window.confirm('Shut down OpenPalAI for all connected users?')) return;
  const notice = document.getElementById('shutdown-instructions');
  button.disabled = true;
  notice.hidden = false;
  notice.textContent = 'Requesting shutdown…';
  try {
    const response = await fetch('/debug/shutdown', {
      method: 'POST',
      headers: { 'X-Shutdown-Token': button.dataset.token },
    });
    if (!response.ok) throw new Error();
    button.textContent = 'Shutting down…';
    notice.textContent = `Check the terminal for completion. Restart with ./run.bat on Windows or ./run.sh on Linux or macOS, then refresh ${centerTitle}.`;
    document.querySelector('#memory-panel iframe').contentWindow.postMessage('server-stopping', location.origin);
  } catch {
    button.disabled = false;
    notice.textContent = `Shutdown unconfirmed. Check the terminal. If still running, reload ${centerTitle} and try again.`;
  }
});

function browserVoiceState() {
  return window.commandVoice?.capabilities() || {};
}

const brainFilter = document.getElementById('brain-filter');
function filterBrain() {
  const mode = brainFilter.value;
  const attention = new Set(['Needs setup', 'Waiting for chat', 'Failed', 'Error', 'Offline', 'Disconnected',
    'No client', 'Locked', 'Recovering', 'Stopped', 'Restart required', 'No adapter', 'Blocked', 'Restricted',
    'Denied', 'Unsupported']);
  let count = 0;
  for (const card of document.querySelectorAll('#brain-results article')) {
    const group = card.querySelector('h4').textContent;
    let shown = 0;
    for (const item of card.querySelectorAll('div')) {
      const match = mode === 'all' || (mode === 'history' && group === 'Recent checks')
        || (mode === 'roles' && group === 'Model roles')
        || (mode === 'attention' && attention.has(item.querySelector('span').dataset.state));
      item.classList.toggle('hidden', !match);
      if (match) shown++;
    }
    card.classList.toggle('hidden', !shown);
    count += shown;
  }
  const empty = document.getElementById('brain-empty');
  empty.hidden = count > 0;
  empty.textContent = mode === 'history' ? 'No completed checks since startup.' : 'No matching capabilities.';
}
brainFilter.addEventListener('change', filterBrain);

let brainRequest = 0;
async function loadBrain() {
  const request = ++brainRequest;
  const status = document.getElementById('brain-status');
  const results = document.getElementById('brain-results');
  const id = selectedAgentId;
  const name = agentIdentity.name || id;
  status.textContent = 'Checking capabilities…';
  document.getElementById('brain-empty').hidden = true;
  results.replaceChildren();
  try {
    const params = new URLSearchParams({agent_id: id, ...browserVoiceState()});
    const response = await fetch('/command/brain?' + params);
    if (!response.ok) throw new Error();
    const data = await response.json();
    if (request !== brainRequest || (id && id !== selectedAgentId)) return;
    const groups = new Map();
    for (const row of data.rows) {
      if (!groups.has(row.group)) {
        const article = document.createElement('article');
        const title = document.createElement('h4');
        title.textContent = row.group === 'Voice · Community Center' ? `Voice · ${centerTitle}` : row.group;
        article.append(title);
        groups.set(row.group, article);
      }
      const item = document.createElement('div');
      const label = document.createElement('strong');
      label.textContent = row.name === 'Community Center' ? centerTitle : row.name;
      const state = document.createElement('span');
      state.textContent = row.state;
      state.dataset.state = row.state;
      item.append(label, state);
      if (row.detail) {
        const detail = document.createElement('small');
        detail.textContent = row.detail;
        item.append(detail);
      }
      groups.get(row.group).append(item);
    }
    results.replaceChildren(...groups.values());
    filterBrain();
    status.textContent = (name || data.agent_id) + ' · Checked at ' + new Date().toLocaleTimeString();
  } catch {
    if (request === brainRequest) status.textContent = 'Could not check this companion. Refresh to retry.';
  }
}
document.getElementById('brain-refresh').addEventListener('click', loadBrain);
