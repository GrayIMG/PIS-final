/**
 * PIS 桌面玩偶 — 娃娃元件
 *
 * 使用 Canvas + PNG 渲染角色，管理動畫狀態、拖曳、表情切換。
 */

'use strict';

class Doll {
  constructor() {
    this.container = document.getElementById('doll-container');
    this.canvas = document.getElementById('doll-canvas');
    this.ctx = this.canvas ? this.canvas.getContext('2d') : null;
    this.statusIndicator = document.getElementById('status-indicator');
    this.rolePanel = document.getElementById('role-panel');

    this.currentRole = 'butler-male';
    this.currentExpression = 'idle';

    this.isDragging = false;
    this.dragOffsetX = 0;
    this.dragOffsetY = 0;

    this.roles = {};
    this.animationId = null;
    this._ignoreMouseEvents = null;

    this._bindEvents();
  }

  _bindEvents() {
    this.container.addEventListener('mousedown', (e) => this._onDragStart(e));
    document.addEventListener('mousemove', (e) => {
      this._updateMousePassthrough(e);
      this._onDrag(e);
    });
    document.addEventListener('mouseup', () => this._onDragEnd());

    const switchBtn = document.getElementById('role-switch-btn');
    if (switchBtn) {
      switchBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        this._toggleRolePanel();
      });
    }
  }

  _updateMousePassthrough(e) {
    if (!window.pis || !window.pis.setIgnoreMouseEvents) return;
    const target = e.target;
    const control = target && typeof target.closest === 'function'
      ? target.closest('.role-switch-btn, #role-panel, #chat-bubble, #input-box')
      : null;
    let onCharacter = false;

    if (!control && target === this.canvas && this.ctx) {
      const rect = this.canvas.getBoundingClientRect();
      const x = Math.floor((e.clientX - rect.left) * this.canvas.width / rect.width);
      const y = Math.floor((e.clientY - rect.top) * this.canvas.height / rect.height);
      if (x >= 0 && y >= 0 && x < this.canvas.width && y < this.canvas.height) {
        onCharacter = this.ctx.getImageData(x, y, 1, 1).data[3] > 16;
      }
    }

    const ignore = !(this.isDragging || control || onCharacter);
    if (ignore !== this._ignoreMouseEvents) {
      this._ignoreMouseEvents = ignore;
      window.pis.setIgnoreMouseEvents(ignore);
    }
  }

  registerRole(roleModule) {
    this.roles[roleModule.roleId] = roleModule;
  }

  _toggleRolePanel() {
    this.rolePanel.classList.toggle('visible');
  }

  switchRole(roleId) {
    if (!this.roles[roleId]) {
      console.warn(`[Doll] 找不到角色: ${roleId}`);
      return;
    }
    if (this.currentRole === roleId) return;
    this.currentRole = roleId;
    this.container.setAttribute('data-role', roleId);
    document.querySelectorAll('.role-option').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.role === roleId);
    });
    this._render();
    if (window.pis && window.pis.switchRole) {
      window.pis.switchRole(roleId);
    }
  }

  render(expression) {
    this.currentExpression = expression || 'idle';
    this._render();
  }

  _render() {
    if (!this.canvas || !this.ctx) return;
    const role = this.roles[this.currentRole];
    if (!role) return;
    const expression = this.currentExpression || 'idle';

    // 直接繪製到現有 canvas
    this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    role.draw(this.ctx, expression, 1);
  }

  _onDragStart(e) {
    if (e.target.closest('.role-switch-btn') || e.target.closest('#role-panel')) return;
    this.isDragging = true;
    this._didDrag = false;
    this.dragOffsetX = e.clientX - this.container.offsetLeft;
    this.dragOffsetY = e.clientY - this.container.offsetTop;
    this.dragStartScreenX = e.screenX;
    this.dragStartScreenY = e.screenY;
    this.dragWindowStartX = e.screenX - e.clientX;
    this.dragWindowStartY = e.screenY - e.clientY;
    this.container.style.transition = 'none';
    this.container.style.cursor = 'grabbing';
    e.preventDefault();
  }

  _onDrag(e) {
    if (!this.isDragging) return;
    if (Math.abs(e.screenX - this.dragStartScreenX) > 4 || Math.abs(e.screenY - this.dragStartScreenY) > 4) {
      this._didDrag = true;
    }
    if (window.pis && window.pis.moveWindow && Number.isFinite(e.screenX)) {
      // 移動整個無邊框視窗，避免把人物拖出固定 Canvas 後遭到裁切。
      window.pis.moveWindow({
        x: this.dragWindowStartX + e.screenX - this.dragStartScreenX,
        y: this.dragWindowStartY + e.screenY - this.dragStartScreenY,
      });
      return;
    }

    // 瀏覽器測試環境沒有 Electron IPC 時，保留容器拖曳降級。
    this.container.style.left = (e.clientX - this.dragOffsetX) + 'px';
    this.container.style.top = (e.clientY - this.dragOffsetY) + 'px';
  }

  _onDragEnd() {
    if (!this.isDragging) return;
    this.isDragging = false;
    this.container.style.transition = '';
    this.container.style.cursor = 'grab';
    if (!this._didDrag && typeof CustomEvent === 'function') {
      this.container.dispatchEvent(new CustomEvent('doll-click', { bubbles: true }));
    }
    this._didDrag = false;
  }

  setStatus(state) {
    this.currentStatus = state || 'idle';
    this.statusIndicator.className = 'status-indicator';
    if (this.currentStatus !== 'idle') {
      this.statusIndicator.classList.add(this.currentStatus);
    }

    const poseByStatus = {
      idle: 'idle',
      listening: 'listening',
      waiting: 'listening',
      speaking: 'talking',
      thinking: 'thinking',
      working: 'working',
      resting: 'sleepy',
      alert: 'alert',
      error: 'concerned',
    };
    this.render(poseByStatus[this.currentStatus] || 'idle');
  }

  wave() {
    if (this._waveTimer) clearTimeout(this._waveTimer);
    this.render('greeting');
    this._waveTimer = setTimeout(() => {
      // 若期間已切入說話或其他姿勢，不用舊計時器覆蓋新狀態。
      if (this.currentExpression === 'greeting') this.render('idle');
      this._waveTimer = null;
    }, 800);
  }

  hideRolePanel() {
    this.rolePanel.classList.remove('visible');
  }

  init() {
    if (this.canvas && !this.ctx) {
      this.ctx = this.canvas.getContext('2d');
    }

    // 先註冊實際 PNG 角色，再開始繪製，避免初始化介面不一致。
    if (typeof window.butlerCanvas !== 'undefined') {
      Object.values(window.butlerCanvas.roles).forEach((roleModule) => {
        this.registerRole(roleModule);
      });
    }
    this.container.setAttribute('data-role', this.currentRole);
    this.render('idle');
    this._loadSavedRole();

    // 圖片是非同步載入；完成後必須重繪目前角色與姿勢。
    if (typeof window.butlerCanvas !== 'undefined' && window.butlerCanvas.loadImages) {
      window.butlerCanvas.loadImages().then((results) => {
        this._render();
        const failed = results.filter((result) => !result.ok);
        if (failed.length) {
          console.warn('[Doll] 部分角色圖片載入失敗:', failed);
        }
      }).catch((error) => {
        console.error('[Doll] 角色圖片載入流程失敗:', error);
      });
    }
  }

  async _loadSavedRole() {
    try {
      if (window.pis && window.pis.getStore) {
        const store = await window.pis.getStore();
        if (store.role && this.roles[store.role]) {
          this.currentRole = store.role;
          this.container.setAttribute('data-role', store.role);
          document.querySelectorAll('.role-option').forEach((btn) => {
            btn.classList.toggle('active', btn.dataset.role === store.role);
          });
          this._render();
        }
      }
    } catch (e) {
      console.warn('[Doll] 讀取記憶角色失敗:', e);
    }
  }

  destroy() {
    if (this.animationId) {
      cancelAnimationFrame(this.animationId);
    }
    if (this._waveTimer) {
      clearTimeout(this._waveTimer);
      this._waveTimer = null;
    }
  }
}

if (typeof window !== 'undefined') {
  window.Doll = Doll;
}
