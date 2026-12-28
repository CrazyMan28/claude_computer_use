// What the second check of the new pages found: presses that land on the next page, places that jump, and words that were not true.
import { test, expect, watch, open, phone, dev, change, sw, button, byHand, region, sheet, rule, choice, toast, sent, posts, settle, slow } from './page.js';

watch();
const main = (page) => page.locator('main');
const middle = async (at) => { const b = await at.boundingBox(); return [b.x + b.width / 2, b.y + b.height / 2]; };
const twice = async (page, at, gap) => { const [x, y] = await middle(at); await page.mouse.click(x, y); await page.waitForTimeout(gap); await page.mouse.click(x, y); };
/** Both presses by the page's own clock, so a busy computer can't put them further apart. Like a finger, it hits what lies on top there. */
const tapTwice = async (page, at, gap) => { await page.waitForTimeout(400); const [x, y] = await middle(at); await dev(page, ([a, b, ms]) => new Promise((done) => { const tap = () => document.elementFromPoint(a, b).click(); setTimeout(() => { tap(); done(); }, ms); tap(); }), [x, y, gap]); };
const top = async (at) => Math.round((await at.boundingBox()).y);
const request = (page, r) => change(page, (s, x) => { s.requests.push({ actor: 'desktop', expires: Date.now() / 1000 + 500, raw: '', ...x }); }, r);

