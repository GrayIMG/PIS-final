'use strict';

const { EventEmitter } = require('events');
const fs = require('fs');
const http = require('http');
const path = require('path');
const { spawn } = require('child_process');

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

class BackendManager extends EventEmitter {
  constructor(options) {
    super();
    this.projectRoot = options.projectRoot;
    this.resourcesPath = options.resourcesPath || null;
    this.pythonPath = options.pythonPath || null;
    this.dbPath = options.dbPath;
    this.logDir = options.logDir;
    this.host = options.host || '127.0.0.1';
    this.port = options.port || 8765;
    this.env = options.env || process.env;
    this.spawnImpl = options.spawnImpl || spawn;
    this.startTimeoutMs = options.startTimeoutMs || 30000;
    this.pollIntervalMs = options.pollIntervalMs || 300;
    this.child = null;
    this.owned = false;
    this.state = 'stopped';
    this.startPromise = null;
  }

  get healthUrl() {
    return `http://${this.host}:${this.port}/health`;
  }

  _status(status, detail = {}) {
    this.state = status;
    this.emit('status', { status, ...detail });
  }

  requestHealth(timeoutMs = 5000) {
    return new Promise((resolve, reject) => {
      const request = http.get(this.healthUrl, { timeout: timeoutMs }, (response) => {
        let body = '';
        response.setEncoding('utf8');
        response.on('data', (chunk) => { body += chunk; });
        response.on('end', () => {
          if (response.statusCode !== 200) {
            reject(new Error(`健康檢查回應 ${response.statusCode}`));
            return;
          }
          try {
            resolve(JSON.parse(body));
          } catch (error) {
            reject(new Error('健康檢查不是有效 JSON'));
          }
        });
      });
      request.on('timeout', () => request.destroy(new Error('健康檢查逾時')));
      request.on('error', reject);
    });
  }

  _resolvePython() {
    // 正式版只能使用隨附 Python，避免依賴開發機或誤用其他環境。
    if (this.resourcesPath) {
      const bundled = path.join(this.resourcesPath, 'python', 'python.exe');
      if (!fs.existsSync(bundled)) {
        throw new Error('正式版本缺少內建 Python，請重新取得完整 PIS 套件');
      }
      return bundled;
    }
    const candidates = [
      this.pythonPath,
      this.env.PIS_PYTHON,
      path.join(this.projectRoot, '.venv', 'Scripts', 'python.exe'),
    ].filter(Boolean);
    for (const candidate of candidates) {
      if (fs.existsSync(candidate)) return candidate;
    }
    if (this.pythonPath || this.env.PIS_PYTHON) {
      throw new Error(`找不到指定的 Python：${this.pythonPath || this.env.PIS_PYTHON}`);
    }
    return 'python';
  }

  async start() {
    if (this.state === 'ready') return { reused: !this.owned };
    if (this.startPromise) return this.startPromise;
    this.startPromise = this._start();
    try {
      return await this.startPromise;
    } finally {
      this.startPromise = null;
    }
  }

  async _start() {
    this._status('starting', { healthUrl: this.healthUrl });
    try {
      const existing = await this.requestHealth();
      if (existing.service !== 'pis') throw new Error('8765 連接埠被其他服務占用');
      this.owned = false;
      this._status('ready', { reused: true, healthUrl: this.healthUrl, health: existing });
      return { reused: true, health: existing };
    } catch (error) {
      if (String(error.message).includes('其他服務')) throw error;
    }

    const python = this._resolvePython();
    fs.mkdirSync(this.logDir, { recursive: true });
    fs.mkdirSync(path.dirname(this.dbPath), { recursive: true });
    const logFd = fs.openSync(path.join(this.logDir, 'backend.log'), 'a');
    let child;
    try {
      child = this.spawnImpl(python, ['-m', 'pis.ui.chat'], {
        cwd: this.projectRoot,
        env: {
          ...this.env,
          PYTHONPATH: path.join(this.projectRoot, 'src'),
          PIS_DB_PATH: this.dbPath,
          PIS_HOST: this.host,
          PIS_PORT: String(this.port),
          PYTHONIOENCODING: 'utf-8',
        },
        stdio: ['ignore', logFd, logFd],
        windowsHide: true,
      });
    } finally {
      fs.closeSync(logFd);
    }
    this.child = child;
    this.owned = true;

    child.once('error', (error) => {
      this._status('error', { message: `後端啟動失敗：${error.message}` });
    });
    child.once('exit', (code) => {
      const wasStopping = this.state === 'stopping' || this.state === 'stopped';
      this.child = null;
      this.owned = false;
      if (!wasStopping) {
        this._status('error', { message: `PIS 後端意外停止（代碼 ${code}）` });
      }
    });

    const deadline = Date.now() + this.startTimeoutMs;
    while (Date.now() < deadline) {
      if (this.state === 'error') throw new Error('PIS 後端未能啟動，請查看 backend.log');
      try {
        const health = await this.requestHealth();
        if (health.service !== 'pis') throw new Error('8765 連接埠被其他服務占用');
        this._status('ready', { reused: false, health, pid: child.pid });
        return { reused: false, health, pid: child.pid };
      } catch (error) {
        if (String(error.message).includes('其他服務')) {
          await this.stop();
          throw error;
        }
      }
      await sleep(this.pollIntervalMs);
    }
    await this.stop();
    throw new Error(`PIS 後端在 ${this.startTimeoutMs / 1000} 秒內未就緒`);
  }

  async stop() {
    const child = this.child;
    if (!child || !this.owned) {
      this._status('stopped');
      return;
    }
    this._status('stopping');
    this.child = null;
    this.owned = false;
    await new Promise((resolve) => {
      let finished = false;
      const done = () => {
        if (finished) return;
        finished = true;
        resolve();
      };
      const timer = setTimeout(done, 5000);
      if (process.platform === 'win32' && child.pid) {
        const killer = this.spawnImpl('taskkill', ['/pid', String(child.pid), '/T', '/F'], {
          windowsHide: true,
          stdio: 'ignore',
        });
        killer.once('error', done);
        killer.once('exit', () => {
          clearTimeout(timer);
          done();
        });
      } else {
        child.once('exit', () => {
          clearTimeout(timer);
          done();
        });
        child.kill('SIGTERM');
      }
    });
    this._status('stopped');
  }
}

module.exports = { BackendManager };
