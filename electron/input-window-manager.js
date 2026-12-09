'use strict';

const path = require('path');
const { BrowserWindow, screen } = require('electron');

/** 獨立輸入浮窗：位置、尺寸與生命週期都不依附人物視窗。 */
class InputWindowManager {
  constructor({ store, getMainWindow, isQuitting, onEvent }) {
    this.store = store;
    this.getMainWindow = getMainWindow;
    this.isQuitting = isQuitting;
    this.onEvent = onEvent;
    this.window = null;
    this.ready = false;
    this.pending = [];
    this.resizeStart = null;
  }

  _defaults() {
    const area = screen.getPrimaryDisplay().workArea;
    const width = Math.min(480, area.width);
    const height = Math.min(240, area.height);
    return {
      x: Math.round(area.x + (area.width - width) / 2),
      y: Math.round(area.y + area.height - height - 24),
      width,
      height,
    };
  }

  _number(value, fallback) {
    return Number.isFinite(value) ? Math.round(value) : fallback;
  }

  _bounds() {
    const fallback = this._defaults();
    const candidate = {
      x: this.store.get('inputBoxX'),
      y: this.store.get('inputBoxY'),
      width: this._number(this.store.get('inputBoxWidth'), fallback.width),
      height: this._number(this.store.get('inputBoxHeight'), fallback.height),
    };
    if (!Number.isFinite(candidate.x) || !Number.isFinite(candidate.y)) return fallback;
    candidate.x = Math.round(candidate.x);
    candidate.y = Math.round(candidate.y);
    const area = screen.getDisplayMatching(candidate).workArea;
    const width = Math.max(320, Math.min(720, area.width, candidate.width));
    const height = Math.max(210, Math.min(500, area.height, candidate.height));
    return {
      x: Math.max(area.x, Math.min(area.x + area.width - width, candidate.x)),
      y: Math.max(area.y, Math.min(area.y + area.height - height, candidate.y)),
      width,
      height,
    };
  }

  _remember() {
    if (!this.window || this.window.isDestroyed()) return;
    const bounds = this.window.getBounds();
    this.store.set({
      inputBoxX: bounds.x,
      inputBoxY: bounds.y,
      inputBoxWidth: bounds.width,
      inputBoxHeight: bounds.height,
    });
  }

  create() {
    if (this.window && !this.window.isDestroyed()) return this.window;
    this.ready = false;
    this.pending = [{ type: 'role', role: this.store.get('role', 'butler-male') }];
    this.window = new BrowserWindow({
      ...this._bounds(),
      show: false,
      frame: false,
      transparent: false,
      backgroundColor: '#f7fbff',
      resizable: true,
      minimizable: true,
      maximizable: false,
      minWidth: 320,
      minHeight: 210,
      maxWidth: 720,
      maxHeight: 500,
      alwaysOnTop: 'screen-saver',
      skipTaskbar: false,
      hasShadow: true,
      thickFrame: true,
      webPreferences: {
        preload: path.join(__dirname, 'input-preload.js'),
        contextIsolation: true,
        nodeIntegration: false,
      },
    });
    this.window.loadFile(path.join(__dirname, 'renderer', 'input.html'));
    this.window.on('move', () => this._remember());
    this.window.on('resize', () => this._remember());
    this.window.on('close', (event) => {
      if (this.isQuitting()) return;
      event.preventDefault();
      this.hide();
    });
    this.window.on('closed', () => {
      this.window = null;
      this.ready = false;
      this.pending = [];
      this.resizeStart = null;
    });
    return this.window;
  }

  _allowed(sender) {
    const main = this.getMainWindow();
    return Boolean(
      (this.window && !this.window.isDestroyed() && sender === this.window.webContents)
      || (main && !main.isDestroyed() && sender === main.webContents)
    );
  }

  send(message) {
    if (!message || typeof message !== 'object') return;
    this.create();
    if (this.ready && this.window && !this.window.isDestroyed()) {
      this.window.webContents.send('input-window-message', message);
    } else {
      this.pending.push(message);
      if (this.pending.length > 100) this.pending.shift();
    }
  }

  _flush() {
    if (!this.ready || !this.window || this.window.isDestroyed()) return;
    const messages = this.pending.splice(0);
    for (const message of messages) {
      this.window.webContents.send('input-window-message', message);
    }
  }

