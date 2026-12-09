/* 首次使用畫面：真名稱、可跳過、完成後不干擾一般聊天。 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

class Element {
  constructor() {
    this.value = '';
    this._text = '';
    this.disabled = false;
    this.placeholder = '';
    this.children = [];
    this.dataset = {};
    this.listeners = {};
    const classes = new Set();
    this.classList = {
      add: (...names) => names.forEach((name) => classes.add(name)),
      remove: (...names) => names.forEach((name) => classes.delete(name)),
      contains: (name) => classes.has(name),
    };
  }
  set textContent(value) {
    this._text = String(value);
    if (value === '') this.children = [];
  }
  get textContent() { return this._text; }
  appendChild(child) { this.children.push(child); return child; }
  addEventListener(type, handler) { (this.listeners[type] ||= []).push(handler); }
  click() {
    if (!this.disabled) (this.listeners.click || []).forEach((handler) => handler());
  }
  focus() { this.focused = true; }
}

const elements = {};
[
  'chat-bubble', 'bubble-content', 'bubble-options', 'bubble-tts-indicator',
  'voice-wake-indicator', 'chat-input',
].forEach((id) => { elements[id] = new Element(); });
const micText = new Element();
const inputLabel = new Element();
elements['voice-wake-indicator'].querySelector = () => micText;

const document = {
  readyState: 'complete',
  getElementById: (id) => elements[id] || null,
  createElement: () => new Element(),
  querySelector: (selector) => selector === '.input-box-label' ? inputLabel : null,
  querySelectorAll: () => [],
  addEventListener: () => {},
};

class FakeWebSocket {
  static OPEN = 1;
  static CONNECTING = 0;
  constructor() {
    this.readyState = FakeWebSocket.CONNECTING;
    this.sent = [];
    FakeWebSocket.instance = this;
  }
  send(text) { this.sent.push(JSON.parse(text)); }
}
class Doll {
  constructor() { this.container = { addEventListener() {} }; }
  init() {}
  setStatus() {}
  hideRolePanel() {}
  switchRole() {}
}
class InputBox {
  constructor() {
    this.visible = false;
    this.chatInput = elements['chat-input'];
    this.voiceBtn = new Element();
    this.voiceIndicator = elements['voice-wake-indicator'];
    InputBox.instance = this;
  }
  initPosition() {}
  getValue() { return this.chatInput.value.trim(); }
  clear() { this.chatInput.value = ''; }
  show() { this.visible = true; }
  hide() { this.visible = false; }
  restore() { this.restored = true; }
  setDisabled(value) { this.disabled = value; }
}

const context = {
  console,
  document,
  WebSocket: FakeWebSocket,
  Doll,
  InputBox,
  setTimeout: () => 1,
  clearTimeout: () => {},
  setInterval: () => 1,
  clearInterval: () => {},
};
context.window = context;
vm.createContext(context);
const root = path.resolve(__dirname, '..', 'renderer');
vm.runInContext(fs.readFileSync(path.join(root, 'components', 'bubble.js'), 'utf8'), context);
vm.runInContext(fs.readFileSync(path.join(root, 'app.js'), 'utf8'), context);

const socket = FakeWebSocket.instance;
socket.readyState = FakeWebSocket.OPEN;
socket.onopen();
function receive(message) { socket.onmessage({ data: JSON.stringify(message) }); }

receive({ type: 'system', content: 'PIS 已就緒' });
receive({ type: 'profile', profile: {
  assistant_name: 'PIS', onboarding_step: 'naming', onboarding_completed: false,
} });
receive({ type: 'onboarding', step: 'naming', content: '先幫我取個名字吧', options: ['跳過'], onboarding_completed: false,
  profile: { assistant_name: 'PIS', onboarding_step: 'naming', onboarding_completed: false },
});
assert.strictEqual(InputBox.instance.visible, true, '首次使用應自動打開輸入框');
assert.strictEqual(elements['bubble-options'].children.length, 1);
elements['bubble-options'].children[0].click();
assert.deepStrictEqual(socket.sent[0], { type: 'option', value: '跳過' });

receive({ type: 'onboarding', step: 'basic_info', content: '我是小星', options: ['跳過'], onboarding_completed: false,
  profile: { assistant_name: '小星', onboarding_step: 'basic_info', onboarding_completed: false },
});
assert.strictEqual(inputLabel.textContent, '💬 小星 對話');
assert.strictEqual(elements['chat-input'].placeholder, '輸入訊息給 小星...');
assert.strictEqual(micText.textContent, '喊「小星」即可喚醒');

InputBox.instance.chatInput.value = '叫我林先生';
InputBox.instance._onSend();
assert.deepStrictEqual(socket.sent[1], { type: 'message', content: '叫我林先生' });
assert.strictEqual(InputBox.instance.chatInput.value, '');
receive({ type: 'onboarding', step: 'completed', content: '設定完成了', options: [], onboarding_completed: true,
  profile: { assistant_name: '小星', onboarding_step: 'completed', onboarding_completed: true },
});
assert.strictEqual(elements['bubble-options'].children.length, 0);

InputBox.instance.chatInput.value = '今天過得如何';
InputBox.instance._onSend();
assert.deepStrictEqual(socket.sent[2], { type: 'message', content: '今天過得如何' });
receive({ type: 'response', content: '一般聊天回覆' });
receive({ type: 'profile', profile: {
  assistant_name: '小星', onboarding_step: 'completed', onboarding_completed: true,
} });
assert.strictEqual(inputLabel.textContent, '💬 小星 對話');
assert.strictEqual(elements['chat-input'].value, '');
console.log('onboarding: 命名、跳過、名稱顯示與一般聊天操作通過');
