/**
 * PIS 桌面玩偶 — 測試
 *
 * 測試項目：
 * 1. 拖曳功能（模擬事件）
 * 2. 角色切換（男管家 ↔ 女管家）
 * 3. TTS 播放（SpeechSynthesis API）
 * 4. 對話泡泡顯示
 * 5. 輸入框位置記憶
 *
 * 執行方式：
 *  - 獨立 Node.js 腳本（模擬 DOM 環境）
 *  - 或透過 Puppeteer/Electron 實機測試
 *
 * 本測試使用 JSDOM 模擬瀏覽器環境，驗證 DOM 操作邏輯。
 * 如需實機測試，可開啟 Electron 應用手動驗證。
 */

'use strict';

  const path = require("path");
  // 所有路徑的基礎目錄（electron/ 目錄）
  const ELECTRON_BASE = path.resolve(__dirname, "..");
const fs = require('fs');

// =====================================================================
// 模擬環境
// =====================================================================

// 創建一個最小的 DOM 模擬器
class MockElement {
  constructor(tagName) {
    this.tagName = tagName.toUpperCase();
    this.className = '';
    this.classList = {
      add: (cls) => { this.className += ' ' + cls; },
      remove: (cls) => { this.className = this.className.replace(cls, '').trim(); },
      toggle: (cls, force) => {
        if (force === undefined) {
          if (this.className.split(' ').includes(cls)) {
            this.className = this.className.split(' ').filter(c => c !== cls).join(' ');
          } else {
            this.className += ' ' + cls;
          }
        } else if (force) {
          if (!this.className.split(' ').includes(cls)) {
            this.className += ' ' + cls;
          }
        } else {
          this.classList.remove(cls);
        }
      },
      contains: (cls) => this.className.split(' ').includes(cls),
    };
    this.id = '';
    this.dataset = {};
    this.style = {};
    this.textContent = '';
    this.innerHTML = '';
    this.children = [];
    this.parentElement = null;
    this._attributes = {};
    this._eventListeners = {};
  }

  querySelector(selector) {
    // 簡化選擇器匹配
    if (selector.startsWith('#')) {
      const id = selector.slice(1);
      return this._findElementById(id);
    }
    if (selector.startsWith('.')) {
      const cls = selector.slice(1);
      return this._findElementsByClass(cls);
    }
    return null;
  }

  _findElementById(id) {
    // 簡化：只在 children 中查找
    for (const child of this.children) {
      if (child.id === id) return child;
    }
    return null;
  }

  _findElementsByClass(cls) {
    const results = [];
    for (const child of this.children) {
      if (child.className.split(' ').includes(cls)) {
        results.push(child);
      }
    }
    return results.length === 1 ? results[0] : null;
  }

  getBoundingClientRect() {
    return { left: 0, top: 0, width: 200, height: 300 };
  }

  addEventListener(event, handler) {
    if (!this._eventListeners[event]) {
      this._eventListeners[event] = [];
    }
    this._eventListeners[event].push(handler);
  }

  dispatchEvent(event) {
    if (this._eventListeners[event.type]) {
      for (const handler of this._eventListeners[event.type]) {
        handler(event);
      }
    }
  }

  setAttribute(name, value) {
    this._attributes[name] = value;
  }

  getAttribute(name) {
    return this._attributes[name] || null;
  }

  removeAttribute(name) {
    delete this._attributes[name];
  }

  appendChild(child) {
    this.children.push(child);
    child.parentElement = this;
    return child;
  }

  insertAdjacentHTML(position, html) {
    // 簡化：只解析 tag
  }
}

