// Layout and access rules, on every page: computer and phone, narrow and wide, large text, less motion, high contrast.
import AxeBuilder from '@axe-core/playwright';
import { button, choice, dev, DESKTOP, expect, open, PHONE, phone, rule, sheet, sw, test, watch } from './page.js';

watch();
const spills = (page) => dev(page, () => document.documentElement.scrollWidth - innerWidth);
/** What a finger hits, wherever the edges of the thing are drawn. */
const small = (page, size) => dev(page, (px) => {
  const top = document.querySelector('dialog[open]:not([inert])') || document;
  return [...top.querySelectorAll('button,a,select,input,summary')].filter((e) => e.checkVisibility() && !e.disabled && !e.classList.contains('skip') && !e.closest('p')).flatMap((e) => {
    e.scrollIntoView({ block: 'center', inline: 'center' });
    const r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2, d = px / 2 - 1, own = (a, b) => { const hit = document.elementFromPoint(a, b); return e.contains(hit) || hit?.contains(e); };
    return [[0, -d], [0, d], [-d, 0], [d, 0]].every(([a, b]) => own(x + a, y + b)) ? [] : [`${e.getAttribute('aria-label') || e.textContent.slice(0, 30)} ${Math.round(r.width)}x${Math.round(r.height)}`];
  });
}, size);
/** Words that are cut in two at the end of a line. */
const broken = (page) => dev(page, () => [...document.querySelectorAll('nav a span, h1, h2, h3, .btn, .big b, .seg button, .row .tt, .val')].filter((e) => e.checkVisibility()).flatMap((e) => {
  const r = document.createRange(), out = [], walk = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);
  for (let n; (n = walk.nextNode());) for (const m of n.data.matchAll(/[A-Za-z()]+/g)) { r.setStart(n, m.index); r.setEnd(n, m.index + m[0].length); if (new Set([...r.getClientRects()].map((x) => Math.round(x.top))).size > 1) out.push(m[0]); }
  return out;
}));

const press = (name) => (page) => button(page, name).first().click();
const tap = (key) => (page) => rule(page, key).click();
/** What opens over the pages: on the computer, then on the phone. */
const SHEETS = [['home', 'kinds', press('Show what is waiting')], ['home', 'quiet', press('Stop everything')], ['agents/claude-code', 'quiet', tap('pair:claude-code>codex-1')], ['agents/claude-code', 'quiet', tap('tier:claude-code:control')], ['agents/claude-code', 'quiet', (p) => p.locator('#mine-claude').click()],
  ['agents/codex', 'quiet', (p) => p.locator('#add-agent').click()], ['agents/codex', 'hookoff', (p) => sw(p, 'Incoming messages in Codex').click()], ['agents/grok', 'closed', (p) => sw(p, 'Internet access').click()], ['agents/grok', 'closed', (p) => sw(p, 'Your screen').click()], ['agents/grok', 'on', (p) => p.locator('#signin').click()],
  ['activity/run_done', 'quiet', press('See the changes')]];
const PHONE_SHEETS = [['approvals', 'quiet', press('Stop everything')], ['agents/claude-code', 'quiet', tap('pair:claude-code>codex-1')], ['agents/claude-code', 'quiet', tap('tier:claude-code:control')], ['agents/grok', 'closed', (p) => sw(p, 'Internet access').click()], ['agents/grok', 'closed', (p) => sw(p, 'Your screen').click()]];
const show = async (page, [at, s, act], how = open) => { await how(page, at, s); await act(page); await expect(sheet(page)).toBeVisible(); await page.waitForTimeout(350); };

