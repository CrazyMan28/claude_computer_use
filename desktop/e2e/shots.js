// Pictures of every page: node e2e/shots.js <folder> [part of a name]   (needs e2e/serve.js running on 8899)
import { chromium } from '@playwright/test';
import { join } from 'node:path';

const [out, only] = process.argv.slice(2), press = (name) => (p) => p.getByRole('button', { name, exact: true }).first().click(), at = (sel) => (p) => p.locator(sel).first().click();
const turn = (name) => (p) => p.getByRole('switch', { name, exact: true }).click(), rule = (key) => at(`[id="r-${key}"]`);
// Page, state, and what to do before the picture with a word for it.
const computer = [['home'], ['home', 'quiet'], ['home', 'first'], ['home', 'empty'], ['home', 'locked'], ['home', 'down'], ['home', 'huboff'], ['home', 'old'], ['home', 'loading'], ['home', 'kinds', press('Show what is waiting'), 'waiting'], ['home', '', press('Stop everything'), 'stop'],
  ['setup', 'first'], ['setup', 'first', press('Set up with Claude'), 'claude'], ['setup', 'first', press('Do it by hand'), 'hand'], ['setup', 'quiet'], ['agents/cursor', 'cursor'], ['home', 'cursor'], ['agents/grok', 'quiet'], ['agents/grok', 'on'], ['agents/grok', 'closed'], ['agents/grok', 'blocked'], ['agents/grok', 'closed', turn('Let Grok bot in'), 'open'], ['agents/grok', 'on', at('#signin'), 'signin'],
  ['agents/claude-code', 'quiet'], ['agents/claude-code', 'quiet', rule('pair:claude-code>codex-1'), 'rule'], ['agents/claude-code', 'quiet', at('#mine-claude'), 'agent'], ['agents/claude-code/more', 'quiet'], ['agents/codex', 'quiet'], ['agents/codex', 'hookbad'], ['agents/codex', 'hookoff', turn('Incoming messages in Codex'), 'hook'], ['agents/codex', 'quiet', at('#add-agent'), 'add'], ['agents/forge', 'quiet'],
  ['activity'], ['activity', 'empty'], ['activity/finished', 'quiet'], ['activity/run_live', 'quiet'], ['activity/run_done', 'quiet'], ['activity/run_done', 'quiet', press('See the changes'), 'changes'],
  ['settings', 'quiet'], ...['phones', 'folders', 'limits', 'protection', 'tools', 'app'].map((x) => [`settings/${x}`, 'quiet']), ['settings/phones', 'first'], ['settings/tools', 'first']];
const phone = [['approvals'], ['approvals', 'kinds'], ['approvals', 'signin'], ['approvals', 'quiet'], ['approvals', 'down'], ['approvals', 'locked'], ['approvals', '', press('Stop everything'), 'stop'], ['agents', 'quiet'], ['agents/grok', 'on'], ['agents/grok', 'closed'], ['agents/grok', 'closed', turn('Let Grok bot in'), 'open'], ['agents/claude-code', 'quiet'], ['agents/claude-code', 'quiet', rule('pair:claude-code>codex-1'), 'rule'], ['agents/codex', 'quiet']];
const odd = (list) => list.flatMap((p) => [[p, 'long'], [p, 'hostile']]);
const sizes = [[1280, 'desktop', computer], [900, 'desktop', [['home', 'quiet'], ['agents/claude-code', 'quiet'], ['settings/tools', 'quiet']]], [1280, 'desktop', odd(['home', 'agents/codex', 'activity', 'settings/folders'])], [640, 'desktop', [['home'], ['setup', 'first'], ['agents/grok'], ['agents/claude-code'], ['settings']]],
  [390, 'phone', phone], [320, 'phone', phone.filter(([, s = '', act]) => !act && ['', 'kinds', 'quiet'].includes(s))], [390, 'phone', odd(['approvals', 'agents', 'agents/codex'])]];
const browser = await chromium.launch({ channel: 'chrome' });
for (const [width, platform, list] of sizes) {
  const size = { width, height: width < 400 ? 844 : 820 }, page = await browser.newPage({ viewport: size, reducedMotion: 'reduce' });
  for (const [where, s = '', act, word] of list) {
    const name = [platform === 'phone' ? 'phone' : 'win', where.replaceAll('/', '-'), s, word, width].filter(Boolean).join('-');
    if (only && !name.includes(only)) continue;
    await page.goto('about:blank');
    await page.goto(`http://127.0.0.1:${process.env.PORT || 8899}/dev.html?platform=${platform}&s=${s}#${where}`);
    await page.locator('main h1').waitFor();
    if (s !== 'loading') await page.locator('.bones').waitFor({ state: 'detached' });
    await act?.(page);
    await page.waitForTimeout(250);
    // As tall as the page, unless something is open over it.
    const height = act ? 0 : await page.evaluate(() => document.documentElement.scrollHeight);
    if (height > size.height) await page.setViewportSize({ width, height });
    await page.screenshot({ path: join(out, `${name}.png`) });
    if (height > size.height) await page.setViewportSize(size);
  }
  await page.close();
}
await browser.close();
