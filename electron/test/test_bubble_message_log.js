/** 直接測試 bubble.js 的完整功能（含對話紀錄）*/
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ELECTRON_BASE = path.resolve(__dirname, '..');
let passed = 0;
let failed = 0;
const results = [];

function test(name, fn) {
  try { fn(); passed++; results.push({ name, status: 'PASS' }); console.log('  ✅ ' + name); }
  catch (e) { failed++; results.push({ name, status: 'FAIL', error: e.message }); console.log('  ❌ ' + name + ': ' + e.message); }
}
function assert(c, m) { if (!c) throw new Error(m || 'assertion failed'); }

// ===== Mock DOM =====
class MockEl {
  constructor(tagName) {
    this.tagName = tagName || 'DIV';
    this.id = ''; this.className = ''; this.dataset = {}; this.children = [];
    this.parentElement = null; this.textContent = ''; this.innerHTML = '';
    this.style = {}; this.scrollTop = 0; this.scrollHeight = 10;
    this.classList = { _s: new Set(), add: n => this.classList._s.add(n), remove: n => this.classList._s.delete(n), contains: n => this.classList._s.has(n) };
    this.querySelectorAll = (sel) => {
      // Simple class selector: .xxx — search recursively
      if (sel.startsWith('.')) {
        const cls = sel.slice(1);
        const results = [];
        const search = (node) => {
          if (node.className && node.className.includes(cls)) results.push(node);
          for (const child of (node.children || [])) search(child);
        };
        search(this);
        return results;
      }
      return [];
    };
    this.querySelector = (sel) => {
      if (sel === '#bubble-message-log') return this._msgLog;
      return null;
    };
  }
  appendChild(child) { this.children.push(child); child.parentElement = this; }
}

// Mock document
const document = {
  getElementById: (id) => {
    if (id === 'chat-bubble') {
      if (!document._bubble) {
        document._bubble = new MockEl('DIV');
        document._bubble.id = 'chat-bubble';
        document._bubble.className = 'chat-bubble hidden';
        document._bubble.style.width = '';
        document._bubble.style.maxWidth = '';
        document._bubble.style.minWidth = '';
        document._bubble.style.transform = '';
        document._bubble.style.opacity = '0';
        document._bubble.scrollTop = 0;
        // Create child elements
        const msgLog = new MockEl('DIV'); msgLog.id = 'bubble-message-log';
        const content = new MockEl('DIV'); content.id = 'bubble-content';
        const options = new MockEl('DIV'); options.id = 'bubble-options';
        const tts = new MockEl('DIV'); tts.id = 'bubble-tts-indicator';
        document._bubble._msgLog = msgLog;
        document._bubble._content = content;
        document._bubble.appendChild(msgLog);
        document._bubble.appendChild(content);
        document._bubble.appendChild(options);
        document._bubble.appendChild(tts);
      }
      return document._bubble;
    }
    if (id === 'bubble-message-log') {
      const b = document.getElementById('chat-bubble');
      return b ? b._msgLog : null;
    }
    return new MockEl('DIV');
  },
  createElement: (tag) => {
    const el = new MockEl(tag);
    return el;
  }
};
document._bubble = null;

// ===== Load bubble.js =====
const bubblePath = path.join(ELECTRON_BASE, 'renderer', 'components', 'bubble.js');
const bubbleCode = fs.readFileSync(bubblePath, 'utf8');

const context = {
  document,
  window: { ChatBubble: null },
  console,
  setTimeout: () => 0,
  clearInterval: () => {},
  setInterval: () => 0,
};

vm.createContext(context);
vm.runInContext(bubbleCode, context);
const ChatBubble = context.window.ChatBubble;
assert(ChatBubble, 'ChatBubble 未定義');

// ===== Run tests =====
console.log('\n🧪 Bubble.js 對話紀錄功能測試\n');
console.log('═══════════════════════════════');

function resetDom() { document._bubble = null; }

