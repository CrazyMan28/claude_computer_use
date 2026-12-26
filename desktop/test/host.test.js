import test from 'node:test';
import assert from 'node:assert/strict';
import { join } from 'node:path';
import { chmodSync, mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { findCcu, desktopEntry, pageOf, separate } from '../src/system.js';
import { createNotifier } from '../src/notifier.js';
import { patchFile, patchText } from '../src/patch.js';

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
test('the ccu command can say which page to open, and nothing more than its name', () => {
  assert.equal(pageOf(['ccu.exe', '--hidden', '--page=phones']), 'phones');
  for (const odd of [undefined, [], ['ccu.exe'], ['--page='], ['--page=../x'], ['--page=a/b'], ['--page=Phones'], ['--page=x#y'], [`--page=${'a'.repeat(40)}`], ['x--page=phones']]) assert.equal(pageOf(odd), null);
});
test('separate accounts: ccu does it with fixed words, and what went wrong is said in its own', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'ccu-sep-')), file = join(dir, 'ccu.mjs');
  writeFileSync(file, "const a = process.argv.slice(2); if (a.join(' ') === 'isolate --sign-in codex-1') process.exit(0); if (a.length === 1) { console.log('Windows asks'); console.error('ccu: you said no to Windows. Nothing was changed'); process.exit(1); } console.log('It did not finish.'); process.exit(3);\n");
  chmodSync(file, 0o755);
  const run = (agent) => separate(process.execPath, agent, [file]);
  assert.equal(await run('codex-1'), null);
  assert.equal(await run(), 'you said no to Windows. Nothing was changed'.replace(/^y/, 'Y'));
  assert.match(await run('claude'), /didn't finish/);
  assert.match(await separate(join(dir, 'missing'), 'claude'), /couldn't be started/);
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
test('the file for a run gets a plain name, whatever the project is called', () => {
  assert.equal(patchFile('music-app', 'run_ab12cd34ef'), 'music-app-run_ab12cd34ef.patch');
  assert.equal(patchFile('..\\..\\evil:name/x\u202E', 'run_1'), 'evil-name-x-run_1.patch');
  assert.equal(patchFile('', 'run_1'), 'changes-run_1.patch');
  assert.equal(patchFile(undefined, 'run_1'), 'changes-run_1.patch');
});
test('a very long change is cut for reading, and says so', () => {
  assert.deepEqual(patchText(Buffer.from('a\nb\n')), { text: 'a\nb\n', cut: false });
  const long = patchText(Buffer.from('x\n'.repeat(300_000)));
  assert.equal(long.cut, true); assert.ok(long.text.length <= 200_000);
});
test('requests that ran out are not news', () => {
  const got = []; const n = createNotifier({ title: () => 'x', show: (x) => got.push(x), now: () => 100 });
  n.update({ requests: [{ id: 'a', actor: 'grok', expires: 99 }] });
  assert.equal(got.length, 0);
});