for (const width of [640, 900, 1280, 1440]) {
  test(`computer: nothing spills sideways at ${width} px`, async ({ page }) => {
    test.setTimeout(90_000);
    await page.setViewportSize({ width, height: 800 });
    for (const s of ['', 'hostile', 'long', 'locked']) for (const at of [...DESKTOP, 'setup']) {
      await open(page, at, s);
      expect(await spills(page), `${at} ${s}`).toBeLessThanOrEqual(0);
    }
    for (const x of SHEETS) { await show(page, x); expect(await sheet(page).evaluate((e) => e.scrollWidth - e.clientWidth), `${x[0]} sheet`).toBeLessThanOrEqual(0); }
  });
}
test('computer: a very narrow window works too, and every small one shows the page and not only the menu', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  for (const at of [...DESKTOP, 'setup']) { await open(page, at); expect(await spills(page), at).toBeLessThanOrEqual(0); }
  for (const [width, height] of [[640, 490], [590, 410], [740, 550], [900, 540]]) {
    await page.setViewportSize({ width, height });
    await open(page, 'home');
    await expect(page.locator('main h1')).toBeInViewport();
    await expect(button(page, 'Stop everything')).toBeInViewport();
  }
});
for (const width of [320, 390]) {
  test(`phone: nothing spills sideways at ${width} px, and everything is big enough to tap`, async ({ page }) => {
    test.setTimeout(120_000);
    const fits = async (what) => { expect(await spills(page), what).toBeLessThanOrEqual(0); expect(await small(page, 48), what).toEqual([]); };
    for (const s of ['', 'kinds', 'on', 'closed', 'hostile', 'long', 'locked', 'down']) for (const at of PHONE) {
      await phone(page, at, s);
      await page.setViewportSize({ width, height: 700 });
      await page.waitForTimeout(60);
      await fits(`${at} ${s}`);
    }
    for (const x of PHONE_SHEETS) { await show(page, x, async (p, at, s) => { await phone(p, at, s); await p.setViewportSize({ width, height: 700 }); }); await fits(`${x[0]} sheet`); }
  });
}
test('phone, large text: no word is broken and nothing spills', async ({ page }) => {
  test.setTimeout(60_000);
  for (const at of PHONE) for (const s of ['', 'kinds', 'on']) {
    await phone(page, at, s, 'text=1.6');
    await page.waitForTimeout(100);
    expect(await spills(page), at).toBeLessThanOrEqual(0);
    expect(await broken(page), `${at} ${s}`).toEqual([]);
  }
});
test('phone: the bar with the pages never covers the end of a page', async ({ page }) => {
  for (const at of PHONE) for (const more of ['', 'text=1.6']) {
    await phone(page, at, 'long', more);
    await page.evaluate(() => scrollTo(0, 1e6));
    await page.waitForTimeout(60);
    const [end, bar] = await dev(page, () => [[...document.querySelectorAll('main *')].filter((e) => e.checkVisibility()).reduce((m, e) => Math.max(m, e.children.length ? 0 : e.getBoundingClientRect().bottom), 0), document.querySelector('.dock').getBoundingClientRect().top]);
    expect(end, `${at} ${more}`).toBeLessThanOrEqual(bar);
  }
});

test('nothing moves when the owner asked for less motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' });
  const moving = () => dev(page, () => document.getAnimations().length);
  for (const [at, s] of [['home', 'loading'], ['home', 'quiet'], ['home', 'kinds'], ['setup', 'first'], ['agents/claude-code', 'quiet']]) { await open(page, at, s); expect(await moving(), `${at} ${s}`).toBe(0); }
  await rule(page, 'pair:claude-code>codex-1').click();
  await expect(sheet(page)).toBeVisible();
  expect(await moving()).toBe(0);
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await phone(page, 'approvals', 'kinds');
  expect(await moving()).toBe(0);
});
test('high contrast: buttons and choices keep an edge, and lines are drawn in the page colour', async ({ page }) => {
  await page.emulateMedia({ forcedColors: 'active', colorScheme: 'light' });
  await open(page, 'agents/claude-code');
  const edge = (at) => at.first().evaluate((e) => { const c = getComputedStyle(e); return parseFloat(c.borderTopWidth) || (c.outlineStyle !== 'none' && parseFloat(c.outlineWidth)) || 0; });
  expect(await edge(choice(page, 'Ask me'))).toBeGreaterThan(0);
  expect(await edge(page.getByRole('switch'))).toBeGreaterThan(0);
  await rule(page, 'pair:claude-code>codex-1').click();
  const [on, off] = await Promise.all([true, false].map((x) => page.locator(`.big button[aria-pressed=${x}]`).first().evaluate((e) => { const c = getComputedStyle(e); return [c.borderTopColor, c.borderTopWidth].join(); })));
  expect(on).not.toBe(off);
  await open(page, 'home');
  const [line, ink] = await dev(page, () => [getComputedStyle(document.querySelector('.lines path.allow')).stroke, getComputedStyle(document.querySelector('h1')).color]);
  expect(line).toBe(ink);
});
test('lists end where the bar above them ends', async ({ page }) => {
  const end = async (at) => { const b = await page.locator(at).first().boundingBox(); return Math.round(b.x + b.width); };
  for (const at of ['activity', 'settings', 'settings/tools', 'settings/folders']) { await open(page, at); expect(await end('main .pg .rows'), at).toBe(await end('.bar')); }
  for (const at of ['home', 'agents/claude-code', 'agents/claude-code/more']) { await open(page, at); expect(await end('.net, .cl:last-child .rows'), at).toBe(await end('.bar')); }
});
test('a picked choice has an edge that can be seen', async ({ page }) => {
  // How strongly the line around it stands out from what is behind it. 3 to 1 is the least.
  const edges = () => page.evaluate(() => {
    const parse = (c) => { const [r, g, b, a = 1] = c.match(/[\d.]+/g).map(Number); return [r, g, b, a]; };
    const over = ([r, g, b, a], [x, y, z]) => [r * a + x * (1 - a), g * a + y * (1 - a), b * a + z * (1 - a)];
    const light = (c) => { const [r, g, b] = c.map((v) => { const x = v / 255; return x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4; }); return .2126 * r + .7152 * g + .0722 * b; };
    const ratio = (x, y) => { const [a, b] = [light(x), light(y)].sort((m, n) => n - m); return (a + .05) / (b + .05); };
    const behind = (e) => { for (let p = e.parentElement; p; p = p.parentElement) { const c = parse(getComputedStyle(p).backgroundColor); if (c[3] === 1) return c; } return [31, 30, 28, 1]; };
    return [...document.querySelectorAll(':is(.seg, .big, .netw) [aria-pressed=true]:not(:disabled)')].filter((e) => e.checkVisibility()).map((e) => {
      const s = getComputedStyle(e), back = behind(e), line = s.boxShadow === 'none' ? s.borderColor : s.boxShadow.match(/rgba?\([^)]*\)/)[0];
      return [e.closest('.seg, .big, .netw').className.split(' ')[0], e.textContent.slice(0, 20), Math.round(ratio(over(parse(line), back), back) * 10) / 10];
    });
  });
  const seen = [];
  for (const [at, s] of [['home', 'quiet'], ['agents/codex', 'quiet'], ['agents/claude-code', 'quiet']]) { await open(page, at, s); seen.push(...await edges()); }
  await open(page, 'agents/codex'); await page.locator('#add-agent').click(); await page.waitForTimeout(300); seen.push(...await edges());
  await phone(page, 'agents/codex'); seen.push(...await edges());
  await rule(page, 'pair:codex>claude').click(); await page.waitForTimeout(300); seen.push(...await edges());
  expect([...new Set(seen.map((x) => x[0]))].sort()).toEqual(['big', 'netw', 'seg']);
  expect(seen.filter((x) => x[2] < 3)).toEqual([]);
});
test('code, commands and changes read left to right, and no two characters are joined', async ({ page }) => {
  const look = (at) => at.first().evaluate((e) => { const c = getComputedStyle(e); return [c.direction, c.unicodeBidi, c.fontVariantLigatures]; });
  await open(page, 'activity/run_done');
  await button(page, 'See the changes').click();
  expect(await look(page.locator('.diff bdi'))).toEqual(['ltr', 'isolate-override', 'none']);
  await open(page, 'settings/folders');
  expect(await look(page.locator('code bdi'))).toEqual(['ltr', 'isolate-override', 'none']);
});
test('no page says "hub" or "remote access" to the owner', async ({ page }) => {
  test.setTimeout(60_000);
  // Names for screen readers count too.
  const words = () => page.evaluate(() => [document.body.innerText, ...[...document.querySelectorAll('[aria-label]')].map((e) => e.ariaLabel)].join('\n').match(/.*(\bhub\b|remote access|\bMCP\b).*/gi) || []);
  for (const s of ['quiet', 'huboff', 'first', 'problem', 'locked']) {
    for (const at of [...DESKTOP, 'setup']) { await open(page, at, s); expect(await words(), `${at} ${s}`).toEqual([]); }
    for (const at of PHONE) { await phone(page, at, s); expect(await words(), `phone ${at} ${s}`).toEqual([]); }
  }
});

