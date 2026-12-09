/**
 * PIS 桌面玩偶 — 浮動輸入框元件
 *
 * 功能：
 *  - 可拖曳位置
 *  - 可縮放大小
 *  - 記憶位置與大小
 *  - 最小化/關閉
 */

'use strict';

/**
 * @class InputBox
 * 浮動輸入框元件
 */
class InputBox {
  constructor() {
    this.element = document.getElementById('input-box');
    this.header = this.element.querySelector('.input-box-header');
    this.minimizeBtn = document.getElementById('input-minimize');
    this.closeBtn = document.getElementById('input-close');
    this.chatInput = document.getElementById('chat-input');
    this.sendBtn = document.getElementById('send-btn');
    this.voiceBtn = document.getElementById('voice-btn');
    this.voiceIndicator = document.getElementById('voice-wake-indicator');

    this.isDragging = false;
    this.isResizing = false;
    this.dragOffsetX = 0;
    this.dragOffsetY = 0;
    this.startX = 0;
    this.startY = 0;
    this.startWidth = 0;
    this.startHeight = 0;

    this.savedPos = null;
    this.visible = false;

    this._bindEvents();
  }

  /**
   * 綁定事件
   */
  _bindEvents() {
    // 拖曳
    this.header.addEventListener('mousedown', (e) => this._onDragStart(e));
    document.addEventListener('mousemove', (e) => this._onDrag(e));
    document.addEventListener('mouseup', () => this._onDragEnd());

    // 縮放
    const resizeHandle = this.element.querySelector('.resize-handle');
    if (resizeHandle) {
      resizeHandle.addEventListener('mousedown', (e) => this._onResizeStart(e));
    }

    // 最小化
    this.minimizeBtn.addEventListener('click', () => this.minimize());

    // 關閉
    this.closeBtn.addEventListener('click', () => this.hide());

    // 發送
    this.sendBtn.addEventListener('click', () => this._onSend());
    this.chatInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        this._onSend();
      }
    });

    // 語音按鈕
    this.voiceBtn.addEventListener('click', () => this._toggleVoice());
  }

  /**
   * 初始化位置（從記憶體或預設）
   */
  async initPosition() {
    try {
      if (window.pis && window.pis.getInputBoxPosition) {
        this.savedPos = await window.pis.getInputBoxPosition();
      }
    } catch (e) {
      console.warn('[InputBox] 讀取記憶位置失敗:', e);
    }

    if (this.savedPos && this.savedPos.x !== null) {
      this.element.style.left = this.savedPos.x + 'px';
      this.element.style.top = this.savedPos.y + 'px';
      this.element.style.width = this.savedPos.width + 'px';
      this.element.style.height = this.savedPos.height + 'px';
    } else {
      // 預設位置：玩偶右下方
      this._setDefaultPosition();
    }
  }

  /**
   * 設置預設位置
   */
  _setDefaultPosition() {
    const container = document.getElementById('doll-container');
    if (container) {
      const dx = parseFloat(container.style.left) || 0;
      const dy = parseFloat(container.style.top) || 0;
      const cw = container.offsetWidth;
      const ch = container.offsetHeight;

      const x = dx + cw + 16;
      const y = dy + ch / 2 - 30;

      this.element.style.left = x + 'px';
      this.element.style.top = y + 'px';
    }
  }

  /**
   * 記憶位置
   */
  _rememberPosition() {
    if (window.pis && window.pis.saveInputBoxPosition) {
      window.pis.saveInputBoxPosition({
        x: parseInt(this.element.style.left, 10),
        y: parseInt(this.element.style.top, 10),
        width: this.element.offsetWidth,
        height: this.element.offsetHeight,
      });
    }
  }

  /**
   * 拖曳開始
   */
  _onDragStart(e) {
    if (e.target.tagName === 'BUTTON') return;
    this.isDragging = true;
    this.dragOffsetX = e.clientX - this.element.offsetLeft;
    this.dragOffsetY = e.clientY - this.element.offsetTop;
    this.element.style.transition = 'none';
    e.preventDefault();
  }

  /**
   * 拖曳中
   */
  _onDrag(e) {
    if (!this.isDragging) return;
    const newX = e.clientX - this.dragOffsetX;
    const newY = e.clientY - this.dragOffsetY;
    this.element.style.left = newX + 'px';
    this.element.style.top = newY + 'px';
  }

  /**
   * 拖曳結束
   */
  _onDragEnd() {
    if (!this.isDragging) return;
    this.isDragging = false;
    this.element.style.transition = '';
    this._rememberPosition();
  }

  /**
   * 縮放開始
   */
  _onResizeStart(e) {
    this.isResizing = true;
    this.startX = e.clientX;
    this.startY = e.clientY;
    this.startWidth = this.element.offsetWidth;
    this.startHeight = this.element.offsetHeight;
    this.element.style.transition = 'none';
    e.preventDefault();
    e.stopPropagation();

    const onMouseMove = (e2) => {
      if (!this.isResizing) return;
      const newW = Math.max(280, this.startWidth + (e2.clientX - this.startX));
      const newH = Math.max(60, this.startHeight + (e2.clientY - this.startY));
      this.element.style.width = newW + 'px';
      this.element.style.height = newH + 'px';
    };

    const onMouseUp = () => {
      this.isResizing = false;
      this.element.style.transition = '';
      this._rememberPosition();
      document.removeEventListener('mousemove', onMouseMove);
      document.removeEventListener('mouseup', onMouseUp);
    };

    document.addEventListener('mousemove', onMouseMove);
    document.addEventListener('mouseup', onMouseUp);
  }

  /**
   * 顯示輸入框
   */
  show() {
    this.element.classList.remove('hidden');
    this.visible = true;
    // 添加轉場動畫
    this.element.style.transition = 'opacity 0.2s ease, transform 0.2s ease';
    requestAnimationFrame(() => {
      this.element.style.opacity = '1';
      this.element.style.transform = 'scale(1)';
    });
  }

  /**
   * 隱藏輸入框
   */
  hide() {
    this.element.style.transition = 'opacity 0.2s ease, transform 0.2s ease';
    this.element.style.opacity = '0';
    this.element.style.transform = 'scale(0.9)';
    setTimeout(() => {
      this.element.classList.add('hidden');
    }, 200);
    this.visible = false;
    this.chatInput.value = '';
    this._stopVoice();
  }

  /**
   * 最小化輸入框
   */
  minimize() {
    const body = this.element.querySelector('.input-box-body');
    if (body) {
      body.style.display = 'none';
      this.minimizeBtn.textContent = '□';
    }
  }

  /**
   * 恢復輸入框
   */
  restore() {
    const body = this.element.querySelector('.input-box-body');
    if (body) {
      body.style.display = '';
      this.minimizeBtn.textContent = '─';
    }
  }

  /**
   * 獲取輸入文字
   * @returns {string}
   */
  getValue() {
    return this.chatInput.value.trim();
  }

  /**
   * 清空輸入
   */
  clear() {
    this.chatInput.value = '';
  }

  /**
   * 設置 disabled
   */
  setDisabled(disabled) {
    this.chatInput.disabled = disabled;
    this.sendBtn.disabled = disabled;
    this.voiceBtn.disabled = disabled;
  }

  /**
   * 切換語音模式
   */
  _toggleVoice() {
    if (this.voiceBtn.classList.contains('recording')) {
      this._stopVoice();
    } else {
      this._startVoice();
    }
  }

  /**
   * 開始語音監聽（視覺效果）
   */
  _startVoice() {
    this.voiceBtn.classList.add('recording');
    this.voiceIndicator.querySelector('.mic-text').textContent = '正在聽...';
    if (this._onVoiceRecord) this._onVoiceRecord(true);
  }

  /**
   * 停止語音監聽
   */
  _stopVoice() {
    this.voiceBtn.classList.remove('recording');
    this.voiceIndicator.querySelector('.mic-text').textContent = '喊「PIS」即可喚醒';
    if (this._onVoiceRecord) this._onVoiceRecord(false);
  }

  /**
   * 語音回調（由 app.js 綁定）
   */
  _onVoiceRecord = null;

  /**
   * 發送回調（由 app.js 綁定）
   */
  _onSend = null;

  /**
   * 銷毀
   */
  destroy() {
    this.hide();
  }
}

// 如果在全局環境，自動初始化
if (typeof window !== 'undefined') {
  window.InputBox = InputBox;
}
