// Pictures of every screen: node e2e/shots.js <folder>   (needs e2e/serve.js running on 8899)
import { chromium } from '@playwright/test';
import { join } from 'node:path';

const out = process.argv[2], only = process.argv[3];
const list = [['approvals'], ['runs'], ['runs/run_live'], ['agents'], ['access'], ['log'], ['setup'],
  ['approvals', 'locked'], ['approvals', 'down'], ['approvals', 'empty'], ['approvals', 'loading'], ['access', 'on'], ['agents', 'hostile'],
  ['access', 'huboff', (p) => p.getByRole('switch', { name: 'Agent hub', exact: true }).click(), 'asked'],
  ['setup', '', (p) => p.getByRole('button', { name: 'Pair a phone' }).click(), 'pairing'],
  ['approvals', '', (p) => p.getByRole('button', { name: 'Stop everything' }).click(), 'stop']];
const browser = await chromium.launch({ channel: 'chrome' });
for (const width of [390, 1280]) for (const colorScheme of ['light', 'dark']) {
  const page = await browser.newPage({ viewport: { width, height: width === 390 ? 844 : 860 }, colorScheme });
  for (const [screen, s = '', act, tag] of list) {
    const name = `${[screen.replace('/', '-'), s, tag].filter(Boolean).join('-')}-${width}-${colorScheme}`;
    if (only && !name.includes(only)) continue;
    if (width === 390 && tag === 'pairing') continue;
    await page.goto('about:blank');
    await page.goto(`http://127.0.0.1:8899/dev.html?platform=${width === 390 ? 'phone' : 'desktop'}&s=${s}#${screen}`);
    await page.locator('main h1').waitFor();
    await act?.(page);
    await page.waitForTimeout(350);
    await page.screenshot({ path: join(out, `${name}.png`), fullPage: tag !== 'stop' });
  }
  await page.close();
}
await browser.close();
