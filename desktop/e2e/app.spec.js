import { test, expect, _electron } from '@playwright/test';
import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { fakeServer } from './fakeserver.js';

test.describe.configure({ mode: 'serial' });
const open = (s, more) => _electron.launch({ args: ['.', `--user-data-dir=${s.data}`], env: { ...process.env, CCU_HOME: s.home, PATH: '', USERPROFILE: s.home, HOME: s.home, ...more } });

test('the desktop app shows the server, keeps the key, and stays shut in', async () => {
  const s = await fakeServer(), app = await open(s);
  try {
    const page = await app.firstWindow();
    await expect(page.getByRole('heading', { name: 'Connections' })).toBeVisible();
    await expect(page.getByRole('region', { name: '1 waiting on your phone' })).toContainText('Grok bot wants to message Claude Code');
    // The frame around the page is dark too, and the window can't be made too narrow for it.
    expect(await app.evaluate(({ BrowserWindow, nativeTheme }) => { const [w] = BrowserWindow.getAllWindows(); return [w.getBackgroundColor().toLowerCase(), w.getMinimumSize()[0], nativeTheme.themeSource]; })).toEqual(['#1f1e1c', 640, 'dark']);
    expect(page.url()).toMatch(/^app:\/\/ccu\//);
    expect(s.seen.some((q) => q.url === '/v1/events')).toBe(true);
    expect(s.seen.every((q) => !q.headers.origin && q.headers.host === `127.0.0.1:${s.port}`)).toBe(true);

    const inside = await page.evaluate(async () => ({
      keys: Object.keys(window.ccu).sort(), node: typeof require + typeof process, platform: ccu.platform,
      approve: (await ccu.call('POST', '/v1/requests/req_1/resolve', {})).status,
      outside: await fetch('https://example.com').then(() => 'open', () => 'shut'),
      fakeHost: await fetch('app://ccu/dev-host.js').then((r) => r.status, () => 'shut'),
      popup: window.open('https://example.com') === null,
      camera: await navigator.mediaDevices.getUserMedia({ video: true }).then(() => 'open', () => 'shut'),
    }));
    expect(inside).toMatchObject({ keys: ['call', 'onEvent', 'platform'], node: 'undefinedundefined', platform: 'desktop', approve: 403, outside: 'shut', popup: true, camera: 'shut' });
    expect(inside.fakeHost).not.toBe(200);
    expect(await page.evaluate(() => JSON.stringify([window.ccu, document.documentElement.outerHTML]))).not.toContain(s.token);

    await page.getByRole('button', { name: 'Stop everything' }).click();
    await page.getByRole('button', { name: 'Stop everything now' }).click();
    await expect(page.getByText('Everything is stopped', { exact: true })).toBeVisible();

    // Closing hides to the tray instead of quitting.
    const visible = () => app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows().map((w) => w.isVisible()));
    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].close());
    expect(await visible()).toEqual([false]);
    await app.evaluate(({ app: a }) => { a.emit('second-instance'); });
    expect(await visible()).toEqual([true]);

    // Last, because Playwright waits forever for a navigation the app refused.
    await page.evaluate(() => { location.href = 'https://example.com'; });
    await page.waitForTimeout(400);
    expect(page.url()).toMatch(/^app:\/\/ccu\//);
    expect(app.windows()).toHaveLength(1);
  } finally { await app.evaluate(({ app: a }) => a.exit(0)).catch(() => {}); s.close(); }
});

test('with no server it says so, and a missing ccu is explained', async () => {
  const s = await fakeServer(false), app = await open(s);
  try {
    const page = await app.firstWindow();
    await expect(page.getByRole('heading', { name: "ccu isn't running" })).toBeVisible();
    await page.getByRole('button', { name: 'Start ccu' }).click();
    await expect(page.getByText("ccu isn't installed where this app looks for it")).toBeVisible();
  } finally { await app.evaluate(({ app: a }) => a.exit(0)).catch(() => {}); }
});

