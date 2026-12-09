const { app, BrowserWindow, ipcMain, Tray, Menu, nativeImage } = require('electron');
const path = require('path');
const Store = require('electron-store');
const { BackendManager } = require('./backend-manager');
const { VoiceManager } = require('./voice-manager');
const { InputWindowManager } = require('./input-window-manager');

const hasSingleInstanceLock = app.requestSingleInstanceLock();
if (!hasSingleInstanceLock) app.quit();

if (process.argv.includes('--remote-debugging-port')) {
  const port = parseInt(process.argv[process.argv.indexOf('--remote-debugging-port') + 1] || '9225', 10);
  app.commandLine.appendSwitch('remote-debugging-port', String(port));
}

const store = new Store({
  name: 'pis-doll-position',
  defaults: {
    x: null, y: null, width: 680, height: 420,
    isMinimized: false, isHidden: false,
    role: 'butler-male',
    inputBoxX: null, inputBoxY: null,
    inputBoxWidth: 480, inputBoxHeight: 240,
    layoutVersion: 3,
  },
});

let mainWindow = null;
let tray = null;
let willQuit = false;
let backend = null;
let voice = null;
let inputWindows = null;
let backendStatus = { status: 'stopped' };
let stoppingBackend = false;

function startBackend() {
  const projectRoot = app.isPackaged
    ? path.join(process.resourcesPath, 'backend')
    : path.resolve(__dirname, '..');
  backend = new BackendManager({
    projectRoot,
    resourcesPath: app.isPackaged ? process.resourcesPath : null,
    pythonPath: app.isPackaged ? null : (process.env.PIS_PYTHON || null),
    dbPath: path.join(app.getPath('userData'), 'data', 'pis.db'),
    logDir: path.join(app.getPath('userData'), 'logs'),
  });
  backend.on('status', (status) => {
    backendStatus = status;
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('backend-status', status);
    }
  });
  return backend.start().catch((error) => {
    backendStatus = { status: 'error', message: error.message };
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('backend-status', backendStatus);
    }
    throw error;
  });
}

function sendVoiceEvent(data) {
  if (mainWindow && !mainWindow.isDestroyed()) {
    mainWindow.webContents.send('voice-event', data);
  }
}

function createVoice() {
  if (voice) return voice;
  voice = new VoiceManager();
  voice.on('status', (status) => sendVoiceEvent({ type: 'status', ...status }));
  voice.on('wake', (result) => sendVoiceEvent({ type: 'wake', ...result }));
  voice.on('speech-start', (result) => sendVoiceEvent({ type: 'speech-start', ...result }));
  voice.on('speech-end', (result) => sendVoiceEvent({ type: 'speech-end', ...result }));
  return voice;
}

async function startVoice() {
  const manager = createVoice();
  try {
    return await manager.start();
  } catch (error) {
    const status = { ...manager.getStatus(), available: false, error: error.message };
    sendVoiceEvent({ type: 'status', status: 'error', ...status });
    return status;
  }
}

function createInputWindow() {
  if (!inputWindows) {
    inputWindows = new InputWindowManager({
      store,
      getMainWindow: () => mainWindow,
      isQuitting: () => willQuit || stoppingBackend,
      onEvent: (message) => {
        if (mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.webContents.send('input-event', message);
        }
      },
    });
  }
  return inputWindows.create();
}

