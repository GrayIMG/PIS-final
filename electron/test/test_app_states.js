/* 以真實 app.js 驗證桌面操作、TTS 與語音輸入的 Pose to Pose 狀態。 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');

class Element {
  constructor() {
    this.dataset = {};
    this.disabled = false;
    this.value = '';
    this.textContent = '';
    this.children = [];
    const classes = new Set();
    this.classList = {
      add: (...names) => names.forEach((name) => classes.add(name)),
      remove: (...names) => names.forEach((name) => classes.delete(name)),
      contains: (name) => classes.has(name),
    };
  }
}

function createHarness({ speech = true, recognition = true } = {}) {
  const micText = new Element();
  const wakeIndicator = new Element();
  wakeIndicator.querySelector = () => micText;
  const document = {
    readyState: 'complete',
    getElementById: (id) => id === 'voice-wake-indicator' ? wakeIndicator : null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener: () => {},
  };
  const timers = [];

  class FakeWebSocket {
    static OPEN = 1;
    static CONNECTING = 0;
    constructor(url) {
      this.url = url;
      this.readyState = FakeWebSocket.CONNECTING;
      this.sent = [];
      this.failSend = false;
      FakeWebSocket.instance = this;
    }
    open() {
      this.readyState = FakeWebSocket.OPEN;
      this.onopen();
    }
    send(text) {
      if (this.failSend) throw new Error('模擬送出失敗');
      this.sent.push(JSON.parse(text));
    }
  }

  class Doll {
    constructor() {
      this.status = null;
      this.statuses = [];
      this.currentRole = 'butler-male';
      this.roles = { 'butler-male': { roleName: '男管家' } };
      this.waveCalls = 0;
      this.renderCalls = [];
      this.container = { addEventListener() {} };
      Doll.instance = this;
    }
    init() {}
    setStatus(status) { this.status = status; this.statuses.push(status); }
    hideRolePanel() {}
    switchRole() {}
    wave() { this.waveCalls++; }
    render(pose) { this.renderCalls.push(pose); }
  }

  class ChatBubble {
    constructor() { ChatBubble.instance = this; }
    show() {}
    showUserMessage() {}
    confirmAiResponse() {}
    setTTSSpeaking() {}
    setOptionsEnabled() {}
    showOptions(options, decisionId, onSelect) {
      this.options = options;
      this.decisionId = decisionId;
      this.onSelect = onSelect;
    }
  }

  class InputBox {
    constructor() {
      this.visible = false;
      this.chatInput = new Element();
      this.voiceBtn = new Element();
      this.voiceIndicator = wakeIndicator;
      InputBox.instance = this;
    }
    initPosition() {}
    getValue() { return this.chatInput.value.trim(); }
    clear() { this.chatInput.value = ''; }
    show() { this.visible = true; }
    hide() { this.visible = false; }
  }

  class FakeRecognition {
    constructor() {
      this.startCalls = 0;
      FakeRecognition.instances.push(this);
    }
    start() { this.startCalls++; }
    stop() { if (this.onend) this.onend(); }
  }
  FakeRecognition.instances = [];

  class FakeUtterance {
    constructor(text) { this.text = text; }
  }

  const context = {
    console,
    document,
    WebSocket: FakeWebSocket,
    Doll,
    ChatBubble,
    InputBox,
    setTimeout: (handler) => { timers.push(handler); return timers.length; },
    clearTimeout: () => {},
    setInterval: () => 1,
    clearInterval: () => {},
  };
  context.window = context;
  if (recognition) context.SpeechRecognition = FakeRecognition;
  if (speech) {
    context.SpeechSynthesisUtterance = FakeUtterance;
    context.speechSynthesis = {
      spoken: [],
      cancelCalls: 0,
      getVoices: () => [{ lang: 'zh-TW' }],
      speak(utterance) { this.spoken.push(utterance); },
      cancel() { this.cancelCalls++; },
    };
  }
  vm.createContext(context);
  const root = path.resolve(__dirname, '..', 'renderer');
  vm.runInContext(fs.readFileSync(path.join(root, 'app.js'), 'utf8'), context);
  return {
    context,
    timers,
    socket: FakeWebSocket.instance,
    doll: Doll.instance,
    bubble: ChatBubble.instance,
    input: InputBox.instance,
    recognitions: FakeRecognition.instances,
  };
}

function receive(harness, message) {
  harness.socket.onmessage({ data: JSON.stringify(message) });
}

const tests = [];
function test(name, fn) { tests.push({ name, fn }); }

test('連線成功為 idle，錯誤與斷線為 error', () => {
  const h = createHarness({ speech: false, recognition: false });
  assert.strictEqual(h.doll.status, 'listening');
  h.socket.open();
  assert.strictEqual(h.doll.status, 'idle');
  h.socket.onerror(new Error('模擬連線錯誤'));
  assert.strictEqual(h.doll.status, 'error');
  h.socket.onclose();
  assert.strictEqual(h.doll.status, 'error');
});

test('聊天實際送出後才 thinking，失敗保留文字並顯示 error', () => {
  const h = createHarness({ speech: false, recognition: false });
  h.socket.open();
  h.input.chatInput.value = '今天天氣如何';
  h.input._onSend();
  assert.deepStrictEqual(h.socket.sent[0], { type: 'message', content: '今天天氣如何' });
  assert.strictEqual(h.doll.status, 'thinking');
  assert.strictEqual(h.input.chatInput.value, '');

  h.input.chatInput.value = '這句不能遺失';
  h.socket.failSend = true;
  h.input._onSend();
  assert.strictEqual(h.doll.status, 'error');
  assert.strictEqual(h.input.chatInput.value, '這句不能遺失');
});

test('一般選項為 waiting，critical 選項為 alert，送出後為 thinking', () => {
  const h = createHarness({ speech: false, recognition: false });
  h.socket.open();
  receive(h, { type: 'options', content: '請選擇', options: ['要', '不要'], decision_id: 'd1' });
  assert.strictEqual(h.doll.status, 'waiting');
  assert.strictEqual(h.bubble.onSelect('要', 'd1'), true);
  assert.strictEqual(h.doll.status, 'thinking');

  receive(h, { type: 'options', content: '緊急', options: ['處理'], decision_id: 'd2', priority: 'critical' });
  assert.strictEqual(h.doll.status, 'alert');
  h.socket.failSend = true;
  assert.strictEqual(h.bubble.onSelect('處理'), false);
  assert.strictEqual(h.doll.status, 'error');
});

test('TTS 開始切 talking，結束與錯誤回 idle，不額外揮手', () => {
  const h = createHarness({ recognition: false });
  h.socket.open();
  receive(h, { type: 'response', content: '您好' });
  const utterance = h.context.speechSynthesis.spoken[0];
  utterance.onstart();
  assert.strictEqual(h.doll.status, 'speaking');
  utterance.onend();
  assert.strictEqual(h.doll.status, 'idle');
  assert.strictEqual(h.doll.waveCalls, 0);
  assert.deepStrictEqual(h.doll.renderCalls, []);

  receive(h, { type: 'response', content: '再試一次' });
  const second = h.context.speechSynthesis.spoken[1];
  second.onstart();
  second.onerror();
  assert.strictEqual(h.doll.status, 'idle');
});

test('舊 TTS 回呼不得覆蓋新語音，不支援 TTS 也能回 idle', () => {
  const h = createHarness({ recognition: false });
  h.socket.open();
  receive(h, { type: 'response', content: '第一句' });
  const first = h.context.speechSynthesis.spoken[0];
  first.onstart();
  receive(h, { type: 'response', content: '第二句' });
  const second = h.context.speechSynthesis.spoken[1];
  first.onend();
  assert.strictEqual(h.doll.status, 'speaking');
  second.onstart();
  second.onend();
  assert.strictEqual(h.doll.status, 'idle');

  const unsupported = createHarness({ speech: false, recognition: false });
  unsupported.socket.open();
  receive(unsupported, { type: 'response', content: '純文字回覆' });
  assert.strictEqual(unsupported.doll.status, 'idle');
});

test('語音結束後恢復實際等待狀態，而非一律 idle', () => {
  const h = createHarness({ recognition: false });
  h.socket.open();
  receive(h, { type: 'response', content: '需要確認' });
  const utterance = h.context.speechSynthesis.spoken[0];
  receive(h, { type: 'options', content: '請確認', options: ['確認'], decision_id: 'd1' });
  utterance.onstart();
  utterance.onend();
  assert.strictEqual(h.doll.status, 'waiting');

  receive(h, { type: 'response', content: '緊急通知' });
  const criticalSpeech = h.context.speechSynthesis.spoken[1];
  receive(h, { type: 'options', content: '立即處理', options: ['處理'], priority: 'critical' });
  criticalSpeech.onstart();
  criticalSpeech.onend();
  assert.strictEqual(h.doll.status, 'alert');
});

test('語音輸入開始為 listening，結束與錯誤恢復目前工作狀態', () => {
  const h = createHarness({ speech: false });
  h.socket.open();
  h.input._onVoiceRecord(true);
  const voice = h.recognitions[1];
  assert.strictEqual(voice.startCalls, 1);
  assert.strictEqual(h.doll.status, 'listening');
  voice.onend();
  assert.strictEqual(h.doll.status, 'idle');

  h.input.chatInput.value = '幫我記住';
  h.input._onSend();
  assert.strictEqual(h.doll.status, 'thinking');
  h.input._onVoiceRecord(true);
  h.recognitions[2].onerror({ error: 'no-speech' });
  assert.strictEqual(h.doll.status, 'thinking');
});

test('喚醒沒有三秒計時器打斷說話姿勢', () => {
  const h = createHarness();
  h.socket.open();
  const wake = h.recognitions[0];
  wake.onresult({ results: [{ isFinal: true, 0: { transcript: 'PIS', confidence: 0.95 }, length: 1 }] });
  const utterance = h.context.speechSynthesis.spoken[0];
  utterance.onstart();
  h.timers.forEach((handler) => handler());
  assert.strictEqual(h.doll.status, 'speaking');
  assert.strictEqual(h.doll.waveCalls, 0);
  utterance.onend();
  assert.strictEqual(h.doll.status, 'idle');
});

let passed = 0;
let failed = 0;
for (const { name, fn } of tests) {
  try {
    fn();
    passed++;
    console.log(`✅ ${name}`);
  } catch (error) {
    failed++;
    console.error(`❌ ${name}: ${error.stack}`);
  }
}
console.log(`app states: ${passed} 通過 / ${failed} 失敗`);
if (failed) process.exitCode = 1;
