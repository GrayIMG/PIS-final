/* E4 桌面實機：輸入浮窗建立提醒、泡泡主動顯示、離線補送與重開不重複。 */
'use strict';

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { spawn, execFile, execFileSync } = require('child_process');
const { BackendManager } = require('../backend-manager');

const electronRoot = path.resolve(__dirname, '..');
const productRoot = path.resolve(electronRoot, '..');
const workspaceRoot = path.resolve(productRoot, '..');
const workDir = path.join(workspaceRoot, 'verification', 'e4-desktop');
const sourceDb = path.join(workspaceRoot, 'verification', 'e2-onboarding', 'data', 'pis.db');
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

let backend = null;
const backendPort = 8765;
const debugPort = 9234;
let electron = null;
let cdp = null;
let inputCdp = null;
const runtimeErrors = [];

class Cdp {
  constructor(url) {
    this.url = url;
    this.nextId = 0;
    this.pending = new Map();
    this.errors = [];
    this.webSocketFrames = [];
    this.createdWebSockets = [];
    this.consoleMessages = [];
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
      if (message.method === 'Runtime.consoleAPICalled') {
        this.consoleMessages.push(message.params.args.map((item) => item.value ?? item.description));
      }
      if (message.method === 'Network.webSocketCreated') this.createdWebSockets.push(message.params.url);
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

async function evaluate(expression, target = cdp) {
  const result = await target.send('Runtime.evaluate', {
    expression, awaitPromise: true, returnByValue: true,
  });
  if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
  return result.result.value;
}

async function waitFor(expression, description, target = cdp, timeoutMs = 30000) {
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
  const env = {
    ...process.env,
    PIS_PYTHON: path.join(productRoot, '.venv', 'Scripts', 'python.exe'),
  };
  delete env.ELECTRON_RUN_AS_NODE;
  delete env.ELECTRON_OVERRIDE_DIST_PATH;
  const logFd = fs.openSync(path.join(workDir, 'electron.log'), 'a');
  electron = spawn(path.join(electronRoot, 'node_modules', 'electron', 'dist', 'electron.exe'), [
    '.', `--remote-debugging-port=${debugPort}`, `--user-data-dir=${path.join(workDir, 'user-data')}`,
  ], { cwd: electronRoot, env, stdio: ['ignore', logFd, logFd], windowsHide: false });
  fs.closeSync(logFd);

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
  assert(dollPage && inputPage, '找不到人物頁與獨立輸入浮窗');
  cdp = new Cdp(dollPage.webSocketDebuggerUrl);
  inputCdp = new Cdp(inputPage.webSocketDebuggerUrl);
  await cdp.connect();
  await inputCdp.connect();
  await cdp.send('Runtime.enable');
  await cdp.send('Network.enable');
  await inputCdp.send('Runtime.enable');
  await inputCdp.send('Network.enable');
  await waitFor('window.pis && window.pis.getBackendStatus().then(s => s.status === \'ready\')', '隔離後端就緒');
  await waitFor('Boolean(window.pisInput)', '獨立輸入浮窗就緒', inputCdp);
  await evaluate('window.pis.inputCommand({ type: \'show\' })');
  await waitFor('window.pis.getWindowLayout().then(layout => layout.inputVisible)', '顯示獨立輸入浮窗');
}

async function stopElectron() {
  if (cdp) { runtimeErrors.push(...cdp.errors); cdp.close(); cdp = null; }
  if (inputCdp) { runtimeErrors.push(...inputCdp.errors); inputCdp.close(); inputCdp = null; }
  const child = electron;
  electron = null;
  if (!child || child.exitCode !== null) return;
  const exited = new Promise((resolve) => child.once('exit', resolve));
  await new Promise((resolve) => execFile(
    'taskkill', ['/pid', String(child.pid), '/T', '/F'], { windowsHide: true }, () => resolve()
  ));
  await Promise.race([exited, sleep(8000)]);
}

async function stopAll() {
  await stopElectron();
  if (backend) await backend.stop();
}

function parsedFrames(start = 0) {
  return cdp.webSocketFrames.slice(start).map((frame) => {
    try { return JSON.parse(frame); } catch (_) { return null; }
  }).filter(Boolean);
}

async function createReminder(text) {
  const framesBefore = cdp.webSocketFrames.length;
  await evaluate(`(() => {
    document.querySelector('#chat-input').value = ${JSON.stringify(text)};
    document.querySelector('#send-btn').click();
  })()`, inputCdp);
  await waitFor("document.querySelector('#chat-input').value === ''", '提醒訊息已從獨立浮窗送出', inputCdp);
  await waitFor("document.querySelector('#bubble-content').textContent.includes('已建立本機提醒')", '泡泡顯示提醒建立結果');
  const deadline = Date.now() + 5000;
  while (Date.now() < deadline) {
    const message = parsedFrames(framesBefore).find((item) => item.reminder_id && item.reminder_status === 'scheduled');
    if (message) return message.reminder_id;
    await sleep(100);
  }
  throw new Error('沒有捕捉到提醒建立的真實 WebSocket 回覆');
}

async function screenshot(name) {
  const shot = await cdp.send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: false });
  fs.writeFileSync(path.join(workDir, name), Buffer.from(shot.data, 'base64'));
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
  const health = await (await fetch(`http://127.0.0.1:${backendPort}/health`)).json();
  assert.strictEqual(health.llm.base_url, 'http://127.0.0.1:18434/v1');
  assert.strictEqual(health.onboarding_completed, true);

