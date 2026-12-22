// ccu itself travels inside this app. This puts it on the computer, or updates an older one.

import { execFile, spawn } from 'node:child_process';
import { closeSync, existsSync, openSync } from 'node:fs';
import { delimiter, join } from 'node:path';
import { pathToFileURL } from 'node:url';

const WIN = process.platform === 'win32';
const wheel = (dir, version) => join(dir, `claude_computer_use-${version}-py3-none-any.whl`);
const parts = (v) => /^(\d+)\.(\d+)\.(\d+)$/.exec(v ?? '')?.slice(1).map(Number);

/** Whether version `a` came before `b`. Anything that isn't a plain version is never older. */
export function older(a, b) {
  const x = parts(a), y = parts(b), i = x && y ? [0, 1, 2].find((n) => x[n] !== y[n]) : undefined;
  return i !== undefined && x[i] < y[i];
}

/** The installer that comes with the app, as fixed arguments for a program Windows or Linux brings. */
export function command(dir, version, from) {
  const env = { ...from }, path = Object.entries(env).find(([k]) => /^path$/i.test(k))?.[1] ?? '';
  for (const k of Object.keys(env)) if (/^path$/i.test(k)) delete env[k];
  // An AppImage brings its own libraries, which break other programs.
  if (env.APPDIR) { delete env.LD_LIBRARY_PATH; delete env.GSETTINGS_SCHEMA_DIR; }
  Object.assign(env, {
    PATH: [dir, path].filter(Boolean).join(delimiter), CCU_APP: '1', CCU_SOURCE: wheel(dir, version),
    UV_CONSTRAINT: pathToFileURL(join(dir, 'constraints.txt')).href, // uv splits a plain path at its spaces
    CCU_SETUP_ARGS: from.CCU_SETUP_ARGS ?? '--no-open',
  });
  return WIN
    ? { file: join(from.SystemRoot || from.SYSTEMROOT || 'C:\\Windows', 'System32', 'WindowsPowerShell', 'v1.0', 'powershell.exe'), args: ['-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', join(dir, 'install.ps1')], env }
    : { file: '/bin/bash', args: [join(dir, 'install.sh')], env };
}

/** Runs it to its end, and keeps what it said in `log`. Resolves to its exit code. */
function runToEnd({ file, args, env }, log) {
  return new Promise((done, fail) => {
    const out = openSync(log, 'w');
    const child = spawn(file, args, { env, shell: false, windowsHide: true, stdio: ['ignore', out, out] });
    closeSync(out);
    child.on('error', fail);
    child.on('exit', done);
  });
}

/** What the installed ccu says its version is, or null. Windows throws at once for a damaged program. */
export function askVersion(file) {
  return new Promise((done) => {
    execFile(file, ['--version'], { shell: false, windowsHide: true, timeout: 20_000 }, (e, out) => done(e ? null : /^ccu (\S+)/m.exec(out)?.[1] ?? null));
  }).catch(() => null);
}

/** `ready`: whether ccu was ever set up here. An install that was cut off leaves a ccu that never was. */
export function createInstaller({ dir, version, env, log, find, ready, exists = existsSync, ask = askVersion, run = runToEnd }) {
  let busy = null;

  async function status() {
    const offer = dir && exists(wheel(dir, version)) ? version : null, file = find(), installed = file ? await ask(file) : null;
    const need = !file || !ready() ? 'install' : !installed ? 'repair' : older(installed, offer) ? 'update' : null;
    return { need: offer && need, installed, offer };
  }
  async function start() {
    const { need } = await status();
    if (!need) return 'There is nothing to install.';
    const code = await run(command(dir, version, env), log).catch(() => null);
    if (code === 0) return null;
    return `${need === 'update' ? "ccu couldn't be updated. The version you had should be running again." : `ccu couldn't be ${need}ed. Check the internet connection and try again.`} The details are in ${log}`;
  }
  /** Resolves to null or what went wrong. Asking twice still runs it once. */
  return { status, busy: () => busy !== null, run: () => (busy ??= start().finally(() => { busy = null; })) };
}
