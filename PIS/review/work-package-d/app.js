/**
 * PIS 桌面玩偶 — 主應用程式
 *
 * §7.4 桌面玩偶形象（電腦端）
 *
 * 整合所有元件：
 *  - Doll（娃娃角色渲染與動畫）
 *  - ChatBubble（對話泡泡）
 *  - InputBox（浮動輸入框）
 *  - WebSocket 聊天連線
 *  - SpeechRecognition（語音喚醒）
 *  - SpeechSynthesis（TTS 語音回應）
 */

'use strict';

(function () {
  // =====================================================================
  // 配置
  // =====================================================================

  const WSS_URL = 'ws://localhost:8765/chat';
  const WAKE_WORD = 'PIS'; // 語音喚醒詞
  const WAKE_WORD_THRESHOLD = 0.7; // 識別可信度閾值

  // =====================================================================
  // 狀態
  // =====================================================================

  let doll = null;
  let bubble = null;
  let inputBox = null;
  let ws = null;
  let isConnecting = false;
  let ttsUtterance = null;
  let awaitingResponse = false;
  let pendingOptionStatus = null;

  // 語音喚醒
  let recognition = null;
  let isListening = false;

  // 語音輸入
  let voiceInputActive = false;
  let voiceRecognition = null;

  // =====================================================================
  // 初始化
  // =====================================================================

  function init() {
    // 1. 創建娃娃元件
    doll = new Doll();
    doll.init();

    // 2. 創建對話泡泡元件
    bubble = new ChatBubble();

    // 3. 創建輸入框元件
    inputBox = new InputBox();
    inputBox.initPosition();

    // 4. 綁定事件
    bindEvents();

    // 5. 啟動語音喚醒
    initWakeWord();

    // 6. 連接到 WebSocket
    connectWebSocket();

    // 7. 監聽主進程的角色切換通知
    if (window.pis && window.pis.onRoleSwitch) {
      window.pis.onRoleSwitch((data) => {
        if (data.role) {
          doll.switchRole(data.role);
        }
      });
    }

    console.log('[PIS-Doll] 應用程式已初始化');
  }

  // =====================================================================
  // 事件綁定
  // =====================================================================

  function bindEvents() {
    // 角色面板選項點擊
    document.querySelectorAll('.role-option').forEach((btn) => {
      btn.addEventListener('click', () => {
        const roleId = btn.dataset.role;
        doll.switchRole(roleId);
        doll.hideRolePanel();
      });
    });

    // 點擊其他地方關閉角色面板
    document.addEventListener('click', (e) => {
      if (!e.target.closest('.role-panel') && !e.target.closest('.role-switch-btn')) {
        doll.hideRolePanel();
      }
    });

    // 輸入框發送按鈕
    inputBox._onSend = () => {
      const text = inputBox.getValue();
      if (text && sendChatMessage(text)) {
        inputBox.clear();
      }
    };

    // 輸入框語音回調
    inputBox._onVoiceRecord = (active) => {
      voiceInputActive = active;
      if (active) {
        startVoiceInput();
      } else {
        stopVoiceInput();
      }
    };

    // 窗口關閉按鈕（系統列）
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        // 如果輸入框開啟則關閉
        if (inputBox.visible) {
          inputBox.hide();
        }
        // 如果角色面板開啟則關閉
        doll.hideRolePanel();
      }
    });
  }

  // =====================================================================
  // WebSocket 聊天連線
  // =====================================================================

  function connectWebSocket() {
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
      return;
    }

    if (isConnecting) return;
    isConnecting = true;

    updateStatus('listening');

    try {
      ws = new WebSocket(WSS_URL);

      ws.onopen = () => {
        console.log('[PIS-Doll] WebSocket 已連線');
        isConnecting = false;
        awaitingResponse = false;
        updateStatus('idle');
        // 重連後保留尚未收到回覆的決策，讓使用者可以重新確認。
        showBubble('💡 已連線到 PIS 服務器', true);
        bubble.setOptionsEnabled(true);
      };

      ws.onmessage = (event) => {
        try {
          const msg = JSON.parse(event.data);
          handleWebSocketMessage(msg);
        } catch (e) {
          console.error('[PIS-Doll] 解析消息失敗:', e);
          awaitingResponse = false;
          updateStatus('error');
          showBubble('⚠️ 收到無法解析的消息', true);
        }
      };

      ws.onclose = () => {
        console.log('[PIS-Doll] WebSocket 已斷開');
        isConnecting = false;
        awaitingResponse = false;
        cancelSpeech();
        updateStatus('error');
        // 斷線時保留原選項，避免等待中的決策變成永久不可點擊。
        showBubble('⚠️ 與 PIS 的連線已中斷，正在重新連線。', true);
        bubble.setOptionsEnabled(true);
        // 3 秒後重連
        setTimeout(() => {
          if (!ws || ws.readyState !== WebSocket.OPEN) {
            console.log('[PIS-Doll] 嘗試重連...');
            connectWebSocket();
          }
        }, 3000);
      };

      ws.onerror = (err) => {
        console.error('[PIS-Doll] WebSocket 錯誤:', err);
        isConnecting = false;
        awaitingResponse = false;
        cancelSpeech();
        updateStatus('error');
      };
    } catch (e) {
      console.error('[PIS-Doll] 創建 WebSocket 失敗:', e);
      isConnecting = false;
      awaitingResponse = false;
      updateStatus('error');
    }
  }

  /**
   * 處理 WebSocket 消息
   */
  function handleWebSocketMessage(msg) {
    const type = msg.type;
    const isCritical = msg.priority === 'critical';

    if (type === 'system') {
      // 系統狀態不是決策回覆，不應順手清除仍在等待回覆的選項。
      if (isCritical) updateStatus('alert');
      showBubble(msg.content, true);
    } else if (type === 'response') {
      awaitingResponse = false;
      pendingOptionStatus = null;
      if (isCritical) updateStatus('alert');
      onPISResponse(msg.content);
    } else if (type === 'options' || type === 'inquiry') {
      awaitingResponse = false;
      pendingOptionStatus = isCritical ? 'alert' : 'waiting';
      updateStatus(pendingOptionStatus);
      showBubble(msg.content);
      bubble.showOptions(msg.options, msg.decision_id || '', (option) => {
        return sendOption(option, msg.decision_id || null);
      });
    } else if (type === 'error') {
      awaitingResponse = false;
      cancelSpeech();
      updateStatus('error');
      showBubble(msg.content || '⚠️ PIS 回報錯誤', true);
    }
  }

  /**
   * 發送聊天消息
   */
  function sendChatMessage(text) {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      updateStatus('error');
      showBubble('⚠️ 尚未連線到 PIS 服務器', true);
      return false;
    }

    try {
      ws.send(JSON.stringify({
        type: 'message',
        content: text,
      }));
      cancelSpeech();
      awaitingResponse = true;
      updateStatus('thinking');
      return true;
    } catch (error) {
      console.error('[PIS-Doll] 訊息送出失敗:', error);
      awaitingResponse = false;
      updateStatus('error');
      showBubble('⚠️ 訊息送出失敗，請重新發送', true);
      return false;
    }
  }

  /** 選項始終綁定後端核發的 decision_id，不在前端假裝已執行。 */
  function sendOption(value, decisionId = null) {
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      updateStatus('error');
      showBubble('⚠️ 尚未連線到 PIS 服務器，選項尚未送出', true);
      return false;
    }
    const message = { type: 'option', value: value };
    if (decisionId) message.decision_id = decisionId;
    try {
      ws.send(JSON.stringify(message));
      cancelSpeech();
      pendingOptionStatus = null;
      awaitingResponse = true;
      updateStatus('thinking');
      return true;
    } catch (error) {
      console.error('[PIS-Doll] 選項送出失敗:', error);
      awaitingResponse = false;
      updateStatus('error');
      showBubble('⚠️ 選項送出失敗，請重新選擇', true);
      return false;
    }
  }

  /**
   * PIS 回應處理（TTS + 對話泡泡）
   */
  function onPISResponse(text) {
    // 顯示對話泡泡（打字效果）
    showBubble(text);

    // 播放 TTS
    speakText(text);
  }

  // =====================================================================
  // 對話泡泡
  // =====================================================================

  function showBubble(text, preserveOptions = false) {
    if (bubble) {
      bubble.setTTSSpeaking(false);
      bubble.show(text, 30, preserveOptions);
    }
  }

  // =====================================================================
  // TTS 語音合成
  // =====================================================================

  function restorePoseAfterActivity() {
    if (voiceInputActive) {
      updateStatus('listening');
    } else if (awaitingResponse) {
      updateStatus('thinking');
    } else if (pendingOptionStatus) {
      updateStatus(pendingOptionStatus);
    } else {
      updateStatus('idle');
    }
  }

  function cancelSpeech() {
    // 先解除目前 utterance，避免取消時的舊回呼覆蓋新的 PIS 狀態。
    ttsUtterance = null;
    if ('speechSynthesis' in window) {
      speechSynthesis.cancel();
    }
    if (bubble) bubble.setTTSSpeaking(false);
  }

  function speakText(text) {
    cancelSpeech();
    if (!('speechSynthesis' in window) || typeof SpeechSynthesisUtterance !== 'function') {
      console.warn('[PIS-Doll] 瀏覽器不支持 SpeechSynthesis');
      restorePoseAfterActivity();
      return;
    }

    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = 'zh-TW';
    utterance.rate = 0.95;
    utterance.pitch = 1.0;

    const voices = speechSynthesis.getVoices();
    const zhVoice = voices.find(v => v.lang.startsWith('zh'));
    if (zhVoice) utterance.voice = zhVoice;

    const finishSpeech = () => {
      if (ttsUtterance !== utterance) return;
      ttsUtterance = null;
      if (bubble) bubble.setTTSSpeaking(false);
      restorePoseAfterActivity();
    };

    utterance.onstart = () => {
      if (ttsUtterance !== utterance) return;
      updateStatus('speaking');
      if (bubble) bubble.setTTSSpeaking(true);
    };
    utterance.onend = finishSpeech;
    utterance.onerror = finishSpeech;

    ttsUtterance = utterance;
    try {
      speechSynthesis.speak(utterance);
    } catch (error) {
      console.warn('[PIS-Doll] 語音播放失敗:', error);
      finishSpeech();
    }
  }

  // =====================================================================
  // 語音喚醒（SpeechRecognition）
  // =====================================================================

  function initWakeWord() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      console.warn('[PIS-Doll] 瀏覽器不支持 SpeechRecognition，語音喚醒功能將不可用');
      const wakeEl = document.getElementById('voice-wake-indicator');
      if (wakeEl) {
        wakeEl.querySelector('.mic-text').textContent = '語音喚醒不支援';
      }
      return;
    }

    recognition = new SpeechRecognition();
    recognition.continuous = true;
    recognition.interimResults = false;
    recognition.lang = 'zh-TW';

    recognition.onresult = (event) => {
      const lastResult = event.results[event.results.length - 1];
      if (lastResult.isFinal) {
        const transcript = lastResult[0].transcript.trim().toUpperCase();
        const confidence = lastResult[0].confidence;

        console.log(`[PIS-Doll] 識別: "${transcript}" (可信度: ${confidence.toFixed(2)})`);

        // 檢查喚醒詞
        if (confidence >= WAKE_WORD_THRESHOLD && transcript.includes(WAKE_WORD.toUpperCase())) {
          console.log('[PIS-Doll] 🎯 喚醒！');
          onWakeUp();
        }
      }
    };

    recognition.onerror = (event) => {
      if (event.error !== 'no-speech') {
        console.warn(`[PIS-Doll] 識別錯誤: ${event.error}`);
      }
    };

    recognition.onend = () => {
      // 如果仍需監聽，自動重啟
      if (isListening) {
        try {
          recognition.start();
        } catch (e) {
          console.warn('[PIS-Doll] 語音識別重啟失敗:', e);
        }
      }
    };

    // 啟動語音喚醒監聽
    startWakeWord();
  }

  function startWakeWord() {
    if (!recognition) return;
    if (isListening) return;
    try {
      recognition.start();
      isListening = true;
    } catch (e) {
      console.warn('[PIS-Doll] 啟動語音喚醒失敗:', e);
    }
  }

  function stopWakeWord() {
    if (!recognition) return;
    isListening = false;
    try {
      recognition.stop();
    } catch (e) {
      // ignore
    }
  }

  /**
   * 喚醒處理
   */
  function onWakeUp() {
    updateStatus('listening');

    if (!inputBox.visible) {
      inputBox.show();
    }

    // 保留仍在等待回覆的選項；說話開始與結束由 TTS 回呼切換姿勢。
    showBubble(`我在！${doll.roles[doll.currentRole] ? doll.roles[doll.currentRole].roleName : '管家'}隨時為您服務。`, true);
    speakText('我在，隨時為您服務。');
  }

  // =====================================================================
  // 語音輸入（按鈕觸發的語音轉文字）
  // =====================================================================

  function finishVoiceInput() {
    voiceInputActive = false;
    voiceRecognition = null;
    inputBox.voiceBtn.classList.remove('recording');
    inputBox.voiceIndicator.querySelector('.mic-text').textContent = '喊「PIS」即可喚醒';
    restorePoseAfterActivity();
  }

  function startVoiceInput() {
    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRecognition) {
      showBubble('⚠️ 瀏覽器不支持語音輸入', true);
      finishVoiceInput();
      return;
    }

    voiceRecognition = new SpeechRecognition();
    voiceRecognition.continuous = false;
    voiceRecognition.interimResults = false;
    voiceRecognition.lang = 'zh-TW';

    voiceRecognition.onresult = (event) => {
      const transcript = event.results[0][0].transcript;
      inputBox.chatInput.value = transcript;
    };
    voiceRecognition.onerror = (event) => {
      console.warn(`[PIS-Doll] 語音輸入錯誤: ${event.error || 'unknown'}`);
      finishVoiceInput();
    };
    voiceRecognition.onend = finishVoiceInput;

    try {
      voiceRecognition.start();
      voiceInputActive = true;
      cancelSpeech();
      updateStatus('listening');
    } catch (e) {
      console.warn('[PIS-Doll] 語音輸入啟動失敗:', e);
      finishVoiceInput();
    }
  }

  function stopVoiceInput() {
    const activeRecognition = voiceRecognition;
    voiceRecognition = null;
    if (activeRecognition) {
      try {
        activeRecognition.stop();
      } catch (e) {
        // 已停止的辨識不需重複處理。
      }
    }
    finishVoiceInput();
  }

  // =====================================================================
  // 狀態更新
  // =====================================================================

  function updateStatus(status) {
    if (doll) {
      doll.setStatus(status);
    }
  }

  // =====================================================================
  // 啟動
  // =====================================================================

  // DOM 就緒後啟動
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  // 載入語音列表（有些瀏覽器需要觸發）
  if ('speechSynthesis' in window) {
    speechSynthesis.getVoices();
    speechSynthesis.onvoiceschanged = () => {
      speechSynthesis.getVoices();
    };
  }
})();