function createWindow() {
  // 此視窗只承載人物與跟隨人物的 PIS 泡泡，不包含輸入框。
  const width = 680;
  const height = 420;
  let x = store.get('x');
  let y = store.get('y');
  const { screen } = require('electron');
  const primaryDisplay = screen.getPrimaryDisplay();
  const area = primaryDisplay.workArea;

  if (store.get('layoutVersion', 1) !== 3) {
    x = null;
    y = null;
    store.set({
      layoutVersion: 3,
      inputBoxX: null,
      inputBoxY: null,
      inputBoxWidth: 480,
      inputBoxHeight: 240,
    });
  }
  if (x === null || y === null || x < area.x || y < area.y
      || x > area.x + area.width - width || y > area.y + area.height - height) {
    x = Math.max(area.x, Math.floor(area.x + area.width - width - 24));
    y = Math.max(area.y, Math.floor(area.y + area.height - height - 24));
  }

  mainWindow = new BrowserWindow({
    x, y, width, height,
    frame: false,
    transparent: true,
    acceptFirstMouse: true,
    alwaysOnTop: true,
    resizable: false,
    skipTaskbar: false,
    hasShadow: false,
    thickFrame: false,
    roundedCorners: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  // 主窗口設為 'floating' 層級，讓輸入框的 'screen-saver' 層級可以蓋住它。
  mainWindow.setAlwaysOnTop(true, 'floating');

  mainWindow.setIgnoreMouseEvents(false);
  mainWindow.loadFile(path.join(__dirname, 'renderer', 'index.html'));

  mainWindow.on('move', () => {
    if (!mainWindow || mainWindow.isDestroyed()) return;
    const pos = mainWindow.getPosition();
    store.set('x', pos[0]);
    store.set('y', pos[1]);
  });

  mainWindow.on('close', (event) => {
    if (!willQuit) {
      event.preventDefault();
      mainWindow.hide();
    }
    store.set('isHidden', willQuit || mainWindow.isVisible() === false);
    store.set('isMinimized', false);
  });
  mainWindow.on('closed', () => { mainWindow = null; });
  mainWindow.on('blur', () => {
    if (inputWindows && inputWindows.window && !inputWindows.window.isDestroyed()
        && inputWindows.window.isVisible()) {
      inputWindows.window.focus();
    }
  });
}

ipcMain.on('set-ignore-mouse-events', (_event, ignore) => {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  mainWindow.setIgnoreMouseEvents(Boolean(ignore), { forward: true });
});

ipcMain.on('move-window', (_event, pos) => {
  if (!mainWindow || mainWindow.isDestroyed() || !pos) return;
  if (!Number.isFinite(pos.x) || !Number.isFinite(pos.y)) return;
  // 使用固定設計尺寸，絕不把 Windows DPI 回報的外框誤差累加回去。
  mainWindow.setBounds({ x: Math.round(pos.x), y: Math.round(pos.y), width: 680, height: 420 });
});

ipcMain.on('move-input-window', (_event, pos) => {
  if (!inputWindows || !pos || ![pos.x, pos.y].every(Number.isFinite)) return;
  const bounds = inputWindows._bounds();
  inputWindows.window.setBounds({
    x: Math.round(pos.x),
    y: Math.round(pos.y),
    width: bounds.width,
    height: bounds.height,
  });
  inputWindows._remember();
});

function createTray() {
  const iconPath = path.join(__dirname, 'renderer', 'assets', 'tray-icon.png');
  const img = nativeImage.createFromPath(iconPath);
  const trayImage = img.isEmpty() ? nativeImage.createFromDataURL(createTraySVG()) : img;
  tray = new Tray(trayImage.resize({ width: 16, height: 16 }));
  tray.setToolTip('PIS 桌面玩偶');
  const contextMenu = Menu.buildFromTemplate([
    { label: '顯示玩偶', click: () => showMain() },
    { label: '退出', click: () => quitApp() },
  ]);
  tray.setContextMenu(contextMenu);
  tray.on('click', () => {
    if (mainWindow.isVisible()) {
      mainWindow.hide();
      store.set('isHidden', true);
    } else {
      showMain();
    }
  });
}

function createTraySVG() {
  const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><circle cx="8" cy="8" r="7" fill="#4A90D9" stroke="#fff" stroke-width="1"/><text x="8" y="12" text-anchor="middle" font-size="9" fill="white">P</text></svg>';
  return 'data:image/svg+xml;base64,' + Buffer.from(svg).toString('base64');
}

function showMain() {
  if (mainWindow) {
    mainWindow.show();
    mainWindow.focus();
    store.set('isHidden', false);
  }
}

function quitApp() {
  willQuit = true;
  app.quit();
}

function minimizeWindow() {
  if (mainWindow) {
    mainWindow.minimize();
    store.set('isMinimized', true);
  }
}

function switchRole(role, notifyRenderer = true) {
  store.set('role', role);
  if (inputWindows) inputWindows.send({ type: 'role', role });
  // Renderer 自己發起的切換已更新畫面，不再回送形成循環。
  if (notifyRenderer && mainWindow) mainWindow.webContents.send('role-switch', { role });
}

function saveInputBoxPosition(pos) {
  if (inputWindows) inputWindows.setBounds(pos);
}

function getInputBoxPosition() {
  return inputWindows ? inputWindows.getBounds() : null;
}

function setupIPC() {
  ipcMain.on('minimize', () => minimizeWindow());
  ipcMain.on('close', () => { mainWindow.hide(); store.set('isHidden', true); });
  ipcMain.on('toggle', () => {
    if (mainWindow.isVisible()) { mainWindow.hide(); store.set('isHidden', true); }
    else showMain();
  });
  ipcMain.on('role-switch', (_event, { role }) => switchRole(role, false));
  ipcMain.on('save-input-box-pos', (_event, pos) => saveInputBoxPosition(pos));
  ipcMain.handle('get-input-box-pos', () => getInputBoxPosition());
  ipcMain.handle('get-window-layout', () => inputWindows ? inputWindows.getLayout() : null);
  ipcMain.handle('input-window-command', (event, message) => {
    if (!inputWindows) createInputWindow();
    return inputWindows.command(event, message);
  });
  ipcMain.on('input-window-event', (event, message) => {
    if (inputWindows) inputWindows.receive(event, message);
  });
  ipcMain.handle('input-window-resize', (event, message) => {
    return inputWindows ? inputWindows.resize(event, message) : false;
  });
  ipcMain.handle('input-window-move', (event, message) => {
    return inputWindows ? inputWindows.move(event, message) : false;
  });
  ipcMain.handle('get-store', () => ({
    role: store.get('role', 'butler-male'),
    x: store.get('x'),
    y: store.get('y'),
  }));
  ipcMain.handle('get-backend-status', () => backendStatus);
  ipcMain.handle('voice-start', () => startVoice());
  ipcMain.handle('voice-get-status', () => createVoice().getStatus());
  ipcMain.handle('voice-configure', async (_event, config) => {
    const manager = createVoice();
    if (!manager.ready) {
      const status = await startVoice();
      if (!status.available) return status;
    }
    return manager.configure(config || {});
  });
  ipcMain.handle('voice-listen', async () => {
    const manager = createVoice();
    if (!manager.ready) await manager.start();
    return manager.listen();
  });
  ipcMain.handle('voice-cancel-listen', () => createVoice().cancelListen());
  ipcMain.handle('voice-speak', (_event, text) => createVoice().speak(text));
  ipcMain.handle('voice-stop-speaking', () => createVoice().stopSpeaking());
}

if (hasSingleInstanceLock) {
  app.whenReady().then(async () => {
    setupIPC();
    const backendStarting = startBackend();
    createWindow();
    createInputWindow();
    createTray();
    startVoice();
    await backendStarting;
    app.on('activate', () => {
      if (!mainWindow || mainWindow.isDestroyed()) createWindow();
    });
  }).catch((error) => {
    console.error('[PIS] 啟動失敗：', error);
  });

  app.on('second-instance', () => showMain());
}

app.on('before-quit', (event) => {
  willQuit = true;
  if (stoppingBackend) return;
  const stopping = [];
  if (backend && backend.owned) stopping.push(backend.stop());
  if (voice) stopping.push(voice.stop());
  if (!stopping.length) return;
  event.preventDefault();
  stoppingBackend = true;
  Promise.allSettled(stopping).finally(() => {
    willQuit = true;
    app.quit();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

module.exports = {
  showMain, quitApp, switchRole, minimizeWindow, createWindow,
  createInputWindow, startBackend, startVoice,
};
