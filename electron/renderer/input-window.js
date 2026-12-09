'use strict';

(function () {
  const text = document.getElementById('chat-input');
  const sendButton = document.getElementById('send-btn');
  const voiceButton = document.getElementById('voice-btn');
  const micText = document.querySelector('#voice-wake-indicator .mic-text');
  const resizeHandle = document.getElementById('input-resize-handle');
  let recording = false;
  let resizing = false;
  let dragging = false;

  function setRecording(active, notify = true) {
    recording = Boolean(active);
    voiceButton.classList.toggle('recording', recording);
    if (notify) window.pisInput.send({ type: 'voice', active: recording });
  }

  function submit() {
    if (sendButton.disabled || text.disabled) return;
    const value = text.value.trim();
    if (value) window.pisInput.send({ type: 'send', text: value });
  }

  sendButton.addEventListener('click', submit);
  text.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      submit();
    }
  });
  voiceButton.addEventListener('click', () => {
    if (!voiceButton.disabled) setRecording(!recording);
  });
  document.getElementById('input-minimize').addEventListener('click', () => {
    window.pisInput.command({ type: 'minimize' });
  });
  document.getElementById('input-close').addEventListener('click', () => {
    setRecording(false);
    window.pisInput.command({ type: 'hide' });
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') {
      setRecording(false);
      window.pisInput.command({ type: 'hide' });
    }
  });

  document.querySelector('.input-box-header').addEventListener('mousedown', (event) => {
    if (event.button !== 0 || event.target.closest('button')) return;
    event.preventDefault();
    dragging = true;
    window.pisInput.move({ type: 'start', screenX: event.screenX, screenY: event.screenY });
  });
  resizeHandle.addEventListener('mousedown', (event) => {
    if (event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    resizing = true;
    window.pisInput.resize({ type: 'start', screenX: event.screenX, screenY: event.screenY });
  });
  document.addEventListener('mousemove', (event) => {
    if (dragging) window.pisInput.move({ type: 'move', screenX: event.screenX, screenY: event.screenY });
    if (resizing) window.pisInput.resize({ type: 'move', screenX: event.screenX, screenY: event.screenY });
  });
  document.addEventListener('mouseup', () => {
    if (dragging) {
      dragging = false;
      window.pisInput.move({ type: 'end' });
    }
    if (resizing) {
      resizing = false;
      window.pisInput.resize({ type: 'end' });
    }
  });

  window.pisInput.onMessage((message) => {
    if (!message || typeof message !== 'object') return;
    if (message.type === 'clear') text.value = '';
    else if (message.type === 'value') text.value = String(message.value || '');
    else if (message.type === 'placeholder') text.placeholder = String(message.value || '');
    else if (message.type === 'label') document.querySelector('.input-box-label').textContent = String(message.value || '💬 PIS 對話');
    else if (message.type === 'mic-text') micText.textContent = String(message.value || '');
    else if (message.type === 'disabled') {
      text.disabled = Boolean(message.value);
      sendButton.disabled = Boolean(message.value);
      voiceButton.disabled = Boolean(message.value);
    } else if (message.type === 'voice-disabled') voiceButton.disabled = Boolean(message.value);
    else if (message.type === 'voice-active') setRecording(message.value, false);
    else if (message.type === 'focus') text.focus();
    else if (message.type === 'show') {
      if (message.focus !== false) text.focus();
    } else if (message.type === 'role') document.body.dataset.role = message.role || 'butler-male';
  });

  window.pisInput.ready();
})();
