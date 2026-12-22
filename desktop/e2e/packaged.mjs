// Launch the unpacked build once against the stand-in server, then close it.
import { spawn, execFileSync } from 'node:child_process';
import { fileURLToPath } from 'node:url';
import { fakeServer } from './fakeserver.js';

const s = await fakeServer(), exe = fileURLToPath(new URL('../dist/win-unpacked/ccu.exe', import.meta.url));
const child = spawn(exe, [`--user-data-dir=${s.data}`], { env: { ...process.env, CCU_HOME: s.home }, stdio: 'ignore' });
await new Promise((r) => setTimeout(r, 6000));
const title = execFileSync('powershell', ['-NoProfile', '-Command', `(Get-Process -Id ${child.pid}).MainWindowTitle`]).toString().trim();
console.log({ pid: child.pid, title, home: s.home, port: s.port, calls: s.seen.map((q) => `${q.method} ${q.url}`), origin: s.seen.some((q) => q.headers.origin) });
execFileSync('taskkill', ['/PID', String(child.pid), '/T', '/F']);
s.close();