test('a double tap on a row that opens a page presses nothing on that page', async ({ page }) => {
  test.slow(); // twelve pages with fixed waits: over 20 seconds on GitHub's Windows, and once more than the 30 it had
  for (const gap of [140, 300, 450]) {
    for (const who of ['codex', 'grok', 'claude-code']) {
      await phone(page, 'agents');
      await tapTwice(page, page.locator(`#who-${who}`), gap);
      await expect(page).toHaveURL(new RegExp(`#agents/${who}$`));
      await page.waitForTimeout(300);
      expect(await posts(page), `${who} ${gap}`).toEqual([]);
    }
    await phone(page, 'agents/codex');
    const at = page.locator('#more'); await at.scrollIntoViewIfNeeded();
    await tapTwice(page, at, gap);
    await expect(page).toHaveURL(/#agents\/codex\/more$/);
    await page.waitForTimeout(300);
    expect(await posts(page), `more ${gap}`).toEqual([]);
  }
  // A press after that counts.
  await phone(page, 'agents');
  await page.locator('#who-codex').click();
  await page.waitForTimeout(700);
  await page.mouse.click(...await middle(choice(main(page), 'Off')));
  await expect.poll(async () => (await posts(page)).length).toBe(1);
});

test('a double press on a switch that is on only turns it off', async ({ page }) => {
  for (const [start, at, name] of [[open, 'settings/limits', 'Messages between agents'], [open, 'agents/codex/more', 'Codex may use ccu'], [phone, 'agents', 'Messages between agents']]) {
    await start(page, at);
    await twice(page, sw(page, name), 130);
    await page.waitForTimeout(500);
    expect((await sent(page)).length, `${at} ${name}`).toBe(1);
    await expect(sw(page, name)).toHaveAttribute('aria-checked', 'false');
    await expect(sw(page, name)).not.toHaveClass(/wt/);
  }
});

test('a switch that waits says so in words, and nothing moves for it', async ({ page }) => {
  await open(page, 'settings/limits', 'huboff');
  const below = main(page).getByText('Agents at the same time'), was = await top(below);
  await sw(page, 'Messages between agents').click();
  await expect(main(page).locator('.row').first()).toContainText('Waiting for your phone');
  expect(await top(below)).toBe(was);
  await phone(page, 'agents', 'huboff');
  await sw(page, 'Messages between agents').click();
  await expect(region(page, 'All of them')).toContainText('Waiting for your fingerprint');
});

test('the menu works while new entries push the rows of Activity down', async ({ page }) => {
  await open(page, 'activity');
  await dev(page, () => { setInterval(() => { ccuDev.audit.unshift({ ...ccuDev.audit[0], ts: Date.now() / 1000 }); ccuDev.event({ type: 'changed' }); }, 300); });
  await page.waitForTimeout(1000);
  await page.mouse.click(...await middle(page.locator('.side').getByText('Settings', { exact: true })));
  await expect(page).toHaveURL(/#settings$/);
});

test('the short message in a sheet covers none of its controls', async ({ page }) => {
  const covered = () => dev(page, () => {
    const t = document.querySelector('dialog[open] .toast'), r = t.getBoundingClientRect();
    return [r.width > 0, [...document.querySelectorAll('dialog[open] :is(button, a, input, select, textarea)')].filter((e) => { const b = e.getBoundingClientRect(); return b.left < r.right && b.right > r.left && b.top < r.bottom && b.bottom > r.top; }).map((e) => e.textContent)];
  });
  for (const [start, at, press] of [[open, 'agents/forge', () => button(page, 'Connect Forge').click()], [phone, 'agents/grok', async () => { await page.locator('#signin').click(); await sheet(page).getByRole('button', { name: 'Copy the address' }).click(); }]]) {
    await start(page, at);
    await press();
    await expect(sheet(page).locator('.toast')).not.toBeEmpty();
    expect(await covered(), at).toEqual([true, []]);
  }
});

test('who closed the way in is said as it was, also when ccu did it for safety', async ({ page }) => {
  const bar = page.locator('.bar').filter({ hasText: 'Grok bot' }), why = 'Closed for safety: An old Grok sign-in token was used again';
  const safety = () => change(page, (s, x) => { Object.assign(s.remote, { on: false, problem: x }); }, why);
  await open(page, 'home');
  await bar.getByRole('button', { name: 'Close now' }).click();
  await expect(bar).toContainText('You closed it.');
  await change(page, (s) => { Object.assign(s.remote, { on: true, until: Date.now() / 1000 + 900 }); });
  await expect(bar).toContainText('Grok bot can reach your computer');
  await safety();
  await expect(bar).toContainText(why);
  await expect(bar).not.toContainText('You closed it');
  for (const start of [open, phone]) {
    await start(page, start === open ? 'home' : 'approvals');
    const was = await top(bar);
    await safety();
    await expect(bar).toContainText(why);
    expect(await top(bar)).toBe(was);
  }
  await bar.getByRole('link', { name: 'See' }).click();
  await expect(main(page).locator('h1')).toHaveText('Grok bot'); // the address changes first, and going back at once would skip the page
  await page.goBack();
  await expect(bar).toHaveCount(0); // it was read
});

test('Grok bot can be signed out while it is shut out', async ({ page }) => {
  await open(page, 'agents/grok', 'closed');
  await change(page, (s) => { Object.assign(s.remote, { on: false, connected: true, url: null }); });
  await page.locator('#signin').click();
  await expect(sheet(page)).toContainText('Grok bot is signed in');
  await sheet(page).getByRole('button', { name: 'Sign Grok bot out' }).click();
  await button(sheet(page), 'Sign Grok bot out now').click();
  await expect.poll(() => sent(page, '/v1/remote/disconnect')).toHaveLength(1);
});

test('a notification never throws away what is open', async ({ page }) => {
  await open(page, 'agents/forge');
  await button(page, 'Connect Forge').click();
  await expect(sheet(page)).toContainText('Paste both of these into Forge');
  await dev(page, () => ccuDev.event({ type: 'page', name: 'waits' }));
  await expect(sheet(page).getByRole('heading', { level: 2 })).toContainText('waiting');
  await sheet(page).getByRole('button', { name: 'Close', exact: true }).click();
  await expect(sheet(page)).toContainText('Paste both of these into Forge');
  await expect(sheet(page).getByRole('button', { name: 'Copy the key' })).toBeVisible();
});

test('closing the way in from the page Phones moves nothing at its top', async ({ page }) => {
  await open(page, 'settings/phones');
  await button(page, 'Show the code').click();
  const head = main(page).getByText('Pair another phone'), was = await top(head);
  await button(page, 'Close it now').click();
  await expect(page.locator('.qrs')).toBeVisible();
  expect(await top(head)).toBe(was);
});

test('an update that is done keeps its place until the page changes', async ({ page }) => {
  await open(page, 'home', 'quiet', 'install=update');
  const node = page.locator('.node').first(), was = await top(node);
  await button(page, 'Update').click();
  await expect(page.locator('.bar').first()).toContainText('ccu was updated to 0.2.7');
  await page.waitForTimeout(300);
  expect(await top(node)).toBe(was);
  await page.locator('.side').getByText('Activity', { exact: true }).click();
  await page.locator('.side').getByText('Home', { exact: true }).click();
  await expect(main(page)).not.toContainText('updated');
});

test('a rule of one tool that waits moves none of the others', async ({ page }) => {
  await open(page, 'agents/claude-code');
  await rule(page, 'tier:claude-code:control').click();
  await sheet(page).getByText('Set tools one by one').click();
  await page.waitForTimeout(500); // until the sheet has come in
  const rows = sheet(page).locator('.tl li'), was = await top(rows.nth(3));
  await rows.first().getByRole('combobox').selectOption('allow');
  await expect(rows.first()).toContainText('is waiting for your phone');
  expect(await top(rows.nth(3))).toBe(was);
});

test('stopped and without a phone, the way on is to pair one', async ({ page }) => {
  await open(page, 'home', 'first');
  await change(page, (s) => { s.locked = true; });
  await page.locator('.side').getByText('Home', { exact: true }).click(); // the setup has the code right there
  await expect(button(page, 'Ask my phone')).toHaveCount(0);
  await page.locator('.bar').getByRole('link', { name: 'Pair your phone' }).click();
  await expect(page.getByRole('img', { name: 'Pairing code' })).toBeVisible();
  // And whoever paired is named before that phone can unlock anything.
  await change(page, (s) => { s.phones.push({ id: 'dev_x', name: 'Pixel 9', added: 1, mark: 'deadbeef' }); });
  await expect(main(page)).toContainText('Its check code is deadbeef.');
  await expect(button(page, 'Not my phone')).toBeVisible();
});

test('the setup knows its own request after a reload, and no other', async ({ page }) => {
  const there = (s) => { s.phones.push({ id: 'dev_x', name: 'Pixel 9', added: 1, mark: 'deadbeef' }); s.hub.agents['codex-1'] = { kind: 'codex', label: 'Codex', enabled: true, can: [] }; };
  await open(page, 'setup', 'first');
  await change(page, there);
  await byHand(page);
  await request(page, { id: 'req_forge', kind: 'change', actor: 'claude-code', target: '2 changes', changes: [{ op: 'agent_set', name: 'forge', kind: 'forge', enabled: true }, { op: 'pair_set', caller: 'claude-code', target: 'forge', mode: 'ask' }] });
  await expect(page.locator('main h1')).toHaveText('Who may Claude Code message?');
  await request(page, { id: 'req_team', kind: 'change', target: '3 changes', changes: [{ op: 'hub', enabled: true }, { op: 'pair_set', caller: 'claude-code', target: 'codex-1', mode: 'ask' }, { op: 'project_set', name: 'website', path: 'C:\\code\\website', enabled: true }] });
  await expect(page.locator('main h1')).toHaveText('Approve it on your phone');
});

test('what went wrong with an account of their own goes once it is solved, and stays with its agent', async ({ page }) => {
  await open(page, 'settings/protection', 'blocked');
  await dev(page, () => { ccuDev.isolateError = "Windows didn't allow it."; });
  await button(page, 'Set it up').click();
  await expect(main(page)).toContainText("Windows didn't allow it.");
  await change(page, (s) => { s.hub.isolated = true; });
  await expect(main(page)).toContainText("On. Claude Code and Codex can't reach your files");
  await expect(main(page)).not.toContainText("Windows didn't allow it.");
});

test('a sign-in that failed is said at its own agent only', async ({ page }) => {
  await open(page, 'agents/codex');
  await dev(page, () => { ccuDev.signedIn = []; ccuDev.isolateError = 'The window was closed.'; ccuDev.change(() => {}); });
  await page.locator('#mine-codex-1').click();
  await button(sheet(page), 'Sign in').click();
  await expect(sheet(page)).toContainText('The window was closed.');
  await sheet(page).getByRole('button', { name: 'Close', exact: true }).click();
  await page.locator('#mine-codex-2').click();
  await expect(sheet(page)).toContainText('Needs you to sign in');
  await expect(sheet(page)).not.toContainText('The window was closed.');
});

test('"Sent to your phone" goes as soon as the phone has answered', async ({ page }) => {
  await open(page, 'agents/claude-code');
  await rule(page, 'tier:claude-code:control').click();
  await choice(sheet(page), 'Allow').click();
  await expect(toast(page, 'Sent to your phone. Approve it there.')).toBeVisible();
  await settle(page, 'denied');
  await expect(page.locator('#app > .toasts')).toContainText('Denied. Nothing changed.');
  await expect(toast(page, 'Sent to your phone. Approve it there.')).toHaveCount(0, { timeout: 300 });
});

test('what waits is said where it is looked for', async ({ page }) => {
  await open(page, 'agents/claude-code', 'hookwait');
  await rule(page, 'talk:@claude-code>@codex').click();
  await expect(sheet(page)).toContainText('You asked to turn it on. That waits for your phone.');
  await open(page, 'settings/folders');
  const name = await dev(page, () => Object.keys(ccuDev.state.hub.projects)[0]);
  await request(page, { id: 'req_tests', kind: 'change', target: 'project_set', op: { op: 'project_set', name, tests: ['npm run brand-new'] } });
  await page.locator(`[id="folder-${name}"]`).click();
  await expect(sheet(page)).toContainText('npm run brand-new');
  await open(page, 'home');
  await change(page, (s) => { s.hub.running = false; });
  await expect(page.locator('.who')).toContainText("Messages between agents are on, but that isn't running, so nobody can message anyone now.");
});
