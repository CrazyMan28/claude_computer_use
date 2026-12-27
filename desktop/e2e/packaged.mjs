// The built app, on a computer without ccu: it installs the ccu that travels inside
// it, starts it and connects. With OLD_WHEEL, that older ccu is there first and gets
// updated. Everything goes to a throwaway home.
//   node e2e/packaged.mjs <the installed or unpacked app> [arguments for it]
import { chromium } from '@playwright/test';
import { execFileSync, spawn } from 'node:child_process';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { delimiter, dirname, join } from 'node:path';

const win = process.platform === 'win32', [exe, ...more] = process.argv.slice(2), { version } = JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8'));
const freePort = () => new Promise((done) => { const s = createServer().listen(0, '127.0.0.1', () => { const { port } = s.address(); s.close(() => done(port)); }); });
const home = mkdtempSync(join(tmpdir(), 'ccu packed ')), bin = join(home, '.local', 'bin'), ccu = join(bin, win ? 'ccu.exe' : 'ccu'), port = await freePort(), debug = await freePort();
if (win) mkdirSync(join(home, 'AppData', 'Local'), { recursive: true }); // or PowerShell puts its cache in the current folder
const old = process.env.OLD_WHEEL, server = join(dirname(exe), 'resources', 'server');
// Not the ccu of whoever runs this. The app brings its own uv too.
const path = (process.env.PATH || '').split(delimiter).filter((d) => d && !existsSync(join(d, win ? 'ccu.exe' : 'ccu'))).join(delimiter);
const env = {
  ...Object.fromEntries(Object.entries(process.env).filter(([k]) => !/^path$/i.test(k))), PATH: path, HOME: home, USERPROFILE: home, CCU_HOME: join(home, 'conf'), CCU_DATA_DIR: join(home, 'data'), UV_TOOL_DIR: join(home, 'tools'), UV_TOOL_BIN_DIR: bin,
  CCU_SETUP_ARGS: `--port ${port} --no-autostart --no-claude --no-chrome --no-open`,
};
if (old) {
  const say = (file, ...args) => execFileSync(file, args, { env, stdio: ['ignore', 'ignore', 'inherit'] });
  say(join(server, win ? 'uv.exe' : 'uv'), 'tool', 'install', '--python', '3.12', old);
  say(ccu, 'setup', ...env.CCU_SETUP_ARGS.split(' '));
}
const app = spawn(exe, [...more, `--user-data-dir=${join(home, 'app')}`, `--remote-debugging-port=${debug}`], { env, stdio: 'inherit' });
const until = async (what, fn, seconds) => { for (const end = Date.now() + seconds * 1000; Date.now() < end;) { try { const v = await fn(); if (v) return v; } catch { /* not yet */ } await new Promise((r) => setTimeout(r, 250)); } throw new Error(`timed out: ${what}`); };
let browser, ok = false;
try {
  await until('the app opens', async () => (await fetch(`http://127.0.0.1:${debug}/json/version`)).ok, 60);
  browser = await chromium.connectOverCDP(`http://127.0.0.1:${debug}`);
  const page = await until('its window', () => browser.contexts()[0]?.pages().find((p) => p.url().startsWith('app://ccu/')), 30);
  const t = Date.now();
  await page.getByRole('button', { name: old ? 'Update' : 'Install ccu', exact: true }).click({ timeout: 30_000 });
  console.log(`PASS the app offers to ${old ? 'update' : 'install'} ccu`);
  await until('ccu answers', async () => {
    if (await page.locator('.note.bad').count()) { console.log(await page.locator('.note.bad').first().textContent()); throw Object.assign(new Error('the install failed'), { stop: true }); }
    return (await (await fetch(`http://127.0.0.1:${port}/health`)).json()).version === version;
  }, 420);
  console.log(`PASS ccu ${version} runs (${Math.round((Date.now() - t) / 1000)} s)`);
  await page.getByRole('heading', { name: 'Let Claude set it up' }).waitFor({ timeout: 60_000 });
  console.log('PASS the app is connected to it');
  if (!execFileSync(ccu, ['--version'], { env }).toString().includes(version)) throw new Error('another version was installed');
  // ccu answers a little before its installer is done.
  await until('the app has nothing left to install', async () => (await page.evaluate(() => window.ccu.call('GET', '/host/install'))).body.need === null && !(await page.getByText(/isn't installed yet|can be updated|is damaged/).count()), 90);
  console.log('PASS there is nothing left to install');
  ok = true;
} catch (e) {
  console.log(`FAIL ${e.message}`);
  const log = join(home, 'app', 'install.log');
  if (existsSync(log)) console.log(readFileSync(log, 'utf8').slice(-4000));
} finally {
  await browser?.close().catch(() => {});
  if (existsSync(ccu)) try { execFileSync(ccu, ['stop'], { env, stdio: 'ignore' }); } catch { /* it wasn't running */ }
  if (win) try { execFileSync('taskkill', ['/PID', String(app.pid), '/T', '/F'], { stdio: 'ignore' }); } catch { /* gone already */ } else app.kill();
  await new Promise((r) => setTimeout(r, 1500));
  try { rmSync(home, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 }); } catch (e) { console.warn(`left behind: ${home} (${e.code})`); }
}
process.exit(ok ? 0 : 1);
