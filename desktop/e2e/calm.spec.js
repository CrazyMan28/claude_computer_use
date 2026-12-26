// Nothing jumps: whatever is pressed, everything that is still there afterwards is where it was.
import { test, expect, watch, open, phone, dev, change, button, rule, choice, sheet, settle, region, DESKTOP, PHONE } from './page.js';

watch();
test.use({ contextOptions: { reducedMotion: 'reduce' } });

/** Presses every control of the page, and every control of what opens over it. Says what moved, by how much and because of what. */
const pressAll = async ({ leave, more }) => {
  const rest = (ms = 45) => new Promise((r) => { setTimeout(r, ms); }), moved = [], at = location.hash;
  const name = (e) => [e.closest('dialog') && 'sheet', e.closest('[role=group]')?.ariaLabel, e.id, e.ariaLabel || e.textContent.slice(0, 40)].filter(Boolean).join('|');
  const list = (where) => [...document.querySelectorAll(`${where} :is(button, select, a[href])`)].filter((e) => e.checkVisibility() && !e.closest('[inert]'));
  const places = (where) => new Map(list(where).map((e) => [e, e.getBoundingClientRect()]));
  const compare = (was, because) => { for (const [e, r] of was) if (e.isConnected && !e.closest('[inert]') && e.checkVisibility()) { const n = e.getBoundingClientRect(), y = Math.round(n.y - r.y), x = Math.round(n.x - r.x); if (Math.abs(y) > 1 || Math.abs(x) > 1) moved.push(`${because} moved "${name(e)}" by ${x}, ${y}`); } };
  const top = () => document.querySelector('dialog[open]:not([inert])');
  const close = async () => { for (let i = 0; i < 4 && top(); i++) { top().querySelector('.x[aria-label=Close]').click(); await rest(); } };
  const settle = async (was, because) => { if (!/^req_ui/.test(ccuDev.state.requests.at(-1)?.id)) return; ccuDev.settle('approved'); await rest(); if (!more.some((x) => because.startsWith(x))) compare(was, `${because}, approved,`); };
  let pressed = 0;
  async function walk(where, depth, because) {
    const done = new Set(), next = () => list(where).find((e) => !e.disabled && !done.has(name(e)) && !leave.some((x) => name(e).includes(x)));
    for (let e = next(); e && done.size < 60; e = next()) {
      const who = `${because}${name(e)}`, was = places('main'), inside = depth && places('dialog[open]:not([inert])'), title = top()?.textContent && top().querySelector('h2').textContent;
      done.add(name(e));
      e.scrollIntoView({ block: 'nearest' }); // as a finger that gets there would have to
      const from = scrollY, start = places('main');
      e.focus({ preventScroll: true });
      if (e.tagName === 'SELECT') { e.value = [...e.options].find((o) => o.value !== e.value && !o.disabled).value; e.dispatchEvent(new Event('change')); } else if (!e.matches('a[href^="#"]')) e.click(); else continue;
      pressed++;
      await rest();
      compare(start, who);
      if (scrollY !== from) moved.push(`${who} scrolled the page by ${scrollY - from}`);
      if (depth && top()?.querySelector('h2').textContent === title) compare(inside, who);
      if (!depth && top()) { await walk('dialog[open]:not([inert])', 1, `${who} > `); await close(); }
      if (depth && top()?.querySelector('h2').textContent !== title) { await close(); await settle(start, who); return; } // the rest of it is pressed when its page is
      await settle(start, who);
      if (location.hash !== at) { location.hash = at; await rest(); }
    }
  }
  await walk('main', 0, '');
  return { moved: [...new Set(moved)], pressed };
};

// Typing a search and choosing what the log shows change the list on purpose. Showing the pairing code adds it at the end.
const LEAVE = ['Show|', 'Search'];
// Once the phone approves these, the page has more or less to show.
const MORE = ['Connect ', 'Disconnect ', 'Remove '];
for (const [width, height] of [[1180, 820], [640, 800]]) {
  test(`computer, ${width} px: pressing anything moves nothing else`, async ({ page }) => {
    test.setTimeout(120_000);
    await page.setViewportSize({ width, height });
    let pressed = 0;
    for (const [at, s] of [...DESKTOP.map((x) => [x, 'quiet']), ['home', 'kinds'], ['agents/grok', 'on'], ['agents/grok', 'closed'], ['agents/codex', 'hookbad'], ['settings/limits', 'huboff']]) {
      await open(page, at, s);
      const r = await dev(page, pressAll, { leave: LEAVE, more: MORE });
      expect(r.moved, `${at} ${s}`).toEqual([]);
      pressed += r.pressed;
    }
    expect(pressed).toBeGreaterThan(150);
  });
}
test('phone: pressing anything moves nothing else', async ({ page }) => {
  test.setTimeout(120_000);
  let pressed = 0;
  for (const [at, s] of [...PHONE.map((x) => [x, 'quiet']), ['approvals', 'kinds'], ['agents/grok', 'on'], ['agents/grok', 'closed'], ['agents', 'huboff'], ['agents/claude-code', 'long']]) {
    await phone(page, at, s);
    const r = await dev(page, pressAll, { leave: LEAVE, more: MORE });
    expect(r.moved, `${at} ${s}`).toEqual([]);
    pressed += r.pressed;
  }
  expect(pressed).toBeGreaterThan(60);
});