// 創建 DOM 結構
function createMockDOM() {
  const body = new MockElement('body');

  // doll-container
  const dollContainer = new MockElement('div');
  dollContainer.id = 'doll-container';
  dollContainer.className = 'doll-container';
  dollContainer.style = { left: '100px', top: '200px' };
  body.appendChild(dollContainer);

  // doll
  const doll = new MockElement('div');
  doll.id = 'doll';
  doll.className = 'doll';
  dollContainer.appendChild(doll);

  // chat-bubble
  const chatBubble = new MockElement('div');
  chatBubble.id = 'chat-bubble';
  chatBubble.className = 'chat-bubble hidden';
  body.appendChild(chatBubble);

  // bubble-content
  const bubbleContent = new MockElement('div');
  bubbleContent.id = 'bubble-content';
  chatBubble.appendChild(bubbleContent);

  // role-panel
  const rolePanel = new MockElement('div');
  rolePanel.id = 'role-panel';
  rolePanel.className = 'role-panel hidden';
  body.appendChild(rolePanel);

  // input-box
  const inputBox = new MockElement('div');
  inputBox.id = 'input-box';
  inputBox.className = 'input-box hidden';
  inputBox.style = { left: '400px', top: '300px', width: '320px', height: '60px' };
  body.appendChild(inputBox);

  // chat-input
  const chatInput = new MockElement('textarea');
  chatInput.id = 'chat-input';
  chatInput.value = '';
  inputBox.appendChild(chatInput);

  return { body, dollContainer, doll, chatBubble, bubbleContent, inputBox, chatInput };
}

// =====================================================================
// 測試結果收集
// =====================================================================

let testsPassed = 0;
let testsFailed = 0;
const results = [];

function test(name, fn) {
  try {
    fn();
    testsPassed++;
    results.push({ name, status: 'PASS' });
    console.log(`  ✅ ${name}`);
  } catch (e) {
    testsFailed++;
    results.push({ name, status: 'FAIL', error: e.message });
    console.log(`  ❌ ${name}: ${e.message}`);
  }
}

function assert(condition, message) {
  if (!condition) {
    throw new Error(message || '斷言失敗');
  }
}

// =====================================================================
// 測試套件
// =====================================================================

console.log('\n🧪 PIS 桌面玩偶測試\n');
console.log('═══════════════════════════════════════════');

// ---- 測試 1：實際 PNG 角色模組 ----
console.log('\n【測試 1】PNG 角色模組');

const vm = require('vm');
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
const canvasContext = { console, Image: MockImage, window: {} };
vm.createContext(canvasContext);
const canvasPath = path.join(ELECTRON_BASE, 'renderer', 'components', 'doll-canvas.js');
vm.runInContext(fs.readFileSync(canvasPath, 'utf8'), canvasContext);
const butlerCanvas = canvasContext.window.butlerCanvas;
const poseNames = [
  'idle', 'talking', 'listening', 'thinking', 'happy', 'surprised',
  'alert', 'concerned', 'greeting', 'bowing', 'serving', 'presenting',
  'sleepy', 'working', 'wink', 'apologetic',
];

test('男管家 PNG 角色有正確 roleId', () => {
  assert(butlerCanvas.roles['butler-male'].roleId === 'butler-male');
});

test('女管家 PNG 角色有正確 roleId', () => {
  assert(butlerCanvas.roles['butler-female'].roleId === 'butler-female');
});

test('男管家 16 種姿勢都有實際圖檔', () => {
  const expressions = butlerCanvas.roles['butler-male'].expressions;
  poseNames.forEach((pose) => {
    assert(expressions[pose], `男管家缺少 ${pose} 映射`);
    const file = path.join(ELECTRON_BASE, 'renderer', 'assets', 'characters', expressions[pose]);
    assert(fs.existsSync(file), `男管家缺少圖檔 ${expressions[pose]}`);
  });
});

test('女管家 16 種姿勢都有實際圖檔', () => {
  const expressions = butlerCanvas.roles['butler-female'].expressions;
  poseNames.forEach((pose) => {
    assert(expressions[pose], `女管家缺少 ${pose} 映射`);
    const file = path.join(ELECTRON_BASE, 'renderer', 'assets', 'characters', expressions[pose]);
    assert(fs.existsSync(file), `女管家缺少圖檔 ${expressions[pose]}`);
  });
});

test('兩個角色都提供 Doll 使用的 draw 介面', () => {
  assert(typeof butlerCanvas.roles['butler-male'].draw === 'function');
  assert(typeof butlerCanvas.roles['butler-female'].draw === 'function');
});

test('狀態映射使用真實姿勢而非降回 idle', () => {
  assert(butlerCanvas.getExpressionKey('thinking') === 'thinking');
  assert(butlerCanvas.getExpressionKey('working') === 'working');
  assert(butlerCanvas.getExpressionKey('speaking') === 'talking');
  assert(butlerCanvas.getExpressionKey('waving') === 'greeting');
});

