import { test, expect, _electron } from '@playwright/test';
import { fakeServer } from './fakeserver.js';

test.describe.configure({ mode: 'serial' });
const open = (s) => _electron.launch({ args: ['.', `--user-data-dir=${s.data}`], env: { ...process.env, CCU_HOME: s.home, PATH: '', USERPROFILE: s.home, HOME: s.home } });

test('the desktop app shows the server, keeps the key, and stays shut in', async () => {
  const s = await fakeServer(), app = await open(s);
  try {
    const page = await app.firstWindow();
    await expect(page.getByRole('heading', { name: '1 request is waiting' })).toBeVisible();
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
