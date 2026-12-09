/* 以實際 doll-canvas.js / doll.js 驗證 PNG 載入與 Pose to Pose 狀態連動。 */
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

class Element {
  constructor(tag = 'div') {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.dataset = {};
    this.style = {};
    this.offsetLeft = 0;
    this.offsetTop = 0;
    this._attributes = {};
    this._listeners = {};
    const classes = new Set();
    this.classList = {
      add: (...names) => names.forEach((name) => classes.add(name)),
      remove: (...names) => names.forEach((name) => classes.delete(name)),
      contains: (name) => classes.has(name),
      toggle: (name, force) => {
        if (force === undefined) {
          if (classes.has(name)) classes.delete(name); else classes.add(name);
        } else if (force) classes.add(name); else classes.delete(name);
      },
    };
  }
  addEventListener(type, handler) {
    (this._listeners[type] ||= []).push(handler);
  }
  setAttribute(name, value) { this._attributes[name] = String(value); }
}

class MockImage {
  constructor() {
    this.complete = true;
    this.naturalWidth = 1024;
    this.naturalHeight = 1600;
  }
  set src(value) {
    this._src = value;
    if (this.onload) this.onload();
  }
  get src() { return this._src; }
}

function assert(condition, message) {
  if (!condition) throw new Error(message || '斷言失敗');
}

function settle() {
  return new Promise((resolve) => setImmediate(resolve));
}

function createDoll() {
  const elements = Object.fromEntries([
    'doll-container', 'doll-canvas', 'status-indicator', 'role-panel', 'role-switch-btn',
  ].map((id) => [id, new Element(id === 'doll-canvas' ? 'canvas' : 'div')]));
  const drawn = [];
  const context2d = {
    canvas: elements['doll-canvas'],
    clearRect() {},
    drawImage(img) { drawn.push(img.src); },
  };
  elements['doll-canvas'].width = 280;
  elements['doll-canvas'].height = 380;
  elements['doll-canvas'].getContext = () => context2d;

  const document = {
    getElementById: (id) => elements[id] || null,
    querySelectorAll: () => [],
    addEventListener: () => {},
  };
  const timers = [];
  const context = {
    console,
    document,
    Image: MockImage,
    requestAnimationFrame: () => 1,
    cancelAnimationFrame: () => {},
    setTimeout: (handler) => { timers.push(handler); return timers.length; },
    clearTimeout: () => {},
  };
  context.window = context;
  context.pis = {
    getStore: () => Promise.resolve({ role: 'butler-male' }),
    switchRole: () => {},
    updateHitRegionPosition: () => {},
  };
  vm.createContext(context);
  const root = path.resolve(__dirname, '..', 'renderer', 'components');
  vm.runInContext(fs.readFileSync(path.join(root, 'doll-canvas.js'), 'utf8'), context);
  vm.runInContext(fs.readFileSync(path.join(root, 'doll.js'), 'utf8'), context);
  return { context, elements, drawn, timers };
}

async function readyDoll() {
  const setup = createDoll();
  setup.doll = new setup.context.Doll();
  setup.doll.init();
  await settle();
  return setup;
}

const tests = [];
function test(name, fn) { tests.push({ name, fn }); }

test('初始化後實際顯示男管家 idle PNG', async () => {
  const { drawn } = await readyDoll();
  assert(drawn.length > 0, '初始化沒有 drawImage，角色會空白');
  assert(drawn.at(-1).includes('butler-male-idle.png'), `初始圖檔錯誤：${drawn.at(-1)}`);
});

test('render 直接切換到真正的 thinking 姿勢', async () => {
  const { doll, drawn } = await readyDoll();
  doll.render('thinking');
  assert(doll.currentExpression === 'thinking');
  assert(drawn.at(-1).includes('butler-male-thinking.png'), `姿勢圖檔錯誤：${drawn.at(-1)}`);
});

test('PIS 狀態會切換到對應姿勢', async () => {
  const { doll, drawn } = await readyDoll();
  const expected = {
    listening: 'listening',
    speaking: 'talking',
    thinking: 'thinking',
    waiting: 'listening',
    working: 'working',
    resting: 'sleepy',
    alert: 'alert',
    error: 'concerned',
    idle: 'idle',
  };
  for (const [status, pose] of Object.entries(expected)) {
    doll.setStatus(status);
    assert(doll.currentExpression === pose, `${status} 應切換到 ${pose}，實際為 ${doll.currentExpression}`);
    assert(drawn.at(-1).includes(`butler-male-${pose}.png`), `${status} 沒有繪製 ${pose}`);
  }
});

test('切換女管家後沿用目前姿勢並使用女性圖檔', async () => {
  const { doll, drawn } = await readyDoll();
  doll.render('listening');
  doll.switchRole('butler-female');
  assert(doll.currentRole === 'butler-female');
  assert(drawn.at(-1).includes('butler-female-listening.png'), `角色切換圖檔錯誤：${drawn.at(-1)}`);
});

test('重複選擇相同角色不重繪，避免姿勢閃爍', async () => {
  const { doll, drawn } = await readyDoll();
  doll.switchRole('butler-female');
  const drawCount = drawn.length;
  doll.switchRole('butler-female');
  assert(drawn.length === drawCount, '相同角色不得重複繪製造成閃爍');
});

test('兩位角色的 32 種姿勢都能實際繪製對應 PNG', async () => {
  const { doll, drawn } = await readyDoll();
  const poses = [
    'idle', 'talking', 'listening', 'thinking', 'happy', 'surprised',
    'alert', 'concerned', 'greeting', 'bowing', 'serving', 'presenting',
    'sleepy', 'working', 'wink', 'apologetic',
  ];
  for (const role of ['butler-male', 'butler-female']) {
    doll.switchRole(role);
    for (const pose of poses) {
      doll.render(pose);
      assert(
        drawn.at(-1).includes(`${role}-${pose}.png`),
        `${role} 的 ${pose} 繪製了錯誤圖檔：${drawn.at(-1)}`,
      );
    }
  }
});

test('wave 只切換 greeting／idle，不叠加整張圖片震動', async () => {
  const { doll, elements, timers } = await readyDoll();
  doll.wave();
  assert(doll.currentExpression === 'greeting', `wave 應顯示 greeting，實際為 ${doll.currentExpression}`);
  assert(!elements['doll-canvas'].classList.contains('wave-animation'), '不得再使用整張圖片搖擺');
  assert(timers.length > 0, 'wave 應安排回到 idle');
  timers.pop()();
  assert(doll.currentExpression === 'idle');
});

(async () => {
  let passed = 0;
  let failed = 0;
  for (const { name, fn } of tests) {
    try {
      await fn();
      passed++;
      console.log(`✅ ${name}`);
    } catch (error) {
      failed++;
      console.error(`❌ ${name}: ${error.message}`);
    }
  }
  console.log(`doll runtime: ${passed} 通過 / ${failed} 失敗`);
  if (failed) process.exitCode = 1;
})();
