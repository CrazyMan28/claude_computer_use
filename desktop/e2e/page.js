// What the tests of the pages share. The pages run in dev.html, against a pretend host.
import { test as base, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';

export { expect };
export const test = base;
export const DESKTOP = ['home', 'agents/grok', 'agents/claude-code', 'agents/codex', 'agents/forge', 'agents/claude-code/more', 'activity', 'activity/finished', 'activity/run_live', 'activity/run_done', 'settings', 'settings/phones', 'settings/folders', 'settings/limits', 'settings/protection', 'settings/tools', 'settings/app'];
export const PHONE = ['approvals', 'agents', 'agents/grok', 'agents/claude-code', 'agents/codex', 'agents/forge'];
export const read = (path) => readFileSync(new URL(`../../${path}`, import.meta.url), 'utf8');
export const dev = (page, fn, arg) => page.evaluate(`(${fn})(${JSON.stringify(arg ?? null)})`);
export const change = (page, fn, arg) => page.evaluate(`((x) => ccuDev.change((s) => (${fn})(s, x)))(${JSON.stringify(arg ?? null)})`);

/** No page may throw, log an error or ask another server for anything. */
export function watch() {
  test.beforeEach(({ page }) => {
    page.problems = [];
    page.on('pageerror', (e) => page.problems.push(String(e)));
    page.on('console', (m) => { if (m.type() === 'error') page.problems.push(m.text()); });
    page.on('request', (r) => { if (!r.url().startsWith('http://127.0.0.1:8899/')) page.problems.push(`network: ${r.url()}`); });
  });
  test.afterEach(({ page }) => { expect(page.problems).toEqual([]); });
}

export async function open(page, at, s = 'quiet', more = '') {
  const isPhone = more.includes('platform=phone'), size = page.viewportSize();
  // A computer page after a phone page gets its own size back.
  if (isPhone) { if (size.width !== 390) page.wide = size; await page.setViewportSize({ width: 390, height: 844 }); } else if (page.wide && size.width === 390) await page.setViewportSize(page.wide);
  await page.goto('about:blank'); // the same page with another # would only move, not load
  await page.goto(`/dev.html?s=${s}&${more}#${at}`);
  await expect(page.locator('main h1')).toBeVisible();
  if (s !== 'loading') await expect(page.locator('.bones')).toHaveCount(0); // or a test may look before there is anything
}
export const phone = (page, at, s, more = '') => open(page, at, s, `platform=phone&${more}`);

export const sw = (at, name) => at.getByRole('switch', { name, exact: true });
export const button = (at, name) => at.getByRole('button', { name, exact: true });
/** The first steps one by one, without Claude. */
export const byHand = (page) => button(page, 'Do it by hand').click();
export const region = (page, name) => page.getByRole('region', { name, exact: true });
/** The one sheet that is open. One that is closing is inert, and doesn't count. */
export const sheet = (page) => page.locator('dialog[open]:not([inert])');
/** The row of one rule, by its key: pair:claude-code>codex-1. */
export const rule = (page, key) => page.locator(`[id="r-${key}"]`);
/** One of Off, Ask me and Allow, as the big choices show them. */
export const choice = (at, name) => at.locator('.big button').filter({ has: (at.page?.() ?? at).getByText(name, { exact: true }) });
export const pressed = (at) => expect(at).toHaveAttribute('aria-pressed', 'true');
export const toast = (page, words) => page.locator('#app > .toasts').getByText(words);
export const posts = (page) => dev(page, () => ccuDev.calls.filter((c) => c.method === 'POST' && !c.path.startsWith('/host/')).map((c) => [c.path, c.body]));
export const sent = (page, path = '/v1/change') => dev(page, (p) => ccuDev.calls.filter((c) => c.method === 'POST' && c.path === p).map((c) => c.body), path);
/** A press sooner than this is the second half of a double one, and takes nothing back. */
export const beat = (page) => page.waitForTimeout(600);
/** Answers what the page just asked for, once it has arrived. */
export async function settle(page, outcome) {
  await expect.poll(() => dev(page, () => ccuDev.state.requests.at(-1)?.id)).toMatch(/^req_ui/);
  await dev(page, (o) => ccuDev.settle(o), outcome);
}
export const focused = (page) => dev(page, () => { const e = document.activeElement; return e === document.body ? 'nothing' : e.id || e.getAttribute('aria-label') || e.textContent; });
/** Lets every answer of ccu take this long. The requests themselves arrive at once. */
export const slow = (page, ms) => dev(page, (t) => { const call = ccu.call.bind(ccu); ccu.call = async (...a) => { const r = await call(...a); await new Promise((done) => { setTimeout(done, t); }); return r; }; }, ms);
