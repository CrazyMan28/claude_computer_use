import test from 'node:test';
import assert from 'node:assert/strict';
import { join } from 'node:path';
import { findCcu, desktopEntry } from '../src/system.js';
import { createNotifier } from '../src/notifier.js';

test('finds the installed ccu, never one in the current folder', () => {
  const home = process.platform === 'win32' ? 'C:\\u' : '/u';
  const local = join(home, '.local', 'bin', process.platform === 'win32' ? 'ccu.exe' : 'ccu');
  assert.equal(findCcu({ PATH: '' }, home, (p) => p === local), local);
  assert.equal(findCcu({ PATH: '.' }, home, () => false), null);
  const checked = []; findCcu({ PATH: ['.', 'rel', ''].join(process.platform === 'win32' ? ';' : ':') }, home, (p) => { checked.push(p); return false; });
  assert.ok(checked.length && checked.every((p) => p.startsWith(home)));
});
test('the Linux login entry quotes odd paths', () => {
  const e = desktopEntry('/opt/my app/ccu"$x`%');
  assert.match(e, /^Exec="\/opt\/my app\/ccu\\\\"\\\\\$x\\\\`%%" --hidden$/m);
});
const st = (...ids) => ({ requests: ids.map((id) => ({ id, kind: 'agent_start', actor: 'grok', target: 'claude', raw: 'c2VjcmV0' })) });
test('one notification per new request, with names only', () => {
  const got = []; const n = createNotifier({ title: (s, r) => `${r.actor} wants to start ${r.target}`, show: (x) => got.push(x) });
  n.update(st('a')); n.update(st('a')); n.update(st('a', 'b'));
  assert.equal(got.length, 2);
  assert.deepEqual(got[0], { title: 'grok wants to start claude', body: 'Approve on your phone, or deny it here.' });
  assert.ok(!JSON.stringify(got).includes('c2VjcmV0'));
});
test('a burst becomes one notification', () => {
  const got = []; const n = createNotifier({ title: () => 'x', show: (x) => got.push(x) });
  n.update(st('a', 'b', 'c', 'd'));
  assert.deepEqual(got, [{ title: '4 requests are waiting', body: 'Approve on your phone, or deny them here.' }]);
});
test('requests the owner made here are not news', () => {
  const got = []; const n = createNotifier({ title: () => 'x', show: (x) => got.push(x) });
  n.update({ requests: [{ id: 'a', actor: 'desktop' }] });
  assert.equal(got.length, 0);
});
