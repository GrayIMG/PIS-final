'use strict';

const assert = require('assert');

async function evaluate(webSocket, expression) {
  const result = await webSocket.send('Runtime.evaluate', {
    expression,
    awaitPromise: true,
    returnByValue: true,
  });
  if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails));
  return result.result.value;
}

class Cdp {
  constructor(url) {
    this.url = url;
    this.nextId = 1;
    this.pending = new Map();
  }

  async connect() {
    this.socket = new WebSocket(this.url);
    await new Promise((resolve, reject) => {
      this.socket.addEventListener('open', resolve, { once: true });
      this.socket.addEventListener('error', reject, { once: true });
    });
    this.socket.addEventListener('message', (event) => {
      const message = JSON.parse(event.data);
      if (!message.id || !this.pending.has(message.id)) return;
      const { resolve, reject } = this.pending.get(message.id);
      this.pending.delete(message.id);
      if (message.error) reject(new Error(JSON.stringify(message.error)));
      else resolve(message.result);
    });
  }

  send(method, params) {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.socket.send(JSON.stringify({ id, method, params }));
    });
  }

  close() { this.socket.close(); }
}

async function main() {
  const debugPort = process.env.PIS_DEBUG_PORT || '9226';
  let health = null;
  const deadline = Date.now() + 40000;
  while (Date.now() < deadline) {
    try {
      health = await (await fetch('http://127.0.0.1:8765/health')).json();
      break;
    } catch (error) {
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
  }
  assert.ok(health, '後端未在 40 秒內提供健康檢查');
  assert.strictEqual(health.service, 'pis');
  assert.strictEqual(health.status, 'ok');
  assert.strictEqual(health.database.ready, true);
  assert.strictEqual(health.llm.base_url, 'http://127.0.0.1:18434/v1');
  assert.ok(!health.llm.base_url.includes('8642'));
  if (process.env.PIS_REQUIRE_LLM === '1') assert.strictEqual(health.llm.available, true);

  const pages = await (await fetch(`http://127.0.0.1:${debugPort}/json`)).json();
  const page = pages.find((item) => item.type === 'page');
  assert.ok(page, '找不到桌面 Renderer');
  const cdp = new Cdp(page.webSocketDebuggerUrl);
  await cdp.connect();
  const status = await evaluate(cdp, 'window.pis.getBackendStatus()');
  assert.strictEqual(status.status, 'ready');
  assert.strictEqual(status.health.llm.base_url, 'http://127.0.0.1:18434/v1');
  const chatResult = await evaluate(cdp, `new Promise((resolve) => {
    const socket = new WebSocket('ws://localhost:8765/chat');
    const timer = setTimeout(() => { socket.close(); resolve({ error: 'timeout' }); }, 5000);
    socket.onmessage = (event) => {
      const data = JSON.parse(event.data);
      if (data.type === 'system') {
        clearTimeout(timer);
        socket.close();
        resolve({ content: data.content });
      }
    };
    socket.onerror = () => { clearTimeout(timer); resolve({ error: 'websocket error', state: socket.readyState }); };
    socket.onclose = (event) => {
      if (!event.wasClean) resolve({ error: 'websocket close', code: event.code, reason: event.reason });
    };
  })`);
  console.log('Renderer chat diagnostics:', chatResult);
  assert.ok(chatResult && chatResult.content && chatResult.content.includes('PIS 已就緒'));
  cdp.close();
  console.log(JSON.stringify({ health, rendererStatus: status.status, chatReady: chatResult.content }, null, 2));
  console.log('E1 smoke: 單一啟動、直連 LLAMACPP、健康檢查與桌面聊天連線通過');
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
