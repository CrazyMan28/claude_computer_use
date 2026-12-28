// What the pages say has to be true in every state, and say what to do next.
import { test, expect, watch, open, phone, dev, change, sw, button, byHand, region, sheet, rule, choice, sent, posts, settle, slow } from './page.js';

watch();
const main = (page) => page.locator('main');
/** Changes what ccu answers to one path, from the very first question on. */
const answers = (page, path, fn) => page.addInitScript(`{ let real; Object.defineProperty(window, 'ccu', { configurable: true, get: () => real, set: (v) => { const call = v.call.bind(v); v.call = async (m, p, b) => { const r = await call(m, p, b); return p === ${JSON.stringify(path)} ? (${fn})(r) : r; }; real = v; } }); }`);

// ---- the one choice over everything

test('a denied "ask me for everything" says that what got stricter stays', async ({ page }) => {
  await open(page, 'agents/claude-code');
  await choice(main(page), 'Ask me').click();
  await expect.poll(async () => (await sent(page)).length).toBe(2);
  await settle(page, 'denied');
  await expect(page.locator('#app > .toasts')).toContainText('Denied. What got stricter stays that way.');
  await expect(rule(page, 'tier:claude-code:read')).toContainText('Ask me');
});

test('what the choice over everything leaves alone stands right under it, with its own setting, on the phone too', async ({ page }) => {
  for (const start of [open, phone]) {
    await start(page, 'agents/claude-code');
    const row = main(page).getByRole('link', { name: /^Its own files and commands/ });
    await expect(row).toContainText('The choice above leaves these alone');
    await expect(row).toContainText('Mixed');
    await row.click();
    await expect(rule(page, 'window:claude-code:run')).toContainText('Ask me');
    await rule(page, 'window:claude-code:run').click();
    await choice(sheet(page), 'Allow').click();
    await settle(page, 'approved');
    await expect(rule(page, 'window:claude-code:run')).toContainText('Allow');
    await expect(page.getByRole('dialog')).toHaveCount(0); // on the phone it goes back in the history, which would undo the next page
  }
  await open(page, 'agents/claude-code');
  await expect(main(page)).toContainText('Mixed now. Pressing one sets all 9 rules for messages and this computer');
  await expect(choice(main(page), 'Ask me')).toContainText('each message and each use of this computer');
});

// ---- who may message whom

test('messages are told apart: agents that ccu starts, and windows that are open', async ({ page }) => {
  for (const start of [open, phone]) {
    await start(page, 'agents/claude-code');
    await expect(region(page, 'Agents it may message').locator('.row b')).toHaveText(['Another Claude Code', 'Codex (work)', 'Codex (personal)', 'Forge']);
    await expect(region(page, 'Open windows it may message').locator('.row b')).toHaveText(['Another Claude Code window', 'Your Codex window']);
  }
});

test('Home names only what counts now', async ({ page }) => {
  await open(page, 'home');
  const say = page.locator('.say'), pick = (name) => page.locator('.side0').getByRole('button', { name }).click();
  await pick(/^Claude Code/);
  await expect(say).toContainText('Claude Code may message Codex (work) without asking you');
  await expect(say).not.toContainText('Codex window'); // the hook it needs is off
  await change(page, (s) => { s.hub.agents['codex-1'].enabled = false; });
  await expect(say).not.toContainText('Codex (work)');
  await change(page, (s) => { s.clients['claude-code'].enabled = false; });
  await expect(say).toHaveText('Claude Code is paused, so it can\'t message anyone now.');
  await change(page, (s) => { s.locked = true; });
  await expect(say).toHaveText('Everything is stopped, so nobody can message anyone now.');
  await open(page, 'home');
  await expect(page.locator('.side1')).toContainText("Can't get messages yet"); // Codex, without its hook
  await expect(page.locator('.side1')).not.toContainText('You opened it');
});

test('a message rule that needs a hook leads to the hook', async ({ page }) => {
  await open(page, 'agents/claude-code');
  await rule(page, 'talk:@claude-code>@codex').click();
  await button(sheet(page), 'Turn on Incoming messages in Codex').click();
  await expect(sheet(page).getByRole('heading')).toHaveText('Turn on Incoming messages in Codex?');
});

