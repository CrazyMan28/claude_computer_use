import test from 'node:test';
import assert from 'node:assert/strict';
import { resolve, join } from 'node:path';
import { uiFile } from '../src/uifile.js';

const root = resolve('some', 'ui');
test('serves the page and its files', () => {
  assert.deepEqual(uiFile(root, 'app://ccu/'), { path: join(root, 'index.html'), type: 'text/html; charset=utf-8' });
  assert.equal(uiFile(root, 'app://ccu/js/app.js').type, 'text/javascript; charset=utf-8');
  assert.equal(uiFile(root, 'app://ccu/fonts/hanken-grotesk-latin.woff2').type, 'font/woff2');
  assert.equal(uiFile(root, 'app://ccu/js/app.js?v=1').path, join(root, 'js', 'app.js'));
});
for (const u of ['app://other/index.html', 'https://ccu/index.html', 'app://ccu/..%2f..%2fsecret.js', 'app://ccu/%2e%2e/%2e%2e/x.js', 'app://ccu/js/..%5c..%5cx.js',
  'app://ccu/js%00.js', 'app://ccu/C:/x.js', 'app://ccu/C%3A/x.js', 'app://ccu//server/x.js', 'app://ccu/js/', 'app://ccu/OFL.txt', 'app://ccu/%zz.js', 'app://ccu/.hidden.js',
  'app://ccu/dev-host.js', 'app://ccu/dev.html', 'app://ccu/test/view.test.js', 'nonsense', '']) {
  test(`refuses ${JSON.stringify(u)}`, () => {
    const f = uiFile(root, u);
    if (f) assert.ok(f.path.startsWith(root + (process.platform === 'win32' ? '\\' : '/')) && u.includes('2e'), f.path);
    else assert.equal(f, null);
  });
}
