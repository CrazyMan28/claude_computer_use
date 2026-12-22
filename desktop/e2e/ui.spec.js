import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { readFileSync } from 'node:fs';

const DESKTOP = ['connections', 'connections/grok', 'connections/claude-code', 'connections/codex', 'connections/forge', 'permissions', 'hooks', 'phones', 'activity', 'activity/run_live', 'activity/run_done', 'setup'];
const PHONE = ['approvals', 'modes'];
const dev = (page, fn, arg) => page.evaluate(`(${fn})(${JSON.stringify(arg ?? null)})`);

test.beforeEach(({ page }) => {
  page.problems = [];
  page.on('pageerror', (e) => page.problems.push(String(e)));
  page.on('console', (m) => { if (m.type() === 'error') page.problems.push(m.text()); });
  page.on('request', (r) => { if (!r.url().startsWith('http://127.0.0.1:8899/')) page.problems.push(`network: ${r.url()}`); });
});
test.afterEach(({ page }) => { expect(page.problems).toEqual([]); });

async function open(page, at, query = '') {
  if (query.includes('platform=phone')) await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('about:blank'); // the same page with another # would only move, not load
  await page.goto(`/dev.html?${query}#${at}`);
  await expect(page.locator('main h1')).toBeVisible();
}
const phone = (page, at, query = '') => open(page, at, `platform=phone&${query}`);
const sw = (page, name) => page.getByRole('switch', { name, exact: true });
const button = (at, name) => at.getByRole('button', { name, exact: true });
const region = (page, name) => page.getByRole('region', { name, exact: true });
const choice = (at, group, name) => button(at.getByRole('group', { name: group, exact: true }), name);
const sent = (page, path = '/v1/change') => dev(page, (p) => ccuDev.calls.filter((c) => c.method === 'POST' && c.path === p).map((c) => c.body), path);
/** Answers what the page just asked for, once it has arrived. */
async function settle(page, outcome) {
  await expect.poll(() => dev(page, () => ccuDev.state.requests.at(-1)?.id)).toMatch(/^req_ui/);
  await dev(page, (o) => ccuDev.settle(o), outcome);
}
const pressed = (at) => expect(at).toHaveAttribute('aria-pressed', 'true');
const waits = (at) => at.getByText('waiting for your phone', { exact: false });

test('the real page has a strict policy, no inline code and no fake host', async ({ page }) => {
  const html = readFileSync(new URL('../../ui/index.html', import.meta.url), 'utf8');
  expect(html).not.toContain('dev-host');
  expect(html).toContain("default-src 'none'");
  expect(html).not.toMatch(/unsafe-|<style|style=|\son\w+=|https?:/);
  for (const m of html.matchAll(/<script[^>]*>/g)) expect(m[0]).toContain('src=');
  await page.goto('/index.html');
  await expect(page.getByRole('heading', { name: 'Open this in the ccu app' })).toBeVisible();
});

// ---- what waits

test('computer: a request can be read and denied, never approved', async ({ page }) => {
  await open(page, 'connections');
  const bar = region(page, '1 waiting on your phone');
  await expect(bar).toContainText('Grok bot wants to message Codex (personal)');
  await bar.getByRole('button', { name: /^Read/ }).click();
  await expect(bar).toContainText('Update the download page');
  await expect(page.getByRole('button', { name: /approve/i })).toHaveCount(0);
  await bar.getByRole('button', { name: /^Deny/ }).click();
  await expect(bar).toHaveCount(0);
});

test('phone: only approvals and modes, and saying yes or no happens in its own screen', async ({ page }) => {
  await phone(page, 'approvals', 's=kinds');
  await expect(page.getByRole('navigation').getByRole('link')).toHaveText([/^Approvals/, 'Modes']);
  await expect(page.getByRole('button', { name: /^(approve|deny)$/i })).toHaveCount(0);
  await expect(page.locator('main')).toContainText('Update the download page');
  await expect(page.getByRole('definition').filter({ hasText: "Run the project's test commands" })).toContainText('Ask you before any other command'); // what the server says this agent can do
  await page.getByRole('button', { name: /^Claude Code wants to open a program/ }).click();
  await expect(page.getByRole('heading', { name: 'Claude Code wants to open a program' })).toBeFocused();
  await expect(page.locator('main')).not.toContainText('Update the download page');
  await button(page, 'Approve or deny: Claude Code wants to open a program').click();
  expect(await dev(page, () => ccuDev.opened)).toEqual(['req_tool']);
  expect(await dev(page, () => ccuDev.calls.filter((c) => c.method === 'POST'))).toEqual([]);
});

test('phone: a sign-in goes to the native code entry', async ({ page }) => {
  await phone(page, 'approvals', 's=signin');
  await button(page, 'Enter the code').click();
  expect(await dev(page, () => ccuDev.signIns)).toBe(1);
});

test('a request that runs out leaves by itself', async ({ page }) => {
  await phone(page, 'approvals');
  await dev(page, () => { ccuDev.change((s) => s.requests.forEach((r) => { r.expires = Date.now() / 1000 + 1; })); });
  await expect(page.getByRole('heading', { name: 'Nothing is waiting' })).toBeVisible({ timeout: 4000 });
  await expect(page.locator('nav .count')).toHaveCount(0);
});

// ---- loosening waits for the phone

test('loosening waits for the phone and only the server turns it on', async ({ page }) => {
  await open(page, 'setup', 's=huboff');
  const hub = sw(page, 'Agent hub');
  await hub.click();
  await expect(waits(region(page, 'Agents that can be messaged'))).toBeVisible();
  await expect(hub).toHaveAttribute('aria-checked', 'false');
  await expect(hub).toBeDisabled();
  await settle(page, 'approved');
  await expect(hub).toHaveAttribute('aria-checked', 'true');
  await expect(waits(page)).toHaveCount(0);
});

test('a denied change says so and stays off', async ({ page }) => {
  await open(page, 'setup', 's=huboff');
  await sw(page, 'Agent hub').click();
  await expect(waits(page)).toBeVisible();
  await settle(page, 'denied');
  await expect(page.getByText('Denied. Nothing changed.')).toBeVisible();
  await expect(sw(page, 'Agent hub')).toHaveAttribute('aria-checked', 'false');
});

