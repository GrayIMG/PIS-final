/** 主人物頁與獨立輸入浮窗之間的安全代理，不在人物頁放置第二個輸入框。 */
'use strict';

class InputBox {
  constructor() {
    this.visible = false;
    this._value = '';
    this._placeholder = '輸入訊息給 PIS...';
    this._micText = '';
    this._voiceDisabled = false;
    this.chatInput = {
      focus: () => this._command({ type: 'focus' }),
    };
    Object.defineProperties(this.chatInput, {
      value: {
        get: () => this._value,
        set: (value) => {
          this._value = String(value ?? '');
          this._command({ type: 'value', value: this._value });
        },
      },
      placeholder: {
        get: () => this._placeholder,
        set: (value) => {
          this._placeholder = String(value ?? '');
          this._command({ type: 'placeholder', value: this._placeholder });
        },
      },
    });
    this._mic = {};
    Object.defineProperty(this._mic, 'textContent', {
      get: () => this._micText,
      set: (value) => {
        this._micText = String(value ?? '');
        this._command({ type: 'mic-text', value: this._micText });
      },
    });
    this.voiceIndicator = { querySelector: () => this._mic };
    this.voiceBtn = {
      classList: {
        remove: () => this._command({ type: 'voice-active', value: false }),
        add: () => this._command({ type: 'voice-active', value: true }),
      },
    };
    Object.defineProperty(this.voiceBtn, 'disabled', {
      get: () => this._voiceDisabled,
      set: (value) => {
        this._voiceDisabled = Boolean(value);
        this._command({ type: 'voice-disabled', value: this._voiceDisabled });
      },
    });
    if (window.pis && window.pis.onInputEvent) {
      window.pis.onInputEvent((message) => this._receive(message));
    }
  }

  _command(message) {
    if (window.pis && window.pis.inputCommand) {
      window.pis.inputCommand(message).catch((error) => {
        console.warn('[InputBox] 浮窗操作失敗:', error);
      });
    }
  }

  _receive(message) {
    if (!message) return;
    if (message.type === 'send') {
      this._value = message.text;
      if (this._onSend) this._onSend();
    } else if (message.type === 'voice') {
      if (this._onVoiceRecord) this._onVoiceRecord(message.active);
    } else if (message.type === 'closed') {
      this.visible = false;
      if (this._onVoiceRecord) this._onVoiceRecord(false);
    }
  }

  async initPosition() {
    // 獨立視窗的螢幕座標由主程序保存，不使用人物頁的相對座標。
    if (window.pis && window.pis.createInputWindow) await window.pis.createInputWindow();
  }

  show() {
    this.visible = true;
    this._command({ type: 'show' });
  }

  hide() {
    this.visible = false;
    this._command({ type: 'hide' });
  }

  minimize() { this._command({ type: 'minimize' }); }
  restore() { this._command({ type: 'restore' }); }
  getValue() { return this._value.trim(); }
  clear() {
    this._value = '';
    this._command({ type: 'clear' });
  }
  setDisabled(disabled) {
    this._command({ type: 'disabled', value: Boolean(disabled) });
  }
  setAssistantName(name) {
    this._command({ type: 'label', value: `💬 ${name} 對話` });
  }
  destroy() { this.hide(); }
  _onVoiceRecord = null;
  _onSend = null;
}

if (typeof window !== 'undefined') window.InputBox = InputBox;
