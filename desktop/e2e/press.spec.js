// What a press may do, and when: twice, too late, next to a sheet, or while an answer is still on its way.
import { test, expect, watch, open, phone, dev, change, sw, button, sheet, rule, choice, pressed, toast, sent, posts, settle, slow } from './page.js';

watch();

const twice = async (page, at, gap = 130) => { const b = await at.boundingBox(), x = b.x + b.width / 2, y = b.y + b.height / 2; await page.mouse.click(x, y); await page.waitForTimeout(gap); await page.mouse.click(x, y); };

test('a second press in a rule never lands on the page behind it', async ({ page }) => {
  for (const [name, start] of [['Off', open], ['Allow', open], ['Off', phone]]) {
    await start(page, 'agents/claude-code');
    const at = page.url();
    await rule(page, 'tier:claude-code:control').click();
    await page.waitForTimeout(400);
    await twice(page, choice(sheet(page), name));
    await page.waitForTimeout(500);
    expect((await sent(page)).length, name).toBe(1);
    await expect(sheet(page)).toHaveCount(0);
    expect(page.url()).toBe(at);
  }
});

test('a double press asks once and takes nothing back', async ({ page }) => {
  await open(page, 'agents/claude-code');
  await twice(page, choice(page, 'Allow'), 200);
  await expect(choice(page, 'Allow')).toHaveClass(/wait/);
  await open(page, 'settings/limits', 'huboff');
  await twice(page, sw(page, 'Messages between agents'), 200);
  await expect(sw(page, 'Messages between agents')).toHaveClass(/wt/);
  await page.waitForTimeout(600);
  expect((await posts(page)).map(([path]) => path)).toEqual(['/v1/change']);
  // A press after that is meant, and it says what it did.
  await sw(page, 'Messages between agents').click();
  await expect(sw(page, 'Messages between agents')).not.toHaveClass(/wt/);
  await expect(toast(page, 'Taken back')).toBeVisible();
});

test('a double press on the one choice over everything still asks for all of it', async ({ page }) => {
  await open(page, 'agents/claude-code');
  await slow(page, 300);
  await twice(page, choice(page, 'Ask me'), 120);
  await expect.poll(async () => (await sent(page)).length).toBe(2); // what gets stricter, and what the phone is asked
  await expect(choice(page, 'Ask me')).toHaveClass(/wait/);
});

test('what was asked is said, also when it was asked from a sheet that closed', async ({ page }) => {
  await open(page, 'agents/claude-code');
  await rule(page, 'tier:claude-code:control').click();
  await choice(sheet(page), 'Allow').click();
  await expect(toast(page, 'Sent to your phone. Approve it there.')).toBeVisible();
});

test('a press shows at once that it is being saved, but never as done', async ({ page }) => {
  await open(page, 'agents/claude-code');
  await slow(page, 900);
  await rule(page, 'tier:claude-code:control').click();
  const off = choice(sheet(page), 'Off');
  await off.click();
  await expect(off).toContainText('Saving', { timeout: 500 });
  await expect(off).toHaveAttribute('aria-pressed', 'false');
  await expect(sheet(page)).toHaveCount(0);
  await open(page, 'settings/limits');
  await slow(page, 900);
  await sw(page, 'Messages between agents').click();
  await expect(sw(page, 'Messages between agents')).toHaveAttribute('aria-busy', 'true', { timeout: 500 });
  await expect(sw(page, 'Messages between agents')).toHaveAttribute('aria-checked', 'true', { timeout: 100 });
});

test('a late answer never closes another sheet', async ({ page }) => {
  await open(page, 'agents/claude-code');
  await slow(page, 700);
  await rule(page, 'tier:claude-code:control').click();
  await choice(sheet(page), 'Off').click();
  await page.keyboard.press('Escape');
  await expect(sheet(page)).toHaveCount(0);
  await page.waitForTimeout(450);
  await rule(page, 'tier:claude-code:read').click();
  await page.waitForTimeout(1200);
  await expect(sheet(page).getByRole('heading', { level: 2 })).toHaveText('Claude Code: see your screen');
});

test('leaving a sheet before its answer never stops the page', async ({ page }) => {
  await open(page, 'agents/codex');
  await slow(page, 500);
  await page.locator('#mine-codex-1').click();
  await sheet(page).getByLabel('Name', { exact: true }).fill('Codex at work');
  await page.keyboard.press('Enter');
  await page.keyboard.press('Escape');
  await expect(page.locator('#mine-codex-1')).toContainText('Codex at work');
  await change(page, (s) => { s.hub.agents['codex-1'].label = 'Codex again'; });
  await expect(page.locator('#mine-codex-1')).toContainText('Codex again');
});