test('a waiting change can be cancelled on the computer and opened on the phone', async ({ page }) => {
  await open(page, 'setup', 's=huboff');
  await sw(page, 'Agent hub').click();
  await page.getByRole('button', { name: /^Cancel: / }).click();
  await expect(waits(page)).toHaveCount(0);
  await phone(page, 'modes', 's=huboff');
  await sw(page, 'Agent hub').click();
  await expect.poll(() => dev(page, () => ccuDev.opened.length)).toBe(1); // it opens by itself
  await button(page, 'Open the request').click();
  expect((await dev(page, () => ccuDev.opened)).length).toBe(2);
});

test('a waiting change still shows after a reload of the page', async ({ page }) => {
  await open(page, 'permissions', 's=quiet');
  await dev(page, () => ccuDev.change((s) => { s.requests.push({ id: 'req_x', kind: 'change', actor: 'desktop', target: 'pair_set', expires: Date.now() / 1000 + 500, raw: '', op: 'pair_set', changes: [{ op: 'pair_set', caller: 'grok', target: 'codex-1', mode: 'ask' }] }); }));
  await button(page, 'Grok bot to Codex (work): Off, a change is waiting').click();
  await expect(choice(page, 'Grok bot to Codex (work)', 'Ask me')).toHaveClass(/wt/);
  await expect(choice(page, 'Grok bot to Codex (work)', 'Off')).toBeDisabled();
});

// ---- Connections

test('the picture has one line per rule, and each leads to that rule', async ({ page }) => {
  await open(page, 'connections', 's=quiet');
  const pic = page.locator('.pic');
  await expect(pic.locator('.gr')).toHaveText(['Ask me', 'Ask me', '2 off', 'Allow', 'Ask me', 'Ask me', '1 off', 'Ask me', '3 off', 'All off']);
  await expect(pic.getByRole('link', { name: "Grok bot can't message Codex (work), Forge" })).toBeVisible();
  await pic.getByRole('link', { name: 'Codex to Claude Code: Ask me' }).click();
  await expect(page.getByRole('heading', { name: 'Permissions' })).toBeVisible();
  const cell = button(page, 'Codex to Claude Code: Ask me');
  await pressed(cell);
  await expect(cell).toBeFocused();
  await expect(cell).toBeInViewport();
});

test('every connection has its own page, and turning down works at once', async ({ page }) => {
  await open(page, 'connections', 's=quiet');
  await page.locator('.pic').getByRole('link', { name: /^Claude Code Connected/ }).click();
  await expect(page.getByRole('heading', { name: 'Claude Code', level: 1 })).toBeVisible();
  await choice(page, 'Claude Code to Codex (work)', 'Off').click();
  await pressed(choice(page, 'Claude Code to Codex (work)', 'Off'));
  await choice(page, 'Forge to Claude Code', 'Allow').click();
  await expect(page.getByText('Allow is waiting for your phone')).toBeVisible();
  await pressed(choice(page, 'Forge to Claude Code', 'Off'));
  expect(await sent(page)).toEqual([{ op: 'pair_set', caller: 'claude-code', target: 'codex-1', mode: 'off' }, { op: 'pair_set', caller: 'forge', target: 'claude', mode: 'allow' }]);
});

test('internet access: pick a time, the button names it, open shows when it ends', async ({ page }) => {
  await open(page, 'connections/grok', 's=closed');
  const s = region(page, 'Internet access');
  await expect(button(s, 'Open for 1 h')).toBeVisible();
  await button(s, '4 h').click();
  await button(s, 'Open for 4 h').click();
  await expect(waits(s)).toBeVisible();
  await expect(s).toContainText('Closed');
  await settle(page, 'approved');
  await expect(s).toContainText('4 h left');
  await button(s, 'Close internet access now').click();
  await expect(button(s, 'Open for 4 h')).toBeVisible();
  expect(await sent(page, '/v1/remote')).toEqual([{ on: true, minutes: 240 }, { on: false }]);
});

test('screen access sends the level and time shown', async ({ page }) => {
  await open(page, 'connections/grok', 's=quiet');
  const s = region(page, 'Screen access');
  await button(s, 'Look, click and type').click();
  await expect(s).toContainText('act as you in any app');
  await button(s, '15 min').click();
  await button(s, 'Open for 15 minutes').click();
  expect(await sent(page, '/v1/screen')).toEqual([{ on: true, level: 'control', minutes: 15 }]);
});

test('what blocks access and why it closed are shown', async ({ page }) => {
  await open(page, 'connections/grok', 's=blocked');
  await expect(region(page, 'Internet access')).toContainText('Needs a separate account first');
  await expect(page.getByRole('button', { name: /^Open for/ })).toHaveCount(0);
  await open(page, 'connections/grok', 's=problem');
  await expect(region(page, 'Internet access')).toContainText('Closed for safety');
});

test('connecting Grok: the phone has the code button, the computer explains', async ({ page }) => {
  await phone(page, 'modes', 's=connect');
  await button(region(page, 'How it finds ccu'), "Enter Grok bot's code").click();
  expect(await dev(page, () => ccuDev.signIns)).toBe(1);
  await open(page, 'connections/grok', 's=connect');
  await expect(region(page, 'How it finds ccu')).toContainText('shows a code to type on your phone');
  await expect(page.getByRole('button', { name: /code$/ })).toHaveCount(0);
});

test("Grok's address can be copied", async ({ page }) => {
  for (const go of [() => open(page, 'connections/grok', 's=connect'), () => phone(page, 'modes', 's=connect')]) {
    await go();
    await button(page, 'Copy the address').click();
    await expect(page.getByText('The address is copied')).toBeVisible();
    expect(await dev(page, () => ccuDev.copied)).toEqual(['https://my-pc.example.ts.net/mcp']);
  }
});

test('Grok can be signed out, after asking once more', async ({ page }) => {
  await open(page, 'connections/grok', 's=on');
  await button(page, 'Sign Grok bot out').click();
  expect(await sent(page, '/v1/remote/disconnect')).toEqual([]);
  await button(page, 'Sign it out now').click();
  await expect(region(page, 'Internet access')).toContainText("isn't signed in yet");
  await button(page, 'Let it sign in').click();
  await expect(region(page, 'How it finds ccu')).toContainText('It can sign in now');
});

