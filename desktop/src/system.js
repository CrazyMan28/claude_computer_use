// Finding and starting the installed ccu, and starting this app at login.

import { spawn } from 'node:child_process';
import { delimiter, isAbsolute, join } from 'node:path';
import { mkdirSync, rmSync, writeFileSync } from 'node:fs';

export function findCcu(env, home, exists) {
  const name = process.platform === 'win32' ? 'ccu.exe' : 'ccu';
  const dirs = [join(home, '.local', 'bin'), ...(env.PATH || env.Path || '').split(delimiter)];
  return dirs.filter(isAbsolute).map((d) => join(d, name)).find(exists) ?? null;
}

/** Run `ccu start`: fixed arguments, no shell. Resolves to null or what went wrong. */
export function startCcu(file) {
  return new Promise((done) => {
    const child = spawn(file, ['start'], { shell: false, windowsHide: true, stdio: 'ignore' });
    const timer = setTimeout(() => done('ccu is taking a long time to start. Run "ccu doctor" to see why.'), 40_000);
    const end = (problem) => { clearTimeout(timer); done(problem); };
    child.on('error', () => end("ccu couldn't be started. Run \"ccu doctor\" to see why."));
    child.on('exit', (code) => end(code === 0 ? null : 'ccu did not start. Run "ccu doctor" to see why.'));
  });
}

/** The page that `ccu` wants open: ccu-desktop --page=phones. A plain word, or nothing. */
export const pageOf = (argv) => (argv || []).map((a) => /^--page=([a-z]{1,20})$/.exec(a)?.[1]).find(Boolean) ?? null;

/** `ccu isolate`: Windows asks the owner itself, and signing in happens in the window that ccu opens. Fixed arguments,
 * no shell. Resolves to null or what went wrong. It has no time limit, because a person is at the other end. */
export function separate(file, agent, before = []) {
  return new Promise((done) => {
    const child = spawn(file, [...before, 'isolate', ...(agent ? ['--sign-in', agent] : [])], { shell: false, windowsHide: true, stdio: ['ignore', 'ignore', 'pipe'] });
    let said = '';
    child.stderr.on('data', (d) => { said = (said + d).slice(-2000); });
    child.on('error', () => done("ccu couldn't be started. Run \"ccu doctor\" to see why."));
    child.on('close', (code) => {
      const why = /^ccu: (.+)$/m.exec(said)?.[1].trim();
      done(code === 0 ? null : why ? why[0].toUpperCase() + why.slice(1) : "It didn't finish. The window that opened said why. Try again.");
    });
  });
}

export function desktopEntry(exe) {
  const quoted = exe.replace(/["`$\\]/g, '\\$&').replace(/\\/g, '\\\\').replace(/%/g, '%%');
  return `[Desktop Entry]\nType=Application\nName=ccu\nComment=Control panel for your AI agents\nExec="${quoted}" --hidden\nTerminal=false\n`;
}

/** Start at login: Electron does it on Windows, Linux wants an autostart file. */
export function loginItem(app, env, home, exists) {
  const file = join(env.XDG_CONFIG_HOME || join(home, '.config'), 'autostart', 'ccu.desktop');
  if (process.platform !== 'linux') {
    const args = ['--hidden'];
    return {
      get: () => app.getLoginItemSettings({ args }).openAtLogin,
      set: (on) => app.setLoginItemSettings({ openAtLogin: on, args }),
    };
  }
  return {
    get: () => exists(file),
    set(on) {
      if (!on) return rmSync(file, { force: true });
      mkdirSync(join(file, '..'), { recursive: true });
      writeFileSync(file, desktopEntry(env.APPIMAGE || process.execPath));
    },
  };
}
