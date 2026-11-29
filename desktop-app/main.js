// BAZAR для Windows: окно Electron, которое открывает форум с вашего сервера.
const { app, BrowserWindow, shell, session } = require('electron');
const fs = require('node:fs');
const path = require('node:path');

let BASE = '';
try {
  BASE = String(JSON.parse(fs.readFileSync(path.join(__dirname, 'config.json'), 'utf8')).url || '').replace(/\/+$/, '');
} catch (e) { /* ниже покажем понятную ошибку */ }

app.setAppUserModelId('com.exg.forum.desktop'); // нужно Windows для уведомлений

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  let win = null;
  app.on('second-instance', () => {
    if (win) { if (win.isMinimized()) win.restore(); win.focus(); }
  });

  const sameOrigin = (u) => { try { return new URL(u).origin === new URL(BASE).origin; } catch (e) { return false; } };

  function createWindow() {
    win = new BrowserWindow({
      width: 1280, height: 860, minWidth: 420, minHeight: 600,
      backgroundColor: '#000000', title: 'BAZAR', autoHideMenuBar: true,
      icon: path.join(__dirname, 'build', 'icon.png'),
      webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true },
    });

    // камера, микрофон (звонки, голосовые), уведомления — только для нашего сервера
    const allowed = new Set(['media', 'notifications', 'fullscreen', 'clipboard-sanitized-write', 'display-capture']);
    session.defaultSession.setPermissionRequestHandler((wc, perm, cb) => cb(allowed.has(perm) && sameOrigin(wc.getURL())));
    session.defaultSession.setPermissionCheckHandler((wc, perm, origin) => allowed.has(perm) && sameOrigin(origin));

    // внешние ссылки — в обычном браузере, свои — внутри приложения
    win.webContents.setWindowOpenHandler(({ url }) => {
      if (sameOrigin(url)) return { action: 'allow' };
      if (/^https?:/i.test(url)) shell.openExternal(url);
      return { action: 'deny' };
    });
    win.webContents.on('will-navigate', (e, url) => {
      if (url.startsWith('file:') || sameOrigin(url)) return;
      e.preventDefault();
      if (/^https?:/i.test(url)) shell.openExternal(url);
    });

    // нет сети / сервер спит (бесплатный хостинг) — показываем страницу с кнопкой «Повторить»
    win.webContents.on('did-fail-load', (e, code, desc, url, isMainFrame) => {
      if (!isMainFrame || code === -3) return; // -3 = отмена загрузки
      win.loadFile(path.join(__dirname, 'offline.html'), { query: { url: BASE + '/forum', err: desc } });
    });

    if (!BASE) {
      win.loadFile(path.join(__dirname, 'offline.html'), { query: { url: '', err: 'Не задан адрес сервера (config.json)' } });
    } else {
      win.loadURL(BASE + '/forum');
    }
  }

  app.whenReady().then(createWindow);
  app.on('window-all-closed', () => app.quit());
  app.on('activate', () => { if (BrowserWindow.getAllWindows().length === 0) createWindow(); });
}
