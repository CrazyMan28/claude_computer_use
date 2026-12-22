// Stands in for the ccu server: just enough of docs/api.md for one launch.
import http from 'node:http';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

export async function fakeServer(listen = true) {
  const token = 'fake-desktop-token-0123456789', seen = [], streams = new Set();
  const state = { me: 'desktop', computer: { id: 'pc_t', version: 'test' }, locked: false, requests: [{ id: 'req_1', kind: 'agent_start', actor: 'grok', target: 'claude', expires: Date.now() / 1000 + 500, raw: '' }], phones: [{ id: 'd', name: 'Pixel', added: 1 }], clients: {}, tools: {} };
  const patch = Buffer.concat([Buffer.from('diff --git a/x b/x\r\n+caf'), Buffer.from([0xe9, 0xff, 0x0a])]);
  const srv = http.createServer((q, r) => {
    seen.push({ method: q.method, url: q.url, headers: q.headers });
    if (q.headers.authorization !== `Bearer ${token}` || q.headers.origin) { r.writeHead(401); return r.end('{}'); }
    if (q.url === '/v1/events') { r.writeHead(200, { 'content-type': 'text/event-stream' }); r.write('event: ready\ndata: {}\n\n'); streams.add(r); return; }
    if (q.url === '/v1/stop') { state.locked = true; state.requests = []; streams.forEach((s) => s.write('event: changed\ndata: {}\n\n')); }
    if (q.url === '/v1/runs/run_1/patch') { r.writeHead(200, { 'content-type': 'text/plain' }); return r.end(patch); }
    r.writeHead(200, { 'content-type': 'application/json' });
    r.end(JSON.stringify(q.url === '/v1/state' ? state : { status: 'done' }));
  });
  await new Promise((ok) => srv.listen(0, '127.0.0.1', ok));
  const { port } = srv.address(), home = mkdtempSync(join(tmpdir(), 'ccu-app-')), data = mkdtempSync(join(tmpdir(), 'ccu-data-'));
  writeFileSync(join(home, 'config.yaml'), `port: ${port}\ndesktop_token: ${token}\n`);
  const close = () => { srv.closeAllConnections(); srv.close(); };
  if (!listen) close();
  return { token, seen, patch, state, home, data, port, close };
}
