const { app, BrowserWindow, ipcMain, Tray, Menu, nativeImage } = require('electron');
const path = require('path');
const Store = require('electron-store');





if (process.argv.includes('--remote-debugging-port')) {
  const port = parseInt(process.argv[process.argv.indexOf('--remote-debugging-port') + 1] || '9225', 10);
  app.commandLine.appendSwitch('remote-debugging-port', String(port));
}

const store = new Store({
  name: 'pis-doll-position',
  defaults: {
    x: null, y: null, width: 280, height: 380,
    isMinimized: false, isHidden: false,
    role: 'butler-male',
    inputBoxX: null, inputBoxY: null,
    inputBoxWidth: 320, inputBoxHeight: 60,
  },
});

let mainWindow = null;
let tray = null;
let willQuit = false;

function createWindow() {
  // 角色容器固定為 280 × 380；舊版誤存視窗尺寸不得裁切人物。
  const width = 280;
  const height = 380;
  let x = store.get('x');
  let y = store.get('y');
  const { screen } = require('electron');
  const primaryDisplay = screen.getPrimaryDisplay();
  const { width: sw, height: sh } = primaryDisplay.workAreaSize;

  if (x === null || y === null || x < 0 || y < 0 || x > sw - width || y > sh - height) {
    x = Math.floor(sw / 2 - width / 2);
    y = Math.floor(sh / 2 - height / 2);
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
    roundedCorners: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });

  // 啟動時先接收滑鼠，讓使用者能直接點到人物或角色按鈕。
  mainWindow.setIgnoreMouseEvents(false);

  mainWindow.loadFile(path.join(__dirname, 'renderer', 'index.html'));

  mainWindow.on('move', () => {
    const pos = mainWindow.getPosition();
    store.set('x', pos[0]);
    store.set('y', pos[1]);
  });

  mainWindow.on('close', (e) => {
    if (!willQuit) {
      e.preventDefault();
      mainWindow.hide();
    }
    store.set('isHidden', willQuit || mainWindow.isVisible() === false);
    store.set('isMinimized', false);
  });
}

// 只有人物非透明像素與可見控制項接收滑鼠，其餘區域保持桌面穿透。
ipcMain.on('set-ignore-mouse-events', (_event, ignore) => {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  mainWindow.setIgnoreMouseEvents(Boolean(ignore), { forward: true });
});

ipcMain.on('move-window', (_event, pos) => {
  if (!mainWindow || mainWindow.isDestroyed() || !pos) return;
  if (!Number.isFinite(pos.x) || !Number.isFinite(pos.y)) return;
  mainWindow.setPosition(Math.round(pos.x), Math.round(pos.y));
});

function createTray() {
  const iconPath = path.join(__dirname, 'renderer', 'assets', 'tray-icon.png');
  const img = nativeImage.createFromPath(iconPath);
  let trayImage;
  if (img.isEmpty()) {
    trayImage = nativeImage.createFromDataURL(createTraySVG());
  } else {
    trayImage = img;
  }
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

function restoreWindow() {
  if (mainWindow) {
    if (mainWindow.isMinimized()) mainWindow.restore();
    mainWindow.show();
    mainWindow.focus();
    store.set('isMinimized', false);
    store.set('isHidden', false);
  }
}

function switchRole(role, notifyRenderer = true) {
  store.set('role', role);
  // Renderer 自己發起的切換已更新畫面，不再回送形成循環。
  if (notifyRenderer && mainWindow) mainWindow.webContents.send('role-switch', { role });
}

function saveInputBoxPosition(pos) {
  store.set('inputBoxX', pos.x);
  store.set('inputBoxY', pos.y);
  store.set('inputBoxWidth', pos.width);
  store.set('inputBoxHeight', pos.height);
}

function getInputBoxPosition() {
  return {
    x: store.get('inputBoxX'),
    y: store.get('inputBoxY'),
    width: store.get('inputBoxWidth', 320),
    height: store.get('inputBoxHeight', 60),
  };
}

function setupIPC() {
  ipcMain.on('minimize', () => minimizeWindow());
  ipcMain.on('close', () => { mainWindow.hide(); store.set('isHidden', true); });
  ipcMain.on('toggle', () => {
    if (mainWindow.isVisible()) { mainWindow.hide(); store.set('isHidden', true); }
    else showMain();
  });
  ipcMain.on('role-switch', (_event, { role }) => switchRole(role, false));
  ipcMain.on('save-input-box-pos', (event, pos) => saveInputBoxPosition(pos));
  ipcMain.handle('get-input-box-pos', () => getInputBoxPosition());
  ipcMain.handle('get-store', () => ({
    role: store.get('role', 'butler-male'),
    x: store.get('x'),
    y: store.get('y'),
  }));
}

app.whenReady().then(() => {
  createWindow();
  createTray();
  setupIPC();
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});

module.exports = { showMain, quitApp, switchRole, minimizeWindow, createWindow };
