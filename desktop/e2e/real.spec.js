// The app against the real ccu server, in a throwaway home and on a spare port.
import { test, expect, _electron } from '@playwright/test';
import { spawn } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { choice } from './page.js';

const repo = resolve(import.meta.dirname, '../..');
const python = join(repo, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
const freePort = () => new Promise((done) => { const s = createServer().listen(0, '127.0.0.1', () => { const { port } = s.address(); s.close(() => done(port)); }); });
const until = async (fn) => { for (let i = 0; i < 100; i++) { try { if (await fn()) return; } catch { /* not up yet */ } await new Promise((r) => setTimeout(r, 200)); } throw new Error('timed out'); };

/** Starts a server and the app on it, runs `fn`, and always takes both down again. */
async function withServer(fn) {
  const dir = mkdtempSync(join(tmpdir(), 'ccu-real-')), port = await freePort();
  writeFileSync(join(dir, 'config.yaml'), `port: ${port}\n`);
  // The home folder is a throwaway too: ccu looks there for the settings of Claude Code and Codex.
  const env = { ...process.env, CCU_HOME: dir, CCU_DATA_DIR: join(dir, 'data'), HOME: dir, USERPROFILE: dir };
  delete env.CLAUDE_CONFIG_DIR; delete env.CODEX_HOME;
  const server = spawn(python, ['-m', 'claude_computer_use.server'], { env, stdio: ['ignore', 'pipe', 'pipe'] });
  let log = ''; for (const s of [server.stdout, server.stderr]) s.on('data', (d) => { log += d; });
  let app;
  try {
    await until(async () => (await fetch(`http://127.0.0.1:${port}/health`)).ok);
    app = await _electron.launch({ args: ['.', `--user-data-dir=${join(dir, 'app')}`], env });
    const page = await app.firstWindow(), errors = [];
    page.on('pageerror', (e) => errors.push(String(e))); page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
    await expect(page.getByRole('heading', { name: 'Let Claude set it up' })).toBeVisible(); // no phone yet, so it starts with the setup
    await fn({ page, dir, call: (...x) => page.evaluate((y) => window.ccu.call(...y), x) });
    expect(errors).toEqual([]);
  } catch (e) { e.message += `\nserver said:\n${log.slice(-1500)}`; throw e; } finally {
    const gone = app && new Promise((r) => app.process().once('exit', r));
    await app?.evaluate(({ app: a }) => a.exit(0)).catch(() => {});
    await gone;
    server.kill();
    await new Promise((r) => (server.exitCode === null && server.signalCode === null ? server.once('exit', r) : r()));
    try { rmSync(dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 }); } catch (e) { console.warn(`left behind: ${dir} (${e.code})`); }
  }
}

const go = async (page, at, title) => { await page.evaluate((x) => { location.hash = x; }, at); await expect(page.locator('main h1')).toHaveText(title); };