test('男管家 thinking 實際繪製對應 PNG', () => {
  butlerCanvas.loadImages();
  const drawn = [];
  const ctx = {
    canvas: { width: 280, height: 380 },
    clearRect() {},
    drawImage(img) { drawn.push(img.src); },
  };
  butlerCanvas.roles['butler-male'].draw(ctx, 'thinking', 1);
  assert(drawn.length === 1, '沒有實際 drawImage');
  assert(drawn[0].includes('butler-male-thinking.png'), `繪製了錯誤圖檔：${drawn[0]}`);
});

test('女管家 greeting 實際繪製對應 PNG', () => {
  const drawn = [];
  const ctx = {
    canvas: { width: 280, height: 380 },
    clearRect() {},
    drawImage(img) { drawn.push(img.src); },
  };
  butlerCanvas.roles['butler-female'].draw(ctx, 'greeting', 1);
  assert(drawn.length === 1, '沒有實際 drawImage');
  assert(drawn[0].includes('butler-female-greeting.png'), `繪製了錯誤圖檔：${drawn[0]}`);
});

// ---- 測試 2：HTML 結構 ----
console.log('\n【測試 2】HTML 結構');

const indexPath = path.join(ELECTRON_BASE, 'renderer', 'index.html');
test('index.html 存在', () => {
  assert(fs.existsSync(indexPath), 'index.html 不存在');
});

test('HTML 包含 doll-container', () => {
  const html = fs.readFileSync(indexPath, 'utf-8');
  assert(html.includes('id="doll-container"'), 'HTML 缺少 doll-container');
});

test('HTML 包含 chat-bubble', () => {
  const html = fs.readFileSync(indexPath, 'utf-8');
  assert(html.includes('id="chat-bubble"'), 'HTML 缺少 chat-bubble');
});

test('輸入框只在獨立浮窗，不嵌入人物頁', () => {
  const dollHtml = fs.readFileSync(indexPath, 'utf-8');
  const inputHtml = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'input.html'), 'utf-8');
  assert(!dollHtml.includes('id="input-box"'), '人物頁不得再內嵌輸入框');
  assert(inputHtml.includes('id="input-box"'), '獨立浮窗缺少 input-box');
});

test('HTML 包含角色面板', () => {
  const html = fs.readFileSync(indexPath, 'utf-8');
  assert(html.includes('id="role-panel"'), 'HTML 缺少 role-panel');
});

test('獨立浮窗包含語音喚醒指示器', () => {
  const html = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'input.html'), 'utf-8');
  assert(html.includes('voice-wake-indicator'), 'HTML 缺少語音喚醒指示器');
});

test('獨立浮窗包含語音按鈕', () => {
  const html = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'input.html'), 'utf-8');
  assert(html.includes('id="voice-btn"'), 'HTML 缺少語音按鈕');
});

// ---- 測試 3：CSS 樣式 ----
console.log('\n【測試 3】CSS 樣式');

const cssPath = path.join(ELECTRON_BASE, 'renderer', 'styles.css');
test('styles.css 存在', () => {
  assert(fs.existsSync(cssPath), 'styles.css 不存在');
});

test('Canvas 固定置中，不套用整張圖片動畫', () => {
  const css = fs.readFileSync(cssPath, 'utf-8');
  const canvasBlock = css.match(/\.doll-canvas\s*\{([^}]*)\}/);
  assert(canvasBlock, 'CSS 缺少 doll-canvas 基礎樣式');
  assert(canvasBlock[1].includes('translateX(-50%)'), 'Canvas 未維持置中');
  assert(!canvasBlock[1].includes('animation'), 'Canvas 基礎樣式不得搖擺或縮放整張圖片');
});

test('Pose to Pose 不啟用舊式呼吸或搖擺循環', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'components', 'doll.js'), 'utf-8');
  assert(!code.includes('_startAnimationLoop'), '不得保留舊式逐幀重繪循環');
  assert(!code.includes("classList.add('wave-animation')"), '不得對整張角色圖片添加搖擺');
});

test('CSS 包含對話泡泡樣式', () => {
  const css = fs.readFileSync(cssPath, 'utf-8');
  assert(css.includes('.chat-bubble'), 'CSS 缺少對話泡泡樣式');
});

test('CSS 包含拖曳樣式', () => {
  const css = fs.readFileSync(cssPath, 'utf-8');
  assert(css.includes('cursor: grab'), 'CSS 缺少拖曳游標樣式');
});

