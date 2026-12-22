/**
 * Electron Desktop & Steam Wrapper for 《夏末的星轨邮局》
 * Serves ../game over an ephemeral 127.0.0.1 HTTP server to avoid file:// ES Module & CORS issues.
 */

const { app, BrowserWindow, ipcMain, Menu } = require('electron');
const http = require('http');
const fs = require('fs');
const path = require('path');

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.svg': 'image/svg+xml',
  '.ico': 'image/x-icon',
  '.ogg': 'audio/ogg',
  '.wav': 'audio/wav',
  '.mp3': 'audio/mpeg',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
};

const GAME_DIR = fs.existsSync(path.join(__dirname, 'game', 'index.html'))
  ? path.join(__dirname, 'game')
  : path.resolve(__dirname, '..', 'game');

let mainWindow = null;
let staticServer = null;
let steamClient = null;

function initSteamworksSafe() {
  try {
    const steamworks = require('steamworks.js');
    const appId = Number(process.env.STEAM_APP_ID || 480);
    steamClient = steamworks.init(appId);
    console.log('[Steam] Steamworks initialized successfully for AppID:', appId);
  } catch (err) {
    steamClient = null;
    console.log('[Steam] Running in standalone mode (Steamworks unavailable):', err?.message || err);
  }
}

function getBackupFilePath() {
  return path.join(app.getPath('userData'), 'starlight_meta_backup.json');
}

function readBackupFile() {
  try {
    const fp = getBackupFilePath();
    if (!fs.existsSync(fp)) return null;
    return JSON.parse(fs.readFileSync(fp, 'utf-8'));
  } catch {
    return null;
  }
}

function writeBackupFile(meta) {
  try {
    const fp = getBackupFilePath();
    fs.mkdirSync(path.dirname(fp), { recursive: true });
    fs.writeFileSync(
      fp,
      JSON.stringify({ updatedAt: new Date().toISOString(), meta }, null, 2),
      'utf-8'
    );
    return true;
  } catch (err) {
    console.warn('[Desktop] Failed writing meta backup:', err);
    return false;
  }
}

function startStaticServer() {
  return new Promise((resolve, reject) => {
    const rootPrefix = path.resolve(GAME_DIR) + path.sep;
    const server = http.createServer((req, res) => {
      const reqUrl = (req.url || '/').split('?')[0];
      let relPath = decodeURIComponent(reqUrl === '/' ? '/index.html' : reqUrl);
      relPath = relPath.replace(/^\/+/, '');
      const fullPath = path.resolve(GAME_DIR, relPath);

      if (fullPath !== path.resolve(GAME_DIR) && !fullPath.startsWith(rootPrefix)) {
        res.writeHead(403);
        res.end('Forbidden');
        return;
      }

      fs.stat(fullPath, (err, stat) => {
        if (err || !stat.isFile()) {
          res.writeHead(404);
          res.end('Not found');
          return;
        }
        const ext = path.extname(fullPath).toLowerCase();
        const mime = MIME_TYPES[ext] || 'application/octet-stream';
        res.writeHead(200, {
          'Content-Type': mime,
          'Content-Length': stat.size,
          'Accept-Ranges': 'bytes',
          'Cache-Control': 'no-cache',
        });
        fs.createReadStream(fullPath).pipe(res);
      });
    });

    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => {
      const addr = server.address();
      resolve({ server, url: `http://127.0.0.1:${addr.port}/index.html` });
    });
  });
}

function registerIPCHandlers() {
  ipcMain.handle('spo:loadBackup', () => readBackupFile());

  ipcMain.handle('spo:saveMeta', (_event, meta) => {
    return writeBackupFile(meta);
  });

  ipcMain.handle('spo:unlockAchievement', (_event, achId) => {
    if (!achId) return false;
    try {
      if (steamClient?.achievement?.activate) {
        return Boolean(steamClient.achievement.activate(String(achId)));
      }
    } catch (err) {
      console.warn('[Steam] Achievement sync failed:', achId, err);
    }
    return false;
  });

  ipcMain.handle('spo:toggleFullscreen', () => {
    if (!mainWindow) return false;
    const next = !mainWindow.isFullScreen();
    mainWindow.setFullScreen(next);
    return next;
  });

  ipcMain.handle('spo:getAppInfo', () => ({
    version: app.getVersion(),
    isSteamActive: Boolean(steamClient),
    platform: process.platform,
  }));
}

async function createMainWindow() {
  const { server, url } = await startStaticServer();
  staticServer = server;

  Menu.setApplicationMenu(null);

  mainWindow = new BrowserWindow({
    width: 1280,
    height: 720,
    minWidth: 960,
    minHeight: 540,
    title: '夏末的星轨邮局 — Starlight Post Office at Summer\'s End',
    backgroundColor: '#070B14',
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  mainWindow.webContents.on('before-input-event', (event, input) => {
    if (input.type === 'keyDown' && input.key === 'F11') {
      event.preventDefault();
      mainWindow.setFullScreen(!mainWindow.isFullScreen());
    }
  });

  await mainWindow.loadURL(url);

  mainWindow.on('closed', () => {
    mainWindow = null;
  });
}

app.whenReady().then(async () => {
  initSteamworksSafe();
  registerIPCHandlers();
  await createMainWindow();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createMainWindow();
    }
  });
});

app.on('window-all-closed', () => {
  if (staticServer) {
    staticServer.close();
    staticServer = null;
  }
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
