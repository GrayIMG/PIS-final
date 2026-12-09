/* E3 實機：人物＋泡泡與獨立輸入浮窗的配置、操作及重開保存。 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { spawn, execFile } = require('child_process');
const { BackendManager } = require('../backend-manager');

const electronRoot = path.resolve(__dirname, '..');
const productRoot = path.resolve(electronRoot, '..');
const workspaceRoot = path.resolve(productRoot, '..');
const workDir = path.join(workspaceRoot, 'verification', 'e3-desktop');
const sourceDb = path.join(workspaceRoot, 'verification', 'e2-onboarding', 'data', 'pis.db');
const debugPort = 9233;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

class Cdp {
  constructor(url) {
    this.url = url;
    this.nextId = 0;
    this.pending = new Map();
    this.errors = [];
    this.webSocketFrames = [];
  }
  async connect() {
    this.socket = new WebSocket(this.url);
    await new Promise((resolve, reject) => {
      this.socket.addEventListener('open', resolve, { once: true });
      this.socket.addEventListener('error', reject, { once: true });
    });
    this.socket.addEventListener('message', (event) => {
      const message = JSON.parse(event.data);
      if (message.method === 'Runtime.exceptionThrown') this.errors.push(message.params.exceptionDetails);
      if (message.method === 'Network.webSocketFrameReceived') {
        this.webSocketFrames.push(message.params.response.payloadData);
      }
      if (!message.id || !this.pending.has(message.id)) return;
      const pending = this.pending.get(message.id);
      this.pending.delete(message.id);
      if (message.error) pending.reject(new Error(JSON.stringify(message.error)));
      else pending.resolve(message.result);
    });
  }
  send(method, params = {}) {
    const id = ++this.nextId;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.socket.send(JSON.stringify({ id, method, params }));
    });
  }
  close() { if (this.socket) this.socket.close(); }
}

let backend;
let electron;
let cdp;
let inputCdp;

async function evaluate(expression, target = cdp) {
  const result = await target.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
  return result.result.value;
}

async function waitFor(expression, description, target = cdp, timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  let lastError;
  while (Date.now() < deadline) {
    try {
      const value = await evaluate(expression, target);
      if (value) return value;
    } catch (error) { lastError = error; }
    await sleep(200);
  }
  throw new Error(`等待逾時：${description}${lastError ? `；${lastError.message}` : ''}`);
}

async function startElectron() {
  const env = { ...process.env, PIS_PYTHON: path.join(productRoot, '.venv', 'Scripts', 'python.exe') };
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.ELECTRON_OVERRIDE_DIST_PATH;
  const logFd = fs.openSync(path.join(workDir, 'electron.log'), 'a');
  electron = spawn(path.join(electronRoot, 'node_modules', 'electron', 'dist', 'electron.exe'), [
    '.', `--remote-debugging-port=${debugPort}`, `--user-data-dir=${path.join(workDir, 'user-data')}`,
  ], { cwd: electronRoot, env, stdio: ['ignore', logFd, logFd], windowsHide: false });
  fs.closeSync(logFd);
  const deadline = Date.now() + 40000;
  let dollPage;
  let inputPage;
  while (Date.now() < deadline && (!dollPage || !inputPage)) {
    try {
      const pages = await (await fetch(`http://127.0.0.1:${debugPort}/json`)).json();
      dollPage = pages.find((item) => item.type === 'page' && item.title === 'PIS 桌面玩偶');
      inputPage = pages.find((item) => item.type === 'page' && item.title === 'PIS 輸入框');
    } catch (_) { /* starting */ }
    if (!dollPage || !inputPage) await sleep(300);
  }
  assert(dollPage && inputPage, '找不到人物與獨立輸入浮窗');
  cdp = new Cdp(dollPage.webSocketDebuggerUrl);
  inputCdp = new Cdp(inputPage.webSocketDebuggerUrl);
  await cdp.connect();
  await inputCdp.connect();
  await cdp.send('Runtime.enable');
  await cdp.send('Network.enable');
  await inputCdp.send('Runtime.enable');
  await waitFor(`window.pis && window.pis.getBackendStatus().then(s => s.status === 'ready')`, '後端就緒');
  await waitFor(`window.pis.voiceGetStatus().then(s => s.available && s.assistantName === '小星')`, '本機語音與動態名字就緒');
  await waitFor(`Boolean(window.pisInput)`, '輸入浮窗橋接就緒', inputCdp);
}