test('waiting shows only at the agent that waits', async ({ page }) => {
  await open(page, 'agents/codex', 'empty');
  await change(page, (s) => { s.phones.push({ id: 'dev_x', name: 'Pixel 9', added: 1, mark: 'deadbeef' }); });
  await page.locator('#add-agent').click();
  await button(sheet(page), 'Ask my phone to add Codex').click();
  await expect(page.locator('#add-agent')).toContainText('Waiting');
  await page.getByRole('link', { name: 'Claude Code' }).click();
  await expect(page.locator('#add-agent')).toBeVisible();
  await expect(page.locator('#add-agent')).not.toContainText('Waiting');
});

test('a Codex that has to sign in can do that from its own sheet', async ({ page }) => {
  await open(page, 'agents/codex', 'first');
  await change(page, (s) => { s.hub.enabled = true; s.hub.isolated = true; s.phones.push({ id: 'dev_x', name: 'Pixel 9', added: 1, mark: 'deadbeef' }); s.hub.agents['codex-1'] = { kind: 'codex', label: 'Codex', enabled: true, can: [] }; });
  await expect(page.locator('#mine-codex-1')).toContainText('Needs you to sign in');
  await page.locator('#mine-codex-1').click();
  await button(sheet(page), 'Sign in').click();
  await expect(sheet(page)).not.toContainText('Needs you to sign in');
  expect(await dev(page, () => ccuDev.calls.filter((c) => c.path === '/host/isolate').map((c) => c.body))).toEqual([{ agent: 'codex-1' }]);
});

test('a Codex that runs as the owner signs in on its own too, and Claude Code has their sign-in', async ({ page }) => {
  await open(page, 'agents/codex', 'first');
  await change(page, (s) => { s.hub.enabled = true; s.hub.reduced_protection = true; s.phones.push({ id: 'dev_x', name: 'Pixel 9', added: 1, mark: 'deadbeef' }); for (const [name, kind] of [['codex-1', 'codex'], ['claude', 'claude']]) s.hub.agents[name] = { kind, label: name, enabled: true, can: [] }; });
  await page.locator('#mine-codex-1').click();
  await button(sheet(page), 'Sign in').click();
  await expect(sheet(page)).not.toContainText('Needs you to sign in');
  expect(await dev(page, () => ccuDev.calls.filter((c) => c.method === 'POST').map((c) => c.path))).toEqual(['/v1/setup/signin_codex%3Acodex-1']);
  await open(page, 'agents/claude-code', 'on');
  await expect(main(page)).not.toContainText('Needs you to sign in');
});

test('an agent page says what holds: hub off, a key that ran out', async ({ page }) => {
  await open(page, 'agents/codex', 'huboff');
  await expect(page.locator('#mine-codex-1')).toContainText('Messages between agents are off');
  await open(page, 'agents/codex');
  await change(page, (s) => { s.clients.codex.expires_at = new Date(Date.now() - 3 * 86400000).toISOString(); });
  await expect(page.locator('main header')).toContainText('Its key ran out');
  await expect(page.locator('main header')).not.toContainText('works until');
});

test('the agent page shows what is used, and the rest is one press away', async ({ page }) => {
  await open(page, 'agents/codex');
  await expect(main(page)).not.toContainText('Hooks from other tools');
  await expect(sw(page, 'Codex may use ccu')).toHaveCount(0);
  await expect(main(page)).toContainText('A window is open in website');
  await main(page).getByRole('link', { name: /^Its own files and commands/ }).click();
  await expect(page.locator('main h1')).toHaveText('Its own files and commands');
  await expect(main(page)).toContainText('Hooks from other tools');
  await expect(sw(page, 'Codex may use ccu')).toBeVisible();
});

// ---- Grok bot

