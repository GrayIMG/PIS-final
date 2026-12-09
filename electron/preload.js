/** 人物頁的安全 IPC 橋接；獨立輸入浮窗使用 input-preload.js。 */
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('pis', {
  minimize: () => ipcRenderer.send('minimize'),
  close: () => ipcRenderer.send('close'),
  toggle: () => ipcRenderer.send('toggle'),
  switchRole: (role) => ipcRenderer.send('role-switch', { role }),

  createInputWindow: () => ipcRenderer.invoke('input-window-command', { type: 'create' }),
  inputCommand: (message) => ipcRenderer.invoke('input-window-command', message),
  saveInputBoxPosition: (pos) => ipcRenderer.send('save-input-box-pos', pos),
  getInputBoxPosition: () => ipcRenderer.invoke('get-input-box-pos'),
  getWindowLayout: () => ipcRenderer.invoke('get-window-layout'),
  onInputEvent: (callback) => {
    ipcRenderer.on('input-event', (_event, message) => callback(message));
  },
  getStore: () => ipcRenderer.invoke('get-store'),
  getBackendStatus: () => ipcRenderer.invoke('get-backend-status'),

  voiceStart: () => ipcRenderer.invoke('voice-start'),
  voiceGetStatus: () => ipcRenderer.invoke('voice-get-status'),
  voiceConfigure: (config) => ipcRenderer.invoke('voice-configure', config),
  voiceListen: () => ipcRenderer.invoke('voice-listen'),
  voiceCancelListen: () => ipcRenderer.invoke('voice-cancel-listen'),
  voiceSpeak: (text) => ipcRenderer.invoke('voice-speak', text),
  voiceStopSpeaking: () => ipcRenderer.invoke('voice-stop-speaking'),
  onVoiceEvent: (callback) => {
    ipcRenderer.on('voice-event', (_event, data) => callback(data));
  },

  setIgnoreMouseEvents: (ignore) => ipcRenderer.send('set-ignore-mouse-events', ignore),
  moveWindow: (pos) => ipcRenderer.send('move-window', pos),
  onRoleSwitch: (callback) => {
    ipcRenderer.on('role-switch', (_event, data) => callback(data));
  },
  onBackendStatus: (callback) => {
    ipcRenderer.on('backend-status', (_event, data) => callback(data));
  },
});
