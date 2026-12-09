/** PIS 對話泡泡：文字、TTS 狀態與真正的決策選項。 */
'use strict';

class ChatBubble {
  constructor() {
    this.element = document.getElementById('chat-bubble');
    this.content = document.getElementById('bubble-content');
    this.options = document.getElementById('bubble-options');
    this.messageLog = document.getElementById('bubble-message-log');
    this.ttsIndicator = document.getElementById('bubble-tts-indicator');
    this.currentText = '';
    this.typingInterval = null;
    this.ttsSpeaking = false;
    this.messages = []; // { role: 'user'|'ai', text, timestamp }
  }

  /** 新增一條使用者訊息到對話紀錄並顯示。 */
  showUserMessage(text) {
    const msg = { role: 'user', text, timestamp: Date.now() };
    this.messages.push(msg);
    this._appendMessage(msg);
  }

  /** 追加一筆訊息到對話紀錄區。 */
  _appendMessage(msg) {
    if (!this.messageLog) return;

    const wrapper = document.createElement('div');
    wrapper.className = `message-row message-${msg.role}`;
    wrapper.dataset.timestamp = msg.timestamp;

    const bubble = document.createElement('div');
    bubble.className = `message-bubble ${msg.role === 'user' ? 'user-bubble' : 'ai-bubble'}`;
    bubble.textContent = msg.text;

    wrapper.appendChild(bubble);
    this.messageLog.appendChild(wrapper);

    // 自動捲動到底部
    this.element.scrollTop = this.element.scrollHeight;
  }

  show(text, speed = 30, preserveOptions = false) {
    if (!preserveOptions) this.clearOptions();
    this.currentText = text;
    this.element.classList.remove('hidden');
    void this.element.offsetWidth;
    this.element.classList.add('visible');
    this.content.textContent = '';
    let index = 0;
    this.content.classList.add('typing-dots');
    if (this.typingInterval) clearInterval(this.typingInterval);
    this.typingInterval = setInterval(() => {
      if (index < text.length) {
        this.content.textContent = text.substring(0, index + 1);
        index++;
      } else {
        this.content.classList.remove('typing-dots');
        clearInterval(this.typingInterval);
        this.typingInterval = null;
        this.confirmAiResponse(text);
      }
    }, speed);
  }

  /** 打字效果完成後，將完整回應寫入對話紀錄。 */
  confirmAiResponse(text) {
    this.content.textContent = text;
    this.content.classList.remove('typing-dots');
    if (this.typingInterval) {
      clearInterval(this.typingInterval);
      this.typingInterval = null;
    }
    const msg = { role: 'ai', text, timestamp: Date.now() };
    this.messages.push(msg);
    this._appendMessage(msg);
  }

  showInstant(text) {
    this.clearOptions();
    this.currentText = text;
    this.element.classList.remove('hidden');
    void this.element.offsetWidth;
    this.element.classList.add('visible');
    this.content.classList.remove('typing-dots');
    if (this.typingInterval) {
      clearInterval(this.typingInterval);
      this.typingInterval = null;
    }
    this.content.textContent = text;
    const msg = { role: 'ai', text, timestamp: Date.now() };
    this.messages.push(msg);
    this._appendMessage(msg);
  }

  /**
   * 以 DOM textContent 建立選項，不插入未經信任的 HTML。
   * onSelect 回傳 false 代表未送出，按鈕會恢復可點擊狀態。
   */
  showOptions(options, decisionId, onSelect) {
    if (!this.options || !Array.isArray(options)) return;
    this.clearOptions();
    this.options.dataset.decisionId = decisionId || '';
    const buttons = options.map((option) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'decision-option';
      button.textContent = option;
      button.dataset.value = option;
      button.addEventListener('click', () => {
        buttons.forEach((item) => { item.disabled = true; });
        const accepted = onSelect(option);
        if (accepted === false) {
          this.setOptionsEnabled(true);
        }
      });
      this.options.appendChild(button);
      return button;
    });
  }

  setOptionsEnabled(enabled) {
    if (!this.options) return;
    Array.from(this.options.children).forEach((button) => {
      button.disabled = !enabled;
    });
  }

  clearOptions() {
    if (!this.options) return;
    this.options.textContent = '';
    this.options.dataset.decisionId = '';
  }

  hide() {
    if (this.typingInterval) {
      clearInterval(this.typingInterval);
      this.typingInterval = null;
    }
    this.content.textContent = '';
    this.currentText = '';
    this.clearOptions();
    this.element.classList.remove('visible');
    this.element.classList.add('hidden');
  }

  setTTSSpeaking(speaking) {
    this.ttsSpeaking = speaking;
    if (speaking) {
      this.ttsIndicator.classList.remove('hidden');
    } else {
      this.ttsIndicator.classList.add('hidden');
    }
  }

  getText() {
    return this.currentText;
  }

  getMessages() {
    return this.messages.slice();
  }

  clearMessages() {
    this.messages = [];
    if (this.messageLog) this.messageLog.innerHTML = '';
  }

  destroy() {
    this.hide();
  }
}

if (typeof window !== 'undefined') {
  window.ChatBubble = ChatBubble;
}