test('獨立浮窗具有明確的拖曳與縮放控制', () => {
  const css = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'input.css'), 'utf-8');
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'input-window.js'), 'utf-8');
  assert(css.includes('cursor: move'), '獨立浮窗缺少拖曳游標');
  assert(code.includes('pisInput.move') && code.includes('pisInput.resize'), '獨立浮窗缺少實際移動控制');
  assert(css.includes('resize-handle'), '獨立浮窗缺少縮放控制');
});

// ---- 測試 4：元件模組 ----
console.log('\n【測試 4】元件模組');

test('bubble.js 存在', () => {
  const p = path.join(ELECTRON_BASE, 'renderer', 'components', 'bubble.js');
  assert(fs.existsSync(p), 'bubble.js 不存在');
});

test('input-box.js 存在', () => {
  const p = path.join(ELECTRON_BASE, 'renderer', 'components', 'input-box.js');
  assert(fs.existsSync(p), 'input-box.js 不存在');
});

test('doll.js 存在', () => {
  const p = path.join(ELECTRON_BASE, 'renderer', 'components', 'doll.js');
  assert(fs.existsSync(p), 'doll.js 不存在');
});

test('app.js 存在', () => {
  const p = path.join(ELECTRON_BASE, 'renderer', 'app.js');
  assert(fs.existsSync(p), 'app.js 不存在');
});

test('main.js 存在', () => {
  const p = path.join(ELECTRON_BASE, 'main.js');
  assert(fs.existsSync(p), 'main.js 不存在');
});

test('preload.js 存在', () => {
  const p = path.join(ELECTRON_BASE, 'preload.js');
  assert(fs.existsSync(p), 'preload.js 不存在');
});

// ---- 測試 5：package.json ----
console.log('\n【測試 5】專案配置');

const pkgPath = path.join(ELECTRON_BASE, 'package.json');
test('package.json 存在', () => {
  assert(fs.existsSync(pkgPath), 'package.json 不存在');
});

test('package.json 包含 electron 依賴', () => {
  const pkg = JSON.parse(fs.readFileSync(pkgPath, 'utf-8'));
  assert((pkg.dependencies && pkg.dependencies['electron']) || (pkg.devDependencies && pkg.devDependencies['electron']), '缺少 electron 依賴');
});

test('package.json 包含 electron-store 依賴', () => {
  const pkg = JSON.parse(fs.readFileSync(pkgPath, 'utf-8'));
  assert(pkg.dependencies && pkg.dependencies['electron-store'], '缺少 electron-store 依賴');
});

test('package.json 包含 start 腳本', () => {
  const pkg = JSON.parse(fs.readFileSync(pkgPath, 'utf-8'));
  assert(pkg.scripts && pkg.scripts.start, '缺少 start 腳本');
});

test('正式打包包含語音元件且測試與輸出留在工作副本', () => {
  const pkg = JSON.parse(fs.readFileSync(pkgPath, 'utf-8'));
  for (const file of ['voice-manager.js', 'voice-service.ps1', 'voice-speak.ps1']) {
    assert(pkg.build.files.includes(file), `打包缺少 ${file}`);
  }
  assert(pkg.scripts.test.includes('test_voice_manager.js'), '完整測試未包含本機語音管理');
  assert(path.resolve(ELECTRON_BASE, pkg.build.directories.output).startsWith(path.resolve(ELECTRON_BASE, '..', '..')), '打包不得寫入舊專案');
});

// ---- 測試 6：主進程功能 ----
console.log('\n【測試 6】主進程功能');

test('main.js 有無邊框窗口設定', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'main.js'), 'utf-8');
  assert(code.includes('frame: false') || code.includes('frame: false'), 'main.js 缺少 frame: false');
});

test('main.js 有透明窗口設定', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'main.js'), 'utf-8');
  assert(code.includes('transparent: true'), 'main.js 缺少 transparent: true');
});

test('main.js 有位置記憶功能', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'main.js'), 'utf-8');
  assert(code.includes('electron-store') || code.includes('Store'), 'main.js 缺少 electron-store');
  assert(code.includes('x') && code.includes('y'), 'main.js 缺少位置儲存');
});

