'use strict';

const assert = require('assert');
const { EventEmitter } = require('events');
const { VoiceManager, containsWakeWord, normalizeSpeech } = require('../voice-manager');

class FakeStream extends EventEmitter {
  setEncoding() {}
}

class FakeChild extends EventEmitter {
  constructor(script) {
    super();
    this.script = script;
    this.pid = FakeChild.nextPid++;
    this.exitCode = null;
    this.stdout = new FakeStream();
    this.stderr = new FakeStream();
    this.requests = [];
    this.stdin = {
      write: (text, _encoding, callback) => {
        const request = JSON.parse(text);
        this.requests.push(request);
        if (callback) callback();
        if (script.includes('voice-service')) {
          if (request.action === 'configure') {
            queueMicrotask(() => this.message({ type: 'configured', id: request.id, assistant_name: request.assistantName }));
          }
        } else if (script.includes('voice-speak')) {
          queueMicrotask(() => {
            const started = JSON.stringify({ type: 'speech-started', id: request.id, voice: 'Microsoft Hanhan Desktop' }) + '\n';
            const completed = JSON.stringify({ type: 'speech-completed', id: request.id }) + '\n';
            // 刻意拆開 JSON，確認實作能處理串流分段。
            this.stdout.emit('data', started.slice(0, 9));
            this.stdout.emit('data', started.slice(9) + completed);
            this.exitCode = 0;
            this.emit('exit', 0);
          });
        }
      },
      end: () => {},
    };
  }
  message(data) { this.stdout.emit('data', JSON.stringify(data) + '\n'); }
}
FakeChild.nextPid = 100;

const children = [];
const killed = [];
function spawnImpl(_command, args) {
  const child = new FakeChild(args[args.length - 1]);
  children.push(child);
  if (child.script.includes('voice-service')) {
    queueMicrotask(() => child.message({ type: 'ready', engine: 'fake-zh-TW', culture: 'zh-TW' }));
  }
  return child;
}

async function createManager() {
  const manager = new VoiceManager({ spawnImpl, killImpl: (child) => killed.push(child) });
  await manager.start();
  return manager;
}

async function testWakeWord() {
  assert(containsWakeWord('小 星，你在嗎？', '小星'));
  assert(containsWakeWord('Hey PIS!', 'pis'));
  assert(!containsWakeWord('今天天氣很好', '小星'));
  assert.strictEqual(normalizeSpeech(' 小 星，你好！ '), '小星你好');
  const manager = await createManager();
  await manager.configure({ assistantName: '小星', wakeEnabled: true });
  const child = manager.child;
  const wakeRequest = child.requests.find((request) => request.action === 'wake');
  let wake = null;
  manager.once('wake', (data) => { wake = data; });
  child.message({ type: 'recognition', id: wakeRequest.id, action: 'wake', text: '小星，你在嗎', confidence: 0.9 });
  assert.strictEqual(wake.text, '小星，你在嗎');
  const lowConfidence = child.requests.filter((request) => request.action === 'wake').at(-1);
  wake = null;
  child.message({ type: 'recognition', id: lowConfidence.id, action: 'wake', text: '小星', confidence: 0.1 });
  assert.strictEqual(wake, null, '低信心誤觸發不得喚醒');
  await manager.stop();
}

async function testListenAndCancel() {
  const manager = await createManager();
  await manager.configure({ assistantName: 'PIS', wakeEnabled: true });
  const firstWake = manager.currentRecognition;
  const listening = manager.listen();
  const service = manager.child;
  service.message({ type: 'recognition', id: firstWake.id, action: 'wake', text: '', confidence: 0, no_speech: true });
  assert.strictEqual(manager.currentRecognition.kind, 'listen', '語音輸入應優先於下一次喚醒');
  const request = service.requests.find((item) => item.action === 'listen');
  service.message({ type: 'recognition', id: request.id, action: 'listen', text: '幫我記住這件事', confidence: 0.88 });
  assert.strictEqual((await listening).text, '幫我記住這件事');

  const secondWake = manager.currentRecognition;
  const cancelled = manager.listen();
  service.message({ type: 'recognition', id: secondWake.id, action: 'wake', text: '', confidence: 0, no_speech: true });
  assert.strictEqual(manager.currentRecognition.kind, 'listen');
  manager.cancelListen();
  assert.strictEqual((await cancelled).cancelled, true);
  assert(killed.includes(service), '取消長時間辨識必須停止原程序');
  await manager.stop();
}

async function testSpeechAndShutdown() {
  const manager = await createManager();
  let started = false;
  let ended = false;
  manager.on('speech-start', () => { started = true; });
  manager.on('speech-end', () => { ended = true; });
  const result = await manager.speak('這是一段本機繁中播音');
  assert.strictEqual(result.ok, true);
  assert(started && ended, '必須收到實際播音開始與完成事件');

  const speaking = manager.speak('這段會被取消');
  const speech = manager.speech;
  manager.stopSpeaking();
  assert.strictEqual((await speaking).cancelled, true);
  assert(killed.includes(speech.child), '取消播音必須停止發聲程序');
  await manager.stop();
  assert.strictEqual(manager.getStatus().available, false);
  assert.strictEqual(manager.getStatus().speaking, false);
}

(async () => {
  await testWakeWord();
  console.log('✅ 動態喚醒詞、標點空白與低信心過濾');
  await testListenAndCancel();
  console.log('✅ 語音輸入優先、結果回傳與取消清理');
  await testSpeechAndShutdown();
  console.log('✅ Hanhan 播音事件、串流解析與停止清理');
  console.log('voice manager: 全部通過');
})().catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
});
