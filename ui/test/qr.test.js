import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { qr, qrPath } from '../js/qr.js';

const jsQR = createRequire(new URL('../../desktop/package.json', import.meta.url))('jsqr');

function read(m) { // draw it with a quiet zone and hand it to an independent reader
  const k = 4, q = 4, w = (m.length + q * 2) * k, px = new Uint8ClampedArray(w * w * 4).fill(255);
  for (let y = 0; y < w; y++) for (let x = 0; x < w; x++) {
    const r = Math.floor(y / k) - q, c = Math.floor(x / k) - q;
    if (m[r]?.[c]) px.fill(0, (y * w + x) * 4, (y * w + x) * 4 + 3);
  }
  return jsQR(px, w, w)?.data;
}

test('a real pairing link reads back', () => {
  const t = `ccu://pair?h=100.101.102.103&p=8834&f=${'0123456789abcdef'.repeat(4)}&c=ABCD-EFGH&i=pc_0123456789abcdef`;
  assert.equal(read(qr(t)), t);
});
test('every size up to 400 bytes reads back', () => {
  for (let n = 1; n <= 400; n += 9) { const t = 'aZ9&'.repeat(100).slice(0, n); assert.equal(read(qr(t)), t, `${n} bytes`); }
});
test('utf-8 reads back', () => assert.equal(read(qr('héllo 漢')), 'héllo 漢'));
test('too much text is refused', () => assert.throws(() => qr('x'.repeat(4000)), /too long/));
test('the path covers exactly the dark modules', () => {
  const m = qr('hi'); const dark = m.flat().filter(Boolean).length;
  const area = [...qrPath(m).matchAll(/h(\d+)v1/g)].reduce((a, x) => a + Number(x[1]), 0);
  assert.equal(area, dark);
});
