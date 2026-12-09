'use strict';

const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('pisInput', {
  ready: () => ipcRenderer.send('input-window-event', { type: 'ready' }),
  send: (message) => ipcRenderer.send('input-window-event', message),
  command: (message) => ipcRenderer.invoke('input-window-command', message),
  resize: (message) => ipcRenderer.invoke('input-window-resize', message),
  move: (message) => ipcRenderer.invoke('input-window-move', message),
  onMessage: (callback) => {
    ipcRenderer.on('input-window-message', (_event, message) => callback(message));
  },
});