test('a stop that failed is always said, also after its sheet was closed', async ({ page }) => {
  await phone(page, 'agents');
  await slow(page, 500);
  await button(page, 'Stop everything').click();
  await page.waitForTimeout(400);
  await dev(page, () => { ccuDev.down = 'no_answer'; });
  await button(sheet(page), 'Stop everything now').click();
  await page.goBack();
  await expect(page.locator('dialog[open]')).toContainText('Not stopped');
  await dev(page, () => ccuDev.back());
  await expect(sheet(page)).toContainText('Not stopped');
});

test('selecting text past the edge of a sheet does not close it, and a press next to it does', async ({ page }) => {
  await open(page, 'agents/codex');
  await page.locator('#add-agent').click();
  const f = sheet(page).getByLabel('Name', { exact: true }), b = await f.boundingBox();
  await f.fill('Codex for the night');
  await page.waitForTimeout(400); // a sheet that just opened takes no press
  await page.mouse.move(b.x + 40, b.y + b.height / 2); await page.mouse.down();
  await page.mouse.move(20, b.y + b.height / 2, { steps: 5 }); await page.mouse.up();
  await expect(sheet(page).getByLabel('Name', { exact: true })).toHaveValue('Codex for the night');
  await page.mouse.click(12, 12);
  await expect(sheet(page)).toHaveCount(0);
});

test('a switch that is on stays on while something else about it waits', async ({ page }) => {
  await open(page, 'settings/folders');
  await button(page, 'Edit music-app').click();
  await sheet(page).getByLabel('Commands agents may run here without asking').fill('npm test\nnpm run lint');
  await button(sheet(page), 'Save').click();
  await expect(sheet(page)).toHaveCount(0);
  const on = sw(page, 'Agents may work in music-app');
  await expect(on).toHaveAttribute('aria-checked', 'true');
  await expect(on).not.toHaveClass(/wt/);
  await expect(button(page, 'Edit music-app')).toContainText('Waiting');
});

test('a hook that waits to be removed is still on, and a press takes that back', async ({ page }) => {
  await open(page, 'agents/claude-code', 'kinds');
  const hook = sw(page, 'Permission check in Claude Code');
  await expect(hook).toHaveAttribute('aria-checked', 'true');
  await expect(hook).not.toHaveClass(/wt/);
  await expect(page.locator('[id="row-hook:claude-code/check"]')).toContainText('Waiting for your phone to turn it off');
  await hook.click();
  await expect.poll(async () => (await posts(page)).map(([path]) => path)).toEqual([expect.stringMatching(/^\/v1\/requests\/.+\/deny$/)]);
});

test('a new folder never takes the place of another one', async ({ page }) => {
  await open(page, 'settings/folders');
  await dev(page, () => { ccuDev.folder = { path: 'C:\\code\\other', name: 'music-app', problem: null }; });
  await button(page, 'Add a folder').click();
  await expect(sheet(page).getByLabel('Name', { exact: true })).toHaveValue('music-app-2');
  await sheet(page).getByLabel('Name', { exact: true }).fill('music-app');
  await expect(sheet(page)).toContainText('There is already a folder with this name');
  await expect(button(sheet(page), 'Ask my phone')).toBeDisabled();
});

test('a new folder says that it waits', async ({ page }) => {
  await open(page, 'settings/folders');
  await button(page, 'Add a folder').click();
  await button(sheet(page), 'Ask my phone').click();
  await expect(page.locator('#add-folder')).toContainText('Waiting');
});

test('phone: pressing the words of a row flips its switch', async ({ page }) => {
  await phone(page, 'agents');
  await page.getByText('Messages between agents', { exact: true }).click();
  await expect(sw(page, 'Messages between agents')).toHaveAttribute('aria-checked', 'false');
  expect((await sent(page)).length).toBe(1);
});

test('what was copied is said where it was copied', async ({ page }) => {
  for (const start of [open, phone]) {
    await start(page, 'agents/grok', 'on');
    await page.locator('#signin').click();
    await page.waitForTimeout(400); // it opens a little smaller
    const copy = sheet(page).getByRole('button', { name: 'Copy the address' }), wide = (await copy.boundingBox()).width;
    await copy.click();
    await expect(sheet(page).getByRole('status').filter({ hasText: 'The address is copied' })).toHaveCount(1);
    await expect(sheet(page).locator('.fact .btn')).toHaveText('Copied');
    await page.waitForTimeout(300); // it gives way a little under the finger
    expect((await sheet(page).locator('.fact .btn').boundingBox()).width).toBeCloseTo(wide, 0);
  }
});