test('a connection that is not one of the four can be paused and removed', async ({ page }) => {
  await open(page, 'connections/accounting-assistant-from-work-01', 's=long');
  await expect(page.locator('main')).toContainText('Its key works until');
  await button(page, 'Disconnect accounting-assistant-from-work-01').click();
  await expect(button(page, 'Connect accounting-assistant-from-work-01')).toBeVisible();
  await button(page, 'Remove accounting-assistant-from-work-01').click();
  await button(page, 'Remove accounting-assistant-from-work-01 and its key').click();
  await expect.poll(() => sent(page)).toEqual([{ op: 'client_rules', name: 'accounting-assistant-from-work-01', enabled: false }, { op: 'client_remove', name: 'accounting-assistant-from-work-01' }]);
});

// ---- Permissions

test('a rule: pick it in the grid, change it below', async ({ page }) => {
  await open(page, 'permissions', 's=quiet');
  const s = region(page, 'Who may message whom');
  await expect(s.locator('thead th')).toHaveText(['Claude Code', 'Codex (work)', 'Codex (personal)', 'Forge']);
  await expect(s.locator('tbody th')).toHaveText([/^Grok bot/, 'Claude Code', 'Codex', /^Forge/]);
  await expect(choice(s, 'Grok bot to Claude Code', 'Allow')).toHaveCount(0); // it comes in from the internet
  await button(s, 'Claude Code to Codex (work): Allow').click();
  await choice(s, 'Claude Code to Codex (work)', 'Off').click();
  await pressed(button(s, 'Claude Code to Codex (work): Off'));
  await choice(s, 'Claude Code to Codex (work)', 'Ask me').click();
  await expect(button(s, 'Claude Code to Codex (work): Off, a change is waiting')).toBeVisible();
  await expect(s).toContainText('Ask me is waiting for your phone');
  await settle(page, 'approved');
  await expect(button(s, 'Claude Code to Codex (work): Ask me')).toBeVisible();
});

test('messages: only the choices that exist are offered', async ({ page }) => {
  await open(page, 'permissions', 's=quiet');
  const between = region(page, 'Between agents ccu started'), into = region(page, 'Into windows you have open');
  await expect(between.locator('tbody th')).toHaveText(['Claude Code', 'Codex (work)', 'Codex (personal)']); // Forge can't be messaged while it works
  await button(between, 'Claude Code to another Claude Code: Off').click();
  await choice(between, 'Claude Code to another Claude Code', 'Allow').click();
  await expect(into.locator('tbody th')).toHaveText([/^Grok bot/, 'Your Claude Code window', 'Your Codex window', 'Claude Code', 'Codex (work)', 'Codex (personal)']);
  const offers = (name) => into.getByRole('group', { name, exact: true }).getByRole('button');
  await expect(offers('Grok bot to your Claude Code window')).toHaveText(['Off', 'Ask me']);
  await button(into, 'Claude Code to your Codex window: Off').click();
  await expect(offers('Claude Code to your Codex window')).toHaveText(['Off', 'Ask me']);
  await button(into, 'Your Claude Code window to your Codex window: Allow').click();
  await expect(offers('Your Claude Code window to your Codex window')).toHaveText(['Off', 'Ask me', 'Allow']);
  await choice(into, 'Your Claude Code window to your Codex window', 'Off').click();
  await expect.poll(() => sent(page)).toEqual([{ op: 'talk_set', sender: 'claude', receiver: 'claude', mode: 'allow' }, { op: 'talk_set', sender: '@claude-code', receiver: '@codex', mode: 'off' }]);
  await into.getByRole('link', { name: 'Go to Hooks' }).click(); // Codex has no hook for messages
  await expect(page.getByRole('heading', { name: 'Hooks', level: 1 })).toBeVisible();
});

test('own windows: off means deny, and a missing hook is said', async ({ page }) => {
  await open(page, 'permissions', 's=quiet');
  const s = region(page, 'What Claude Code and Codex may do in your own windows');
  await expect(s).toContainText('This only works while the Permission check hook is installed');
  await expect(s.getByRole('link', { name: 'Go to Hooks' })).toHaveCount(0);
  await button(s, 'Codex, Run commands: Allow').click();
  await choice(s, 'Codex, Run commands', 'Off').click();
  await expect(s).toContainText('ccu says no to Codex');
  expect(await sent(page)).toEqual([{ op: 'window_rules', app: 'codex', run: 'deny' }]);
  await dev(page, () => ccuDev.change((x) => { x.hooks[1].ours[0].installed = false; }));
  await expect(s).toContainText("Codex doesn't follow these rules, because its Permission check hook isn't installed");
  await expect(s.getByRole('link', { name: 'Go to Hooks' })).toBeVisible();
});

test('what each may do here: groups of tools, and single ones on its page', async ({ page }) => {
  await open(page, 'permissions', 's=quiet');
  const s = region(page, 'What each may do on this computer');
  await button(s, 'Codex, Look: Ask me').click();
  await choice(s, 'Look for Codex', 'Off').click();
  await expect(s).toContainText("Codex can't do any of it");
  await button(s, 'Claude Code, Run and change: Ask me').click();
  await s.getByRole('link', { name: 'Single tools' }).click();
  await expect(page.getByRole('heading', { name: 'Claude Code', level: 1 })).toBeVisible();
  await page.getByLabel('Open programs for Claude Code').or(page.getByRole('combobox', { name: /for Claude Code$/ }).first()).first().selectOption('off');
  const all = await sent(page);
  expect(all[0]).toEqual({ op: 'client_rules', name: 'codex', tiers: { read: 'deny' } });
  expect(all[1]).toMatchObject({ op: 'client_rules', name: 'claude-code' });
  expect(Object.values(all[1].tools)).toEqual(['deny']);
});