  show() {
    const window = this.create();
    if (window.isMinimized()) window.restore();
    window.show();
    window.focus();
    this.send({ type: 'show' });
  }

  hide() {
    if (this.window && !this.window.isDestroyed()) this.window.hide();
    this.onEvent({ type: 'closed' });
  }

  command(event, message) {
    if (!this._allowed(event.sender) || !message || typeof message !== 'object') return false;
    if (message.type === 'create' || message.type === 'show') {
      this.show();
    } else if (message.type === 'hide' || message.type === 'close') {
      this.hide();
    } else if (message.type === 'minimize') {
      if (this.window && !this.window.isDestroyed()) this.window.minimize();
    } else if (message.type === 'restore') {
      if (this.window && !this.window.isDestroyed() && this.window.isMinimized()) this.window.restore();
    } else if (message.type === 'focus') {
      this.show();
    } else {
      this.send(message);
    }
    return true;
  }

  receive(event, message) {
    if (!this.window || event.sender !== this.window.webContents) return;
    if (!message || typeof message !== 'object') return;
    if (message.type === 'ready') {
      this.ready = true;
      this._flush();
      return;
    }
    if (message.type === 'send') {
      if (typeof message.text !== 'string' || message.text.length > 10000) return;
    } else if (message.type === 'voice') {
      message = { type: 'voice', active: Boolean(message.active) };
    } else {
      return;
    }
    this.onEvent(message);
  }

  move(event, message) {
    if (!this._allowed(event.sender) || !message || !this.window) return false;
    if (message.type === 'start') {
      if (![message.screenX, message.screenY].every(Number.isFinite)) return false;
      this.moveStart = {
        screenX: message.screenX,
        screenY: message.screenY,
        bounds: this.window.getBounds(),
      };
    } else if (message.type === 'move' && this.moveStart) {
      if (![message.screenX, message.screenY].every(Number.isFinite)) return false;
      const start = this.moveStart;
      this.window.setPosition(
        start.bounds.x + Math.round(message.screenX - start.screenX),
        start.bounds.y + Math.round(message.screenY - start.screenY),
      );
    } else if (message.type === 'end') {
      this.moveStart = null;
      this._remember();
    }
    return true;
  }

  resize(event, message) {
    if (!this._allowed(event.sender) || !message || !this.window) return false;
    if (message.type === 'start') {
      if (![message.screenX, message.screenY].every(Number.isFinite)) return false;
      this.resizeStart = {
        screenX: message.screenX,
        screenY: message.screenY,
        bounds: this.window.getBounds(),
      };
    } else if (message.type === 'move' && this.resizeStart) {
      if (![message.screenX, message.screenY].every(Number.isFinite)) return false;
      const start = this.resizeStart;
      this.window.setBounds({
        ...start.bounds,
        width: Math.max(320, Math.min(720, start.bounds.width + Math.round(message.screenX - start.screenX))),
        height: Math.max(210, Math.min(500, start.bounds.height + Math.round(message.screenY - start.screenY))),
      });
    } else if (message.type === 'end') {
      this.resizeStart = null;
      this._remember();
    }
    return true;
  }

  setBounds(bounds) {
    if (!bounds || ![bounds.x, bounds.y, bounds.width, bounds.height].every(Number.isFinite)) return;
    this.store.set({
      inputBoxX: Math.round(bounds.x),
      inputBoxY: Math.round(bounds.y),
      inputBoxWidth: Math.max(320, Math.min(720, Math.round(bounds.width))),
      inputBoxHeight: Math.max(210, Math.min(500, Math.round(bounds.height))),
    });
    if (this.window && !this.window.isDestroyed()) this.window.setBounds(this._bounds());
  }

  getBounds() {
    return this.window && !this.window.isDestroyed() ? this.window.getBounds() : this._bounds();
  }

  getLayout() {
    const main = this.getMainWindow();
    return {
      doll: main && !main.isDestroyed() ? main.getBounds() : null,
      input: this.getBounds(),
      inputVisible: Boolean(this.window && !this.window.isDestroyed() && this.window.isVisible()),
      inputMinimized: Boolean(this.window && !this.window.isDestroyed() && this.window.isMinimized()),
    };
  }
}

module.exports = { InputWindowManager };
