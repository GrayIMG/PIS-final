'use strict';

const { EventEmitter } = require('events');
const path = require('path');
const { spawn, execFile } = require('child_process');

function normalizeSpeech(text) {
  return String(text || '').toLowerCase().replace(/[\s，。！？、,.!?；;：:「」『』]/g, '');
}

function containsWakeWord(text, assistantName) {
  const name = normalizeSpeech(assistantName);
  return Boolean(name && normalizeSpeech(text).includes(name));
}

function killProcessTree(child) {
  if (!child || !child.pid || child.exitCode !== null) return;
  if (process.platform === 'win32') {
    execFile('taskkill', ['/pid', String(child.pid), '/T', '/F'], { windowsHide: true }, () => {});
  } else {
    child.kill('SIGTERM');
  }
}

class VoiceManager extends EventEmitter {
  constructor(options = {}) {
    super();
    this.scriptPath = options.scriptPath || path.join(__dirname, 'voice-service.ps1');
    this.speakScriptPath = options.speakScriptPath || path.join(__dirname, 'voice-speak.ps1');
    this.powershellPath = options.powershellPath || 'powershell.exe';
    this.spawnImpl = options.spawnImpl || spawn;
    this.killImpl = options.killImpl || killProcessTree;
    this.child = null;
    this.ready = false;
    this.startPromise = null;
    this.wakeEnabled = false;
    this.assistantName = 'PIS';
    this.queue = [];
    this.currentRecognition = null;
    this.pending = new Map();
    this.nextId = 0;
    this.buffer = '';
    this.speaking = false;
    this.speech = null;
    this.wanted = false;
    this.restartTimer = null;
    this.lastError = null;
    this.engine = null;
  }

  getStatus() {
    return {
      available: this.ready,
      listening: Boolean(this.currentRecognition),
      speaking: this.speaking,
      wakeEnabled: this.wakeEnabled,
      assistantName: this.assistantName,
      engine: this.engine,
      local: true,
      error: this.lastError,
    };
  }

  _emitStatus(status, detail = {}) {
    this.emit('status', { status, ...this.getStatus(), ...detail });
  }

