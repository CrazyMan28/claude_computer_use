// Serves ui/ for the tests and the dev page: node e2e/serve.js 8899
import http from 'node:http';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { extname, join, normalize, sep } from 'node:path';

const root = fileURLToPath(new URL('../../ui/', import.meta.url));
const types = { '.html': 'text/html', '.css': 'text/css', '.js': 'text/javascript', '.woff2': 'font/woff2', '.svg': 'image/svg+xml' };
http.createServer(async (q, r) => {
  const file = normalize(join(root, decodeURIComponent(new URL(q.url, 'http://x').pathname)));
  try {
    if (!file.startsWith(root.endsWith(sep) ? root : root + sep)) throw new Error('outside');
    const data = await readFile(file);
    r.writeHead(200, { 'content-type': types[extname(file)] || 'application/octet-stream', 'cache-control': 'no-store' });
    r.end(data);
  } catch { r.writeHead(404); r.end(); }
}).listen(Number(process.argv[2] || 8899), '127.0.0.1');