test('nobody can take Grok\'s way in for an agent that browses the web', async ({ page }) => {
  await open(page, 'agents/claude-code', 'default');
  await expect(page.locator('.bar', { hasText: 'Grok bot can reach your computer' })).toBeVisible();
  await expect(main(page)).not.toContainText('Internet access');
  await open(page, 'agents/grok', 'closed');
  await expect(sw(page, 'Let Grok bot in')).toHaveAttribute('aria-checked', 'false');
  await expect(main(page)).toContainText("Off. It can't reach your computer");
  await phone(page, 'agents/grok', 'on');
  await dev(page, () => ccuDev.drop('no_answer'));
  await expect(page.locator('main header')).not.toContainText('left');
});

// ---- the phone

test('phone: Stop says that it stops all, and stopped is said while the unlock waits', async ({ page }) => {
  await phone(page, 'agents/codex');
  await expect(button(page, 'Stop all')).toHaveText('Stop all', { useInnerText: true });
  await phone(page, 'approvals', 'locked');
  await button(page, 'Unlock').click();
  await expect(page.locator('.asks button')).toHaveCount(1);
  await expect(main(page)).toContainText('Everything is stopped');
});

test('phone: an error of the server is said, not only what was there before', async ({ page }) => {
  await phone(page, 'agents/claude-code');
  await dev(page, () => { const call = ccu.call.bind(ccu); ccu.call = async (m, p, b) => (p === '/v1/state' ? { status: 500, body: { error: 'The policy file is damaged' } } : call(m, p, b)); });
  await dev(page, () => ccuDev.event({ type: 'changed' }));
  await expect(main(page)).toContainText('ccu reported a problem');
  await expect(main(page)).toContainText('The policy file is damaged');
});

test('phone: requests are in plain words', async ({ page }) => {
  await phone(page, 'approvals', 'kinds');
  const list = page.locator('.asks');
  await expect(list).toContainText('Your Claude Code window wants to run a command');
  await expect(list).toContainText('Turn off Permission check in Claude Code');
  await expect(list).not.toContainText(/\bBash\b|\bHook\b/);
});

// ---- pairing and the setup

test('a stopped ccu without a phone still shows a code', async ({ page }) => {
  await answers(page, '/v1/state', (r) => ({ ...r, body: { ...r.body, locked: true } }));
  for (const at of ['setup', 'settings/phones']) {
    await open(page, at, 'first');
    await expect(page.getByRole('img', { name: 'Pairing code' })).toBeVisible();
  }
});

test('a code that no longer works is replaced', async ({ page }) => {
  const codes = () => dev(page, () => ccuDev.calls.filter((c) => c.path === '/v1/pair/start').length), code = page.getByRole('img', { name: 'Pairing code' });
  await open(page, 'settings/phones', 'closed');
  await button(page, 'Show the code').click();
  await expect(code).toBeVisible();
  expect(await codes()).toBe(1);
  await change(page, (s) => { s.requests.push({ id: 'req_second', kind: 'pair_phone', actor: 'desktop', target: 'Galaxy', expires: Date.now() / 1000 + 200, raw: '' }); });
  await expect(code).toHaveCount(0);
  await expect(main(page)).toContainText('Approve it on a phone you already paired');
  await change(page, (s) => { s.requests = []; });
  await expect(code).toBeVisible();
  expect(await codes()).toBe(2);
  await dev(page, () => ccuDev.drop('no_answer'));
  await expect(code).toHaveCount(0);
  await dev(page, () => ccuDev.back());
  await expect(code).toBeVisible();
  expect(await codes()).toBe(3);
});

test('without the app there is one thing to do, and then the pairing code', async ({ page }) => {
  await open(page, '', 'first');
  await byHand(page);
  await button(page, "I don't have the app").click();
  await expect(page.getByRole('img', { name: 'Link to the ccu app' })).toBeVisible();
  await expect(page.locator('.st li:visible')).toHaveCount(1);
  await expect(page.locator('.st')).toContainText("Point your phone's camera at this code and install the app");
  await button(page, 'I installed it. Show the pairing code').click();
  await expect(page.getByRole('img', { name: 'Pairing code' })).toBeVisible();
  await expect(page.locator('.st li:visible')).toHaveCount(3);
});

