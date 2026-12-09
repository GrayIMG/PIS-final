/* 實機冒煙測試：先以 --remote-debugging-port=9225 啟動 Electron。 */
'use strict';

const assert = require('assert');

const endpoint = process.env.PIS_ELECTRON_CDP || 'http://127.0.0.1:9225';

async function getPage() {
  const pages = await (await fetch(`${endpoint}/json`)).json();
  const page = pages.find((item) => item.title === 'PIS 桌面玩偶' && item.type === 'page');
  assert(page, '找不到正在運行的 PIS 桌面玩偶頁面');
  return page;
}

async function main() {
  const page = await getPage();
  const socket = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true });
    socket.addEventListener('error', reject, { once: true });
  });

  let nextId = 0;
  const pending = new Map();
  const runtimeErrors = [];
  socket.addEventListener('message', (event) => {
    const message = JSON.parse(event.data);
    if (message.id) {
      const request = pending.get(message.id);
      if (!request) return;
      pending.delete(message.id);
      if (message.error) request.reject(new Error(JSON.stringify(message.error)));
      else request.resolve(message.result);
    } else if (message.method === 'Runtime.exceptionThrown') {
      runtimeErrors.push(message.params.exceptionDetails);
    }
  });

  function cdp(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = ++nextId;
      pending.set(id, { resolve, reject });
      socket.send(JSON.stringify({ id, method, params }));
    });
  }

  async function evaluate(expression) {
    const response = await cdp('Runtime.evaluate', {
      expression,
      returnByValue: true,
      awaitPromise: true,
    });
    if (response.exceptionDetails) {
      throw new Error(JSON.stringify(response.exceptionDetails));
    }
    return response.result.value;
  }

  await cdp('Runtime.enable');
  await cdp('Page.enable');
  await cdp('Page.reload', { ignoreCache: true });
  await new Promise((resolve) => setTimeout(resolve, 1500));
  const initial = await evaluate(`(() => {
    const canvas = document.getElementById('doll-canvas');
    const ctx = canvas.getContext('2d');
    const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    let alphaPixels = 0;
    for (let i = 3; i < pixels.length; i += 4) if (pixels[i] > 0) alphaPixels++;
    window.__pisSmokeInspect = () => {
      const data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
      let count = 0;
      let hash = 2166136261;
      let minX = canvas.width;
      let minY = canvas.height;
      let maxX = -1;
      let maxY = -1;
      for (let p = 0; p < data.length; p += 4) {
        if (data[p + 3] === 0) continue;
        const pixel = p / 4;
        const x = pixel % canvas.width;
        const y = Math.floor(pixel / canvas.width);
        count++;
        minX = Math.min(minX, x);
        minY = Math.min(minY, y);
        maxX = Math.max(maxX, x);
        maxY = Math.max(maxY, y);
        hash = Math.imul(hash ^ data[p] ^ data[p + 1] ^ data[p + 2] ^ data[p + 3], 16777619);
      }
      return { count, hash: hash >>> 0, bounds: [minX, minY, maxX, maxY] };
    };
    window.__pisSmokeOriginalRole = document.getElementById('doll-container').dataset.role;
    window.__pisSmokeOriginalSwitch = Doll.prototype.switchRole;
    window.__pisSmokeSwitchCalls = 0;
    Doll.prototype.switchRole = function (...args) {
      window.__pisSmokeSwitchCalls++;
      window.__pisSmokeDoll = this;
      return window.__pisSmokeOriginalSwitch.apply(this, args);
    };
    const otherRole = window.__pisSmokeOriginalRole === 'butler-male' ? 'butler-female' : 'butler-male';
    document.querySelector('.role-option[data-role="' + otherRole + '"]').click();
    return {
      innerWidth,
      innerHeight,
      canvasWidth: canvas.width,
      canvasHeight: canvas.height,
      alphaPixels,
      imagesLoaded: butlerCanvas.areImagesLoaded(),
      capturedDoll: Boolean(window.__pisSmokeDoll),
    };
  })()`);

  assert(initial.innerWidth >= 280, '實機視窗寬度不足，會裁切人物');
  assert(initial.innerHeight >= 380, '實機視窗高度不足，會裁切人物');
  assert.strictEqual(initial.canvasWidth, 280);
  assert.strictEqual(initial.canvasHeight, 380);
  assert(initial.alphaPixels > 1000, '初始角色 Canvas 幾乎空白');
  assert(initial.imagesLoaded, '32 張角色圖片沒有全部成功載入');
  assert(initial.capturedDoll, '無法由實際角色切換取得 Doll 實例');

  const report = await evaluate(`(() => {
    const doll = window.__pisSmokeDoll;
    const results = [];
    for (const role of ['butler-male', 'butler-female']) {
      document.querySelector('.role-option[data-role="' + role + '"]').click();
      for (const pose of butlerCanvas.poseNames) {
        doll.render(pose);
        results.push({ role, pose, expression: doll.currentExpression, ...window.__pisSmokeInspect() });
      }
    }
    const expected = {
      idle: 'idle', listening: 'listening', waiting: 'listening', speaking: 'talking',
      thinking: 'thinking', working: 'working', resting: 'sleepy', alert: 'alert', error: 'concerned',
    };
    const statuses = [];
    for (const [status, pose] of Object.entries(expected)) {
      doll.setStatus(status);
      statuses.push({ status, pose, actual: doll.currentExpression });
    }
    return { poses: results, statuses };
  })()`);

  await new Promise((resolve) => setTimeout(resolve, 350));
  const roleSwitchCalls = await evaluate('window.__pisSmokeSwitchCalls');
  assert.strictEqual(roleSwitchCalls, 3, '角色切換被通知回送重複觸發，會造成閃爍');
  assert.strictEqual(report.poses.length, 32);
  for (const item of report.poses) {
    assert.strictEqual(item.expression, item.pose);
    assert(item.count > 1000, `${item.role}/${item.pose} 幾乎空白`);
    assert(item.bounds[0] >= 0 && item.bounds[1] >= 0, `${item.role}/${item.pose} 超出左上方界線`);
    assert(item.bounds[2] < 280 && item.bounds[3] < 380, `${item.role}/${item.pose} 超出 Canvas 界線`);
  }
  for (const role of ['butler-male', 'butler-female']) {
    const hashes = report.poses.filter((item) => item.role === role).map((item) => item.hash);
    assert.strictEqual(new Set(hashes).size, 16, `${role} 有姿勢實際繪製成相同畫面`);
  }
  for (const item of report.statuses) {
    assert.strictEqual(item.actual, item.pose, `${item.status} 的實機姿勢錯誤`);
  }

  await evaluate(`(() => {
    const doll = window.__pisSmokeDoll;
    doll.setStatus('idle');
    document.querySelector('.role-option[data-role="' + window.__pisSmokeOriginalRole + '"]').click();
    Doll.prototype.switchRole = window.__pisSmokeOriginalSwitch;
    delete window.__pisSmokeInspect;
    delete window.__pisSmokeOriginalRole;
    delete window.__pisSmokeOriginalSwitch;
    delete window.__pisSmokeDoll;
    return true;
  })()`);
  assert.deepStrictEqual(runtimeErrors, [], '實機运行時發生 JavaScript 例外');
  socket.close();
  console.log(JSON.stringify({ initial, verifiedPoses: 32, verifiedStatuses: 9, runtimeErrors: 0 }, null, 2));
  console.log('electron smoke: 實機顯示、32 種姿勢與 9 種狀態全部通過');
}

main().catch((error) => {
  console.error(error.stack || error);
  process.exit(1);
});
