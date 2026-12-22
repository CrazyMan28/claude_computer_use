// Draws the app and tray icons from the same signal the app uses: node assets/make-icons.js
import { chromium } from '@playwright/test';
import { join } from 'node:path';

const svg = (arm, turn) => `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="100%" height="100%"><rect width="64" height="64" rx="11" fill="#12254a"/><g transform="translate(20 38)"><path d="M0 0v20" stroke="#dde9e1" stroke-width="7"/><g transform="rotate(${turn})"><rect x="0" y="-7" width="35" height="14" rx="2" fill="${arm}"/><path d="M26-7v14" stroke="#12254a" stroke-width="4"/></g><circle r="8" fill="#dde9e1"/></g></svg>`;
const looks = { ok: ['#5fce8f', -90], ask: ['#f5c542', -45], off: ['#f0604f', 0] };
const b = await chromium.launch({ channel: 'chrome' }), p = await b.newPage();
async function draw(name, look, size) {
  await p.setViewportSize({ width: size, height: size });
  await p.setContent(`<body style="margin:0">${svg(...look)}`);
  await p.screenshot({ path: join(import.meta.dirname, name), omitBackground: true });
}
await draw('icon.png', looks.ask, 512);
for (const [k, look] of Object.entries(looks)) { await draw(`tray-${k}.png`, look, 16); await draw(`tray-${k}@2x.png`, look, 32); }
await b.close();
