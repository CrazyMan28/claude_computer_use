// Pictures of every page: node e2e/shots.js <folder> [part of a name]   (needs e2e/serve.js running on 8899)
import { chromium } from '@playwright/test';
import { join } from 'node:path';

const [out, only] = process.argv.slice(2), press = (name) => (p) => p.getByRole('button', { name, exact: true }).first().click();
// Page, state, and what to do before the picture with a word for it.
const computer = [['connections'], ['connections', 'quiet'], ['connections', 'first'], ['connections', 'empty'], ['connections', 'locked'], ['connections', 'down'], ['connections', 'closed'], ['connections', 'huboff'], ['connections', 'old'], ['connections', 'loading'],
  ['connections/grok', 'quiet'], ['connections/grok', 'on'], ['connections/grok', 'closed'], ['connections/grok', 'blocked'], ['connections/grok', 'connect'], ['connections/claude-code', 'quiet'], ['connections/codex', 'quiet'], ['connections/forge', 'quiet'],
  ['permissions'], ['permissions', 'quiet', press('Codex, Look: Ask me'), 'tools'], ['permissions', 'locked'], ['permissions', 'hookoff'], ['permissions', 'quiet', press('Remove music-app'), 'remove'], ['permissions', 'kinds'], ['permissions', 'before'], ['permissions', 'first'],
  ['hooks'], ['hooks', 'hookwait'], ['hooks', 'hookbad'], ['hooks', 'hookodd'], ['hooks', 'hookoff'], ['hooks', 'quiet', press('Install Incoming messages in Codex'), 'install'],
  ['phones', 'closed', press('Show QR code'), 'code'], ['phones'], ['phones', 'first'], ['phones', 'first', press('Show QR code'), 'code'], ['activity'], ['activity', 'empty'], ['activity/run_live', 'quiet'], ['activity/run_done', 'quiet', press('See the changes'), 'changes'], ['setup'], ['setup', 'first'], ['setup', 'quiet', press('Add an agent'), 'add'],
  ['connections', 'kinds', press('Show them'), 'waiting'], ['connections', '', press('Stop everything'), 'stop']];
const phone = [['approvals'], ['approvals', 'kinds'], ['approvals', 'signin'], ['approvals', 'quiet'], ['approvals', 'down'], ['approvals', 'locked'], ['modes'], ['modes', 'on'], ['modes', 'closed'], ['modes', 'connect'], ['modes', 'quiet', press('Claude Code'), 'claude'], ['approvals', '', press('Stop everything'), 'stop'], ['modes', 'before']];
const sizes = [[1440, 'desktop', computer], [900, 'desktop', computer.filter(([, s = '', act]) => !act && ['', 'quiet', 'locked', 'first'].includes(s))], [1440, 'desktop', ['connections', 'connections/codex', 'permissions', 'hooks', 'activity', 'setup'].flatMap((p) => [[p, 'long'], [p, 'hostile']])], [900, 'desktop', [['connections', 'long'], ['permissions', 'long']]],
  [640, 'desktop', [['connections'], ['connections/grok'], ['permissions'], ['hooks'], ['setup']]], [390, 'phone', phone], [320, 'phone', phone.filter(([, s = '']) => ['', 'kinds', 'down'].includes(s))], [390, 'phone', [['approvals', 'hostile'], ['modes', 'hostile'], ['approvals', 'long'], ['modes', 'long']]]];
const browser = await chromium.launch({ channel: 'chrome' });
for (const [width, platform, list] of sizes) {
  const size = { width, height: width < 400 ? 844 : 900 }, page = await browser.newPage({ viewport: size, reducedMotion: 'reduce' });
  for (const [at, s = '', act, word] of list) {
    const name = [platform === 'phone' ? 'phone' : 'win', at.replace('/', '-'), s, word, width].filter(Boolean).join('-');
    if (only && !name.includes(only)) continue;
    await page.goto('about:blank');
    await page.goto(`http://127.0.0.1:8899/dev.html?platform=${platform}&s=${s}#${at}`);
    await page.locator('main h1').waitFor();
    if (s !== 'loading') await page.locator('.bones').waitFor({ state: 'detached' });
    await act?.(page);
    await page.waitForTimeout(250);
    // As tall as the page, so what stays put while scrolling is where it belongs.
    const height = ['stop', 'install'].includes(word) ? 0 : await page.evaluate(() => document.documentElement.scrollHeight);
    if (height > size.height) await page.setViewportSize({ width, height });
    await page.screenshot({ path: join(out, `${name}.png`) });
    if (height > size.height) await page.setViewportSize(size);
  }
  await page.close();
}
await browser.close();