async function stopElectron() {
  if (cdp) { cdp.close(); cdp = null; }
  if (inputCdp) { inputCdp.close(); inputCdp = null; }
  const child = electron;
  electron = null;
  if (!child || child.exitCode !== null) return;
  const exited = new Promise((resolve) => child.once('exit', resolve));
  await new Promise((resolve) => execFile('taskkill', ['/pid', String(child.pid), '/T', '/F'], { windowsHide: true }, () => resolve()));
  await Promise.race([exited, sleep(8000)]);
}

async function stopAll() {
  await stopElectron();
  if (backend) await backend.stop();
}

async function characterPoint() {
  return evaluate(`(() => {
    const canvas = document.querySelector('#doll-canvas');
    const ctx = canvas.getContext('2d');
    const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    let best = null;
    let distance = Infinity;
    for (let y = 40; y < canvas.height - 20; y += 8) {
      for (let x = 30; x < canvas.width - 30; x += 8) {
        if (data[(y * canvas.width + x) * 4 + 3] < 100) continue;
        const d = Math.abs(x - 140) + Math.abs(y - 190);
        if (d < distance) { distance = d; best = { x, y }; }
      }
    }
    const rect = canvas.getBoundingClientRect();
    return best && { x: rect.left + best.x, y: rect.top + best.y };
  })()`);
}

async function mouse(type, point, target = cdp, button = 'left') {
  await target.send('Input.dispatchMouseEvent', { type, x: point.x, y: point.y, button, clickCount: 1 });
}

async function clickCharacter() {
  const point = await characterPoint();
  assert(point, '人物沒有可點擊的不透明像素');
  await mouse('mouseMoved', point, cdp, 'none');
  await mouse('mousePressed', point);
  await mouse('mouseReleased', point);
}

async function layout() {
  return evaluate('window.pis.getWindowLayout()');
}

