// The desktop app: one locked-down window, a tray icon, and the only code
// that holds the desktop token.

import { app, BrowserWindow, clipboard, dialog, ipcMain, Menu, nativeImage, nativeTheme, Notification, powerMonitor, protocol, session, Tray } from 'electron';
import { existsSync } from 'node:fs';
import { readFile, writeFile } from 'node:fs/promises';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';
import { createClient } from './client.js';
import { configFile, readConfig } from './config.js';
import { createInstaller } from './install.js';
import { createNotifier } from './notifier.js';
import { patchFile, patchText } from './patch.js';
import { findCcu, loginItem, pageOf, separate, startCcu } from './system.js';
import { uiFile } from './uifile.js';

const HOME = 'app://ccu/index.html';
const ui = join(import.meta.dirname, app.isPackaged ? '../ui' : '../../ui');
const asset = (name) => join(import.meta.dirname, '../assets', name);
const SIZES = [0.8, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];

app.enableSandbox();
protocol.registerSchemesAsPrivileged([{ scheme: 'app', privileges: { standard: true, secure: true } }]);

if (!app.requestSingleInstanceLock()) app.quit();
else {
  const { normalize, requestTitle, waitingNow } = await import(pathToFileURL(join(ui, 'js/view.js')).href);
  run(normalize, requestTitle, waitingNow);
}