test('limits: only what the contract has, and a higher one waits', async ({ page }) => {
  await open(page, 'permissions', 's=quiet');
  const s = region(page, 'Limits');
  await choice(s, 'Messages each may send', '5').click();
  await pressed(choice(s, 'Messages each may send', '5'));
  await choice(s, 'Working at the same time', '6').click();
  await expect(s).toContainText('6 is waiting for your phone');
  await pressed(choice(s, 'Working at the same time', '2'));
  expect(await sent(page)).toEqual([{ op: 'limits', messages: 5 }, { op: 'limits', runs: 6 }]);
});

test('projects can be added, edited, switched and removed', async ({ page }) => {
  await open(page, 'permissions', 's=quiet');
  const s = region(page, 'Projects');
  await button(s, 'Add a project').click();
  await expect(s.getByLabel('Name')).toBeFocused();
  await s.getByLabel('Name').fill('notes');
  await s.getByLabel('Folder').fill('C:\\code\\notes');
  await s.getByLabel('Test commands').fill('npm test\n\n npm run lint ');
  await button(s, 'Add project').click();
  await expect(waits(s)).toBeVisible();
  await settle(page, 'approved');
  await expect(sw(s, 'notes')).toHaveAttribute('aria-checked', 'true');
  await sw(s, 'website').click();
  await expect(sw(s, 'website')).toHaveAttribute('aria-checked', 'false');
  await button(s, 'Remove photo-import').click();
  await button(s, 'Remove photo-import').click();
  await expect(s).not.toContainText('photo-import');
  expect(await sent(page)).toEqual([{ op: 'project_set', name: 'notes', path: 'C:\\code\\notes', tests: ['npm test', 'npm run lint'], enabled: true }, { op: 'project_set', name: 'website', enabled: false }, { op: 'project_remove', name: 'photo-import' }]);
});

// ---- Hooks

test('installing a hook shows its lines, then waits for the phone until the server says otherwise', async ({ page }) => {
  await open(page, 'hooks', 's=quiet');
  const s = region(page, 'Codex'), ask = button(s, 'Install Incoming messages in Codex');
  await ask.click();
  const box = page.getByRole('dialog', { name: 'Install Incoming messages in Codex?' });
  await expect(box).toContainText('hooks.json');
  await expect(box).toContainText('ccu hook messages');
  await button(box, 'Cancel').click();
  await expect(ask).toBeFocused();
  expect(await sent(page, '/v1/hooks')).toEqual([]);
  await ask.click();
  await button(box, 'Install').click();
  await expect(s).toContainText('Not installedWaiting for your phone');
  await expect(ask).toHaveCount(0);
  expect(await sent(page, '/v1/hooks')).toEqual([{ app: 'codex', hook: 'messages', on: true }]);
  await page.waitForTimeout(1500);
  await expect(s).toContainText('Waiting for your phone');
  await settle(page, 'approved');
  await expect(s).toContainText('Both installed');
  await expect(s).toContainText('type /hooks in Codex');
});

test('a hook that waits says so after a reload, and can be cancelled or denied', async ({ page }) => {
  await open(page, 'hooks', 's=hookwait');
  const s = region(page, 'Codex');
  await expect(s).toContainText('Waiting for your phone');
  await dev(page, () => ccuDev.change((x) => { x.hooks[1].ours[1].pending = false; }));
  await button(s, 'Cancel: Incoming messages in Codex').click();
  await expect(button(s, 'Install Incoming messages in Codex')).toBeEnabled();
  await button(s, 'Install Incoming messages in Codex').click();
  await button(page.getByRole('dialog'), 'Install').click();
  await expect(s).toContainText('Waiting for your phone');
  await settle(page, 'denied');
  await expect(s).toContainText('Denied. Nothing changed.');
});

test('removing a hook: at once, unless your own windows lean on it', async ({ page }) => {
  await open(page, 'hooks', 's=quiet');
  const codex = region(page, 'Codex'), claude = region(page, 'Claude Code');
  await button(codex, 'Remove Permission check from Codex').click();
  await expect(codex).toContainText('None installed');
  await button(claude, 'Remove Permission check from Claude Code').click();
  await expect(claude).toContainText('Waiting for your phone');
  await expect(claude).toContainText('Both installed');
});

test('a hook that needs repair, and a file that can not be read', async ({ page }) => {
  await open(page, 'hooks', 's=hookbad');
  await button(page, 'Repair Permission check in Codex').click();
  await button(page.getByRole('dialog'), 'Repair').click();
  await settle(page, 'approved');
  await expect(region(page, 'Codex')).not.toContainText('Needs repair');
  await open(page, 'hooks', 's=hookodd');
  await expect(region(page, 'Claude Code')).toContainText('not valid JSON');
  await expect(button(page, 'Install Permission check in Claude Code')).toBeDisabled();
  await expect(region(page, 'Codex')).toContainText('type /hooks in Codex');
});

// ---- Phones

test('pairing shows a QR code and the time left, and the last phone can be removed', async ({ page }) => {
  await open(page, 'phones', 's=quiet');
  await button(page, 'Show QR code').click();
  await expect(page.getByRole('img', { name: 'Pairing code' })).toBeVisible();
  await expect(page.locator('main')).toContainText('left. Works once.');
  await dev(page, () => ccuDev.change((s) => { s.phones.push({ id: 'dev_new', name: 'Galaxy', added: 1 }); }));
  await expect(page.getByText('Your phone is paired.')).toBeVisible();
  await button(page, 'Remove Galaxy').click();
  await expect(button(page, 'Keep it')).toBeFocused();
  await button(page, 'Remove Galaxy').click();
  await expect(region(page, 'Paired phones')).not.toContainText('Galaxy');
  await open(page, 'connections', 's=first');
  await page.getByRole('link', { name: 'Pair a phone' }).click();
  await expect(page.getByRole('heading', { name: 'No phone is paired yet' })).toBeVisible();
});

// ---- Activity

test('activity: what runs, what it wrote, and stopping it', async ({ page }) => {
  await open(page, 'activity', 's=quiet');
  await expect(page.locator('main')).not.toContainText(/awaiting_approval|pair_set/, { useInnerText: true });
  await expect(region(page, 'Finished work')).toContainText('It ran out of time');
  await page.getByRole('link', { name: 'Open: Claude Code on music-app' }).first().click();
  await expect(page.getByRole('log')).toContainText('Reading the tests');
  await expect(page.locator('main')).toContainText('2 messages with other agents');
  await button(page, 'Stop it').click();
  await expect(button(page, 'Stop it')).toHaveCount(0);
  await expect(page.locator('main')).toContainText('Stopped');
});