test('the setup keeps in mind that it asked, whoever asked', async ({ page }) => {
  await open(page, '', 'first');
  await change(page, (s) => {
    s.phones.push({ id: 'dev_x', name: 'Pixel 9', added: 1, mark: 'deadbeef' });
    s.requests.push({ id: 'req_team', kind: 'change', actor: 'cli', target: '4 changes', expires: Date.now() / 1000 + 500, raw: '', changes: [{ op: 'hub', enabled: true }, { op: 'project_set', name: 'website', path: 'C:\\code\\website', enabled: true }, { op: 'agent_set', name: 'codex-1', kind: 'codex', enabled: true }, { op: 'pair_set', caller: 'claude-code', target: 'codex-1', mode: 'ask' }] });
  });
  await expect(page.locator('main h1')).toHaveText('Approve it on your phone');
});

test('the phone that was paired is named on whatever comes next, with a way to say it is not yours', async ({ page }) => {
  await open(page, 'setup', 'closed');
  await change(page, (s) => { s.phones = []; });
  await byHand(page);
  await expect(page.getByRole('img', { name: 'Pairing code' })).toBeVisible();
  await change(page, (s) => { s.phones.push({ id: 'dev_x', name: 'Pixel 9', added: 1, mark: 'deadbeef' }); });
  await expect(page.locator('main h1')).toHaveText('ccu is ready');
  await expect(main(page)).toContainText('Pixel 9 is paired. Its check code is deadbeef.');
  await expect(main(page)).not.toContainText('ccu reset-phones');
  await button(page, 'Not my phone').click();
  await expect(sheet(page)).toContainText('ccu reset-phones');
});

test('the last sentence of the setup names somebody who can be messaged', async ({ page }) => {
  await open(page, 'setup');
  const lead = page.locator('.lead').first();
  await expect(lead).toContainText('ask Codex (work) to say hello');
  await expect(lead).not.toContainText('Your phone');
  await expect(button(page, 'Do this later')).toHaveCount(0);
  await change(page, (s) => { s.hub.pairs = { 'claude-code>claude': 'ask' }; });
  await expect(lead).toContainText('ask another Claude Code to say hello');
  await expect(lead).toContainText('Your phone asks you first');
  await change(page, (s) => { s.hub.pairs = {}; });
  await expect(lead).toContainText("Claude Code can't message anyone. You can change that on its page.");
});

test('the setup shows what matters everywhere: Grok on the screen, and an update', async ({ page }) => {
  await open(page, 'setup', 'on');
  await expect(button(page, 'Close now')).toBeVisible();
  await open(page, 'setup', 'quiet', 'install=update');
  await expect(button(page, 'Update')).toBeVisible();
});

test('the setup says what to do when there is no agent to message', async ({ page }) => {
  await open(page, '', 'first');
  await dev(page, () => { const call = ccu.call.bind(ccu); ccu.call = async (m, p, b) => { const r = await call(m, p, b); if (p === '/v1/setup' && m === 'GET') r.body.items = r.body.items.map((i) => (['codex', 'claude'].includes(i.id) ? { ...i, found: false } : i)); return r; }; });
  await change(page, (s) => { s.phones.push({ id: 'dev_x', name: 'Pixel 9', added: 1, mark: 'deadbeef' }); });
  await byHand(page);
  await expect(main(page)).toContainText('Install one of them first');
  await main(page).getByRole('link', { name: 'See your tools' }).click();
  await expect(page.locator('main h1')).toHaveText('Tools on this computer');
});

test('a new computer never shows Home before the setup', async ({ page }) => {
  await page.addInitScript(() => { window.seen = []; new MutationObserver(() => { if (document.querySelector('.net')) window.seen.push('the picture on Home'); }).observe(document, { subtree: true, childList: true, characterData: true }); });
  await open(page, '', 'first');
  await expect(page.locator('main h1')).toHaveText('Let Claude set it up');
  expect(await dev(page, () => window.seen)).toEqual([]);
});

test('when Claude runs "ccu pair-phone", the app opens with the code', async ({ page }) => {
  await open(page, 'phones', 'first');
  await expect(page.getByRole('img', { name: 'Pairing code' })).toBeVisible();
  await change(page, (s) => { s.phones.push({ id: 'dev_x', name: 'Pixel 9', added: 1, mark: 'deadbeef' }); });
  await expect(page.locator('main h1')).toHaveText('Let Claude set it up'); // Claude goes on, or the owner by hand
});

