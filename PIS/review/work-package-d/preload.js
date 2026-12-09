/**
 * PIS 桌面玩偶 — IPC 預載橋接
 *
 * 暴露安全的 IPC 方法給渲染進程使用。
 */

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('pis', {
  // 窗口控制
  minimize: () => ipcRenderer.send('minimize'),
  close: () => ipcRenderer.send('close'),
  toggle: () => ipcRenderer.send('toggle'),

  // 角色切換
  switchRole: (role) => ipcRenderer.send('role-switch', { role }),

  // 輸入框位置
  saveInputBoxPosition: (pos) => ipcRenderer.send('save-input-box-pos', pos),
  getInputBoxPosition: () => ipcRenderer.invoke('get-input-box-pos'),
  getStore: () => ipcRenderer.invoke('get-store'),

  // 依滑鼠下方的人物像素或控制項，動態切換桌面穿透。
  setIgnoreMouseEvents: (ignore) => ipcRenderer.send('set-ignore-mouse-events', ignore),
  moveWindow: (pos) => ipcRenderer.send('move-window', pos),

  // 監聽主進程通知
  onRoleSwitch: (callback) => {
    ipcRenderer.on('role-switch', (_event, data) => callback(data));
  },
});