// --- TEST 1: 基本構造 ---
console.log('\n【測試 1】基本構造');
test('ChatBubble 建構子建立', () => {
  resetDom();
  const b = new ChatBubble();
  assert(b.messages.length === 0, 'messages 應為空陣列');
  assert(b.element.id === 'chat-bubble', 'element 應指向 chat-bubble');
  assert(b.messageLog.id === 'bubble-message-log', 'messageLog 應指向 bubble-message-log');
});

// --- TEST 2: showUserMessage ---
console.log('\n【測試 2】使用者訊息顯示');
test('showUserMessage 新增使用者訊息到歷史', () => {
  resetDom();
  const b = new ChatBubble();
  b.showUserMessage('你好 PIS');
  assert(b.messages.length === 1, `預期 1 筆, 實際 ${b.messages.length}`);
  assert(b.messages[0].role === 'user', 'role 應為 user');
  assert(b.messages[0].text === '你好 PIS', 'text 不匹配');
});

test('showUserMessage 建立 DOM 元素', () => {
  resetDom();
  const b = new ChatBubble();
  b.showUserMessage('測試訊息');
  const bubbles = b.messageLog.querySelectorAll('.message-bubble');
  assert(bubbles.length === 1, `預期 1 個泡泡, 實際 ${bubbles.length}`);
  assert(bubbles[0].className.includes('user-bubble'), '應有 user-bubble class');
});

test('showUserMessage 自動捲動', () => {
  resetDom();
  const b = new ChatBubble();
  b.showUserMessage('捲動測試');
  assert(b.element.scrollTop > 0, 'scrollTop 應被設定');
});

// --- TEST 3: show (打字效果) + confirmAiResponse ---
console.log('\n【測試 3】AI 打字效果 → 對話紀錄');
test('show() 啟動打字效果後, confirmAiResponse 寫入紀錄', () => {
  resetDom();
  const b = new ChatBubble();
  b.show('你好, 我是 PIS', 100); // fast speed for testing
  // Manually trigger confirm (simulating typing completion)
  b.confirmAiResponse('你好, 我是 PIS');
  assert(b.messages.length === 1, `預期 1 筆, 實際 ${b.messages.length}`);
  assert(b.messages[0].role === 'ai', 'role 應為 ai');
  assert(b.messages[0].text === '你好, 我是 PIS', 'text 不匹配');
});

test('show() 完成後追加訊息, 不重複顯示', () => {
  resetDom();
  const b = new ChatBubble();
  // First message
  b.show('第一則', 100);
  b.confirmAiResponse('第一則');
  // Second message
  b.show('第二則', 100);
  b.confirmAiResponse('第二則');
  assert(b.messages.length === 2, `預期 2 筆, 實際 ${b.messages.length}`);
});

// --- TEST 4: showInstant ---
console.log('\n【測試 4】即時訊息');
test('showInstant 立即顯示並追加紀錄', () => {
  resetDom();
  const b = new ChatBubble();
  b.showInstant('這是通知');
  assert(b.messages.length === 1, `預期 1 筆, 實際 ${b.messages.length}`);
  assert(b.messages[0].role === 'ai', 'role 應為 ai');
  assert(b.messages[0].text === '這是通知', 'text 不匹配');
});

// --- TEST 5: 混合訊息 ---
console.log('\n【測試 5】混合訊息序列');
test('完整對話流程: AI greeting → 使用者訊息 → AI 回覆 → 使用者訊息', () => {
  resetDom();
  const b = new ChatBubble();
  b.show('你好, 我是 PIS 管家', 50);
  b.confirmAiResponse('你好, 我是 PIS 管家');
  b.showUserMessage('你好 PIS');
  b.show('請問有什麼可以幫您？', 50);
  b.confirmAiResponse('請問有什麼可以幫您？');
  b.showUserMessage('幫我記住會議');

  assert(b.messages.length === 4, `預期 4 筆, 實際 ${b.messages.length}`);
  assert(b.messages[0].role === 'ai' && b.messages[0].text === '你好, 我是 PIS 管家', '第 1 筆錯誤');
  assert(b.messages[1].role === 'user' && b.messages[1].text === '你好 PIS', '第 2 筆錯誤');
  assert(b.messages[2].role === 'ai' && b.messages[2].text === '請問有什麼可以幫您？', '第 3 筆錯誤');
  assert(b.messages[3].role === 'user' && b.messages[3].text === '幫我記住會議', '第 4 筆錯誤');
});