test('without Claude Code the setup offers to install it, and says why it could not open', async ({ page }) => {
  await open(page, '', 'first');
  await dev(page, () => { const call = ccu.call.bind(ccu); ccu.call = async (m, p, b) => {
    if (p === '/v1/setup/setup_claude') return { status: 400, body: { error: 'Claude Code is not installed' } };
    const r = await call(m, p, b);
    if (p === '/v1/setup') r.body.items = r.body.items.map((i) => (i.id === 'claude' ? { ...i, found: false, actions: [{ id: 'install_claude', label: 'Install', command: 'winget.exe install --id Anthropic.ClaudeCode' }] } : i));
    return r;
  }; });
  await change(page, () => {}); // so that the page asks again
  await button(page, 'Set up with Claude').click();
  await expect(main(page)).toContainText('Claude Code is not installed');
  await expect(page.locator('main h1')).toHaveText('Let Claude set it up');
  await button(page, 'Install it').click();
  await expect(sheet(page)).toContainText('winget.exe install --id Anthropic.ClaudeCode');
});

// ---- settings and activity

test('settings say what holds', async ({ page }) => {
  await open(page, 'settings');
  await dev(page, () => { const call = ccu.call.bind(ccu); ccu.call = async (m, p, b) => (p === '/v1/setup' ? { status: 500, body: { error: 'no' } } : call(m, p, b)); });
  await page.reload();
  await open(page, 'settings/protection', 'on');
  await expect(main(page)).not.toContainText("Agents can't start before this");
  await expect(sw(page, 'Run agents as me')).toHaveAttribute('aria-checked', 'true');
  await open(page, 'settings/protection');
  await expect(sw(page, 'Run agents as me')).toHaveCount(0); // there is no use for it once agents have their own account
});

test('tools that could not be read are not called good', async ({ page }) => {
  await answers(page, '/v1/setup', () => ({ status: 500, body: { error: 'It broke' } }));
  await open(page, 'settings');
  await expect(main(page)).toContainText("Can't be read right now");
  await expect(main(page)).not.toContainText('All good');
});

test('only the sign-in that was pressed waits for its window', async ({ page }) => {
  await open(page, 'settings/protection', 'first');
  await change(page, (s) => { s.hub.isolated = true; s.hub.enabled = true; for (const n of [1, 2]) s.hub.agents[`codex-${n}`] = { kind: 'codex', label: `Codex ${n}`, enabled: true, can: [] }; });
  await dev(page, () => { ccuDev.slowIsolate = true; });
  await button(page, 'Sign in').first().click();
  await expect(main(page).getByText('Waiting for the window that opened')).toHaveCount(1);
});

test('activity keeps the place: the row with the focus, and how far it was scrolled', async ({ page }) => {
  await open(page, 'activity');
  const entry = main(page).locator('.day button.row').nth(1), words = await entry.innerText();
  await entry.focus();
  await dev(page, () => { ccuDev.audit.unshift({ ts: new Date().toISOString(), client: 'desktop', tool: 'stop', outcome: 'done', reason: '', args: {} }); ccuDev.event({ type: 'changed' }); });
  await expect(main(page).locator('.day .row').first()).toContainText(/stop/i);
  expect(await dev(page, () => document.activeElement.innerText)).toBe(words);
  await page.setViewportSize({ width: 1180, height: 420 });
  await page.evaluate(() => scrollTo(0, 260));
  await page.waitForTimeout(200);
  await main(page).locator('a.row').nth(2).evaluate((e) => e.click());
  await expect(page.locator('main .back')).toBeVisible();
  await page.goBack();
  await expect(page.locator('main h1')).toHaveText('Activity');
  await expect.poll(() => page.evaluate(() => scrollY)).toBeGreaterThan(200);
});

test('saving work says that there is one more step, and where', async ({ page }) => {
  await open(page, 'activity/run_done');
  await button(page, 'Save as a file').click();
  await expect(sheet(page).getByRole('heading')).toHaveText('One more step');
  await expect(sheet(page)).toContainText('open a terminal in C:\\code\\website and run');
});