test('every page works against the real server', async () => {
  test.setTimeout(60_000);
  await withServer(async ({ page, dir, call }) => {
    const pages = { home: 'Home', activity: 'Activity', 'activity/finished': 'Finished work', settings: 'Settings', phones: 'Phones', 'settings/folders': 'Folders agents may work in', 'settings/limits': 'Messages and limits', 'settings/protection': 'Protection', 'settings/tools': 'Tools on this computer', 'agents/grok': 'Grok bot', 'agents/claude-code/more': 'Its own files and commands', 'agents/codex': 'Codex' };
    for (const [at, title] of Object.entries(pages)) {
      await go(page, at, title);
      await expect(page.getByText(/couldn't|went wrong|no longer there/i)).toHaveCount(0);
    }
    // What is installed differs from one computer to the next, so the server is asked what it found on this one.
    const { items } = (await call('GET', '/v1/setup')).body;
    expect(items.map((i) => i.name)).toContain('Claude Code');
    await go(page, 'settings/tools', 'Tools on this computer');
    for (const i of items) await expect(page.locator('main')).toContainText(i.name, { timeout: 20_000 });

    // The setup's own calls. Nothing here has an agent yet, and the folder is only looked at.
    expect((await call('POST', '/v1/folder', { path: dir })).status).toBe(403);
    expect((await call('POST', '/v1/team', { kinds: ['codex'], folder: dir })).status).toBe(403);

    // Refusals come from the real server, in its own words.
    expect((await call('POST', '/v1/remote', { on: true, minutes: 30 })).status).toBe(400);
    expect((await call('POST', '/v1/remote/pairing', {})).status).toBe(400);
    expect((await call('POST', '/v1/remote/disconnect', {})).status).toBe(200);
    expect((await call('POST', '/v1/change', { op: 'pair_set', caller: 'grok', target: 'claude', mode: 'allow' })).status).toBe(400);

    await page.getByRole('button', { name: 'Stop everything' }).click();
    await page.getByRole('button', { name: 'Stop everything now' }).click();
    await expect(page.getByText('Everything is stopped', { exact: true })).toBeVisible();
    expect(readFileSync(join(dir, 'policy.yaml'), 'utf8')).toMatch(/lock|kill/);
  });
});

test('agents are added, renamed and removed on the real server, and rights need a phone', async () => {
  test.setTimeout(60_000);
  await withServer(async ({ page, call }) => {
    // Adding one that is off allows nothing new, so it needs no phone. That makes it testable here.
    expect((await call('POST', '/v1/change', { op: 'agent_set', name: 'codex-1', kind: 'codex', label: 'Codex', enabled: false })).body.status).toBe('done');
    await go(page, 'agents/claude-code', 'Claude Code');
    await page.locator('[id="r-pair:claude-code>codex-1"]').click();
    const sheet = page.getByRole('dialog');
    await choice(sheet, 'Ask me').click();
    await expect(page.getByText(/Pair your phone first/)).toBeVisible();
    await sheet.getByRole('button', { name: 'Close' }).click();
    await go(page, 'agents/codex', 'Codex');
    await page.locator('#mine-codex-1').click();
    await sheet.getByLabel('Name', { exact: true }).fill('Codex (work)');
    await sheet.getByRole('button', { name: 'Save', exact: true }).click();
    await expect(page.locator('#mine-codex-1')).toContainText('Codex (work)');
    // The id Setup gives this account's sign-in has a colon in it. Only look: pressing it opens a real sign-in.
    const { body } = await call('GET', '/v1/setup');
    const found = body.items.find((i) => i.id === 'codex')?.found === true; // the server lists accounts only where Codex is installed
    expect(body.items.some((i) => i.id === 'codex:codex-1')).toBe(found);
    await sheet.getByRole('button', { name: 'Remove Codex (work)', exact: true }).click(); // asks once more
    await expect(sheet.getByRole('button', { name: 'Keep it' })).toBeFocused();
    await sheet.getByRole('button', { name: 'Remove Codex (work) now' }).click();
    await expect(page.locator('#mine-codex-1')).toHaveCount(0);
    expect((await call('GET', '/v1/state')).body.hub.agents).toEqual({});
  });
});

test('several changes at once, the clock and connecting others, as the apps expect them', async () => {
  test.setTimeout(60_000);
  await withServer(async ({ call }) => {
    const { body } = await call('GET', '/v1/state');
    test.skip(!('now' in body && 'connect' in body), "this server doesn't have them yet");
    expect(Math.abs(body.now - Date.now() / 1000)).toBeLessThan(5);
    expect(body.connect.map((c) => c.name).sort()).toEqual(['codex', 'cursor', 'forge']);
    for (const c of body.connect) expect(Object.keys(c).sort()).toEqual(['connected', 'found', 'label', 'name', 'pending']);
    const off = (name) => ({ op: 'agent_set', name, kind: 'codex', label: name, enabled: false });
    expect((await call('POST', '/v1/change', { changes: [off('codex-1'), off('codex-2')] })).body.status).toBe('done');
    expect((await call('POST', '/v1/change', { changes: [off('codex-3'), { op: 'agent_remove', name: 'nobody' }] })).status).toBe(400);
    expect(Object.keys((await call('GET', '/v1/state')).body.hub.agents)).toEqual(['codex-1', 'codex-2']); // all or nothing
    // Never call /v1/connect here: it writes to the settings of the Codex that is really installed.
  });
});

test('hooks, messages and rules for your own windows, as the pages expect them', async () => {
  test.setTimeout(60_000);
  await withServer(async ({ page, dir, call }) => {
    const { body } = await call('GET', '/v1/state');
    test.skip(!('hooks' in body), "this server doesn't have them yet");
    expect(body.hooks.map((h) => h.app).sort()).toEqual(['claude-code', 'codex', 'cursor']);
    for (const h of body.hooks) {
      expect(h.file.startsWith(dir), 'only the throwaway home').toBe(true);
      expect(h.ours.map((o) => [o.id, o.installed])).toEqual([['check', false], ['messages', false]]);
      for (const id of ['check', 'messages']) expect((await call('GET', `/v1/hooks/${h.app}/${id}`)).body).toMatchObject({ file: h.file, entry: expect.stringContaining('hook') });
    }
    expect(Object.keys(body.hub.windows).sort()).toEqual(['claude-code', 'codex', 'cursor']);
    expect(body.hub.talk).toEqual({});
    expect(body.hub.limits.messages).toBeGreaterThan(0);

    await go(page, 'agents/grok', 'Grok bot');
    const sheet = page.getByRole('dialog');
    await page.locator('[id="r-talk:@grok>@claude-code"]').click();
    await choice(sheet, 'Ask me').click();
    await expect(page.getByText(/Pair your phone first/)).toBeVisible();
    await sheet.getByRole('button', { name: 'Close' }).click();
    // Stricter is done at once, and the page shows what the server then says.
    await go(page, 'agents/codex/more', 'Its own files and commands');
    const row = page.locator('[id="r-window:codex:run"]');
    await row.click();
    await choice(sheet, 'Off').click();
    await expect(sheet).toHaveCount(0); // done, so it closes by itself
    await expect(row).toContainText('Off');
    expect((await call('GET', '/v1/state')).body.hub.windows.codex.run).toBe('deny');
    expect((await call('POST', '/v1/change', { op: 'talk_set', sender: '@grok', receiver: '@codex', mode: 'allow' })).status).toBe(400);
  });
});