test('the app installs the ccu that travels inside it, and does not quit half way', async () => {
  const s = await fakeServer(false), win = process.platform === 'win32', dir = join(s.data, 'server'), { version } = JSON.parse(readFileSync('package.json', 'utf8'));
  mkdirSync(dir, { recursive: true });
  if (win) mkdirSync(join(s.home, 'AppData', 'Local'), { recursive: true }); // or PowerShell puts its cache in the current folder
  writeFileSync(join(dir, `claude_computer_use-${version}-py3-none-any.whl`), '');
  const bin = join(s.home, '.local', 'bin');
  // Stands in for the real installer, which packaged.mjs runs in CI.
  writeFileSync(join(dir, win ? 'install.ps1' : 'install.sh'), win
    ? `New-Item -ItemType Directory -Force '${bin}' | Out-Null; Set-Content '${join(bin, 'ccu.exe')}' "$env:CCU_SOURCE"`
    : `/bin/mkdir -p '${bin}'; echo "$CCU_SOURCE" > '${join(bin, 'ccu')}'\n`);
  const app = await open(s, { CCU_SERVER_DIR: dir });
  try {
    const page = await app.firstWindow();
    expect(await page.evaluate(() => ccu.call('GET', '/host/install'))).toEqual({ status: 200, body: { need: 'install', installed: null, offer: version } });
    await page.getByRole('button', { name: 'Install ccu' }).click();
    await expect.poll(() => existsSync(join(bin, win ? 'ccu.exe' : 'ccu')), { timeout: 20_000 }).toBe(true);
    // The stand-in put a text file there, not a program. The app notices, and offers to put that right.
    await expect(page.getByRole('heading', { name: 'ccu is damaged' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Repair ccu' })).toBeVisible();

    // Quitting now would stop the installer half way.
    writeFileSync(join(dir, win ? 'install.ps1' : 'install.sh'), win ? 'Start-Sleep 4' : '/bin/sleep 4');
    await page.getByRole('button', { name: 'Repair ccu' }).click();
    await expect(page.getByRole('heading', { name: 'Repairing ccu' })).toBeVisible();
    await app.evaluate(({ app: a }) => a.quit());
    await expect(page.getByRole('button', { name: 'Repair ccu' })).toBeVisible({ timeout: 15_000 });
  } finally { await app.evaluate(({ app: a }) => a.exit(0)).catch(() => {}); }
});

test("a run's changes are saved byte for byte where the owner says, and only plain text is copied", async () => {
  const s = await fakeServer();
  s.state.runs = [{ id: 'run_1', run: 'run_1', caller: 'claude-code', target: 'codex-1', project: 'home lab', status: 'done', started: 5, changes: 2 }];
  const app = await open(s), file = join(s.data, 'my.patch');
  try {
    const page = await app.firstWindow();
    // Stand-ins, so a test never opens a dialog or touches the real clipboard.
    expect(await app.evaluate(({ dialog, clipboard }, to) => {
      globalThis.asked = []; globalThis.copied = []; globalThis.answer = { canceled: true, filePath: '' };
      dialog.showSaveDialog = async (_w, o) => { globalThis.asked.push(o.defaultPath); return globalThis.answer; };
      const copy = (t) => { globalThis.copied.push(t); };
      clipboard.writeText = copy;
      globalThis.to = to;
      return clipboard.writeText === copy;
    }, file)).toBe(true);
    await page.getByRole('navigation').getByRole('link', { name: 'Activity' }).click();
    await page.getByRole('link', { name: 'Open: Codex (work) on home lab' }).click();
    await page.getByRole('button', { name: 'See the changes' }).click();
    await expect(page.getByRole('region', { name: 'Changes' })).toContainText('diff --git a/x b/x');
    const save = page.getByRole('button', { name: 'Save the changes' });
    await save.click();
    await expect.poll(() => app.evaluate(() => globalThis.asked.length)).toBe(1);
    await expect(save).toBeEnabled();
    await expect(page.getByText('git apply')).toHaveCount(0);
    await app.evaluate(() => { globalThis.answer = { canceled: false, filePath: globalThis.to }; });
    await save.click();
    await expect(page.getByText(/git apply/)).toBeVisible();
    expect(s.patch.equals(readFileSync(file))).toBe(true);
    expect(await app.evaluate(() => globalThis.asked[1])).toMatch(/home-lab-run_1\.patch$/);
    await page.getByRole('button', { name: 'Copy the command' }).click();
    await expect(page.getByText('The command is copied')).toBeVisible();
    const call = (path, body) => page.evaluate(([p, b]) => ccu.call('POST', p, b).then((r) => r.status), [path, body]);
    for (const text of ['', 'a\nb', 'a\rb', 'a\u0000b', 'x'.repeat(5000), 5, null]) expect(await call('/host/copy', { text })).toBe(400);
    expect((await app.evaluate(() => globalThis.copied)).map((t) => t.startsWith('git apply '))).toEqual([true]);
    for (const run of ['../state', 'a/b', null]) expect(await call('/host/patch/save', { run })).toBe(403);
    expect(await page.evaluate(() => ccu.call('GET', '/v1/runs/run_1/patch').then((r) => r.status))).toBe(403);
  } finally { await app.evaluate(({ app: a }) => a.exit(0)).catch(() => {}); s.close(); }
});

test('a hook goes from its button to the server, and waits there for the phone', async () => {
  const s = await fakeServer();
  s.state.requests = [];
  const app = await open(s);
  try {
    const page = await app.firstWindow();
    await page.getByRole('navigation').getByRole('link', { name: 'Hooks' }).click();
    await page.getByRole('button', { name: 'Install Incoming messages in Codex' }).click();
    await expect(page.getByRole('dialog')).toContainText('ccu hook messages');
    await page.getByRole('dialog').getByRole('button', { name: 'Install' }).click();
    await expect(page.getByRole('region', { name: 'Codex' })).toContainText('Waiting for your phone');
    expect(s.seen.filter((q) => q.method === 'POST').map((q) => [q.url, JSON.parse(q.body)])).toEqual([['/v1/hooks', { app: 'codex', hook: 'messages', on: true }]]);
    // Only the two hooks ccu has, and only for the two apps that have hooks.
    const call = (...x) => page.evaluate((y) => ccu.call(...y).then((r) => r.status), x);
    expect(await call('POST', '/v1/hooks', { app: 'codex', hook: 'other', on: true })).toBe(403);
    expect(await call('GET', '/v1/hooks/forge/check')).toBe(403);
  } finally { await app.evaluate(({ app: a }) => a.exit(0)).catch(() => {}); s.close(); }
});

test('the window is kept out of pictures of the screen only while the page asks for it', async () => {
  const s = await fakeServer(), app = await open(s);
  try {
    const page = await app.firstWindow();
    await expect(page.getByRole('heading', { name: 'Connections' })).toBeVisible();
    // Linux can't do this, so what counts here is what the window is told.
    await app.evaluate(({ BrowserWindow }) => { globalThis.told = []; BrowserWindow.getAllWindows()[0].setContentProtection = (on) => { globalThis.told.push(on); }; });
    const told = () => app.evaluate(() => globalThis.told), ask = (body) => page.evaluate((b) => ccu.call('POST', '/host/private', b).then((r) => r.status), body);
    for (const odd of [undefined, {}, { on: 'yes' }, { on: 1 }]) expect(await ask(odd)).toBe(400);
    expect(await told()).toEqual([]);
    expect([await ask({ on: true }), await ask({ on: false }), await ask({ on: true })]).toEqual([200, 200, 200]);
    expect(await told()).toEqual([true, false, true]);
    // A page that starts over shows no code, and doesn't know that it asked.
    await page.reload();
    await expect.poll(told).toEqual([true, false, true, false]);
  } finally { await app.evaluate(({ app: a }) => a.exit(0)).catch(() => {}); s.close(); }
});

test('Ctrl with plus, minus and zero changes the size of everything, and the app remembers it', async () => {
  const s = await fakeServer();
  let app = await open(s);
  const size = () => app.evaluate(({ BrowserWindow }) => Math.round(BrowserWindow.getAllWindows()[0].webContents.getZoomFactor() * 100));
  try {
    const page = await app.firstWindow(), press = (keyCode, n = 1) => app.evaluate(({ BrowserWindow }, [k, times]) => { for (let i = 0; i < times; i++) BrowserWindow.getAllWindows()[0].webContents.sendInputEvent({ type: 'keyDown', keyCode: k, modifiers: ['control'] }); }, [keyCode, n]);
    await expect(page.getByRole('heading', { name: 'Connections' })).toBeVisible();
    expect(await size()).toBe(100);
    await press('=');
    await expect.poll(size).toBe(110);
    await press('-', 9);
    await expect.poll(size).toBe(80);
    await press('0');
    await expect.poll(size).toBe(100);
    await press('=', 9);
    await expect.poll(size).toBe(200);
    await expect(page.getByRole('button', { name: 'Stop everything' })).toBeInViewport();
    await press('0');
    await press('-', 9);
    await expect.poll(size).toBe(80);
    await app.evaluate(({ app: a }) => a.quit()).catch(() => {});
    await app.close().catch(() => {});
    app = await open(s);
    await expect((await app.firstWindow()).getByRole('heading', { name: 'Connections' })).toBeVisible();
    await expect.poll(size).toBe(80);
  } finally { await app.evaluate(({ app: a }) => a.exit(0)).catch(() => {}); s.close(); }
});
