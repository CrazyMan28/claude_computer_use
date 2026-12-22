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
  await page.getByRole('button', { name: 'Open request' }).click();
  expect((await dev(page, () => ccuDev.opened)).length).toBe(1);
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
  await page.getByRole('link', { name: /music-app/ }).first().click();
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
  await page.getByRole('button', { name: 'Pair a phone' }).click();
  await expect(page.getByRole('img', { name: 'Pairing code' })).toBeVisible();
  await expect(page.getByText(/min left/)).toBeVisible();
});

test('setup shows the exact command and progress', async ({ page }) => {
  await open(page, 'setup');
  await expect(page.locator('main')).toContainText('npm install -g @openai/codex');
  await page.getByRole('button', { name: 'Install Codex' }).click();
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
  await expect(page.getByRole('group', { name: 'Codex (work) to Claude Code' }).getByRole('button')).toHaveText(['Off', 'Ask', 'Allow']);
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
