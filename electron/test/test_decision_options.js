/* 以真實 app.js / bubble.js 驗證按鈕送出的 decision_id；不需額外套件。 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

class Element {
  constructor(tag = 'div') {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.dataset = {};
    this.disabled = false;
    this.offsetWidth = 1;
    this._text = '';
    this._listeners = {};
    const classes = new Set();
    this.classList = {
      add: (...names) => names.forEach((name) => classes.add(name)),
      remove: (...names) => names.forEach((name) => classes.delete(name)),
      contains: (name) => classes.has(name),
    };
  }
  set className(value) {
    this.classList.add(...value.split(/\s+/).filter(Boolean));
  }
  set textContent(value) {
    this._text = String(value);
    if (value === '') this.children = [];
  }
  get textContent() { return this._text; }
  appendChild(child) { this.children.push(child); return child; }
  addEventListener(type, handler) {
    (this._listeners[type] ||= []).push(handler);
  }
  click() {
    if (this.disabled) return;
    (this._listeners.click || []).forEach((handler) => handler());
  }
}

const ids = [
  'chat-bubble', 'bubble-content', 'bubble-options', 'bubble-tts-indicator',
  'voice-wake-indicator', 'voice-btn', 'voice-indicator',
];
const elements = Object.fromEntries(ids.map((id) => [id, new Element()]));
const micText = new Element('span');
elements['voice-wake-indicator'].querySelector = () => micText;

const document = {
  readyState: 'complete',
  getElementById: (id) => elements[id] || null,
  createElement: (tag) => new Element(tag),
  querySelector: () => null,
  querySelectorAll: () => [],
  addEventListener: () => {},
};

class FakeWebSocket {
  static OPEN = 1;
  constructor(url) {
    this.url = url;
    this.readyState = FakeWebSocket.OPEN;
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
  wave() {}
  render() {}
}
class InputBox {
  constructor() { this.visible = false; }
  initPosition() {}
  getValue() { return ''; }
  clear() {}
  show() {}
  hide() {}
}

const context = {
  console,
  document,
  WebSocket: FakeWebSocket,
  Doll,
  InputBox,
  setInterval,
  clearInterval,
  setTimeout,
  clearTimeout,
};
context.window = context;
vm.createContext(context);
const root = path.resolve(__dirname, '..', 'renderer');
vm.runInContext(fs.readFileSync(path.join(root, 'components', 'bubble.js'), 'utf8'), context);
vm.runInContext(fs.readFileSync(path.join(root, 'app.js'), 'utf8'), context);

const socket = FakeWebSocket.instance;
assert(socket, 'app.js 應建立實際 WebSocket');
socket.onmessage({ data: JSON.stringify({
  type: 'options',
  content: '是否確認外送',
  options: ['要', '不要'],
  decision_id: 'decision-123',
}) });

const optionButtons = elements['bubble-options'].children;
assert.strictEqual(optionButtons.length, 2, '應建立兩個真正的按鈕');
assert.strictEqual(optionButtons[0].tagName, 'BUTTON');
optionButtons[0].click();
assert.deepStrictEqual(socket.sent[0], {
  type: 'option', value: '要', decision_id: 'decision-123',
});
optionButtons[1].click();
assert.strictEqual(socket.sent.length, 1, '已點擊的決策不得從畫面重複送出');

socket.onmessage({ data: JSON.stringify({ type: 'response', content: '已記錄' }) });
assert.strictEqual(elements['bubble-options'].children.length, 0, '回覆後應清除舊選項');

// 送出失敗時，錯誤提示不得移除原本可以重試的選項。
socket.onmessage({ data: JSON.stringify({
  type: 'options',
  content: '是否確認出行',
  options: ['要', '不要'],
  decision_id: 'decision-retry',
}) });
const retryButtons = elements['bubble-options'].children;
const originalSend = socket.send.bind(socket);
socket.send = () => { throw new Error('模擬傳送中斷'); };
retryButtons[0].click();
const retryButtonsAfterFailure = elements['bubble-options'].children;
assert.strictEqual(retryButtonsAfterFailure.length, 2, '送出失敗後必須保留原選項');
assert(retryButtonsAfterFailure.every((button) => !button.disabled), '送出失敗後必須重新啟用按鈕');
socket.send = originalSend;
retryButtonsAfterFailure[0].click();
assert.deepStrictEqual(socket.sent[1], {
  type: 'option', value: '要', decision_id: 'decision-retry',
});
socket.onmessage({ data: JSON.stringify({ type: 'response', content: '已記錄重試結果' }) });

// 等待回覆時斷線，重連前後都不能清除或鎖死原決策。
socket.onmessage({ data: JSON.stringify({
  type: 'options',
  content: '是否確認外送',
  options: ['要', '不要'],
  decision_id: 'decision-reconnect',
}) });
const reconnectButtons = elements['bubble-options'].children;
reconnectButtons[0].click();
assert.deepStrictEqual(socket.sent[2], {
  type: 'option', value: '要', decision_id: 'decision-reconnect',
});
assert(reconnectButtons.every((button) => button.disabled), '等待回覆時不得重複點擊');
socket.readyState = 3;
socket.onclose();
assert.strictEqual(reconnectButtons.length, 2, '斷線提示不得移除待回覆選項');
assert(reconnectButtons.every((button) => !button.disabled), '斷線後不得讓按鈕永久失效');
reconnectButtons[0].click();
assert.strictEqual(socket.sent.length, 3, '離線時不得假裝選項已送出');
socket.readyState = FakeWebSocket.OPEN;
socket.onopen();
socket.onmessage({ data: JSON.stringify({
  type: 'system', content: '👋 PIS 已就緒。輸入您的消息或從選項中選擇。',
}) });
assert.strictEqual(elements['bubble-options'].children.length, 2, '重連後的系統提示不得移除待回覆選項');
reconnectButtons[0].click();
assert.deepStrictEqual(socket.sent[3], {
  type: 'option', value: '要', decision_id: 'decision-reconnect',
});
socket.onmessage({ data: JSON.stringify({ type: 'response', content: '已記錄重連結果' }) });

// 沒有 decision_id 的舊式選項仍可使用，但不可憑空添加決策編號。
socket.onmessage({ data: JSON.stringify({
  type: 'inquiry', content: '請確認', options: ['確認', '取消'],
}) });
elements['bubble-options'].children[0].click();
assert.deepStrictEqual(socket.sent[4], { type: 'option', value: '確認' });
console.log('decision options: 送出、失敗重試與斷線重連操作檢查通過');