test('activity: search and filter', async ({ page }) => {
  await open(page, 'activity', 's=quiet');
  const main = page.locator('main');
  await expect(main).toContainText('Grok bot messaged Claude Code');
  await button(page, 'Denied').click();
  await expect(main).not.toContainText('Grok bot messaged Claude Code');
  await expect(main).toContainText('Claude Code asked to open a program');
  await button(page, 'All').click();
  await page.getByRole('searchbox').fill('forge');
  await expect(main).toContainText('Codex to Forge is Off');
  await expect(main).not.toContainText('Grok bot signed in');
  await page.getByText('Details').first().click();
  await expect(main).toContainText('"op": "pair_set"');
  await page.getByRole('searchbox').fill('zzz');
  await expect(main).toContainText('Nothing matches');
});

test('finished work: see the changes, save them, and how to use the file', async ({ page }) => {
  await open(page, 'activity/run_done', 's=quiet');
  await button(page, 'See the changes').click();
  await expect(region(page, 'Changes')).toContainText('return bool(rack.on)');
  const shade = (words) => region(page, 'Changes').getByText(words).locator('..').evaluate((e) => getComputedStyle(e).backgroundColor);
  expect(await shade('return bool(rack.on)')).not.toBe(await shade('return rack.on'));
  await dev(page, () => { ccuDev.saves = false; });
  await button(page, 'Save the changes').click();
  await expect(page.getByText('git apply')).toHaveCount(0);
  await dev(page, () => { ccuDev.saves = true; });
  await button(page, 'Save the changes').click();
  await expect(page.locator('main')).toContainText('git apply "C:\\Users\\you\\Downloads\\website-run_done.patch"');
  expect(await dev(page, () => ccuDev.calls.filter((c) => c.path.startsWith('/host/patch')).map((c) => [c.path, c.body]))).toEqual([
    ['/host/patch/read', { run: 'run_done' }], ['/host/patch/save', { run: 'run_done', project: 'website' }], ['/host/patch/save', { run: 'run_done', project: 'website' }]]);
  await open(page, 'activity/run_live', 's=quiet');
  await expect(page.getByRole('button', { name: /changes$/ })).toHaveCount(0);
});

// ---- Setup

test('from a new install: one approval adds an agent, turns the hub on and lets Claude Code message it', async ({ page }) => {
  await open(page, 'setup', 's=first');
  await button(region(page, 'Agents that can be messaged'), 'Add an agent').click();
  await page.getByRole('group', { name: 'Kind of agent' }).getByRole('button', { name: /^Codex/ }).click();
  await page.getByLabel('Name', { exact: true }).fill('Codex (work)');
  await expect(page.getByRole('group', { name: 'Grok bot', exact: true }).getByRole('button')).toHaveText(['Off', 'Ask me']);
  await choice(page, 'Claude Code', 'Allow').click();
  await expect(page.locator('main')).toContainText('also turns the agent hub on');
  await button(page, 'Add Codex (work)').click();
  await expect(waits(region(page, 'Agents that can be messaged'))).toHaveCount(2); // the hub and the new agent
  const [{ changes }] = await sent(page);
  expect(changes).toEqual(expect.arrayContaining([{ op: 'hub', enabled: true }, { op: 'agent_set', name: 'codex-1', kind: 'codex', label: 'Codex (work)', enabled: true }, { op: 'pair_set', caller: 'claude-code', target: 'codex-1', mode: 'allow' }]));
  await expect(region(page, 'Agents that can be messaged').getByRole('button', { name: 'Add an agent' })).toBeDisabled(); // a second one can't take its name
  await settle(page, 'approved');
  await expect(sw(page, 'Codex (work) can be messaged')).toHaveAttribute('aria-checked', 'true');
  await expect(sw(page, 'Agent hub')).toHaveAttribute('aria-checked', 'true');
  await expect(page.locator('main')).toContainText('Its account is not signed in');
});

test('an agent can be renamed, switched, and removed after asking once more', async ({ page }) => {
  await open(page, 'setup', 's=quiet');
  await button(page, 'Rename Codex (work)').click();
  await expect(page.getByLabel('Name', { exact: true })).toBeFocused();
  await page.getByLabel('Name', { exact: true }).fill('Codex at work');
  await button(page, 'Save name').click();
  await expect(button(page, 'Rename Codex at work')).toBeFocused();
  await sw(page, 'Codex at work can be messaged').click();
  await expect(sw(page, 'Codex at work can be messaged')).toHaveAttribute('aria-checked', 'false');
  await button(page, 'Remove Codex at work').click();
  await button(page, 'Remove Codex at work').click();
  await expect(sw(page, 'Codex at work can be messaged')).toHaveCount(0);
  expect(await sent(page)).toEqual([{ op: 'agent_set', name: 'codex-1', label: 'Codex at work' }, { op: 'agent_set', name: 'codex-1', enabled: false }, { op: 'agent_remove', name: 'codex-1' }]);
});

test('Codex can be disconnected and connected again', async ({ page }) => {
  for (const at of ['setup', 'connections/codex']) {
    await open(page, at, 's=quiet');
    await button(page, 'Disconnect Codex').click();
    await button(page, 'Disconnect Codex now').click();
    await button(page, 'Connect Codex').click();
    await expect(waits(page)).toBeVisible();
    await settle(page, 'approved');
    await expect(button(page, 'Disconnect Codex')).toBeVisible();
    expect(await sent(page, '/v1/connect')).toEqual([{ name: 'codex', on: false }, { name: 'codex' }]);
  }
});

test('Forge gets an address and a key to paste, shown once', async ({ page }) => {
  await open(page, 'setup', 's=quiet');
  await button(page, 'Connect Forge').click();
  await expect(page.locator('main')).toContainText('http://127.0.0.1:8830/mcp');
  await button(page, 'Copy the key').click();
  await button(page, 'Copy the address').click();
  await expect.poll(() => dev(page, () => ccuDev.copied)).toEqual(['example-key-not-real', 'http://127.0.0.1:8830/mcp']);
  await button(page, 'I have pasted both').click();
  await expect(page.locator('main')).not.toContainText('example-key-not-real');
});

