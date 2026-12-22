import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { readFileSync } from 'node:fs';

const SCREENS = ['approvals', 'runs', 'agents', 'access', 'log', 'setup'];
const phoneSize = { width: 390, height: 844 };
const dev = (page, fn, arg) => page.evaluate(`(${fn})(${JSON.stringify(arg ?? null)})`);

test.beforeEach(({ page }) => {
  page.problems = [];
  page.on('pageerror', (e) => page.problems.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error') page.problems.push(m.text()); });
  page.on('request', (r) => { if (!r.url().startsWith('http://127.0.0.1:8899/')) page.problems.push(`network: ${r.url()}`); });
});
test.afterEach(({ page }) => { expect(page.problems).toEqual([]); });

async function open(page, screen = 'approvals', query = '') {
  if (query.includes('platform=phone')) await page.setViewportSize(phoneSize);
  await page.goto(`/dev.html?${query}#${screen}`);
  await expect(page.locator('main h1')).toBeVisible();
}
const sw = (page, name) => page.getByRole('switch', { name, exact: true });

test('the real page has a strict policy, no inline code and no fake host', async ({ page }) => {
  const html = readFileSync(new URL('../../ui/index.html', import.meta.url), 'utf8');
  expect(html).not.toContain('dev-host');
  expect(html).toContain("default-src 'none'");
  expect(html).not.toMatch(/unsafe-|<style|style=|\son\w+=|https?:/);
  for (const m of html.matchAll(/<script[^>]*>/g)) expect(m[0]).toContain('src=');
  await page.goto('/index.html');
  await expect(page.getByRole('heading', { name: 'Open this in the ccu app' })).toBeVisible();
});

test('desktop: a request can be denied, never approved', async ({ page }) => {
  await open(page);
  const row = page.getByRole('listitem').filter({ hasText: 'Grok wants to start Claude Code' });
  await expect(row).toContainText('Approve on your phone');
  await expect(page.getByRole('button', { name: /approve/i })).toHaveCount(0);
  await row.getByRole('button', { name: /^Deny/ }).click();
  await expect(row).toHaveCount(0);
});

test('phone: tapping a request opens the native screen and nothing else', async ({ page }) => {
  await open(page, 'approvals', 'platform=phone');
  await expect(page.getByRole('button', { name: /approve|deny/i })).toHaveCount(0);
  await page.getByRole('button', { name: /Grok wants to start Claude Code/ }).click();
  expect(await dev(page, () => ccuDev.opened)).toEqual(['req_start']);
  await expect(page.locator('main')).not.toContainText('Fix the crash');
});

test('phone: Grok sign-in goes to the native code entry', async ({ page }) => {
  await open(page, 'approvals', 'platform=phone&s=signin');
  await page.getByRole('button', { name: "Enter Grok's code" }).click();
  expect(await dev(page, () => ccuDev.signIns)).toBe(1);
});

test('loosening waits for the phone and only the server turns it on', async ({ page }) => {
  await open(page, 'access', 's=huboff');
  const hub = sw(page, 'Agent hub');
  await hub.click();
  await expect(page.getByText('Waiting for your phone')).toBeVisible();
  await expect(hub).toHaveAttribute('aria-checked', 'false');
  await expect(hub).toBeDisabled();
  await dev(page, () => ccuDev.settle('approved'));
  await expect(hub).toHaveAttribute('aria-checked', 'true');
  await expect(page.getByText('Waiting for your phone')).toHaveCount(0);
});

test('a denied change says so and stays off', async ({ page }) => {
  await open(page, 'access', 's=huboff');
  await sw(page, 'Agent hub').click();
  await expect(page.getByText('Waiting for your phone')).toBeVisible();
  await dev(page, () => ccuDev.settle('denied'));
  await expect(page.getByText('Denied. Nothing changed.')).toBeVisible();
  await expect(sw(page, 'Agent hub')).toHaveAttribute('aria-checked', 'false');
});

test('a waiting change can be cancelled on the desktop and opened on the phone', async ({ page }) => {
  await open(page, 'access', 's=huboff');
  await sw(page, 'Agent hub').click();
  await page.getByRole('button', { name: 'Cancel request' }).click();
  await expect(page.getByText('Waiting for your phone')).toHaveCount(0);
  await open(page, 'access', 's=huboff&platform=phone');
  await sw(page, 'Agent hub').click();
  await expect.poll(() => dev(page, () => ccuDev.opened.length)).toBe(1); // it opens by itself
  await page.getByRole('button', { name: 'Open request' }).click();
  expect((await dev(page, () => ccuDev.opened)).length).toBe(2);
});

test('remote access: pick a time, the button names it, on shows when it ends', async ({ page }) => {
  await open(page, 'access');
  const s = page.getByRole('region', { name: 'Remote access for Grok' });
  await expect(s.getByRole('button', { name: 'Turn on for 1 hour' })).toBeVisible();
  await s.getByRole('button', { name: '4 hours', exact: true }).click();
  await s.getByRole('button', { name: 'Turn on for 4 hours' }).click();
  await expect(s.getByText('Waiting for your phone')).toBeVisible();
  await dev(page, () => ccuDev.settle('approved'));
  await expect(s.getByRole('button', { name: 'Turn off now' })).toBeVisible();
  await s.getByRole('button', { name: 'Turn off now' }).click();
  await expect(s.getByRole('button', { name: 'Turn on for 4 hours' })).toBeVisible();
  const sent = await dev(page, () => ccuDev.calls.filter((c) => c.path === '/v1/remote').map((c) => c.body));
  expect(sent).toEqual([{ on: true, minutes: 240 }, { on: false }]);
});

test('screen control sends the level and time shown', async ({ page }) => {
  await open(page, 'access');
  const s = page.getByRole('region', { name: 'Screen control for Grok' });
  await s.getByRole('button', { name: /^Look, click and type/ }).click();
  await expect(s).toContainText('close to full control');
  await s.getByRole('button', { name: '15 minutes', exact: true }).click();
  await s.getByRole('button', { name: 'Let Grok click and type for 15 minutes' }).click();
  expect(await dev(page, () => ccuDev.calls.find((c) => c.path === '/v1/screen').body)).toEqual({ on: true, level: 'control', minutes: 15 });
});

test('a blocked switch gives the reason', async ({ page }) => {
  await open(page, 'access', 's=blocked');
  const s = page.getByRole('region', { name: 'Remote access for Grok' });
  await expect(s).toContainText('Needs the separate account. Run ccu isolate');
  await expect(s.getByRole('button', { name: /^Turn on for/ })).toBeDisabled();
});

test('who may start whom: board and levers agree with the server', async ({ page }) => {
  await open(page, 'agents');
  const lever = page.getByRole('group', { name: 'Grok to Claude Code' });
  await expect(lever.getByRole('button', { name: 'Ask' })).toHaveAttribute('aria-pressed', 'true');
  await lever.getByRole('button', { name: 'Off' }).click();
  await expect(lever.getByRole('button', { name: 'Off' })).toHaveAttribute('aria-pressed', 'true');
  await expect(page.getByRole('button', { name: 'Grok to Claude Code: off' })).toBeVisible();
  await lever.getByRole('button', { name: 'Ask' }).click();
  await expect(lever.getByRole('button', { name: 'Off' })).toHaveAttribute('aria-pressed', 'true');
  await expect(lever.getByRole('button', { name: 'Ask' })).toHaveAttribute('aria-pressed', 'false');
});

test('tool rules send deny for off', async ({ page }) => {
  await open(page, 'access');
  const s = page.getByRole('region', { name: 'Tool rules' });
  await s.getByRole('group', { name: 'Look for Grok' }).getByRole('button', { name: 'Off' }).click();
  await s.getByText('Click and type tools').click();
  await s.getByRole('combobox', { name: 'type_text for Grok' }).selectOption('default');
  const sent = await dev(page, () => ccuDev.calls.filter((c) => c.path === '/v1/change').map((c) => c.body));
  expect(sent).toEqual([{ op: 'client_rules', name: 'grok', tiers: { read: 'deny' } }, { op: 'client_rules', name: 'grok', tools: { type_text: 'default' } }]);
});

test('runs: list, output, stop', async ({ page }) => {
  await open(page, 'runs');
  await page.getByRole('link', { name: /Claude Code on music-app.*Working/ }).click();
  await expect(page.getByRole('log')).toContainText('Reading the tests');
  await page.getByRole('button', { name: 'Stop this run' }).click();
  await expect(page.getByRole('button', { name: 'Stop this run' })).toHaveCount(0);
  await expect(page.locator('main')).toContainText('Stopped');
});

for (const screen of SCREENS) {
  test(`stop everything works from ${screen}`, async ({ page }) => {
    await open(page, screen, 'platform=phone');
    await page.getByRole('button', { name: 'Stop everything' }).click();
    await page.getByRole('dialog').getByRole('button', { name: 'Stop everything now' }).click();
    await expect(page.getByRole('dialog')).toHaveCount(0);
    await expect(page.getByText('Everything is stopped', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Let agents work again' })).toBeVisible();
  });
}

test('a stop that fails stays open and says so', async ({ page }) => {
  await open(page, 'approvals');
  await dev(page, () => { ccuDev.down = 'not_running'; });
  await page.getByRole('button', { name: 'Stop everything' }).click();
  await page.getByRole('dialog').getByRole('button', { name: 'Stop everything now' }).click();
  await expect(page.getByRole('dialog')).toContainText('Not stopped');
});

test('hostile agent text is inert everywhere', async ({ page }) => {
  for (const screen of [...SCREENS, 'runs/run_live']) {
    await open(page, screen, 's=hostile');
    await page.waitForTimeout(150);
    expect(await page.locator('main img, main script, main iframe, main a[href^="javascript"]').count()).toBe(0);
    expect(await dev(page, () => window.pwned)).toBeUndefined();
    expect(await dev(page, () => /[\u202A-\u202E\u2066-\u2069\u200B]/.test(document.body.textContent))).toBe(false);
  }
  await expect(page.getByRole('log')).toContainText('<img src=x onerror=');
  await expect(page.getByRole('log')).toContainText('[U+202E]');
});

test('not running: says so and offers to start it', async ({ page }) => {
  await open(page, 'approvals', 's=down');
  await expect(page.getByRole('heading', { name: "ccu isn't running" })).toBeVisible();
  await page.getByRole('button', { name: 'Start ccu' }).click();
  await expect(page.getByRole('heading', { name: '2 requests are waiting' })).toBeVisible();
});

test('losing the connection keeps the last state, marked as old, and locks the switches', async ({ page }) => {
  await open(page, 'access', 'platform=phone');
  await dev(page, () => ccuDev.drop('Your computer is asleep or offline'));
  await expect(page.getByText(/Your computer is asleep or offline/)).toBeVisible();
  await expect(sw(page, 'Agent hub')).toBeDisabled();
  await expect(page.getByRole('button', { name: 'Stop everything' })).toBeEnabled();
});

test('loading, empty, error, older server', async ({ page }) => {
  await open(page, 'approvals', 's=loading');
  await expect(page.getByText('Getting the latest')).toBeVisible();
  await open(page, 'approvals', 's=empty');
  await expect(page.getByRole('heading', { name: 'Nothing is waiting' })).toBeVisible();
  await open(page, 'approvals', 's=error');
  await expect(page.getByText('The policy file is damaged')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible();
  for (const s of SCREENS) await open(page, s, 's=old');
});

test('pairing shows a QR code and the time left', async ({ page }) => {
  await open(page, 'setup');
  await page.getByRole('button', { name: 'Pair another phone' }).click();
  await expect(page.getByRole('img', { name: 'Pairing code' })).toBeVisible();
  await expect(page.getByText(/min left/)).toBeVisible();
});

test('setup shows the exact command and progress', async ({ page }) => {
  await open(page, 'setup');
  await expect(page.locator('main')).toContainText('winget.exe install --id Git.Git');
  await page.getByRole('button', { name: 'Install', exact: true }).click();
  await expect(page.locator('main')).toContainText('Working on it');
});

test('typing survives an update from the server', async ({ page }) => {
  await open(page, 'access');
  await page.getByRole('button', { name: 'Add a project' }).click();
  const f = page.getByRole('textbox', { name: 'Name' });
  await f.fill('half-typ');
  await dev(page, () => ccuDev.change((s) => { s.runs = []; }));
  await page.waitForTimeout(200);
  await expect(f).toHaveValue('half-typ');
  await expect(f).toBeFocused();
});

test('keyboard: focus is visible and stays put after a change', async ({ page }) => {
  await open(page, 'access');
  const hub = sw(page, 'Agent hub');
  await page.keyboard.press('Tab');
  await hub.focus();
  await page.keyboard.press('Space');
  await expect(hub).toHaveAttribute('aria-checked', 'false');
  await expect(hub).toBeFocused();
  expect(await hub.evaluate((e) => getComputedStyle(e).outlineStyle)).not.toBe('none');
});

for (const width of [360, 390, 768, 1280]) {
  test(`nothing spills sideways at ${width}px, and targets are 48px`, async ({ page }) => {
    for (const s of ['', 's=hostile', 's=on']) for (const screen of [...SCREENS, 'runs/run_live']) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto(`/dev.html?${s}#${screen}`);
      await expect(page.locator('main h1')).toBeVisible();
      await page.waitForTimeout(80);
      const at = `${screen} ${s}`;
      expect(await dev(page, () => document.documentElement.scrollWidth - innerWidth), at).toBeLessThanOrEqual(0);
      const small = await dev(page, () => [...document.querySelectorAll('button,a,select,input,summary')].filter((e) => e.checkVisibility() && !e.classList.contains('skip'))
        .map((e) => [e.textContent.slice(0, 30) || e.getAttribute('aria-label'), e.getBoundingClientRect()]).filter(([, r]) => r.height < 47.5 || r.width < 43.5).map(([t, r]) => `${t} ${r.width}x${r.height}`));
      expect(small, at).toEqual([]);
    }
  });
}

// Screens as they are after a click, which the loops above don't reach.
const OPENED = [['agents', 's=first', 'Add an agent'], ['setup', 's=first', 'Pair a phone'], ['setup', '', 'Connect Forge'], ['agents', '', 'Rename'], ['runs/run_done', '', 'See the changes'], ['setup', 's=first&platform=phone', null]];
const opened = async (page, [screen, s, click]) => {
  await page.goto(`/dev.html?${s}#${screen}`);
  await expect(page.locator('main h1')).toBeVisible();
  if (click) await page.getByRole('button', { name: click, exact: true }).first().click();
  await page.waitForTimeout(150);
};
for (const [width, colorScheme] of [[360, 'light'], [1280, 'dark'], [768, 'light']]) {
  test(`opened forms and lists hold up at ${width}px (${colorScheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    for (const o of OPENED) {
      await page.setViewportSize({ width, height: 800 });
      await opened(page, o);
      expect(await dev(page, () => document.documentElement.scrollWidth - innerWidth), String(o)).toBeLessThanOrEqual(0);
      const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
      expect(r.violations.map((v) => `${o}: ${v.id} ${v.nodes.slice(0, 3).map((n) => `${n.target} ${n.any[0]?.message ?? ''}`).join(' | ')}`)).toEqual([]);
    }
  });
}

for (const colorScheme of ['light', 'dark']) {
  test(`accessibility rules pass in ${colorScheme}`, async ({ page }) => {
    test.setTimeout(60_000);
    await page.emulateMedia({ colorScheme, reducedMotion: 'reduce' });
    for (const s of ['', 's=on', 's=locked']) for (const screen of [...SCREENS, 'runs/run_live']) {
      await open(page, screen, s);
      await page.waitForTimeout(80);
      const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
      expect(r.violations.map((v) => `${screen} ${s}: ${v.id} ${v.nodes.slice(0, 3).map((n) => `${n.target} ${n.any[0]?.message ?? ''}`).join(' | ')}`)).toEqual([]);
    }
  });
}

// ---- rules the real server has

test('Grok can never be set to go ahead without asking', async ({ page }) => {
  await open(page, 'agents');
  await expect(page.getByRole('group', { name: 'Grok to Claude Code' }).getByRole('button')).toHaveText(['Off', 'Ask']);
  await expect(page.getByRole('group', { name: 'Claude Code to Codex (work)' }).getByRole('button')).toHaveText(['Off', 'Ask', 'Allow']);
});

test('connecting Grok: the phone has the code button, the computer explains', async ({ page }) => {
  await open(page, 'access', 'platform=phone&s=connect');
  const s = page.getByRole('region', { name: 'Remote access for Grok' });
  await s.getByRole('button', { name: "Enter Grok's code" }).click();
  expect(await dev(page, () => ccuDev.signIns)).toBe(1);
  await open(page, 'access', 's=connect');
  await expect(s).toContainText('type it in the ccu app on your phone');
  await expect(s.getByRole('button', { name: "Enter Grok's code" })).toHaveCount(0);
});

test('Grok can be signed out, after asking once more', async ({ page }) => {
  await open(page, 'access', 's=on');
  const s = page.getByRole('region', { name: 'Remote access for Grok' });
  await s.getByRole('button', { name: 'Sign Grok out' }).click();
  await s.getByRole('button', { name: 'Sign Grok out for good' }).click();
  await expect(s).toContainText('Grok is not signed in');
  await s.getByRole('button', { name: 'Allow connecting for 10 minutes' }).click();
  await expect(s).toContainText('type it in the ccu app on your phone');
});

test('why remote access closed is shown', async ({ page }) => {
  await open(page, 'access', 's=problem');
  await expect(page.getByRole('region', { name: 'Remote access for Grok' })).toContainText('Closed for safety');
});

test('limits match what the server accepts', async ({ page }) => {
  await open(page, 'access');
  await expect(page.getByLabel('Runs at the same time')).toHaveAttribute('max', '6');
  await expect(page.getByLabel('Minutes per run')).toHaveAttribute('max', '120');
});

// ---- the main job: agents on this computer starting each other

const sent = (page, path = '/v1/change') => dev(page, (p) => ccuDev.calls.filter((c) => c.path === p).map((c) => c.body), path);
const region = (page, name) => page.getByRole('region', { name, exact: true });

test('from a new install: one approval adds an agent, turns the hub on and lets Claude Code start it', async ({ page }) => {
  await open(page, 'agents', 's=first');
  await page.getByRole('button', { name: 'Add an agent' }).click();
  await page.getByRole('group', { name: 'Kind of agent' }).getByRole('button', { name: /^Codex/ }).click();
  await expect(page.getByLabel('Name', { exact: true })).toHaveValue('Codex');
  await page.getByLabel('Name', { exact: true }).fill('Codex (work)');
  await expect(page.getByRole('group', { name: 'Grok' }).getByRole('button')).toHaveText(['Off', 'Ask']);
  await page.getByRole('group', { name: 'Claude Code' }).getByRole('button', { name: 'Allow' }).click();
  await expect(page.locator('main')).toContainText('also turns the agent hub on');
  await page.getByRole('button', { name: 'Add Codex (work)' }).click();
  await expect(page.getByText('Waiting for your phone')).toBeVisible();
  expect(await sent(page)).toEqual([{ changes: [{ op: 'hub', enabled: true }, { op: 'agent_set', name: 'codex-1', kind: 'codex', label: 'Codex (work)', enabled: true },
    { op: 'pair_set', caller: 'claude-code', target: 'codex-1', mode: 'allow' }] }]);
  await dev(page, () => ccuDev.settle('approved'));
  await expect(page.getByRole('button', { name: 'Claude Code to Codex (work): allow' })).toBeVisible();
  await expect(sw(page, 'Codex (work)')).toHaveAttribute('aria-checked', 'true');
  await expect(page.locator('main')).toContainText('sign in under Setup');
});

test('while one new agent waits for approval, a second can\'t take its name', async ({ page }) => {
  await open(page, 'agents', 's=first');
  await page.getByRole('button', { name: 'Add an agent' }).click();
  await page.getByRole('button', { name: 'Add Claude Code' }).click();
  await expect(page.getByRole('button', { name: 'Add an agent' })).toBeDisabled();
  await page.getByRole('link', { name: 'Setup' }).click();
  await page.locator('.tool').filter({ hasText: 'Claude Code' }).getByRole('button', { name: 'Add to ccu' }).click();
  await expect(page.getByRole('button', { name: 'Add Claude Code' })).toBeDisabled();
  await dev(page, () => ccuDev.settle('denied'));
  await expect(page.getByRole('button', { name: 'Add Claude Code' })).toBeEnabled();
});

test('the board offers who really connects, not the agents themselves', async ({ page }) => {
  await open(page, 'agents');
  await expect(page.locator('.board tbody th')).toHaveText(['Grok', 'Claude Code']);
  await expect(page.locator('.board caption')).toContainText('Each row');
  const l = page.getByRole('group', { name: 'Claude Code to Codex (home)' });
  await l.getByRole('button', { name: 'Ask' }).click();
  await expect(l.getByRole('button', { name: 'Ask' })).toHaveClass(/asked/);
  expect((await sent(page)).at(-1)).toEqual({ op: 'pair_set', caller: 'claude-code', target: 'codex-2', mode: 'ask' });
  await expect(page.getByRole('group', { name: 'Claude Code to Claude Code' })).toBeVisible();
});

test('a Codex agent whose account is not signed in says so', async ({ page }) => {
  await open(page, 'agents');
  await expect(region(page, 'Codex (work)')).toContainText('not signed in');
  await expect(region(page, 'Codex (home)')).not.toContainText('not signed in');
  await region(page, 'Codex (work)').getByRole('link', { name: 'Open Setup' }).click();
  await expect(page.getByRole('heading', { name: 'Setup' })).toBeVisible();
});

test('an agent can be renamed, and removed after asking once more', async ({ page }) => {
  await open(page, 'agents');
  const a = region(page, 'Codex (work)');
  await a.getByRole('button', { name: 'Rename' }).click();
  await expect(a.getByLabel('Name')).toBeFocused();
  await a.getByLabel('Name').fill('Codex at work');
  await a.getByRole('button', { name: 'Save name' }).click();
  const b = region(page, 'Codex at work');
  await expect(b.getByRole('button', { name: 'Rename' })).toBeFocused();
  await b.getByRole('button', { name: 'Remove' }).click();
  await b.getByRole('button', { name: 'Remove Codex at work' }).click();
  await expect(b).toHaveCount(0);
  expect(await sent(page)).toEqual([{ op: 'agent_set', name: 'codex-1', label: 'Codex at work' }, { changes: [{ op: 'pair_set', caller: 'grok', target: 'codex-1', mode: 'off' },
    { op: 'pair_set', caller: 'claude-code', target: 'codex-1', mode: 'off' }, { op: 'agent_remove', name: 'codex-1' }] }]);
});

test('Codex can be connected so it can start others, and disconnected', async ({ page }) => {
  await open(page, 'setup');
  const s = region(page, 'Agents that may use ccu');
  await s.getByRole('button', { name: 'Connect Codex' }).click();
  await expect(s.getByText('Waiting for your phone')).toBeVisible();
  await dev(page, () => ccuDev.settle('approved'));
  await expect(s.getByRole('button', { name: 'Disconnect Codex' })).toBeVisible();
  await s.getByRole('button', { name: 'Disconnect Codex' }).click();
  await s.getByRole('button', { name: 'Disconnect Codex now' }).click();
  await expect(s.getByRole('button', { name: 'Connect Codex' })).toBeVisible();
  expect(await sent(page, '/v1/connect')).toEqual([{ name: 'codex' }, { name: 'codex', on: false }]);
});

test('Forge gets an address and a key to paste, shown once', async ({ page }) => {
  await open(page, 'setup');
  const s = region(page, 'Agents that may use ccu');
  await s.getByRole('button', { name: 'Connect Forge' }).click();
  await expect(s).toContainText('http://127.0.0.1:8830/mcp');
  await s.getByRole('button', { name: 'Copy the key' }).click();
  await s.getByRole('button', { name: 'Copy the address' }).click();
  await expect.poll(() => dev(page, () => ccuDev.copied)).toEqual(['example-key-not-real', 'http://127.0.0.1:8830/mcp']);
  await s.getByRole('button', { name: 'I have pasted both' }).click();
  await expect(page.locator('main')).not.toContainText('example-key-not-real');
  await open(page, 'setup', 'platform=phone');
  await expect(page.getByRole('button', { name: /^Connect (Codex|Forge)/ })).toHaveCount(0);
});

test('signing a Codex account in uses the id the server gives', async ({ page }) => {
  await open(page, 'setup');
  await page.locator('.tool').filter({ hasText: 'Codex (work)' }).getByRole('button', { name: 'Sign in' }).click();
  expect(await dev(page, () => ccuDev.calls.map((c) => c.path).filter((p) => p.startsWith('/v1/setup/')))).toEqual(['/v1/setup/signin_codex%3Acodex-1']);
});

// ---- first steps

test('Setup starts with what to do next, and goes away when it is done', async ({ page }) => {
  await open(page, 'setup', 's=first');
  const s = region(page, 'First steps');
  await expect(s.getByRole('listitem')).toHaveCount(5);
  await expect(s.getByRole('listitem').nth(1)).toContainText('ccu isolate');
  await s.getByRole('button', { name: 'Copy the command' }).click();
  await expect.poll(() => dev(page, () => ccuDev.copied)).toEqual(['ccu isolate']);
  await expect(s.getByText('Copied')).toBeVisible();
  await s.getByRole('button', { name: 'Pair a phone' }).click();
  await expect(page.getByRole('img', { name: 'Pairing code' })).toBeVisible();
  await dev(page, () => ccuDev.change((x) => { x.phones = [{ id: 'dev_a', name: 'Pixel 9', added: 1 }]; }));
  await expect(page.getByText('Your phone is paired')).toBeVisible();
  await expect(region(page, 'Phones').getByRole('button', { name: 'Pair another phone' })).toBeVisible();
  await s.getByRole('button', { name: 'Add an agent' }).click();
  await expect(page.getByRole('group', { name: 'Kind of agent' })).toBeVisible();
  await page.getByRole('link', { name: 'Setup' }).click();
  await expect(page.getByText('Your phone is paired')).toHaveCount(0);
  await s.getByRole('button', { name: 'Add a project' }).click();
  await expect(page.getByRole('textbox', { name: 'Name' })).toBeFocused();
  await open(page, 'setup');
  await expect(region(page, 'First steps')).toHaveCount(0);
});

test('tools: a command in the text can be copied, optional apps are not a problem, Forge is not green', async ({ page }) => {
  await open(page, 'setup');
  const forge = page.locator('.tool').filter({ hasText: 'pair-forge' });
  await expect(forge).toContainText('Not connected');
  await expect(forge.locator('.signal')).toHaveClass(/ask/);
  await expect(forge.getByText('Not connected')).toHaveCount(1);
  await expect(page.locator('.tool').filter({ hasText: 'Chrome extension' })).not.toContainText('Not installed');
  await forge.getByRole('button', { name: 'Copy the command' }).click();
  await expect.poll(() => dev(page, () => ccuDev.copied)).toEqual(['ccu pair-forge <link>']);
  await expect(page.getByText('Not on this computer: Codex app, Grok.')).toBeVisible();
  await open(page, 'setup', 's=first');
  await page.locator('.tool').filter({ hasText: 'Claude Code' }).getByRole('button', { name: 'Add to ccu' }).click();
  await expect(page.getByRole('button', { name: 'Add Claude Code' })).toBeVisible();
});

// ---- runs, as the real server reports them

test('runs say what is really going on, and one that waits can be stopped', async ({ page }) => {
  await open(page, 'runs');
  const now = page.getByRole('list').filter({ hasText: 'Forge on music-app' });
  await expect(now).toContainText('Needs your OK');
  await expect(now).toContainText('Waiting for Claude Code');
  await expect(now).toContainText('Asked for by Claude Code');
  await expect(page.locator('main')).not.toContainText(/awaiting_approval|denied/);
  await expect(page.locator('main')).toContainText('Not started');
  await expect(page.locator('main')).toContainText('It ran out of time');
  await open(page, 'approvals');
  await expect(region(page, 'Right now')).toContainText('1 working, 1 needs your OK, 1 waiting for another agent');
  await open(page, 'runs');
  await page.getByRole('link', { name: /Forge on music-app/ }).click();
  await page.getByRole('button', { name: 'Stop this run' }).click();
  await expect(page.locator('.detail')).toContainText('Stopped');
});

test('a finished run: see the changes, save them, and how to use the file', async ({ page }) => {
  await open(page, 'runs/run_done');
  await page.getByRole('button', { name: 'See the changes' }).click();
  await expect(page.getByRole('region', { name: 'Changes' })).toContainText('return bool(rack.on)');
  await dev(page, () => { ccuDev.saves = false; });
  await page.getByRole('button', { name: 'Save the changes' }).click();
  await expect(page.getByText('git apply')).toHaveCount(0);
  await dev(page, () => { ccuDev.saves = true; });
  await page.getByRole('button', { name: 'Save the changes' }).click();
  await expect(page.locator('.detail')).toContainText('git apply "C:\\Users\\you\\Downloads\\home-lab-run_done.patch"');
  expect(await dev(page, () => ccuDev.calls.filter((c) => c.path.startsWith('/host/patch')).map((c) => [c.path, c.body]))).toEqual([
    ['/host/patch/read', { run: 'run_done' }], ['/host/patch/save', { run: 'run_done', project: 'home-lab' }], ['/host/patch/save', { run: 'run_done', project: 'home-lab' }]]);
  await open(page, 'runs/run_live');
  await expect(page.getByRole('button', { name: /changes$/ })).toHaveCount(0);
  await open(page, 'runs/run_done', 'platform=phone');
  await expect(page.locator('.detail')).toContainText('3 files changed. Save them from the ccu app on your computer.');
  await expect(page.getByRole('button', { name: /changes$/ })).toHaveCount(0);
});

// ---- staying in step with the server

test('one failed call does not leave the app offline', async ({ page }) => {
  await open(page, 'access');
  await dev(page, () => { ccuDev.down = 'no_answer'; });
  await sw(page, 'Agent hub').click();
  await expect(page.getByText("ccu isn't answering")).toBeVisible();
  await expect(page.getByRole('button', { name: 'Try again' })).toBeVisible();
  await dev(page, () => { ccuDev.down = null; }); // and no event says so
  await expect(page.getByText("ccu isn't answering")).toHaveCount(0, { timeout: 6000 });
  await dev(page, () => { ccuDev.drop('no_answer'); ccuDev.down = null; });
  await page.getByRole('button', { name: 'Try again' }).click();
  await expect(page.getByText("ccu isn't answering")).toHaveCount(0, { timeout: 1000 });
});

test('a request that runs out leaves the list and the count by itself', async ({ page }) => {
  await open(page);
  await dev(page, () => { ccuDev.state.requests.forEach((r) => { r.expires = Date.now() / 1000 + 1; }); ccuDev.change(() => {}); });
  await expect(page.getByRole('heading', { name: 'Nothing is waiting' })).toBeVisible({ timeout: 4000 });
  await expect(page.locator('nav .count')).toHaveCount(0);
});

test('a waiting change still shows after a reload of the page', async ({ page }) => {
  await open(page, 'agents');
  await dev(page, () => ccuDev.change((s) => { s.requests.push({ id: 'req_x', kind: 'change', actor: 'desktop', target: 'pair_set', expires: Date.now() / 1000 + 500, raw: '', op: 'pair_set', changes: [{ op: 'pair_set', caller: 'grok', target: 'codex-2', mode: 'ask' }] }); }));
  const l = page.getByRole('group', { name: 'Grok to Codex (home)' });
  await expect(l.getByRole('button', { name: 'Ask' })).toHaveClass(/asked/);
  await expect(l.getByRole('button', { name: 'Off' })).toBeDisabled();
});

// ---- keyboard

const focused = (page) => dev(page, () => { const e = document.activeElement; return e === document.body ? 'nothing' : e.getAttribute('aria-label') || e.textContent; });

test('keyboard focus is never dropped', async ({ page }) => {
  await open(page, 'access', 's=huboff');
  await page.getByRole('button', { name: 'Stop everything' }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(await focused(page)).toBe('Stop everything');

  await sw(page, 'Agent hub').focus();
  await page.keyboard.press('Space');
  await expect(page.getByText('Waiting for your phone')).toBeVisible();
  await expect(sw(page, 'Agent hub')).toBeFocused();
  await page.keyboard.press('Space'); // still waiting, so this does nothing
  expect((await sent(page)).length).toBe(1);

  await page.getByRole('button', { name: 'Cancel request' }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByText('Waiting for your phone')).toHaveCount(0);
  expect(await focused(page)).not.toBe('nothing');

  await page.getByRole('button', { name: 'Edit music-app' }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('textbox', { name: 'Folder' })).toBeFocused();
  await page.getByRole('button', { name: 'Cancel', exact: true }).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('button', { name: 'Edit music-app' })).toBeFocused();

  const remove = page.locator('.project').filter({ hasText: 'music-app' }).getByRole('button', { name: 'Remove' });
  await remove.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('button', { name: 'Keep it' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(remove).toBeFocused();
});

// ---- words and layout

test("Grok's address can be copied, and is not called an MCP server", async ({ page }) => {
  for (const q of ['s=connect', 's=connect&platform=phone']) {
    await open(page, 'access', q);
    const s = region(page, 'Remote access for Grok');
    await expect(s).not.toContainText('MCP');
    await s.getByRole('button', { name: 'Copy the address' }).click();
    await expect.poll(() => dev(page, () => ccuDev.copied)).toEqual(['https://desk.tail1234.ts.net/mcp']);
  }
});

test('large text: no word is broken, rows stack, nothing spills', async ({ page }) => {
  for (const screen of SCREENS) {
    await open(page, screen, 'platform=phone&text=1.6');
    await page.waitForTimeout(150);
    expect(await dev(page, () => document.documentElement.scrollWidth - innerWidth), screen).toBeLessThanOrEqual(0);
    // A label on one line is as tall as one line, and nothing is cut off or split inside a word.
    const broken = await dev(page, () => [...document.querySelectorAll('nav a > span:not(.count), .brand span, .brand b, .board th, .runlist b, .how')].filter((e) => e.checkVisibility()).flatMap((e) => {
      const r = document.createRange(), out = [], walk = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);
      for (let n; (n = walk.nextNode());) for (const m of n.data.matchAll(/[A-Za-z()]+/g)) { r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length); if (new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size > 1) out.push(m[0]); }
      return out;
    }));
    expect(broken, screen).toEqual([]);
  }
  await open(page, 'runs', 'platform=phone&text=1.6');
  const [who, how] = await dev(page, () => { const a = document.querySelector('.runlist a'); return ['.who', '.how'].map((q) => a.querySelector(q).getBoundingClientRect().top); });
  expect(how).toBeGreaterThan(who + 20);
});
