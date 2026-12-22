// app://ccu/<path> -> a file inside the bundled ui folder, or null.

import { join } from 'node:path';

const TYPES = {
  html: 'text/html; charset=utf-8', css: 'text/css; charset=utf-8', js: 'text/javascript; charset=utf-8',
  svg: 'image/svg+xml', png: 'image/png', woff2: 'font/woff2',
};
const PART = /^[A-Za-z0-9_-][A-Za-z0-9_.-]*$/; // no dot files, no "..", no separators, no drive letters
const NEVER = new Set(['dev-host.js', 'dev.html', 'test']);

export function uiFile(root, url) {
  let u, path;
  try { u = new URL(url); path = decodeURIComponent(u.pathname); } catch { return null; }
  if (u.protocol !== 'app:' || u.host !== 'ccu') return null;
  const parts = (path === '/' || path === '' ? '/index.html' : path).slice(1).split('/');
  const type = TYPES[parts.at(-1).split('.').pop()];
  if (!type || NEVER.has(parts[0]) || !parts.every((p) => PART.test(p))) return null;
  return { path: join(root, ...parts), type };
}
