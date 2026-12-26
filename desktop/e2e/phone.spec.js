// How the phone's page sits on the screen: down to the edge, everything in its place, and readable with large text.
import { button, change, dev, expect, phone, PHONE, rule, sheet, test, watch } from './page.js';

watch();
const GESTURE = 24, box = (at) => at.evaluate((e) => { const r = e.getBoundingClientRect(); return { x: Math.round(r.x), y: Math.round(r.y), right: Math.round(r.right), bottom: Math.round(r.bottom) }; });
/** The phone says how much of the page its own bar at the bottom lies over. */
const room = (page, bottom) => dev(page, (px) => ccuDev.event({ type: 'room', bottom: px }), bottom);
const height = (page) => dev(page, () => innerHeight);

for (const bar of [0, GESTURE, 48]) {
  test(`the bar reaches the edge of the screen, and its buttons stay ${bar} px above it`, async ({ page }) => {
    await phone(page, 'agents/grok', 'closed');
    await room(page, bar);
    await expect.poll(async () => (await box(page.locator('.dock a').first())).bottom).toBeLessThanOrEqual(await height(page) - bar - 6);
    const dock = await box(page.locator('.dock')), mark = await dev(page, () => { const d = document.querySelector('.dock'), r = d.getBoundingClientRect(), c = getComputedStyle(d, '::before'); return Math.round(r.bottom - parseFloat(c.bottom)); });
    expect(dock.bottom).toBe(await height(page));
    expect(mark, 'the mark is as high as the button it lies under').toBe((await box(page.locator('.dock a').first())).bottom);
  });
  test(`a panel reaches the edge of the screen, and its buttons stay ${bar} px above it`, async ({ page }) => {
    await phone(page, 'approvals', 'kinds');
    await room(page, bar);
    await button(page, 'Stop all').click();
    await page.waitForTimeout(500);
    expect((await box(sheet(page))).bottom).toBe(await height(page));
    expect((await box(button(page, 'Stop everything now'))).bottom).toBeLessThanOrEqual(await height(page) - bar - 14);
  });
}
test('no line of the page shows under the bar or a panel when the screen has a broken number of points', async ({ page }) => {
  // Phones round the height, so what lies at the bottom can end a hair above it. Both are drawn a little further.
  await phone(page, 'agents/grok', 'closed');
  const below = (at) => page.locator(at).evaluate((e) => { const s = getComputedStyle(e), m = s.boxShadow.match(/^(rgba?\([^)]*\)) 0px (\d+)px 0px 0px/); return m && Number(m[2]) >= 2 && m[1] === s.backgroundColor; });
  expect(await below('.dock')).toBe(true);
  await button(page, 'Stop all').click();
  expect(await below('dialog[open]')).toBe(true);
});

test('"Stop all" is in the same place on every page', async ({ page }) => {
  const at = new Map();
  for (const x of [...PHONE, 'agents/claude-code/more']) { await phone(page, x, 'closed'); const b = await box(page.locator('#stop')); at.set(x, `${b.right} ${b.y}`); }
  expect(new Set(at.values()).size, JSON.stringify([...at])).toBe(1);
});
test('the page starts right under the line with the computer', async ({ page }) => {
  for (const x of PHONE) { await phone(page, x, 'closed'); expect((await box(page.locator('#stop'))).y, x).toBeLessThanOrEqual(6); }
});

for (const text of ['1.3', '1.6', '2']) {
  test(`text at ${text}: nothing lies over something else, and a row stays one row`, async ({ page }) => {
    test.setTimeout(60_000);
    for (const [x, s] of [['approvals', 'kinds'], ['agents', 'kinds'], ['agents/claude-code', 'quiet'], ['agents/claude-code/more', 'quiet'], ['agents/grok', 'closed']]) {
      await phone(page, x, s, `text=${text}`);
      await page.waitForTimeout(100);
      expect(await dev(page, () => {
        const hits = (a, b) => { const p = a.getBoundingClientRect(), q = b.getBoundingClientRect(); return p.width > 0 && q.width > 0 && p.left < q.right - 1 && q.left < p.right - 1 && p.top < q.bottom - 1 && q.top < p.bottom - 1; }, out = [];
        const count = document.querySelector('.dock .count'), word = count?.parentElement.querySelector('span:not(.count)');
        if (count && hits(count, word)) out.push('the number lies over the word');
        if (hits(document.querySelector('#stop'), document.querySelector('main h1')) || (document.querySelector('.back') && hits(document.querySelector('#stop'), document.querySelector('.back')))) out.push('Stop all lies over the title');
        for (const r of document.querySelectorAll('main .row')) { const go = r.querySelector('.go'), v = r.querySelector('.val'); if (go && v && go.getBoundingClientRect().top >= Math.max(...[v, r.querySelector('.tx')].map((e) => e.getBoundingClientRect().bottom)) - 1) out.push(`the arrow is alone in ${r.textContent.slice(0, 30)}`); }
        return out;
      }), `${x} ${s}`).toEqual([]);
    }
  });
}

test('a list ends right under its last words', async ({ page }) => {
  await phone(page, 'agents/grok', 'blocked');
  const gap = await dev(page, () => { const n = document.querySelector('.rows .note:last-child'), r = document.createRange(); r.selectNodeContents(n); return Math.round(n.closest('.rows').getBoundingClientRect().bottom - r.getBoundingClientRect().bottom); });
  expect(gap).toBeLessThanOrEqual(18);
});
test('large text: the two buttons of a panel lie under each other', async ({ page }) => {
  await phone(page, 'approvals', 'quiet', 'text=1.6');
  await button(page, 'Stop all').click();
  await page.waitForTimeout(400);
  const back = await box(button(page, 'Go back')), stop = await box(button(page, 'Stop everything now'));
  expect(stop.y).toBeGreaterThanOrEqual(back.bottom);
  expect(stop.right - stop.x).toBe(back.right - back.x);
});

test('why the rules of a page do not count is said once, not in every row', async ({ page }) => {
  await phone(page, 'agents/claude-code/more', 'quiet');
  const why = "Permission check is off in Claude Code";
  await expect(page.locator('main').getByText(why)).toHaveCount(0);
  await change(page, (s) => { s.hooks[0].ours[0].installed = false; });
  await expect(page.locator('main').getByText(why)).toHaveCount(1);
  await expect(rule(page, 'window:claude-code:read')).not.toContainText('count');
  await rule(page, 'window:claude-code:read').click();
  await expect(sheet(page)).toContainText(why);
});
test('a rule that is off anyway has no reason next to it', async ({ page }) => {
  await phone(page, 'agents/codex', 'quiet');
  await change(page, (s) => { s.hooks[0].ours[1].installed = false; s.hub.talk['@codex>@claude-code'] = 'ask'; });
  await expect(rule(page, 'talk:@codex>@claude-code')).toContainText("doesn't count, because Incoming messages is off in Claude Code");
  await change(page, (s) => { delete s.hub.talk['@codex>@claude-code']; });
  await expect(rule(page, 'talk:@codex>@claude-code')).toContainText('Off');
  await expect(rule(page, 'talk:@codex>@claude-code')).not.toContainText('count');
});

test('the phone darkens its own line together with the page, for as long as a panel is open', async ({ page }) => {
  const dims = () => dev(page, () => ccuDev.dims);
  await phone(page, 'approvals', 'quiet');
  await button(page, 'Stop all').click();
  await expect.poll(dims).toEqual([true]);
  await button(page, 'Go back').click();
  await expect.poll(dims).toEqual([true, false]);
});