// --- TEST 6: DOM 元素結構 ---
console.log('\n【測試 6】DOM 元素結構');
test('每則訊息建立正確的结构: message-row → message-bubble', () => {
  resetDom();
  const b = new ChatBubble();
  b.showUserMessage('測試');
  b.show('回覆', 50);
  b.confirmAiResponse('回覆');

  const rows = b.messageLog.querySelectorAll('.message-row');
  assert(rows.length === 2, `預期 2 列, 實際 ${rows.length}`);
  assert(rows[0].className.includes('message-user'), '第 1 列應為 message-user');
  assert(rows[1].className.includes('message-ai'), '第 2 列應為 message-ai');

  // 檢查每列內有 message-bubble
  const bubbles = b.messageLog.querySelectorAll('.message-bubble');
  assert(bubbles.length === 2, `預期 2 個泡泡, 實際 ${bubbles.length}`);
});

test('訊息依序排列（先前的在上面）', () => {
  resetDom();
  const b = new ChatBubble();
  b.showUserMessage('先前的');
  b.showInstant('後到的');
  const bubbles = b.messageLog.querySelectorAll('.message-bubble');
  assert(bubbles[0].textContent === '先前的', '第 1 個泡泡應為先前的');
  assert(bubbles[1].textContent === '後到的', '第 2 個泡泡應為後到的');
});

// --- TEST 7: getMessages / clearMessages ---
console.log('\n【測試 7】訊息管理');
test('getMessages 回傳副本', () => {
  resetDom();
  const b = new ChatBubble();
  b.showUserMessage('測試');
  const msgs = b.getMessages();
  assert(Array.isArray(msgs), '應回傳陣列');
  msgs.push({ fake: true });
  assert(b.messages.length === 1, '原始陣列應不受外部修改影響');
});

test('clearMessages 清空', () => {
  resetDom();
  const b = new ChatBubble();
  b.showUserMessage('A');
  b.showInstant('B');
  b.clearMessages();
  assert(b.messages.length === 0, 'messages 應清空');
});

// --- TEST 8: CSS !important 防擴 ---
console.log('\n【測試 8】泡泡尺寸鎖定（CSS !important 驗證）');
test('styles.css 包含 !important 鎖定寬度', () => {
  const css = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'styles.css'), 'utf8');
  const bubbleCSS = css.match(/\.chat-bubble\s*\{([^}]*)\}/s);
  assert(bubbleCSS, 'CSS 缺少 .chat-bubble');
  assert(bubbleCSS[1].includes('!important'), '寬度應使用 !important 鎖定');
  assert(bubbleCSS[1].includes('width:') && bubbleCSS[1].includes('360px'), '應有 width: 360px');
});

// --- TEST 9: app.js 整合 ---
console.log('\n【測試 9】app.js 整合驗證');
test('app.js 呼叫 showUserMessage', () => {
  const appCode = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'app.js'), 'utf8');
  assert(appCode.includes('showUserMessage'), 'app.js 未呼叫 showUserMessage');
});

test('bubble.js show() 結尾呼叫 confirmAiResponse', () => {
  const bubbleCode2 = fs.readFileSync(path.join(ELECTRON_BASE, 'renderer', 'components', 'bubble.js'), 'utf8');
  assert(bubbleCode2.includes('this.confirmAiResponse(text)'), 'show() 未完成時應呼叫 confirmAiResponse');
});

// ===== Results =====
console.log('\n═══════════════════════════════');
console.log(`\n測試結果：${passed} 通過 / ${failed} 失敗 / ${passed + failed} 總計`);
if (failed > 0) {
  console.log('\n失敗項目：');
  results.filter(r => r.status === 'FAIL').forEach(r => console.log('  ❌ ' + r.name + ': ' + r.error));
  process.exit(1);
} else {
  console.log('\n🎉 全部測試通過！');
  process.exit(0);
}