  const activeId = await createReminder('2 秒後提醒我桌面泡泡實測');
  await waitFor("document.querySelector('#bubble-content').textContent.includes('未連接外部日曆')", '時間到後人物泡泡顯示完整提醒', cdp, 15000);
  assert((await evaluate("document.querySelector('#bubble-content').textContent")).includes('桌面泡泡實測'));
  assert.strictEqual(await evaluate("document.querySelector('#input-box') === null"), true);
  const activeNotifications = parsedFrames().filter((item) => item.reminder_id === activeId && item.notification_id);
  assert.strictEqual(activeNotifications.length, 1, '主動提醒不應重複送到泡泡');
  await screenshot('active-reminder.png');

  const offlineId = await createReminder('2 秒後提醒我桌面離線補送');
  await stopElectron();
  await sleep(3000);
  await startElectron();
  await waitFor("document.querySelector('#bubble-content').textContent.includes('桌面離線補送')", '重開桌面後泡泡收到離線補送', cdp, 15000);
  await waitFor("document.querySelector('#bubble-content').textContent.includes('未連接外部日曆')", '離線補送完整顯示於人物泡泡', cdp, 15000);
  const offlineText = await evaluate("document.querySelector('#bubble-content').textContent");
  assert(offlineText.includes('這是 PIS 本機提醒，未連接外部日曆。'), '離線補送文字必須完整顯示');
  await screenshot('offline-reminder.png');

  await stopElectron();
  await backend.stop();
  await backend.start();
  await startElectron();
  await sleep(1800);
  const afterRestart = await evaluate("document.querySelector('#bubble-content').textContent");
  assert(!afterRestart.includes('設定的時間到了'), `重開後重複顯示提醒：${afterRestart}`);
  assert(!parsedFrames().some((item) => item.notification_id), '重開後捕捉到重複通知');
  await screenshot('after-restart.png');

  const dbProbe = `
import json, sqlite3, sys
db = sqlite3.connect(sys.argv[1])
print(json.dumps({
    "reminders": db.execute("SELECT COUNT(*) FROM reminders").fetchone()[0],
    "triggered": db.execute("SELECT COUNT(*) FROM reminders WHERE status = 'triggered'").fetchone()[0],
    "notifications": db.execute("SELECT COUNT(*) FROM notifications WHERE json_extract(payload_json, '$.reminder_id') IS NOT NULL").fetchone()[0],
    "delivered": db.execute("SELECT COUNT(*) FROM notifications WHERE status = 'delivered' AND json_extract(payload_json, '$.reminder_id') IS NOT NULL").fetchone()[0],
}))
`;
  const dbResult = JSON.parse(execFileSync(
    path.join(productRoot, '.venv', 'Scripts', 'python.exe'),
    ['-c', dbProbe, path.join(workDir, 'data', 'pis.db')],
    { encoding: 'utf8', windowsHide: true }
  ));
  assert.deepStrictEqual(dbResult, { reminders: 2, triggered: 2, notifications: 2, delivered: 2 });
  runtimeErrors.push(...cdp.errors, ...inputCdp.errors);
  assert.deepStrictEqual(runtimeErrors, [], '桌面與輸入浮窗有 JavaScript 例外');

  const result = {
    passed: true,
    isolatedBackendPort: backendPort,
    llmBaseUrl: health.llm.base_url,
    activeReminderShownInBubble: true,
    offlineReminderShownAfterReopen: true,
    duplicateNotificationsAfterRestart: 0,
    inputWindowRemainsIndependent: true,
    database: dbResult,
    runtimeErrors: 0,
    screenshots: ['active-reminder.png', 'offline-reminder.png', 'after-restart.png'],
  };
  fs.writeFileSync(path.join(workDir, 'result.json'), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
  console.log('E4 桌面實機：浮窗建立提醒、泡泡主動顯示、離線補送與重開不重複全部通過');
}

main().catch(async (error) => {
  console.error(error.stack || error);
  const diagnostics = {};
  try {
    if (cdp) {
      diagnostics.doll = await evaluate(`(async () => ({
        href: location.href,
        backend: await window.pis.getBackendStatus(),
        bubble: document.querySelector('#bubble-content').textContent,
        canvas: Boolean(document.querySelector('#doll-canvas')),
      }))()`);
      diagnostics.dollErrors = cdp.errors;
      diagnostics.consoleMessages = cdp.consoleMessages;
      diagnostics.createdWebSockets = cdp.createdWebSockets;
    }
    if (inputCdp) {
      diagnostics.input = await evaluate(`({
        value: document.querySelector('#chat-input').value,
        disabled: document.querySelector('#chat-input').disabled,
        sendDisabled: document.querySelector('#send-btn').disabled,
      })`, inputCdp);
      diagnostics.inputErrors = inputCdp.errors;
    }
    if (cdp) {
      diagnostics.connectionProbes = [];
      for (const host of ['127.0.0.1', 'localhost']) {
        diagnostics.connectionProbes.push(await evaluate(`new Promise((resolve) => {
          const url = 'ws://${host}:${backendPort}/chat';
          const socket = new WebSocket(url);
          const timer = setTimeout(() => {
            socket.close();
            resolve({ url, connected: false, reason: 'timeout' });
          }, 4000);
          socket.onopen = () => {
            clearTimeout(timer);
            socket.close();
            resolve({ url, connected: true });
          };
          socket.onerror = () => {
            clearTimeout(timer);
            resolve({ url, connected: false, reason: 'error' });
          };
        })`));
      }
    }
  } catch (diagnosticError) { diagnostics.diagnosticError = diagnosticError.message; }
  console.error('E4 diagnostics:', JSON.stringify(diagnostics, null, 2));
  process.exitCode = 1;
}).finally(stopAll);
