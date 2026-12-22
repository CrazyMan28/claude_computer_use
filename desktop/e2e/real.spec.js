// The app against the real ccu server, in a throwaway home and on a spare port.
import { test, expect, _electron } from '@playwright/test';
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const repo = resolve(import.meta.dirname, '../..');
const python = join(repo, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const freePort = () => new Promise((done) => { const s = createServer().listen(0, '127.0.0.1', () => { const { port } = s.address(); s.close(() => done(port)); }); });
const until = async (fn) => { for (let i = 0; i < 100; i++) { try { if (await fn()) return; } catch { /* not up yet */ } await new Promise((r) => setTimeout(r, 200)); } throw new Error('timed out'); };

test('every screen works against the real server', async () => {
  test.setTimeout(60_000);
  const dir = mkdtempSync(join(tmpdir(), 'ccu-real-')), port = await freePort();
  writeFileSync(join(dir, 'config.yaml'), `port: ${port}\n`);
  const env = { ...process.env, CCU_HOME: dir, CCU_DATA_DIR: join(dir, 'data') };
  const server = spawn(python, ['-m', 'claude_computer_use.server'], { env, stdio: ['ignore', 'pipe', 'pipe'] });
  let log = ''; for (const s of [server.stdout, server.stderr]) s.on('data', (d) => { log += d; });
  let app;
  try {
    await until(async () => (await fetch(`http://127.0.0.1:${port}/health`)).ok);
    app = await _electron.launch({ args: ['.', `--user-data-dir=${join(dir, 'app')}`], env });
    const page = await app.firstWindow(), errors = [];
    page.on('pageerror', (e) => errors.push(String(e))); page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
    await expect(page.getByRole('heading', { name: 'Nothing is waiting' })).toBeVisible();
    for (const name of ['Runs', 'Agents', 'Access', 'Log', 'Setup']) {
      await page.getByRole('link', { name }).or(page.getByRole('button', { name, exact: true })).first().click();
      await expect(page.locator('main').getByRole('heading').first()).toBeVisible();
      await expect(page.getByText(/couldn't|went wrong/i)).toHaveCount(0);
    }
    await expect(page.getByText('Claude Code').first()).toBeVisible({ timeout: 20_000 });

    // Refusals come from the real server, in its own words.
    const call = (...a) => page.evaluate((x) => window.ccu.call(...x), a);
    expect((await call('POST', '/v1/remote', { on: true, minutes: 30 })).status).toBe(400);
    expect((await call('POST', '/v1/remote/pairing', {})).status).toBe(400);
    expect((await call('POST', '/v1/remote/disconnect', {})).status).toBe(200);
    expect((await call('POST', '/v1/change', { op: 'pair_set', caller: 'grok', target: 'claude', mode: 'allow' })).status).toBe(400);

    await page.getByRole('button', { name: 'Stop everything' }).click();
    await page.getByRole('button', { name: 'Stop everything now' }).click();
    await expect(page.getByText('Everything is stopped', { exact: true })).toBeVisible();
    expect(readFileSync(join(dir, 'policy.yaml'), 'utf8')).toMatch(/lock|kill/);
    expect(errors).toEqual([]);
  } catch (e) { e.message += `\nserver said:\n${log.slice(-1500)}`; throw e; } finally {
    const gone = app && new Promise((r) => app.process().once('exit', r));
    await app?.evaluate(({ app: a }) => a.exit(0)).catch(() => {});
    await gone;
    server.kill();
    await new Promise((r) => (server.exitCode === null && server.signalCode === null ? server.once('exit', r) : r()));
    try { rmSync(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 }); } catch (e) { console.warn(`left behind: ${dir} (${e.code})`); }
  }
});
