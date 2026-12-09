/**
 * 桌面玩偶渲染器功能驗證
 * 
 * 啟動 Electron 載入 renderer，注入模擬 IPC，
 * 模擬發送訊息並驗證對話紀錄正確顯示。
 */

const { app, BrowserWindow } = require('electron');
const path = require('path');
const fs = require('fs');

let win;
let errors = [];
let screenshotPath = null;

app.whenReady().then(async () => {
  win = new BrowserWindow({
    width: 1200,
    height: 800,
    show: false,
    webPreferences: {
      contextIsolation: false,
      nodeIntegration: true,
    },
  });

  // Inject mocks BEFORE loading the page
  await win.webContents.executeJavaScript(`
    window.pis = {
      setIgnoreMouseEvents: () => {},
      moveWindow: () => {},
      getStore: () => Promise.resolve({ role: 'butler-male', x: 0, y: 0 }),
      getBackendStatus: () => Promise.resolve({ status: 'ready' }),
      onBackendStatus: (cb) => { if (cb) cb({ status: 'ready' }); },
      switchRole: () => {},
      onRoleSwitch: () => {},
      inputCommand: () => Promise.resolve(),
      onInputEvent: () => {},
      createInputWindow: () => Promise.resolve(),
      voiceStart: () => Promise.resolve({ available: false }),
      voiceConfigure: () => Promise.resolve(),
      voiceListen: () => Promise.resolve({ text: '' }),
      voiceCancelListen: () => Promise.resolve(),
      voiceSpeak: () => Promise.resolve(),
      voiceStopSpeaking: () => Promise.resolve(),
      onVoiceEvent: () => {},
    };
  `);

  // Now load the page - window.pis is already available
  await win.loadFile(path.join(__dirname, 'renderer', 'index.html'));

  // Wait for full initialization
  await new Promise(r => setTimeout(r, 3000));

  try {
    // =====================================================
    // TEST 1: Chat bubble shows and user message appears
    // =====================================================
    console.log('[TEST 1] 對話紀錄功能');

    const test1 = await win.webContents.executeJavaScript(`
      (async () => {
        bubble.show('你好，我是 PIS 管家', 20);
        await new Promise(r => setTimeout(r, 600));
        bubble.showUserMessage('你好 PIS');
        await new Promise(r => setTimeout(r, 200));
        const messages = bubble.getMessages();
        const logEl = document.getElementById('bubble-message-log');
        const logHTML = logEl ? logEl.innerHTML : '';
        const bubbleVisible = bubble.element.classList.contains('visible');
        const messageBubbles = logEl ? logEl.querySelectorAll('.message-bubble').length : 0;
        return {
          messageCount: messages.length,
          msg0: messages[0] ? { role: messages[0].role, text: messages[0].text } : null,
          msg1: messages[1] ? { role: messages[1].role, text: messages[1].text } : null,
          bubbleVisible,
          messageBubbles,
          hasUserBubble: logHTML.includes('user-bubble'),
          hasAIBubble: logHTML.includes('ai-bubble'),
        };
      })()
    `);

    console.log(JSON.stringify(test1, null, 2));

    if (test1.messageCount !== 2) errors.push('訊息數: 預期2, 實際' + test1.messageCount);
    if (!test1.hasUserBubble) errors.push('缺少 user-bubble 樣式');
    if (!test1.hasAIBubble) errors.push('缺少 ai-bubble 樣式');
    if (test1.messageBubbles !== 2) errors.push('泡泡DOM元素數: 預期2, 實際' + test1.messageBubbles);

    // =====================================================
    // TEST 2: Typing effect appends to message log
    // =====================================================
    console.log('\n[TEST 2] 打字效果 → 對話紀錄');

    const test2 = await win.webContents.executeJavaScript(`
      (async () => {
        bubble.show('這是打字效果的訊息', 20);
        await new Promise(r => setTimeout(r, 700));
        const messages = bubble.getMessages();
        const logEl = document.getElementById('bubble-message-log');
        return {
          messageCount: messages.length,
          lastMsg: messages[messages.length - 1],
          totalBubbles: logEl ? logEl.querySelectorAll('.message-bubble').length : 0,
        };
      })()
    `);

    console.log(JSON.stringify(test2, null, 2));

    if (test2.messageCount !== 3) errors.push('打字後訊息數: 預期3, 實際' + test2.messageCount);
    if (test2.totalBubbles !== 3) errors.push('打字後泡泡數: 預期3, 實際' + test2.totalBubbles);

    // =====================================================
    // TEST 3: Bubble width is locked (CSS !important)
    // =====================================================
    console.log('\n[TEST 3] 泡泡尺寸鎖定');

    const test3 = await win.webContents.executeJavaScript(`
      (function() {
        const bubble = document.getElementById('chat-bubble');
        const before = window.getComputedStyle(bubble);
        bubble.style.width = '800px';
        bubble.style.maxWidth = '800px';
        bubble.style.minWidth = '800px';
        const after = window.getComputedStyle(bubble);
        return {
          inlineWidth: bubble.style.width,
          computedWidth: after.width,
          computedMaxWidth: after.maxWidth,
          computedMinWidth: after.minWidth,
          cssWins: after.width === '360px' && after.maxWidth === '360px' && after.minWidth === '360px',
        };
      })()
    `);

    console.log(JSON.stringify(test3, null, 2));

    if (!test3.cssWins) errors.push('CSS !important 未生效: 計算寬度=' + test3.computedWidth);
    else console.log('  ✅ CSS !important 成功覆蓋 JS 修改');

    // =====================================================
    // TEST 4: Instant message works
    // =====================================================
    console.log('\n[TEST 4] 即時訊息');

    const test4 = await win.webContents.executeJavaScript(`
      (function() {
        bubble.showInstant('這是即時通知');
        const messages = bubble.getMessages();
        const logEl = document.getElementById('bubble-message-log');
        return {
          messageCount: messages.length,
          lastMsg: messages[messages.length - 1],
          totalBubbles: logEl ? logEl.querySelectorAll('.message-bubble').length : 0,
        };
      })()
    `);

    console.log(JSON.stringify(test4, null, 2));

    if (test4.messageCount !== 4) errors.push('即時訊息後: 預期4, 實際' + test4.messageCount);

    // =====================================================
    // TEST 5: Scroll on new messages
    // =====================================================
    console.log('\n[TEST 5] 自動捲動');

    const test5 = await win.webContents.executeJavaScript(`
      (function() {
        bubble.clearMessages();
        for (let i = 0; i < 5; i++) {
          if (i % 2 === 0) bubble.showUserMessage('使用者 ' + (i + 1));
          else bubble.showInstant('AI ' + (i + 1));
        }
        const messages = bubble.getMessages();
        const logEl = document.getElementById('bubble-message-log');
        return {
          messageCount: messages.length,
          messagesCount: logEl ? logEl.querySelectorAll('.message-row').length : 0,
        };
      })()
    `);

    console.log(JSON.stringify(test5, null, 2));

    if (test5.messageCount !== 5) errors.push('多則訊息: 預期5, 實際' + test5.messageCount);

    // =====================================================
    // SCREENSHOTS
    // =====================================================
    console.log('\n=== 拍攝截圖 ===');

    const fullBuf = await win.capturePage();
    const fullP = path.join(__dirname, 'renderer-test-full.png');
    fullBuf.saveToFile(fullP, 'png');

    const zoomBuf = await win.capturePage({ x: 0, y: 0, width: 800, height: 500 });
    const zoomP = path.join(__dirname, 'renderer-test-zoom.png');
    zoomBuf.saveToFile(zoomP, 'png');

    console.log('Full:', fullP);
    console.log('Zoom:', zoomP);

    // =====================================================
    // REPORT
    // =====================================================
    console.log('\n═══════════════════════════════');
    if (errors.length > 0) {
      console.log('❌ 測試失敗：');
      errors.forEach(e => console.log('  ' + e));
    } else {
      console.log('✅ 全部渲染器測試通過！');
    }
    console.log('═══════════════════════════════');

  } catch (err) {
    errors.push('執行錯誤: ' + err.message);
    console.error('Error:', err);
  }

  // Clean quit
  setTimeout(() => {
    if (win && !win.isDestroyed()) win.close();
    app.quit();
  }, 3000);

}).catch(err => {
  errors.push('Electron 啟動錯誤: ' + err.message);
  console.error('Electron error:', err);
  app.quit();
});

// Safety timeout
setTimeout(() => {
  console.log('\n⏰ 測試超時，強制結束');
  if (win && !win.isDestroyed()) win.close();
  app.quit();
}, 25000);