test('what is on this computer: commands are shown, run and copied', async ({ page }) => {
  await open(page, 'setup', 's=quiet');
  const s = region(page, 'On this computer');
  await expect(s).toContainText('winget.exe install --id Git.Git');
  await button(s, 'Install: Git').click();
  await expect(s).toContainText('Working on it');
  await button(s, 'Sign in: Codex (work)').click();
  expect(await dev(page, () => ccuDev.calls.map((c) => c.path).filter((p) => p.startsWith('/v1/setup/')))).toEqual(['/v1/setup/install_git', '/v1/setup/signin_codex%3Acodex-1']);
  await expect(s).toContainText('Not on this computer: Codex app, Grok.');
  await button(s, 'Copy the command').first().click();
  await expect.poll(() => dev(page, () => ccuDev.copied)).toEqual(['ccu pair-forge <link>']);
  await open(page, 'setup', 's=first');
  await button(page, 'Add Claude Code to ccu').click();
  await expect(button(page, 'Add Claude Code')).toBeFocused();
});

test('first steps lead the way and go away when they are done', async ({ page }) => {
  await open(page, 'connections', 's=blocked');
  await page.getByRole('link', { name: 'Open Setup' }).click();
  await expect(region(page, 'First steps')).toContainText('ccu isolate');
  await open(page, 'setup', 's=first');
  const s = region(page, 'First steps');
  await expect(s.getByRole('listitem')).toHaveCount(5);
  await button(s, 'Copy the command').click();
  await expect.poll(() => dev(page, () => ccuDev.copied)).toEqual(['ccu isolate']);
  await button(s, 'Add a project').click();
  await expect(page.getByRole('textbox', { name: 'Name' })).toBeFocused();
  await open(page, 'setup');
  await expect(region(page, 'First steps')).toHaveCount(0);
});

test('reduced protection waits for the phone, and the app can open by itself', async ({ page }) => {
  await open(page, 'setup', 's=blocked');
  await expect(region(page, 'Where agents run')).toContainText("can't be kept out of your own files");
  await sw(page, 'Reduced protection').click();
  await expect(waits(region(page, 'Where agents run'))).toBeVisible();
  expect(await sent(page)).toEqual([{ op: 'reduced_protection', on: true }]);
  await sw(page, 'Open when I sign in to this computer').click();
  await expect(sw(page, 'Open when I sign in to this computer')).toHaveAttribute('aria-checked', 'true');
  await expect(region(page, 'This app')).toContainText('ccu 0.2.0');
});

// ---- Modes, on the phone

test('phone: modes per connection, and a looser one opens the request', async ({ page }) => {
  await phone(page, 'modes', 's=quiet');
  await expect(page.getByRole('group', { name: 'Grok bot to Claude Code' }).getByRole('button')).toHaveText(['Off', 'Ask me']);
  await button(page.getByRole('group', { name: 'Whose modes' }), 'Claude Code').click();
  await choice(page, 'Claude Code to Codex (work)', 'Off').click();
  await pressed(choice(page, 'Claude Code to Codex (work)', 'Off'));
  await choice(page, 'Look for Claude Code', 'Ask me').click();
  await pressed(choice(page, 'Look for Claude Code', 'Ask me'));
  await choice(page, 'Click and type for Claude Code', 'Allow').click();
  await expect(page.getByText('Allow is waiting for your fingerprint')).toBeVisible();
  await expect.poll(() => dev(page, () => ccuDev.opened.length)).toBe(1);
  expect(await sent(page)).toEqual([{ op: 'pair_set', caller: 'claude-code', target: 'codex-1', mode: 'off' }, { op: 'client_rules', name: 'claude-code', tiers: { read: 'ask' } }, { op: 'client_rules', name: 'claude-code', tiers: { control: 'allow' } }]);
});

test('phone: no chat, no setup, no hooks', async ({ page }) => {
  for (const at of ['setup', 'hooks', 'permissions', 'activity', 'approvals']) {
    await phone(page, at);
    await expect(page.getByRole('heading', { name: 'Approvals', level: 1 })).toBeVisible();
  }
  await expect(page.getByRole('textbox')).toHaveCount(0);
});

// ---- stop everything

for (const [platform, list] of [['desktop', DESKTOP], ['phone', PHONE]]) {
  test(`stop everything is one click away on every page (${platform})`, async ({ page }) => {
    for (const at of list) {
      await (platform === 'phone' ? phone : open)(page, at);
      await button(page, 'Stop everything').click();
      await button(page.getByRole('dialog'), 'Stop everything now').click();
      await expect(page.getByRole('dialog')).toHaveCount(0);
      await expect(page.getByText('Everything is stopped', { exact: true })).toBeVisible();
      await button(page, platform === 'phone' ? 'Unlock' : 'Ask my phone').click();
      await settle(page, 'approved');
      await expect(page.getByText('Everything is stopped', { exact: true })).toHaveCount(0);
    }
  });
}

test('a stop that fails stays open and says so', async ({ page }) => {
  await open(page, 'connections');
  await dev(page, () => { ccuDev.down = 'not_running'; });
  await button(page, 'Stop everything').click();
  await button(page.getByRole('dialog'), 'Stop everything now').click();
  await expect(page.getByRole('dialog')).toContainText('Not stopped');
});

// ---- hostile words, and states of the server

test('hostile text is inert everywhere', async ({ page }) => {
  const look = async (at) => {
    await page.waitForTimeout(120);
    expect(await page.locator('body img, #app script, iframe, a[href^="javascript"], [style*="url"]').count(), at).toBe(0);
    expect(await dev(page, () => window.pwned), at).toBeUndefined();
    expect(await dev(page, () => /[\u202A-\u202E\u2066-\u2069\u200B]/.test(document.body.textContent + [...document.querySelectorAll('*')].flatMap((e) => [...e.attributes].filter((a) => a.name.startsWith('aria') || a.name === 'title').map((a) => a.value)).join('') + document.title)), at).toBe(false);
  };
  for (const at of DESKTOP) { await open(page, at, 's=hostile'); await look(at); }
  await open(page, 'connections', 's=hostile');
  await button(page, 'Show them').click();
  await look('waiting');
  await open(page, 'activity/run_live', 's=hostile');
  await expect(page.getByRole('log')).toContainText('<img src=x onerror=');
  await expect(page.getByRole('log')).toContainText('[U+202E]');
  for (const at of PHONE) { await phone(page, at, 's=hostile'); await look(at); }
});

