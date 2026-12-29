/* Optional voice messages. Audio is never submitted as a chat message. */
(() => {
  'use strict';
  const el = id => document.getElementById(id);
  const enabled = el('voice-enabled'), auto = el('voice-auto');
  const record = el('voice-record'), transcribe = el('voice-transcribe');
  const cancel = el('voice-cancel'), status = el('voice-status');
  const selection = el('voice-selection'), review = el('voice-review');
  const transcript = el('voice-transcript'), input = el('message-input');
  const key = 'openpalai-command-voice';
  let prefs = {};
  try { prefs = JSON.parse(localStorage.getItem(key) || '{}') || {}; } catch {}
  enabled.checked = prefs.enabled === true;
  auto.checked = prefs.auto === true;
  let capability = null, recorder = null, stream = null, timer = null;
  let controller = null, generation = 0, recording = false, currentSpeech = null;
  const speechAvailable = 'speechSynthesis' in window && 'SpeechSynthesisUtterance' in window;
  let permissionDenied = false;
  const canRecord = () => Boolean(navigator.mediaDevices?.getUserMedia && window.MediaRecorder);

  function save() {
    prefs = {
      enabled: enabled.checked, auto: auto.checked, voice: selection.value,
    };
    try { localStorage.setItem(key, JSON.stringify(prefs)); } catch {}
  }
  function refresh() {
    record.disabled = !enabled.checked || recording || !!controller || input.disabled
      || !capability?.transcription_available || !canRecord();
    transcribe.disabled = !recording || !recorder || recorder.state !== 'recording';
    cancel.disabled = !recording && !controller;
    auto.disabled = !enabled.checked || !speechAvailable;
    selection.disabled = !enabled.checked || !speechAvailable;
    el('voice-stop').disabled = !enabled.checked || !speechAvailable;
    for (const button of document.querySelectorAll('.voice-play')) {
      button.hidden = !enabled.checked || !speechAvailable;
    }
    el('voice-insert').disabled = input.disabled || !enabled.checked;
  }
  function stopPlayback() {
    if (speechAvailable) window.speechSynthesis.cancel();
    if (currentSpeech?.button) currentSpeech.button.textContent = '▶ Play';
    currentSpeech = null;
  }
  function speak(text, button = null) {
    if (!enabled.checked || !speechAvailable) return;
    if (button && currentSpeech?.button === button) { stopPlayback(); return; }
    stopPlayback();
    const utterance = new SpeechSynthesisUtterance(text);
    const voice = window.speechSynthesis.getVoices().find(v => v.voiceURI === selection.value);
    if (voice) utterance.voice = voice;
    const item = { utterance, button };
    currentSpeech = item;
    if (button) button.textContent = '■ Stop';
    utterance.onend = () => {
      if (currentSpeech !== item) return;
      if (button) button.textContent = '▶ Play';
      currentSpeech = null;
    };
    utterance.onerror = () => {
      if (currentSpeech !== item) return;
      stopPlayback();
      status.textContent = 'Speech playback unavailable. Try another browser voice.';
    };
    window.speechSynthesis.speak(utterance);
  }
  function voices() {
    const chosen = selection.value || prefs.voice || '';
    selection.replaceChildren(new Option('Browser default', ''));
    if (speechAvailable) {
      for (const voice of window.speechSynthesis.getVoices()) {
        selection.add(new Option(voice.name + ' (' + voice.lang + ')', voice.voiceURI));
      }
    }
    selection.value = Array.from(selection.options).some(o => o.value === chosen) ? chosen : '';
  }
  function releaseMic() {
    clearTimeout(timer); timer = null;
    if (stream) stream.getTracks().forEach(track => track.stop());
    stream = null;
  }
  function cancelRecording() {
    generation++;
    if (controller) controller.abort();
    controller = null;
    if (recorder && recorder.state !== 'inactive') recorder.stop();
    recorder = null;
    recording = false;
    releaseMic();
    refresh();
  }
  function reset() {
    cancelRecording();
    stopPlayback();
    transcript.value = '';
    review.classList.add('hidden');
    status.textContent = enabled.checked ? 'Voice ready.' : 'Voice is off.';
  }
  async function startRecording() {
    if (record.disabled) return;
    stopPlayback();
    const id = ++generation;
    recording = true;
    refresh();
    status.textContent = 'Requesting microphone permission…';
    try {
      const mic = await navigator.mediaDevices.getUserMedia({ audio: true });
      permissionDenied = false;
      if (id !== generation) { mic.getTracks().forEach(t => t.stop()); return; }
      stream = mic;
      const type = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4']
        .find(t => MediaRecorder.isTypeSupported(t));
      recorder = type ? new MediaRecorder(stream, { mimeType: type }) : new MediaRecorder(stream);
      const chunks = [];
      let bytes = 0;
      recorder.ondataavailable = event => {
        if (id !== generation || !event.data.size) return;
        bytes += event.data.size;
        if (bytes > capability.max_audio_bytes) {
          cancelRecording();
          status.textContent = 'Recording exceeded 10 MB and was discarded.';
          return;
        }
        chunks.push(event.data);
      };
      recorder.onerror = () => {
        if (id !== generation) return;
        cancelRecording();
        status.textContent = 'Recording failed. Check your microphone and try again.';
      };
      recorder.onstop = () => {
        if (id !== generation) return;
        releaseMic();
        const blob = new Blob(chunks, { type: recorder.mimeType || type || 'audio/webm' });
        recorder = null;
        recording = false;
        void uploadRecording(blob, id);
      };
      recorder.start(1000);
      status.textContent = 'Recording… Stop & transcribe to review, or Cancel to discard.';
      timer = setTimeout(() => {
        if (id === generation && recorder?.state === 'recording') recorder.stop();
      }, capability.max_recording_seconds * 1000);
      refresh();
    } catch (error) {
      if (id !== generation) return;
      permissionDenied = error.name === 'NotAllowedError';
      cancelRecording();
      status.textContent = 'Microphone unavailable. Allow microphone access and use localhost or HTTPS.';
    }
  }
  async function uploadRecording(blob, id) {
    controller = new AbortController();
    refresh();
    status.textContent = 'Transcribing… You can cancel; nothing is sent to chat yet.';
    try {
      const data = new FormData();
      data.append('audio', blob, 'recording');
      const response = await fetch('/command/voice/transcribe', {
        method: 'POST', body: data, signal: controller.signal,
      });
      const result = await response.json();
      if (id !== generation) return;
      if (!response.ok || !result.ok) throw new Error(result.error || 'Transcription failed.');
      transcript.value = result.text;
      review.classList.remove('hidden');
      status.textContent = 'Review the transcript, insert it into your message, then press Send.';
    } catch (error) {
      if (id === generation) status.textContent = error.name === 'AbortError'
        ? 'Transcription canceled.' : error.message;
    } finally {
      if (id === generation) { controller = null; refresh(); }
    }
  }

  record.addEventListener('click', () => void startRecording());
  transcribe.addEventListener('click', () => {
    if (recorder?.state === 'recording') {
      transcribe.disabled = true;
      recorder.stop();
    }
  });
  cancel.addEventListener('click', () => {
    cancelRecording(); status.textContent = 'Recording/transcription canceled.';
  });
  enabled.addEventListener('change', () => {
    if (!enabled.checked) reset();
    save(); refresh(); describeAvailability();
  });
  auto.addEventListener('change', save);
  selection.addEventListener('change', () => { stopPlayback(); save(); });
  el('voice-stop').addEventListener('click', stopPlayback);
  el('voice-discard').addEventListener('click', () => {
    transcript.value = ''; review.classList.add('hidden');
  });
  el('voice-insert').addEventListener('click', () => {
    if (input.disabled || !enabled.checked) return;
    const text = transcript.value.trim();
    if (!text) return;
    const start = input.selectionStart, end = input.selectionEnd;
    const prefix = start && !/\s$/.test(input.value.slice(0, start)) ? ' ' : '';
    const suffix = end < input.value.length && !/^\s/.test(input.value.slice(end)) ? ' ' : '';
    input.setRangeText(prefix + text + suffix, start, end, 'end');
    input.dispatchEvent(new Event('input', { bubbles: true }));
    transcript.value = ''; review.classList.add('hidden'); input.focus();
    status.textContent = 'Transcript inserted. Edit your message or press Send.';
  });
  function describeAvailability() {
    if (!enabled.checked) status.textContent = 'Voice is off.';
    else if (!capability?.transcription_available) status.textContent = 'For microphone input, configure transcription in Setup Step 3 and restart. Browser reply playback is available if supported.';
    else if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) status.textContent = 'Recording requires a supported browser on localhost or HTTPS.';
    else status.textContent = 'Voice ready. Record a message or play a companion reply.';
  }
  window.commandVoice = {
    reset,
    capabilities() {
      if (!enabled.checked) return { recording: 'Off', speech: 'Off' };
      return {
        recording: !canRecord() ? 'Unsupported' : permissionDenied ? 'Denied' : 'Supported',
        speech: !speechAvailable ? 'Unsupported' : auto.checked ? 'Automatic' : 'Manual',
      };
    },
    autoSpeak(text) { if (auto.checked) speak(text); },
    addReplyControl(actions, text) {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'ghost-button message-action voice-play';
      button.textContent = '▶ Play';
      button.title = 'Play or stop this reply using the selected browser voice';
      button.setAttribute('aria-label', 'Play or stop spoken reply');
      button.hidden = !enabled.checked || !speechAvailable;
      button.addEventListener('click', () => speak(text, button));
      actions.appendChild(button);
    },
  };
  for (const article of document.querySelectorAll('.message.agent')) {
    window.commandVoice.addReplyControl(article.querySelector('.message-actions'), article.querySelector('.message-body').textContent);
  }
  new MutationObserver(refresh).observe(input, { attributes: true, attributeFilter: ['disabled'] });
  window.addEventListener('pagehide', reset);
  if (speechAvailable) window.speechSynthesis.addEventListener('voiceschanged', voices);
  voices(); refresh();
  fetch('/command/voice/status').then(r => {
    if (!r.ok) throw new Error('Voice status unavailable');
    return r.json();
  }).then(data => { capability = data; refresh(); describeAvailability(); })
    .catch(() => { refresh(); describeAvailability(); });
})();
