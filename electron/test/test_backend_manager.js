'use strict';

const assert = require('assert');
const { EventEmitter } = require('events');
const fs = require('fs');
const http = require('http');
const path = require('path');
const { BackendManager } = require('../backend-manager');

const tempRoot = path.join(__dirname, '.tmp-backend-manager');

function listen(handler) {
  return new Promise((resolve) => {
    const server = http.createServer(handler);
    server.listen(0, '127.0.0.1', () => resolve(server));
  });
}

function close(server) {
  return new Promise((resolve) => server.close(resolve));
}

function options(port, spawnImpl) {
  return {
    projectRoot: path.resolve(__dirname, '../..'),
    pythonPath: process.execPath,
    dbPath: path.join(tempRoot, 'data', 'test.db'),
    logDir: path.join(tempRoot, 'logs'),
    port,
    spawnImpl,
    startTimeoutMs: 1500,
    pollIntervalMs: 20,
  };
}

async function testReusesHealthyPis() {
  const server = listenHealth({ service: 'pis', status: 'ok' });
  const s = await server;
  const port = s.address().port;
  const manager = new BackendManager(options(port, () => {
    throw new Error('已有 PIS 時不得重複啟動後端');
  }));
  let readyStatus = null;
  manager.on('status', (status) => {
    if (status.status === 'ready') readyStatus = status;
  });
  const result = await manager.start();
  assert.strictEqual(result.reused, true);
  assert.strictEqual(manager.owned, false);
  assert.strictEqual(readyStatus.healthUrl, `http://127.0.0.1:${port}/health`);
  await manager.stop();
  await close(s);
}

function listenHealth(payload) {
  return listen((_request, response) => {
    response.writeHead(200, { 'Content-Type': 'application/json' });
    response.end(JSON.stringify(payload));
  });
}

async function testRejectsOtherService() {
  const s = await listenHealth({ service: 'another-app' });
  const manager = new BackendManager(options(s.address().port, () => {
    throw new Error('占用連接埠時不得啟動');
  }));
  await assert.rejects(manager.start(), /其他服務占用/);
  await close(s);
}

async function testStartsAndStopsOwnedBackend() {
  let server;
  let killCalled = false;
  const child = new EventEmitter();
  child.pid = 43210;
  const spawnImpl = (command, args) => {
    if (command === 'taskkill') {
      killCalled = true;
      assert.deepStrictEqual(args, ['/pid', '43210', '/T', '/F']);
      const killer = new EventEmitter();
      setImmediate(() => killer.emit('exit', 0));
      return killer;
    }
    return child;
  };

  // 先保留一個連接埠再關閉，讓管理員稍後使用同一連接埠。
  const reservation = await listen((_request, response) => response.end());
  const port = reservation.address().port;
  await close(reservation);
  const manager = new BackendManager(options(port, spawnImpl));
  setTimeout(() => {
    server = http.createServer((_request, response) => {
      response.writeHead(200, { 'Content-Type': 'application/json' });
      response.end(JSON.stringify({ service: 'pis', status: 'ok' }));
    });
    server.listen(port, '127.0.0.1');
  }, 30);
  const result = await manager.start();
  assert.strictEqual(result.reused, false);
  assert.strictEqual(manager.owned, true);
  await manager.stop();
  assert.strictEqual(manager.state, 'stopped');
  assert.strictEqual(manager.child, null);
  if (process.platform === 'win32') assert.strictEqual(killCalled, true);
  if (server) await close(server);
}

async function testReusesSlowHealthResponse() {
  const s = await listen((_request, response) => {
    setTimeout(() => {
      response.writeHead(200, { 'Content-Type': 'application/json' });
      response.end(JSON.stringify({ service: 'pis', status: 'ok' }));
    }, 1300);
  });
  const manager = new BackendManager(options(s.address().port, () => {
    throw new Error('慢速健康檢查不得造成重複啟動');
  }));
  const result = await manager.start();
  assert.strictEqual(result.reused, true);
  await manager.stop();
  await close(s);
}

function testPackagedRequiresBundledPython() {
  const manager = new BackendManager({
    ...options(8765, () => {}),
    resourcesPath: path.join(tempRoot, 'missing-resources'),
  });
  assert.throws(() => manager._resolvePython(), /正式版本缺少內建 Python/);
}

function testPackagedNeverUsesDevelopmentPython() {
  const resourcesPath = path.join(tempRoot, 'resources');
  const bundled = path.join(resourcesPath, 'python', 'python.exe');
  fs.mkdirSync(path.dirname(bundled), { recursive: true });
  fs.writeFileSync(bundled, 'test placeholder');
  const manager = new BackendManager({
    ...options(8765, () => {}),
    pythonPath: path.join(tempRoot, 'wrong-python.exe'),
    env: { PIS_PYTHON: path.join(tempRoot, 'also-wrong.exe') },
    resourcesPath,
  });
  assert.strictEqual(manager._resolvePython(), bundled, '正式版不得改用開發環境 Python');
}

async function main() {
  fs.rmSync(tempRoot, { recursive: true, force: true });
  testPackagedRequiresBundledPython();
  testPackagedNeverUsesDevelopmentPython();
  console.log('✅ 正式版只使用完整內建 Python，不依賴開發環境');
  await testReusesHealthyPis();
  console.log('✅ 重用已運行的健康 PIS，不重複啟動');
  await testReusesSlowHealthResponse();
  console.log('✅ 模型狀態檢查較慢時不會誤判或重複啟動');
  await testRejectsOtherService();
  console.log('✅ 明確拒絕占用連接埠的其他服務');
  await testStartsAndStopsOwnedBackend();
  console.log('✅ 自有後端完成啟動、健康檢查與程序樹清理');
  fs.rmSync(tempRoot, { recursive: true, force: true });
}

main().catch((error) => {
  fs.rmSync(tempRoot, { recursive: true, force: true });
  console.error(error);
  process.exit(1);
});