  _spawnPowerShell(script) {
    return this.spawnImpl(this.powershellPath, [
      '-NoLogo', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', script,
    ], { windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] });
  }

  async start() {
    this.wanted = true;
    if (this.ready) return this.getStatus();
    if (this.startPromise) return this.startPromise;
    this.startPromise = new Promise((resolve, reject) => {
      let settled = false;
      const child = this._spawnPowerShell(this.scriptPath);
      this.child = child;
      this.buffer = '';
      this.lastError = null;
      let stderr = '';
      const timeout = setTimeout(() => {
        if (settled) return;
        settled = true;
        this.startPromise = null;
        this.killImpl(child);
        const error = new Error('本機語音服務啟動逾時');
        this.lastError = error.message;
        this._emitStatus('error', { message: error.message });
        reject(error);
      }, 15000);
      this.startResolve = (value) => {
        if (settled) return;
        settled = true;
        clearTimeout(timeout);
        this.startPromise = null;
        resolve(value);
      };
      this.startReject = (error) => {
        if (settled) return;
        settled = true;
        clearTimeout(timeout);
        this.startPromise = null;
        reject(error);
      };
      child.stdout.setEncoding('utf8');
      child.stdout.on('data', (chunk) => {
        this.buffer += chunk;
        const lines = this.buffer.split(/\r?\n/);
        this.buffer = lines.pop();
        lines.filter(Boolean).forEach((line) => this._handleLine(line));
      });
      child.stderr.setEncoding('utf8');
      child.stderr.on('data', (chunk) => { stderr = (stderr + chunk).slice(-4000); });
      child.once('error', (error) => {
        this.lastError = error.message;
        if (this.startReject) this.startReject(error);
        this._emitStatus('error', { message: error.message });
      });
      child.once('exit', (code) => {
        if (this.child === child) this.child = null;
        this.ready = false;
        this.currentRecognition = null;
        const error = new Error(stderr.trim() || `本機語音服務停止（代碼 ${code}）`);
        for (const pending of this.pending.values()) pending.reject(error);
        this.pending.clear();
        if (this.startReject) this.startReject(error);
        if (this.wanted) {
          this._emitStatus('restarting', { message: error.message });
          clearTimeout(this.restartTimer);
          this.restartTimer = setTimeout(() => {
            this.start().catch((startError) => this._emitStatus('error', { message: startError.message }));
          }, 2000);
        }
      });
    });
    return this.startPromise;
  }

  _handleLine(line) {
    let message;
    try { message = JSON.parse(line); } catch (_) { return; }
    if (message.type === 'ready') {
      this.ready = true;
      this.engine = message.engine;
      this.lastError = null;
      this._emitStatus('ready', { engine: message.engine, culture: message.culture });
      if (this.startResolve) this.startResolve(this.getStatus());
      this._pump();
      return;
    }
    if (message.type === 'recognition') {
      const pending = this.pending.get(message.id);
      if (pending) {
        this.pending.delete(message.id);
        pending.resolve(message);
      }
      this.currentRecognition = null;
      if (message.action === 'wake' && message.confidence >= 0.35 && message.text && containsWakeWord(message.text, this.assistantName)) {
        this.emit('wake', { text: message.text, confidence: message.confidence });
      }
      this._pump();
      return;
    }
    if (message.type === 'configured' || message.type === 'stopped') {
      const pending = this.pending.get(message.id);
      if (pending) { this.pending.delete(message.id); pending.resolve(message); }
      return;
    }
    if (message.type === 'error') {
      const error = new Error(message.message || '本機語音操作失敗');
      this.lastError = error.message;
      const pending = this.pending.get(message.id);
      if (pending) { this.pending.delete(message.id); pending.reject(error); }
      if (this.currentRecognition && (!message.id || this.currentRecognition.id === message.id)) {
        this.currentRecognition = null;
      }
      this._emitStatus('error', { message: error.message, fatal: Boolean(message.fatal) });
      if (message.fatal && this.startReject) this.startReject(error);
      this._pump();
    }
  }

  _request(action, payload = {}) {
    if (!this.child || !this.ready) return Promise.reject(new Error('本機語音服務尚未就緒'));
    const id = `voice-${++this.nextId}`;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.child.stdin.write(JSON.stringify({ id, action, ...payload }) + '\n', 'utf8', (error) => {
        if (!error) return;
        const pending = this.pending.get(id);
        if (pending) { this.pending.delete(id); pending.reject(error); }
      });
    });
  }

  async configure({ assistantName, wakeEnabled = true }) {
    if (assistantName) this.assistantName = String(assistantName).trim().slice(0, 20) || 'PIS';
    this.wakeEnabled = Boolean(wakeEnabled);
    if (!this.ready) await this.start();
    const result = await this._request('configure', { assistantName: this.assistantName });
    this._pump();
    return result;
  }

  listen() {
    if (this.queue.some((item) => item.kind === 'listen') || this.currentRecognition?.kind === 'listen') {
      return Promise.reject(new Error('已經正在聆聽，請先說完或取消'));
    }
    return new Promise((resolve, reject) => {
      this.queue.push({ kind: 'listen', resolve, reject });
      this._pump();
    });
  }

  recognizeFile(filePath) {
    return new Promise((resolve, reject) => {
      this.queue.push({ kind: 'file', filePath, resolve, reject });
      this._pump();
    });
  }

  _pump() {
    if (!this.ready || this.speaking || this.currentRecognition || !this.child) return;
    const queued = this.queue.shift();
    if (queued) {
      const action = queued.kind === 'file' ? 'recognize_file' : 'listen';
      const id = `voice-${++this.nextId}`;
      this.currentRecognition = { id, kind: queued.kind };
      this.pending.set(id, { resolve: queued.resolve, reject: queued.reject });
      this._emitStatus('listening', { mode: queued.kind });
      const payload = { id, action };
      if (queued.kind === 'file') payload.filePath = queued.filePath;
      this.child.stdin.write(JSON.stringify(payload) + '\n', 'utf8', (error) => {
        if (!error) return;
        const pending = this.pending.get(id);
        if (pending) { this.pending.delete(id); pending.reject(error); }
        this.currentRecognition = null;
        this._pump();
      });
      return;
    }
    if (!this.wakeEnabled || !this.wanted) return;
    const id = `voice-${++this.nextId}`;
    this.currentRecognition = { id, kind: 'wake' };
    this.pending.set(id, { resolve: () => {}, reject: () => {} });
    this.child.stdin.write(JSON.stringify({ id, action: 'wake' }) + '\n', 'utf8');
  }

  cancelListen() {
    this.queue = this.queue.filter((item) => {
      if (item.kind !== 'listen') return true;
      item.resolve({ text: '', cancelled: true });
      return false;
    });
    if (this.currentRecognition?.kind === 'listen') {
      const pending = this.pending.get(this.currentRecognition.id);
      if (pending) pending.resolve({ text: '', cancelled: true });
      this.pending.delete(this.currentRecognition.id);
      this.currentRecognition = null;
      const child = this.child;
      this.child = null;
      this.ready = false;
      this.killImpl(child);
      if (this.wanted) {
        clearTimeout(this.restartTimer);
        this.restartTimer = setTimeout(() => this.start().catch(() => {}), 100);
      }
    }
    return { cancelled: true };
  }

  async speak(text) {
    const content = String(text || '').trim();
    if (!content) return { ok: false, message: '沒有可播放的文字' };
    if (content.length > 4000) throw new Error('單次播音文字過長');
    this.stopSpeaking();
    this.speaking = true;
    const id = `speech-${++this.nextId}`;
    const child = this._spawnPowerShell(this.speakScriptPath);
    let stderr = '';
    return new Promise((resolve, reject) => {
      let completed = false;
      let stdoutBuffer = '';
      this.speech = { id, child, resolve, reject };
      child.stdout.setEncoding('utf8');
      child.stdout.on('data', (chunk) => {
        stdoutBuffer += chunk;
        const lines = stdoutBuffer.split(/\r?\n/);
        stdoutBuffer = lines.pop();
        for (const line of lines.filter(Boolean)) {
          let message;
          try { message = JSON.parse(line); } catch (_) { continue; }
          if (message.type === 'speech-started') this.emit('speech-start', message);
          if (message.type === 'speech-completed') {
            completed = true;
            this.emit('speech-end', message);
          }
          if (message.type === 'error') stderr += message.message;
        }
      });
      child.stderr.setEncoding('utf8');
      child.stderr.on('data', (chunk) => { stderr = (stderr + chunk).slice(-4000); });
      child.once('error', (error) => {
        if (this.speech?.id !== id) return;
        this.speech = null;
        this.speaking = false;
        reject(error);
        this._pump();
      });
      child.once('exit', () => {
        if (this.speech?.id !== id) return;
        this.speech = null;
        this.speaking = false;
        if (completed) resolve({ ok: true, id });
        else reject(new Error(stderr.trim() || '語音播放未完成'));
        this._pump();
      });
      child.stdin.write(JSON.stringify({ id, text: content }) + '\n', 'utf8');
      child.stdin.end();
    });
  }

  stopSpeaking() {
    const speech = this.speech;
    if (!speech) return { cancelled: false };
    this.speech = null;
    this.speaking = false;
    this.killImpl(speech.child);
    speech.resolve({ ok: false, cancelled: true });
    this._pump();
    return { cancelled: true };
  }

  async stop() {
    this.wanted = false;
    this.wakeEnabled = false;
    clearTimeout(this.restartTimer);
    this.stopSpeaking();
    const error = new Error('語音服務已關閉');
    for (const item of this.queue) item.reject(error);
    this.queue = [];
    for (const pending of this.pending.values()) pending.reject(error);
    this.pending.clear();
    this.currentRecognition = null;
    this.ready = false;
    const child = this.child;
    this.child = null;
    this.killImpl(child);
    if (this.startReject) this.startReject(error);
    this.startResolve = null;
    this.startReject = null;
  }
}

module.exports = { VoiceManager, containsWakeWord, normalizeSpeech };
