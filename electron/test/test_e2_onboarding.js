/* E2 實機：人物泡泡與獨立輸入浮窗共同完成首次命名，並在重開後保留。 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { spawn, execFile } = require('child_process');
const { BackendManager } = require('../backend-manager');

const electronRoot = path.resolve(__dirname, '..');
const productRoot = path.resolve(electronRoot, '..');
const workspaceRoot = path.resolve(productRoot, '..');
const workDir = path.join(workspaceRoot, 'verification', 'e2-onboarding');
const debugPort = 9232;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

class Cdp {
  constructor(url) { this.url = url; this.nextId = 0; this.pending = new Map(); }
  async connect() {
    this.socket = new WebSocket(this.url);
    await new Promise((resolve, reject) => {
      this.socket.addEventListener('open', resolve, { once: true });
      this.socket.addEventListener('error', reject, { once: true });
    });
    this.socket.addEventListener('message', (event) => {
      const message = JSON.parse(event.data);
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

let backend = null;
let electron = null;
let cdp = null;
let inputCdp = null;
let electronLog = null;

async function evaluate(expression, target = cdp) {
  const result = await target.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
  if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
  return result.result.value;
}

async function waitFor(expression, description, target = cdp, timeoutMs = 25000) {
  const deadline = Date.now() + timeoutMs;
  let lastError = null;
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
  fs.mkdirSync(workDir, { recursive: true });
  electronLog = fs.openSync(path.join(workDir, 'electron.log'), 'a');
  const env = { ...process.env, PIS_PYTHON: path.join(productRoot, '.venv', 'Scripts', 'python.exe') };
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.ELECTRON_OVERRIDE_DIST_PATH;
  electron = spawn(path.join(electronRoot, 'node_modules', 'electron', 'dist', 'electron.exe'), [
    '.', `--remote-debugging-port=${debugPort}`, `--user-data-dir=${path.join(workDir, 'user-data')}`,
  ], { cwd: electronRoot, env, stdio: ['ignore', electronLog, electronLog], windowsHide: false });
  fs.closeSync(electronLog);
  electronLog = null;
  const deadline = Date.now() + 40000;
  let dollPage = null;
  let inputPage = null;
  while (Date.now() < deadline && (!dollPage || !inputPage)) {
    try {
      const pages = await (await fetch(`http://127.0.0.1:${debugPort}/json`)).json();
      dollPage = pages.find((item) => item.type === 'page' && item.title === 'PIS 桌面玩偶');
      inputPage = pages.find((item) => item.type === 'page' && item.title === 'PIS 輸入框');
    } catch (_) { /* starting */ }
    if (!dollPage || !inputPage) await sleep(300);
  }
  assert(dollPage && inputPage, '人物頁與獨立輸入浮窗未在 40 秒內建立');
  cdp = new Cdp(dollPage.webSocketDebuggerUrl);
  inputCdp = new Cdp(inputPage.webSocketDebuggerUrl);
  await cdp.connect();
  await inputCdp.connect();
  await cdp.send('Runtime.enable');
  await inputCdp.send('Runtime.enable');
  await waitFor(`window.pis && window.pis.getBackendStatus().then(s => s.status === 'ready')`, '桌面後端就緒');
  await waitFor(`Boolean(window.pisInput)`, '獨立輸入浮窗橋接就緒', inputCdp);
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
  if (electronLog) { fs.closeSync(electronLog); electronLog = null; }
}

async function main() {
  fs.rmSync(workDir, { recursive: true, force: true });
  fs.mkdirSync(workDir, { recursive: true });
  backend = new BackendManager({
    projectRoot: productRoot,
    pythonPath: path.join(productRoot, '.venv', 'Scripts', 'python.exe'),
    dbPath: path.join(workDir, 'data', 'pis.db'),
    logDir: path.join(workDir, 'logs'),
  });
  await backend.start();
  await startElectron();
  await waitFor(`document.querySelector('#chat-bubble').classList.contains('visible')`, '首次引導泡泡');
  await waitFor(`document.querySelector('#bubble-content').textContent.includes('取個名字')`, '命名引導');
  await waitFor(`window.pis.getWindowLayout().then(layout => layout.inputVisible)`, '命名時打開獨立輸入浮窗');
  const initial = {
    inputVisible: true,
    options: await evaluate(`Array.from(document.querySelectorAll('.decision-option')).map(b => b.textContent)`),
    label: await evaluate(`document.querySelector('.input-box-label').textContent`, inputCdp),
    inputOutsideDollPage: await evaluate(`document.querySelector('#input-box') === null`),
  };
  assert(initial.options.includes('跳過'));
  assert(initial.inputOutsideDollPage);

  await evaluate(`(() => {
    document.querySelector('#chat-input').value = '小星';
    document.querySelector('#send-btn').click();
    return true;
  })()`, inputCdp);
  await waitFor(`document.querySelector('#bubble-content').textContent.includes('以後我叫「小星」')`, '命名後的稱呼');
  await waitFor(`document.querySelector('#chat-input').value === ''`, '成功送出後清空獨立輸入框', inputCdp);
  await waitFor(`Array.from(document.querySelectorAll('.decision-option')).some(b => b.textContent === '跳過')`, '基本資料跳過按鈕');
  await evaluate(`Array.from(document.querySelectorAll('.decision-option')).find(b => b.textContent === '跳過').click()`);
  await waitFor(`document.querySelector('#bubble-content').textContent.includes('設定完成了')`, '首次使用完成');
  const firstHealth = await (await fetch('http://127.0.0.1:8765/health')).json();
  assert.strictEqual(firstHealth.onboarding_completed, true);
  assert.strictEqual(Object.hasOwn(firstHealth, 'basic_info'), false);
  await stopElectron();
  await backend.stop();

  await backend.start();
  await startElectron();
  await waitFor(`document.querySelector('.input-box-label').textContent === '💬 小星 對話'`, '重開後保留助手名稱', inputCdp);
  const restarted = await evaluate(`({
    label: document.querySelector('.input-box-label').textContent,
    placeholder: document.querySelector('#chat-input').placeholder,
    wakeHint: document.querySelector('#voice-wake-indicator .mic-text').textContent,
  })`, inputCdp);
  assert.strictEqual(restarted.placeholder, '輸入訊息給 小星...');
  assert.strictEqual(restarted.wakeHint, '喊「小星」即可喚醒');
  const secondHealth = await (await fetch('http://127.0.0.1:8765/health')).json();
  assert.strictEqual(secondHealth.onboarding_completed, true);

  const result = {
    passed: true,
    firstRun: initial,
    restarted,
    persisted: true,
    independentInputWindow: true,
    databaseIsolated: true,
    llmBaseUrl: secondHealth.llm.base_url,
    llmAvailableDuringTest: secondHealth.llm.available,
  };
  fs.writeFileSync(path.join(workDir, 'result.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
  console.log('E2 實機：獨立浮窗命名、跳過、重開保留與名稱同步全部通過');
}

main().catch((error) => {
  console.error(error.stack || error);
  process.exitCode = 1;
}).finally(stopAll);