function run(normalize, requestTitle, waitingNow) {
  let win = null, tray = null, painted = null, quitting = false, connected = false, state = null, separating = false;
  const login = loginItem(app, process.env, homedir(), existsSync);
  const client = createClient({ config: () => readConfig(process.env, homedir()), onEvent });
  const installer = createInstaller({
    dir: app.isPackaged ? join(process.resourcesPath, 'server') : process.env.CCU_SERVER_DIR, version: app.getVersion(),
    env: process.env, log: join(app.getPath('userData'), 'install.log'), find: () => findCcu(process.env, homedir(), existsSync),
    ready: () => existsSync(configFile(process.env, homedir())),
  });
  const notifier = createNotifier({ title: requestTitle, show: notify });

  function notify({ title, body }) {
    if (!Notification.isSupported()) return;
    const n = new Notification({ title, body, icon: asset('icon.png') });
    n.on('click', () => { show(); win?.webContents.send('ccu:event', { type: 'page', name: 'waits' }); });
    n.show();
  }

  function onEvent(e) {
    if (win && !win.isDestroyed()) win.webContents.send('ccu:event', e);
    if (e.type === 'connection') connected = e.connected;
    if (connected) refresh(); else paintTray();
  }
  async function refresh() {
    const r = await client.call('GET', '/v1/state');
    if (r.status === 200) { state = normalize(r.body); notifier.update(state); }
    paintTray();
  }

  function downloads() {
    try { return app.getPath('downloads'); } catch { return homedir(); } // not every account has that folder
  }

  // ---- what the page may ask for

  const host = {
    async 'POST /host/start'() {
      const file = findCcu(process.env, homedir(), existsSync);
      const problem = file ? await startCcu(file) : "ccu isn't installed where this app looks for it. Install ccu first, then try again.";
      client.retryNow();
      return problem ? { status: 500, body: { error: problem } } : { status: 200, body: { status: 'done' } };
    },
    'GET /host/install': async () => ({ status: 200, body: await installer.status() }),
    async 'POST /host/install'() {
      const problem = await installer.run();
      client.retryNow();
      return problem ? { status: 500, body: { error: problem } } : { status: 200, body: { status: 'done' } };
    },
    'GET /host/login-item': () => ({ status: 200, body: { on: login.get() } }),
    'POST /host/login-item'(body) {
      if (typeof body?.on !== 'boolean') return { status: 400, body: { error: 'expected on: true or false' } };
      login.set(body.on);
      return { status: 200, body: { on: login.get() } };
    },
    /** While a pairing code or a key is on the page, pictures of the screen, Grok bot's too, leave this window out. */
    'POST /host/private'(body) {
      if (typeof body?.on !== 'boolean') return { status: 400, body: { error: 'expected on: true or false' } };
      win.setContentProtection(body.on);
      return { status: 200, body: { status: 'done' } };
    },
    // One line of plain text: a line break could make a terminal run it as soon as it is pasted.
    'POST /host/copy'(body) {
      const t = body?.text;
      if (typeof t !== 'string' || !t || t.length > 2000 || /\p{Cc}/u.test(t)) return { status: 400, body: { error: "That can't be copied" } };
      clipboard.writeText(t);
      return { status: 200, body: { status: 'done' } };
    },
    /** The owner picks it in the computer's own window, and ccu says whether agents can work there. */
    async 'POST /host/folder'() {
      const got = await dialog.showOpenDialog(win, { title: 'Choose a folder', buttonLabel: 'Choose', properties: ['openDirectory'] });
      return got.canceled || !got.filePaths[0] ? { status: 200, body: {} } : client.folder(got.filePaths[0]);
    },
    /** An account of their own for the agents, or signing one of them in there. It needs the owner's password on Linux, so a terminal. */
    async 'POST /host/isolate'(body) {
      const agent = body?.agent;
      if (agent !== undefined && (typeof agent !== 'string' || !/^[A-Za-z0-9_][A-Za-z0-9_-]{0,79}$/.test(agent))) return { status: 400, body: { error: 'expected the name of an agent' } };
      if (process.platform !== 'win32') return { status: 200, body: { command: `ccu isolate${agent ? ` --sign-in ${agent}` : ''}` } };
      if (separating) return { status: 409, body: { error: 'Its window is open already. Look at the taskbar.' } };
      const file = findCcu(process.env, homedir(), existsSync);
      separating = true;
      const problem = file ? await separate(file, agent) : "ccu isn't installed where this app looks for it. Install ccu first, then try again.";
      separating = false;
      return problem ? { status: 500, body: { error: problem } } : { status: 200, body: { status: 'done' } };
    },
    async 'POST /host/patch/read'(body) {
      const r = await client.patch(body?.run);
      return r.data ? { status: 200, body: patchText(r.data) } : r;
    },
    /** The owner picks the place, and the page never does. Written as bytes, because git needs them exact. */
    async 'POST /host/patch/save'(body) {
      const r = await client.patch(body?.run);
      if (!r.data) return r;
      const to = await dialog.showSaveDialog(win, { title: 'Save the changes', defaultPath: join(downloads(), patchFile(body.project, body.run)), filters: [{ name: 'Changes', extensions: ['patch'] }] });
      if (to.canceled || !to.filePath) return { status: 200, body: { status: 'cancelled' } };
      try { await writeFile(to.filePath, r.data); } catch { return { status: 500, body: { error: "The file couldn't be saved there. Pick another folder." } }; }
      return { status: 200, body: { status: 'saved', file: to.filePath } };
    },
  };
  const isOurs = (e) => e.senderFrame && e.senderFrame === win?.webContents.mainFrame && e.senderFrame.url.startsWith('app://ccu/');
  ipcMain.handle('ccu:call', async (e, method, path, body) => {
    if (!isOurs(e)) throw new Error('refused');
    const own = Object.hasOwn(host, `${method} ${path}`) && host[`${method} ${path}`];
    try { return own ? await own(body) : await client.call(method, path, body); } catch { return { status: 500, body: { error: "The app couldn't do that" } }; }
  });

  // ---- window

  app.on('web-contents-created', (_e, wc) => {
    wc.on('will-navigate', (e) => e.preventDefault());
    wc.on('will-frame-navigate', (e) => e.preventDefault());
    wc.on('will-redirect', (e) => e.preventDefault());
    wc.on('will-attach-webview', (e) => e.preventDefault());
    wc.setWindowOpenHandler(() => ({ action: 'deny' }));
  });

  /** How big everything is. The menu that usually has these keys is gone. Chromium remembers it. */
  function resize(e, q) {
    const step = { '+': 1, '=': 1, '-': -1, 0: 0 }[q.key], wc = win.webContents;
    if (q.type !== 'keyDown' || !q.control || q.alt || step === undefined) return;
    e.preventDefault();
    const now = SIZES.findIndex((x) => x > wc.getZoomFactor() - 0.01);
    wc.setZoomFactor(step ? SIZES[Math.min(Math.max(now + step, 0), SIZES.length - 1)] : 1);
  }

  function open(hidden, page) {
    win = new BrowserWindow({
      width: 1180, height: 820, minWidth: 640, minHeight: 520, show: false, title: 'ccu', icon: asset('icon.png'), backgroundColor: '#1f1e1c', autoHideMenuBar: true,
      webPreferences: { preload: join(import.meta.dirname, 'preload.cjs'), contextIsolation: true, sandbox: true, nodeIntegration: false, webviewTag: false, devTools: !app.isPackaged, spellcheck: false },
    });
    if (!hidden) win.once('ready-to-show', () => win.show());
    win.on('close', (e) => { if (!quitting) { e.preventDefault(); win.hide(); } });
    win.webContents.on('before-input-event', resize);
    win.webContents.on('did-navigate', () => win.setContentProtection(false)); // a page that starts over shows no code
    win.webContents.on('render-process-gone', () => { if (!quitting) setTimeout(() => win.loadURL(HOME), 1000); });
    win.loadURL(page ? `${HOME}#${page}` : HOME);
  }
  function show() {
    if (win.isMinimized()) win.restore();
    win.show(); win.focus();
  }

  // ---- tray

  function paintTray() {
    if (!tray) return;
    const n = connected && state ? waitingNow(state, Date.now() / 1000).length : 0;
    const words = !connected ? 'Not connected to ccu' : state?.locked ? 'Everything is stopped' : n ? `${n} request${n > 1 ? 's' : ''} waiting` : 'Nothing is waiting';
    if (words === painted) return; // a new menu would close one that is open
    painted = words;
    tray.setImage(nativeImage.createFromPath(asset(`tray-${!connected || state?.locked ? 'off' : n ? 'ask' : 'ok'}.png`)));
    tray.setToolTip(`ccu: ${words}`);
    tray.setContextMenu(Menu.buildFromTemplate([
      { label: words, enabled: false },
      { type: 'separator' },
      { label: 'Open ccu', click: show },
      { label: 'Stop everything', enabled: connected && !state?.locked, click: stopAll },
      { type: 'separator' },
      { label: 'Quit this app', click: () => app.quit() },
    ]));
  }
  async function stopAll() {
    const r = await client.call('POST', '/v1/stop');
    const ok = r.status === 200 && !r.body.failed;
    notify(ok ? { title: 'Everything is stopped', body: 'Agents stay stopped until you approve it on your phone.' } : { title: 'Not everything stopped', body: 'Open ccu, or run "ccu lock" on this computer.' });
  }

  app.on('second-instance', (_e, argv) => {
    if (!win) return;
    const page = pageOf(argv);
    if (page) win.webContents.send('ccu:event', { type: 'page', name: page });
    show();
  });
  app.on('before-quit', (e) => {
    // Windows would stop the installer together with this app, and leave ccu half installed.
    if (installer.busy()) { e.preventDefault(); return notify({ title: 'ccu is still being installed', body: 'Quit this app when that is done.' }); }
    quitting = true; client.stop();
  });
  app.on('window-all-closed', () => {});

  app.whenReady().then(() => {
    app.setAppUserModelId('com.crazyman28.ccu');
    Menu.setApplicationMenu(null);
    nativeTheme.themeSource = 'dark'; // the page is, so its title bar and dialogs are too
    const s = session.defaultSession;
    s.setPermissionRequestHandler((_wc, _p, done) => done(false));
    s.setPermissionCheckHandler(() => false);
    s.setDevicePermissionHandler(() => false);
    s.on('will-download', (e) => e.preventDefault());
    s.webRequest.onBeforeRequest((d, done) => done({ cancel: !/^(app:\/\/ccu\/|devtools:)/.test(d.url) }));
    protocol.handle('app', async (q) => {
      const f = q.method === 'GET' && uiFile(ui, q.url);
      const data = f && await readFile(f.path).catch(() => null);
      if (!data) return new Response('Not found', { status: 404 });
      return new Response(data, { headers: { 'content-type': f.type, 'x-content-type-options': 'nosniff', 'cache-control': 'no-store' } });
    });
    open(process.argv.includes('--hidden'), pageOf(process.argv));
    tray = new Tray(nativeImage.createFromPath(asset('tray-off.png')));
    tray.on('click', show);
    paintTray();
    client.start();
    powerMonitor.on('resume', () => client.retryNow());
    setInterval(paintTray, 30_000).unref?.(); // nothing tells us when a request runs out
  });
}