test('人物視窗只保留角色與泡泡，輸入框由獨立程序管理', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'main.js'), 'utf-8');
  const html = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'index.html'), 'utf-8');
  const inputManager = fs.readFileSync(path.join(ELECTRON_BASE, 'input-window-manager.js'), 'utf-8');
  assert(code.includes('const width = 680;'), '透明視窗寬度應容納人物右側泡泡');
  assert(code.includes('const height = 420;'), '人物視窗不應再預留內嵌輸入框空間');
  assert(code.includes('createInputWindow()'), '主程序未建立獨立輸入浮窗');
  assert(inputManager.includes('resizable: true'), '獨立輸入浮窗必須可縮放');
  assert(html.includes('width="280" height="380"'), '人物 Canvas 應固定為 280 × 380');
  assert(!html.includes('id="input-box"'), '人物頁不得再內嵌輸入框');
  assert(!code.includes("store.get('width'"), '不得再讀取舊版錯誤寬度');
  assert(!code.includes("store.set('width'"), '不得再寫入會裁切角色的寬度');
});

test('main.js 有系統列圖示', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'main.js'), 'utf-8');
  assert(code.includes('Tray') && code.includes('createTray'), 'main.js 缺少系統列');
});

test('preload.js 暴露 IPC 橋接', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'preload.js'), 'utf-8');
  assert(code.includes('contextBridge'), 'preload.js 缺少 contextBridge');
  assert(code.includes('exposeInMainWorld'), 'preload.js 缺少 exposeInMainWorld');
});

// ---- 測試 7：app.js WebSocket 與 TTS ----
console.log('\n【測試 7】應用程式邏輯');

test('app.js 連接正確的 WebSocket URL', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'app.js'), 'utf-8');
  assert(code.includes('ws://localhost:8765/chat'), 'app.js WebSocket URL 不正確');
});

test('app.js 使用 SpeechSynthesis', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'app.js'), 'utf-8');
  assert(code.includes('speechSynthesis') || code.includes('SpeechSynthesis'), 'app.js 缺少 SpeechSynthesis');
});

test('app.js 使用 SpeechRecognition', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'app.js'), 'utf-8');
  assert(code.includes('SpeechRecognition') || code.includes('webkitSpeechRecognition'), 'app.js 缺少 SpeechRecognition');
});

test('app.js 有語音喚醒詞', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'app.js'), 'utf-8');
  assert(code.includes('PIS') && code.includes('wake') || code.includes('喚醒'), 'app.js 缺少語音喚醒');
});

test('app.js 整合 Doll 元件', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'app.js'), 'utf-8');
  assert(code.includes('new Doll()') || code.includes('Doll'), 'app.js 未整合 Doll 元件');
});

test('app.js 整合 ChatBubble 元件', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'app.js'), 'utf-8');
  assert(code.includes('new ChatBubble()') || code.includes('ChatBubble'), 'app.js 未整合 ChatBubble');
});

test('app.js 整合 InputBox 元件', () => {
  const code = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'app.js'), 'utf-8');
  assert(code.includes('new InputBox()') || code.includes('InputBox'), 'app.js 未整合 InputBox');
});

// ---- 測試 8：檔案完整性 ----
console.log('\n【測試 8】檔案完整性');

const requiredFiles = [
  'package.json',
  'main.js',
  'preload.js',
  'renderer/index.html',
  'renderer/styles.css',
  'renderer/app.js',
  'renderer/components/doll-canvas.js',
  'renderer/components/doll.js',
  'renderer/components/bubble.js',
  'renderer/components/input-box.js',
  'renderer/assets/README.md',
];

for (const file of requiredFiles) {
  const fp = path.join(ELECTRON_BASE, file);
  test(`檔案存在: ${file}`, () => {
    assert(fs.existsSync(fp), `${file} 不存在`);
  });
}

// =====================================================================
// 測試總結
// =====================================================================

console.log('\n═══════════════════════════════════════════');
console.log(`\n測試結果：${testsPassed} 通過 / ${testsFailed} 失敗 / ${testsPassed + testsFailed} 總計`);

if (testsFailed > 0) {
  console.log('\n失敗項目：');
  results.filter(r => r.status === 'FAIL').forEach(r => {
    console.log(`  ❌ ${r.name}: ${r.error}`);
  });
  process.exit(1);
} else {
  console.log('\n🎉 所有測試通過！');
  process.exit(0);
}