async function main() {
  assert(fs.existsSync(sourceDb), '請先執行 E2 實機驗證以建立隔離資料');
  fs.rmSync(workDir, { recursive: true, force: true });
  fs.mkdirSync(path.join(workDir, 'data'), { recursive: true });
  for (const suffix of ['', '-wal', '-shm']) {
    const source = sourceDb + suffix;
    if (fs.existsSync(source)) fs.copyFileSync(source, path.join(workDir, 'data', 'pis.db' + suffix));
  }
  backend = new BackendManager({
    projectRoot: productRoot,
    pythonPath: path.join(productRoot, '.venv', 'Scripts', 'python.exe'),
    dbPath: path.join(workDir, 'data', 'pis.db'),
    logDir: path.join(workDir, 'logs'),
  });
  await backend.start();
  await startElectron();

  const cancellation = await evaluate(`(async () => {
    const listening = window.pis.voiceListen();
    await new Promise(resolve => setTimeout(resolve, 500));
    await window.pis.voiceCancelListen();
    return listening;
  })()`);
  assert.strictEqual(cancellation.cancelled, true);
  await waitFor(`window.pis.voiceGetStatus().then(s => s.available)`, '取消後語音服務恢復');

  await waitFor(`document.querySelector('#chat-bubble').classList.contains('visible')`, '人物旁邊的 PIS 泡泡');
  await clickCharacter();
  await waitFor(`window.pis.getWindowLayout().then(value => value.inputVisible)`, '點人物打開獨立輸入浮窗');
  await sleep(400);
  const bounds = await evaluate(`(() => {
    const rect = (selector) => {
      const r = document.querySelector(selector).getBoundingClientRect();
      return { left: r.left, top: r.top, right: r.right, bottom: r.bottom, width: r.width, height: r.height };
    };
    return {
      width: innerWidth,
      height: innerHeight,
      doll: rect('#doll-container'),
      bubble: rect('#chat-bubble'),
      inputOutside: document.querySelector('#input-box') === null,
    };
  })()`);
  assert.strictEqual(bounds.width, 680);
  assert(bounds.height >= 420 && bounds.height <= 430, `人物內容高度受 DPI 影響異常：${bounds.height}`);
  assert.strictEqual(bounds.doll.width, 280);
  assert.strictEqual(bounds.doll.height, 380);
  assert(bounds.inputOutside, '輸入框仍錯誤嵌入人物頁');
  assert(bounds.bubble.left >= bounds.doll.right, 'PIS 泡泡沒有位於人物右側');
  assert(bounds.bubble.right <= bounds.width && bounds.bubble.bottom <= bounds.height, '泡泡被人物視窗裁切');
  const bubbleStyle = await evaluate(`(() => {
    const style = getComputedStyle(document.querySelector('#chat-bubble'));
    return { scrollbarWidth: style.scrollbarWidth, paddingRight: style.paddingRight };
  })()`);
  assert.strictEqual(bubbleStyle.scrollbarWidth, 'thin');
  assert.strictEqual(bubbleStyle.paddingRight, '28px');

  const beforeInputDrag = await layout();
  const headerPoint = await evaluate(`(() => {
    const rect = document.querySelector('.input-box-header').getBoundingClientRect();
    return { x: rect.left + Math.min(160, rect.width / 2), y: rect.top + 18 };
  })()`, inputCdp);
  await mouse('mousePressed', headerPoint, inputCdp);
  await mouse('mouseMoved', { x: headerPoint.x + 60, y: headerPoint.y - 40 }, inputCdp);
  await mouse('mouseReleased', { x: headerPoint.x + 60, y: headerPoint.y - 40 }, inputCdp);
  await sleep(500);
  const afterInputDrag = await layout();
  assert.deepStrictEqual(afterInputDrag.doll, beforeInputDrag.doll, '拖曳輸入浮窗不應移動人物');
  assert(Math.abs(afterInputDrag.input.x - beforeInputDrag.input.x) >= 50, '輸入浮窗無法獨立拖曳');

  const resizePoint = await evaluate(`(() => {
    const r = document.querySelector('#input-resize-handle').getBoundingClientRect();
    return { x: r.left + 8, y: r.top + 8 };
  })()`, inputCdp);
  await mouse('mousePressed', resizePoint, inputCdp);
  await mouse('mouseMoved', { x: resizePoint.x + 40, y: resizePoint.y + 20 }, inputCdp);
  await mouse('mouseReleased', { x: resizePoint.x + 40, y: resizePoint.y + 20 }, inputCdp);
  await sleep(400);
  const savedLayout = await layout();
  assert(savedLayout.input.width >= afterInputDrag.input.width + 35, '獨立浮窗沒有實際縮放');
  assert(savedLayout.input.height >= afterInputDrag.input.height + 15, '獨立浮窗高度沒有實際縮放');
  assert.deepStrictEqual(savedLayout.doll, beforeInputDrag.doll, '縮放輸入浮窗不應移動人物');
  const saved = savedLayout.input;

  const framesBeforeSend = cdp.webSocketFrames.length;
  await evaluate(`(() => {
    document.querySelector('#chat-input').value = '請記錄這句獨立浮窗測試';
    document.querySelector('#send-btn').click();
  })()`, inputCdp);
  await waitFor(`document.querySelector('#chat-input').value === ''`, '訊息成功送出後清空', inputCdp);
  const responseDeadline = Date.now() + 30000;
  let serverReply = null;
  while (Date.now() < responseDeadline && !serverReply) {
    serverReply = cdp.webSocketFrames.slice(framesBeforeSend).map((frame) => {
      try { return JSON.parse(frame); } catch (_) { return null; }
    }).find((message) => message && ['response', 'system', 'options'].includes(message.type));
    if (!serverReply) await sleep(200);
  }
  assert(serverReply, '後端沒有回覆獨立輸入浮窗送出的訊息');
  await waitFor(`document.querySelector('#bubble-content').textContent.length > 0`, 'PIS 泡泡顯示後端回覆');

  await evaluate(`document.querySelector('#input-close').click()`, inputCdp);
  await waitFor(`window.pis.getWindowLayout().then(value => !value.inputVisible)`, '關閉獨立輸入浮窗');
  await stopElectron();
  await backend.stop();

  await backend.start();
  await startElectron();
  await clickCharacter();
  await waitFor(`window.pis.getWindowLayout().then(value => value.inputVisible)`, '重開後可再次打開獨立輸入浮窗');
  await sleep(500);
  const restored = (await layout()).input;
  console.log('Input bounds persistence:', JSON.stringify({ saved, restored }));
  for (const key of ['x', 'y', 'width', 'height']) {
    // Windows 在 125% DPI 下會以物理像素取整，允許最多 4 DIP 的換算差。
    assert(Math.abs(restored[key] - saved[key]) <= 4, `輸入浮窗 ${key} 未跨重啟保存：${saved[key]} → ${restored[key]}`);
  }

  const beforeDollDrag = await layout();
  const dragStart = await characterPoint();
  console.log('Doll drag start:', JSON.stringify({ beforeDollDrag, dragStart }));
  await mouse('mousePressed', dragStart);
  for (let step = 1; step <= 5; step++) {
    await mouse('mouseMoved', { x: dragStart.x + step * 10, y: dragStart.y + step * 5 });
    await sleep(100);
    console.log(`Doll drag ${step}:`, JSON.stringify(await layout()));
  }
  await mouse('mouseReleased', { x: dragStart.x + 50, y: dragStart.y + 25 });
  await sleep(500);
  const afterDollDrag = await layout();
  console.log('Doll drag end:', JSON.stringify(afterDollDrag));
  assert(Math.abs(afterDollDrag.doll.x - beforeDollDrag.doll.x) >= 40, '人物無法拖曳');
  assert(Math.abs(afterDollDrag.doll.width - beforeDollDrag.doll.width) <= 4, '拖曳人物不得改變視窗寬度');
  assert(Math.abs(afterDollDrag.doll.height - beforeDollDrag.doll.height) <= 4, '拖曳人物不得改變視窗高度');
  assert.deepStrictEqual(afterDollDrag.input, beforeDollDrag.input, '拖曳人物不應移動獨立輸入浮窗');
  const followedBubble = await evaluate(`(() => {
    const doll = document.querySelector('#doll-container').getBoundingClientRect();
    const bubble = document.querySelector('#chat-bubble').getBoundingClientRect();
    return bubble.left >= doll.right && bubble.top >= doll.top;
  })()`);
  assert(followedBubble, '泡泡沒有跟隨人物視窗');

  const dollShot = await cdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
  const inputShot = await inputCdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
  fs.writeFileSync(path.join(workDir, 'desktop.png'), Buffer.from(dollShot.data, 'base64'));
  fs.writeFileSync(path.join(workDir, 'input.png'), Buffer.from(inputShot.data, 'base64'));
  assert.deepStrictEqual(cdp.errors, [], '人物頁發生 JavaScript 例外');
  assert.deepStrictEqual(inputCdp.errors, [], '輸入浮窗發生 JavaScript 例外');
  const result = {
    passed: true,
    localVoiceReady: true,
    dynamicAssistantName: '小星',
    microphoneCancellation: true,
    bounds,
    independentInputWindow: true,
    inputDragLeavesDollStill: true,
    dollDragLeavesInputStill: true,
    bubbleFollowsDoll: true,
    messageRelayWorks: true,
    savedInput: saved,
    restoredInput: restored,
    beforeDollDrag,
    afterDollDrag,
    runtimeErrors: 0,
    screenshots: [path.join(workDir, 'desktop.png'), path.join(workDir, 'input.png')],
  };
  fs.writeFileSync(path.join(workDir, 'result.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
  console.log('E3 實機：人物＋泡泡、獨立輸入浮窗、雙向拖曳互不干擾、縮放與重開記憶全部通過');
}

main().catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
}).finally(stopAll);