test('the notification leads to what waits', async ({ page }) => {
  await open(page, 'settings/app', 'default');
  await dev(page, () => ccuDev.event({ type: 'page', name: 'waits' }));
  await expect(sheet(page).getByRole('heading', { level: 2 })).toContainText('waiting on your phone');
});

test('Home says it in words first, and all of it fits', async ({ page }) => {
  await page.setViewportSize({ width: 1180, height: 820 });
  await open(page, 'home', 'default');
  await expect(page.locator('#open-agent')).toBeInViewport({ ratio: 1 });
  const y = async (at) => (await page.locator(at).boundingBox()).y;
  expect(await y('.say')).toBeLessThan(await y('.netw'));
  const before = await y('.netw');
  for (const n of await page.locator('.side0 button').all()) { await n.click(); expect(await y('.netw')).toBe(before); }
});

// ---- what the second look at the new pages found

test('Off says what it leaves on, and the two rules about running things have names of their own', async ({ page }) => {
  await open(page, 'agents/claude-code');
  await expect(choice(main(page), 'Off')).toContainText('No messages, no use of this computer through ccu');
  await expect(rule(page, 'tier:claude-code:dangerous')).toContainText('Open programs, change files');
  await open(page, 'agents/grok/more', 'closed');
  await change(page, (s) => { s.clients.grok = { ...s.clients.codex, loopback_only: false }; });
  await expect(page.locator('main h1')).toHaveText('More settings'); // it has no windows of its own
  await open(page, 'agents/claude-code/more');
  await expect(main(page)).not.toContainText('Most people');
  await expect(region(page, 'Claude Code in the background')).toContainText('When ccu starts one, that one may message these');
});

test('phone: a message rule whose hook is off says where to turn it on', async ({ page }) => {
  await phone(page, 'agents/claude-code');
  await rule(page, 'talk:@claude-code>@codex').click();
  await expect(sheet(page)).toContainText('On your computer, open ccu, then Codex, and turn on Incoming messages.');
  await expect(sheet(page).getByRole('button', { name: /^Turn on/ })).toHaveCount(0);
});

test('Grok bot that is shut out is said in the same words everywhere', async ({ page }) => {
  await phone(page, 'agents', 'closed');
  await expect(page.locator('#who-grok')).toContainText("Can't reach your computer");
  await phone(page, 'agents/grok', 'closed');
  await expect(page.locator('main header')).toContainText("Can't reach your computer");
});

test('Home says which side sends', async ({ page }) => {
  await open(page, 'home');
  const box = async (at) => page.locator(at).boundingBox(), from = await box('.lg p:first-child'), to = await box('.lg p:last-child');
  await expect(page.locator('.lg p')).toHaveText(['From', 'To']);
  expect(Math.abs(from.x - (await box('.side0 .node >> nth=0')).x)).toBeLessThan(20);
  expect(Math.abs(to.x - (await box('.side1 .node >> nth=0')).x)).toBeLessThan(20);
  expect(from.y).toBeLessThan((await box('.side0 .node >> nth=0')).y);
});

test('Activity says what it does not show', async ({ page }) => {
  await open(page, 'activity');
  await expect(main(page)).toContainText("Messages that your rules don't allow aren't listed");
  await expect(main(page)).not.toContainText('nobody can message anyone now');
  await open(page, 'activity', 'huboff');
  await expect(main(page)).toContainText('Messages between agents are off, so nobody can message anyone now.');
});

test('phone: Approvals says where to see what happened before', async ({ page }) => {
  for (const s of ['quiet', 'kinds']) { await phone(page, 'approvals', s); await expect(main(page)).toContainText('What happened before is in ccu on your computer, under Activity.'); }
});

test('the setup says what Tailscale is for', async ({ page }) => {
  await open(page, '', 'first');
  await byHand(page);
  await expect(page.locator('.st li').first()).toHaveText('Install Tailscale on your phone and sign in with the same account as on this computer. It connects the two.');
  await open(page, 'settings/phones', 'closed');
  await dev(page, () => { ccuDev.tailscale = false; });
  await button(page, 'Show the code').click();
  await expect(main(page)).toContainText('Open Tailscale on this computer and sign in');
});