// ---- access rules

const axe = async (page, at) => {
  const r = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21aa', 'wcag22aa']).analyze();
  expect.soft(r.violations.map((v) => `${at}: ${v.id} ${v.nodes.slice(0, 3).map((n) => `${n.target} ${n.any[0]?.message ?? n.all[0]?.message ?? ''}`).join(' | ')}`)).toEqual([]);
};
const LOOKS = {
  'the agents': DESKTOP.slice(0, 6).flatMap((at) => ['', 'on', 'locked'].map((s) => [at, s])),
  'the other pages': DESKTOP.slice(6).flatMap((at) => ['', 'locked'].map((s) => [at, s])),
  'first run and odd states': [['setup', 'first'], ['setup', 'quiet'], ['setup', 'locked'], ['home', 'first'], ['home', 'kinds'], ['home', 'huboff'], ['home', 'down'], ['home', 'loading'], ['settings/phones', 'first'], ['settings/tools', 'first'], ['agents/codex', 'hookbad'], ['agents/codex', 'hookodd'], ['agents/codex', 'hookwait'], ['agents/codex', 'connect'], ['agents/grok', 'closed'], ['agents/grok', 'blocked'], ['settings/protection', 'before'], ['agents/claude-code', 'old']],
};
for (const [name, list] of Object.entries(LOOKS)) {
  test(`access rules hold: ${name}`, async ({ page }) => {
    test.setTimeout(90_000);
    for (const [at, s] of list) { await open(page, at, s); await page.waitForTimeout(450); await axe(page, `${at} ${s}`); }
  });
}
test('access rules hold: what opens over a page', async ({ page }) => {
  test.setTimeout(90_000);
  for (const x of SHEETS) { await show(page, x); await axe(page, `${x[0]} sheet`); }
  for (const x of PHONE_SHEETS) { await show(page, x, phone); await axe(page, `phone ${x[0]} sheet`); }
});
test('access rules hold: phone', async ({ page }) => {
  test.setTimeout(120_000);
  for (const at of PHONE) for (const s of ['', 'kinds', 'on', 'closed', 'quiet', 'locked', 'down', 'signin']) {
    await phone(page, at, s);
    await page.waitForTimeout(400);
    // As tall as the page, or what is under the bar at the bottom right now counts as covered.
    await page.setViewportSize({ width: 390, height: Math.max(844, await dev(page, () => document.documentElement.scrollHeight)) });
    await axe(page, `${at} ${s}`);
  }
});
