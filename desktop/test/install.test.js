import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { askVersion, command, createInstaller, older } from '../src/install.js';

const WIN = process.platform === 'win32', wheel = (v) => `claude_computer_use-${v}-py3-none-any.whl`;

test('only a lower version counts as older', () => {
  for (const [a, b] of [['0.1.0', '0.2.0'], ['0.2.9', '0.2.10'], ['0.9.9', '1.0.0']]) { assert.equal(older(a, b), true); assert.equal(older(b, a), false); }
  assert.equal(older('0.2.0', '0.2.0'), false);
  for (const odd of [null, '', 'test', '0.2', '0.2.0-beta']) { assert.equal(older(odd, '0.2.0'), false); assert.equal(older('0.2.0', odd), false); }
});

const setup = ({ carries = true, installed = null, found = installed !== null, ready = true, run = async () => 0, version = '0.2.7' } = {}) => createInstaller({
  dir: '/app/server', version, env: {}, log: '/log', exists: (p) => carries && p === join('/app/server', wheel(version)),
  find: () => (found ? '/bin/ccu' : null), ready: () => ready, ask: async () => installed, run });

test('it offers what this computer needs, and never an older version', async () => {
  const need = async (o) => (await setup(o).status()).need;
  assert.equal(await need(), 'install');
  assert.equal(await need({ installed: '0.2.6' }), 'update');
  assert.equal(await need({ installed: '0.2.7' }), null);
  assert.equal(await need({ installed: '0.2.8' }), null);
  assert.equal(await need({ found: true }), 'repair', 'a ccu that can not even say its version');
  assert.equal(await need({ installed: '0.2.8', ready: false }), 'install', 'an install that was cut off before ccu was set up');
  assert.equal(await need({ carries: false }), null);
  assert.deepEqual(await setup({ installed: '0.2.6' }).status(), { need: 'update', installed: '0.2.6', offer: '0.2.7' });
});

test('it only runs when something is needed, and once at a time', async () => {
  let runs = 0, finish; const slow = () => { runs++; return new Promise((r) => { finish = r; }); };
  assert.match(await setup({ installed: '0.2.8', run: slow }).run(), /nothing to install/i);
  assert.match(await setup({ carries: false, run: slow }).run(), /nothing to install/i);
  assert.equal(runs, 0);
  const i = setup({ run: slow });
  assert.equal(i.busy(), false);
  const both = [i.run(), i.run()];
  assert.equal(i.busy(), true, 'the app must not quit now: Windows would stop the installer with it');
  while (!finish) await new Promise((r) => setTimeout(r, 1));
  finish(0);
  assert.deepEqual(await Promise.all(both), [null, null]);
  assert.equal(runs, 1);
  assert.equal(i.busy(), false);
});

test('a failure says so, and where the details are', async () => {
  assert.match(await setup({ run: async () => 1 }).run(), /couldn't be installed.*\/log/);
  assert.match(await setup({ installed: '0.2.6', run: async () => 1 }).run(), /couldn't be updated.*version you had.*\/log/);
  assert.match(await setup({ run: async () => { throw new Error('no such program'); } }).run(), /couldn't be installed/);
});

test('the installer gets this app’s own parts, and no shell reads a path', () => {
  const dir = WIN ? 'C:\\Program Files\\ccu & co\\server' : '/opt/ccu & co/server';
  const c = command(dir, '0.2.7', { Path: 'other', KEEP: '1', SystemRoot: 'C:\\Windows', LD_LIBRARY_PATH: '/tmp/.mount_ccu/usr/lib', APPDIR: '/tmp/.mount_ccu' });
  assert.equal(c.env.CCU_SOURCE, join(dir, wheel('0.2.7')));
  // uv takes a space for the start of a second file, and Windows user names have them.
  assert.match(c.env.UV_CONSTRAINT, /^file:\/\/\S+$/);
  assert.equal(fileURLToPath(c.env.UV_CONSTRAINT), join(dir, 'constraints.txt'));
  assert.equal(c.env.CCU_APP, '1');
  assert.equal(c.env.CCU_SETUP_ARGS, '--no-open');
  assert.equal(c.env.KEEP, '1');
  assert.deepEqual(Object.keys(c.env).filter((k) => /^path$/i.test(k)), ['PATH']);
  assert.ok(c.env.PATH.startsWith(dir) && c.env.PATH.endsWith('other'));
  assert.equal(command(dir, '0.2.7', {}).env.PATH, dir, 'an empty entry would mean the current folder');
  assert.equal('LD_LIBRARY_PATH' in c.env, false, 'an AppImage has its own libraries, which break other programs');
  assert.equal(c.args.at(-1), join(dir, WIN ? 'install.ps1' : 'install.sh'));
  assert.ok(WIN ? c.file.toLowerCase().endsWith('\\powershell.exe') && c.file.startsWith('C:\\Windows') : c.file === '/bin/bash');
  assert.equal(command(dir, '0.2.7', { CCU_SETUP_ARGS: '--port 9' }).env.CCU_SETUP_ARGS, '--port 9');
});

test('a damaged or missing program has no version', async () => {
  const file = join(mkdtempSync(join(tmpdir(), 'ccu-inst-')), 'ccu.exe');
  assert.equal(await askVersion(file), null);
  writeFileSync(file, 'not a program');
  assert.equal(await askVersion(file), null);
});

test('the real thing: it runs the script, waits for it, and keeps what it said', async () => {
  const dir = mkdtempSync(join(tmpdir(), 'ccu-inst-')), log = join(dir, 'install.log');
  writeFileSync(join(dir, wheel('0.2.7')), '');
  const script = (code) => writeFileSync(join(dir, WIN ? 'install.ps1' : 'install.sh'), WIN ? `Write-Output "from $env:CCU_SOURCE"; exit ${code}` : `echo "from $CCU_SOURCE"; exit ${code}\n`);
  const i = createInstaller({ dir, version: '0.2.7', env: process.env, log, find: () => null, ready: () => true });
  script(0); assert.equal(await i.run(), null);
  assert.match(readFileSync(log, 'utf8'), /from .*claude_computer_use-0\.2\.7/);
  script(3); assert.match(await i.run(), /couldn't be installed/);
});