test('not running: says so and offers to start it', async ({ page }) => {
  await open(page, 'connections', 's=down');
  await expect(page.getByRole('heading', { name: "ccu isn't running" })).toBeVisible();
  await button(page, 'Start ccu').click();
  await expect(page.locator('.pic')).toBeVisible();
  await phone(page, 'approvals', 's=down');
  await button(page, 'Pair with a computer').click();
  expect(await dev(page, () => ccuDev.paired)).toBe(1);
});

test('losing the connection: the computer keeps what it knew and locks it, the phone says so', async ({ page }) => {
  await open(page, 'setup', 's=quiet');
  await dev(page, () => ccuDev.drop('no_answer'));
  await expect(page.locator('main')).toContainText('This is how things were at');
  await expect(sw(page, 'Agent hub')).toBeDisabled();
  await expect(button(page, 'Stop everything')).toBeEnabled();
  await phone(page, 'modes', 's=quiet');
  await dev(page, () => ccuDev.drop(null));
  await expect(page.getByRole('heading', { name: "Can't reach your computer" })).toBeVisible();
  await expect(button(page, 'Stop everything')).toBeEnabled();
});

test('one failed call does not leave the app offline', async ({ page }) => {
  await open(page, 'setup', 's=quiet');
  await dev(page, () => { ccuDev.down = 'no_answer'; });
  await sw(page, 'Agent hub').click();
  await expect(page.getByText("ccu isn't answering")).toBeVisible();
  await dev(page, () => { ccuDev.down = null; }); // and no event says so
  await expect(page.getByText("ccu isn't answering")).toHaveCount(0, { timeout: 6000 });
  await dev(page, () => { ccuDev.drop('no_answer'); ccuDev.down = null; });
  await button(page, 'Try again').click();
  await expect(page.getByText("ccu isn't answering")).toHaveCount(0, { timeout: 1000 });
});

test('loading, empty, an error, and older servers', async ({ page }) => {
  await open(page, 'connections', 's=loading');
  await expect(page.getByText('Getting the latest')).toBeVisible();
  await phone(page, 'approvals', 's=empty');
  await expect(page.getByRole('heading', { name: 'Nothing is waiting' })).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 860 });
  await open(page, 'activity', 's=empty');
  await expect(page.getByRole('heading', { name: 'Nothing has happened yet' })).toBeVisible();
  await open(page, 'connections', 's=error');
  await expect(page.getByText('The policy file is damaged')).toBeVisible();
  await expect(button(page, 'Try again')).toBeVisible();
  for (const s of ['old', 'before']) {
    for (const at of DESKTOP) { await open(page, at, `s=${s}`); await expect(page.locator('main .pg')).not.toBeEmpty(); }
    for (const at of PHONE) await phone(page, at, `s=${s}`);
    await page.setViewportSize({ width: 1280, height: 860 });
  }
  await open(page, 'hooks', 's=before');
  await expect(page.locator('main')).toContainText('This version of ccu has no hooks yet');
  await open(page, 'permissions', 's=before');
  await expect(region(page, 'Limits')).not.toContainText('essages');
});

// ---- keyboard

const focused = (page) => dev(page, () => { const e = document.activeElement; return e === document.body ? 'nothing' : e.getAttribute('aria-label') || e.textContent; });

test('typing survives an update from the server', async ({ page }) => {
  await open(page, 'permissions', 's=quiet');
  await button(page, 'Add a project').click();
  const f = page.getByRole('textbox', { name: 'Name' });
  await f.fill('half-typ');
  await dev(page, () => ccuDev.change((s) => { s.runs = []; }));
  await page.waitForTimeout(200);
  await expect(f).toHaveValue('half-typ');
  await expect(f).toBeFocused();
});

test('keyboard: skip link first, then the pages, then stop, then the page itself', async ({ page }) => {
  await open(page, 'connections', 's=quiet');
  const order = [];
  for (let i = 0; i < 9; i++) { await page.keyboard.press('Tab'); order.push(await focused(page)); }
  expect(order).toEqual(['Skip to content', 'Connections', 'Permissions', 'Hooks', 'Phones', 'Activity', 'Setup', 'Stop everything', expect.stringMatching(/^Grok bot/)]);
  expect(await dev(page, () => getComputedStyle(document.activeElement).outlineStyle)).not.toBe('none');
});

test('keyboard focus is never dropped', async ({ page }) => {
  await open(page, 'setup', 's=huboff');
  await button(page, 'Stop everything').focus();
  await page.keyboard.press('Enter');
  await expect(button(page, 'Stop everything now')).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  expect(await focused(page)).toBe('Stop everything');

  await sw(page, 'Agent hub').focus();
  await page.keyboard.press('Space');
  await expect(waits(page)).toBeVisible();
  await page.keyboard.press('Space'); // still waiting, so this does nothing
  expect((await sent(page)).length).toBe(1);
  await page.getByRole('button', { name: /^Cancel: / }).focus();
  await page.keyboard.press('Enter');
  await expect(waits(page)).toHaveCount(0);
  expect(await focused(page)).not.toBe('nothing');

  await button(page, 'Edit music-app').focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('textbox', { name: 'Folder' })).toBeFocused();
  await button(page, 'Cancel').focus();
  await page.keyboard.press('Enter');
  await expect(button(page, 'Edit music-app')).toBeFocused();
  await button(page, 'Remove music-app').focus();
  await page.keyboard.press('Enter');
  await expect(button(page, 'Keep it')).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(button(page, 'Remove music-app')).toBeFocused();

  await open(page, 'permissions', 's=quiet');
  await button(page, 'Codex to Claude Code: Ask me').focus();
  await page.keyboard.press('Enter');
  await choice(page, 'Codex to Claude Code', 'Off').focus();
  await page.keyboard.press('Enter');
  await expect(choice(page, 'Codex to Claude Code', 'Off')).toBeFocused();
});

// ---- layout and access rules

const spills = (page) => dev(page, () => document.documentElement.scrollWidth - innerWidth);
/** What a finger or a pointer hits, wherever the edges of the thing are drawn. */
const small = (page, size) => dev(page, (px) => [...document.querySelectorAll('button,a,select,input,summary')].filter((e) => e.checkVisibility() && !e.classList.contains('skip') && !e.closest('p, .pic')).flatMap((e) => {
  e.scrollIntoView({ block: 'center', inline: 'center' });
  const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2, d = px / 2 - 1, own = (a, b) => { const hit = document.elementFromPoint(a, b); return e.contains(hit) || hit?.contains(e); };
  return [[0, -d], [0, d], [-d, 0], [d, 0]].every(([a, b]) => own(x + a, y + b)) ? [] : [`${e.getAttribute('aria-label') || e.textContent.slice(0, 30)} ${Math.round(r.width)}x${Math.round(r.height)}`];
}), size);

for (const width of [640, 900, 1280, 1440]) {
  test(`computer: nothing spills sideways at ${width} px`, async ({ page }) => {
    for (const s of ['', 's=hostile', 's=long']) for (const at of DESKTOP) {
      await page.setViewportSize({ width, height: 800 });
      await open(page, at, s);
      await page.waitForTimeout(60);
      expect(await spills(page), `${at} ${s}`).toBeLessThanOrEqual(0);
    }
  });
}
for (const width of [320, 390]) {
  test(`phone: nothing spills sideways at ${width} px, and everything is big enough to tap`, async ({ page }) => {
    for (const s of ['', 's=kinds', 's=on', 's=closed', 's=connect', 's=hostile', 's=long', 's=locked', 's=down']) for (const at of PHONE) {
      await phone(page, at, s);
      await page.setViewportSize({ width, height: 700 });
      await page.waitForTimeout(80);
      expect(await spills(page), `${at} ${s}`).toBeLessThanOrEqual(0);
      expect(await small(page, 44), `${at} ${s}`).toEqual([]);
    }
  });
}

test('phone, large text: no word is broken and nothing spills', async ({ page }) => {
  for (const at of PHONE) for (const s of ['', 's=kinds', 's=on']) {
    await phone(page, at, `text=1.6&${s}`);
    await page.waitForTimeout(150);
    expect(await spills(page), at).toBeLessThanOrEqual(0);
    const broken = await dev(page, () => [...document.querySelectorAll('nav a > span:not(.count), h1, h2, .m, .seg button, .who button, .btn')].filter((e) => e.checkVisibility()).flatMap((e) => {
      const r = document.createRange(), out = [], walk = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);
      for (let n; (n = walk.nextNode());) for (const m of n.data.matchAll(/[A-Za-z()]+/g)) { r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length); if (new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size > 1) out.push(m[0]); }
      return out;
    }));
    expect(broken, `${at} ${s}`).toEqual([]);
  }
});

test('nothing moves when the owner asked for less motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await open(page, 'connections', 's=loading');
  const moving = () => dev(page, () => document.getAnimations().length);
  expect(await moving()).toBe(0);
  await open(page, 'connections');
  await page.locator('.cd').first().hover();
  await button(page, 'Stop everything').click();
  expect(await moving()).toBe(0);
});

const axe = async (page, at) => {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  expect(r.violations.map((v) => `${at}: ${v.id} ${v.nodes.slice(0, 3).map((n) => `${n.target} ${n.any[0]?.message ?? n.all[0]?.message ?? ''}`).join(' | ')}`)).toEqual([]);
};
const click = (name) => (page) => button(page, name).first().click();
const LOOKS = {
  'connections, connections/…': DESKTOP.slice(0, 5).flatMap((at) => ['', 's=on', 's=locked'].map((s) => [at, s])),
  'the other pages': DESKTOP.slice(5).flatMap((at) => ['', 's=locked'].map((s) => [at, s])),
  'first run and odd states': [['connections', 's=first'], ['permissions', 's=first'], ['permissions', 's=kinds'], ['phones', 's=first'], ['setup', 's=first'], ['hooks', 's=hookbad'], ['hooks', 's=hookodd'], ['hooks', 's=hookwait'], ['connections', 's=huboff'], ['connections/grok', 's=closed'], ['connections/grok', 's=blocked'], ['connections', 's=down'], ['connections', 's=loading']],
  'what opens after a click': [['connections', '', click('Stop everything')], ['connections', 's=kinds', click('Show them')], ['hooks', 's=quiet', click('Install Incoming messages in Codex')], ['phones', 's=quiet', click('Show QR code')], ['setup', 's=quiet', click('Add an agent')], ['setup', 's=quiet', click('Rename Forge')], ['setup', 's=quiet', click('Connect Forge')], ['setup', 's=quiet', click('Add a project')],
    ['activity/run_done', '', click('See the changes')], ['connections/claude-code', '', (p) => p.getByText('Single tools').first().click()], ['permissions', 's=quiet', async (p) => { await button(p, 'Grok bot to Forge: Off').click(); await choice(p, 'Grok bot to Forge', 'Ask me').click(); }]],
};
for (const [name, list] of Object.entries(LOOKS)) {
  test(`access rules hold: ${name}`, async ({ page }) => {
    test.setTimeout(60_000);
    for (const [at, s, act] of list) { await open(page, at, s); await act?.(page); await page.waitForTimeout(250); await axe(page, `${at} ${s}`); }
  });
}
test('access rules hold: phone', async ({ page }) => {
  test.setTimeout(60_000);
  for (const at of PHONE) for (const s of ['', 's=kinds', 's=on', 's=closed', 's=quiet', 's=locked', 's=down', 's=signin']) {
    await phone(page, at, s);
    await page.waitForTimeout(250);
    // As tall as the page, or what is under the bar at the bottom right now counts as covered.
    await page.setViewportSize({ width: 390, height: Math.max(844, await dev(page, () => document.documentElement.scrollHeight)) });
    await axe(page, `${at} ${s}`);
  }
});
