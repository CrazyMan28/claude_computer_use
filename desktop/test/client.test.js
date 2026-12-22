import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { once } from 'node:events';
import { createClient, backoff } from '../src/client.js';

const TOKEN = 'T'.repeat(43);
async function server(t, handler) {
  const seen = [];
  const srv = http.createServer((q, r) => { let b = ''; q.on('data', (c) => (b += c)); q.on('end', () => { seen.push({ method: q.method, url: q.url, headers: q.headers, body: b, from: q.socket.remoteAddress }); handler(q, r); }); });
  srv.listen(0, '127.0.0.1'); await once(srv, 'listening');
  t.after(() => { srv.closeAllConnections(); srv.close(); });
  return { seen, srv, config: () => ({ port: srv.address().port, token: TOKEN }) };
}
const json = (r, o, s = 200) => { r.writeHead(s, { 'content-type': 'application/json' }); r.end(JSON.stringify(o)); };
const until = async (fn) => { for (let i = 0; i < 200; i++) { if (fn()) return; await new Promise((r) => setTimeout(r, 10)); } throw new Error('timed out'); };

test('sends the token, no Origin, to 127.0.0.1', async (t) => {
  const s = await server(t, (q, r) => json(r, { ok: 1 }));
  const c = createClient({ config: s.config });
  assert.deepEqual(await c.call('POST', '/v1/change', { op: 'lock' }), { status: 200, body: { ok: 1 } });
  const q = s.seen[0];
  assert.equal(q.headers.authorization, `Bearer ${TOKEN}`);
  assert.equal(q.headers.origin, undefined);
  assert.equal(q.headers.host, `127.0.0.1:${s.config().port}`);
  assert.equal(q.body, '{"op":"lock"}');
  assert.equal(q.from, '127.0.0.1');
});
test('a refused path never reaches the network', async (t) => {
  const s = await server(t, (q, r) => json(r, {}));
  const r = await createClient({ config: s.config }).call('POST', '/v1/requests/x/resolve', {});
  assert.equal(r.status, 403); assert.equal(s.seen.length, 0);
});
test('does not follow redirects', async (t) => {
  const s = await server(t, (q, r) => { r.writeHead(302, { location: 'http://127.0.0.1:1/' }); r.end(); });
  assert.equal((await createClient({ config: s.config }).call('GET', '/v1/state')).status, 302);
  assert.equal(s.seen.length, 1);
});
test('nothing listening reads as not running', async () => {
  const srv = http.createServer(); srv.listen(0, '127.0.0.1'); await once(srv, 'listening');
  const { port } = srv.address(); srv.close(); await once(srv, 'close');
  const r = await createClient({ config: () => ({ port, token: TOKEN }) }).call('GET', '/v1/state');
  assert.equal(r.status, 0); assert.equal(r.body.reason, 'not_running');
});
test('missing config reads as its own reason', async () => {
  const r = await createClient({ config: () => ({ error: 'no_config' }) }).call('GET', '/v1/state');
  assert.deepEqual([r.status, r.body.reason], [0, 'no_config']);
});
test('a wrong token is named', async (t) => {
  const s = await server(t, (q, r) => json(r, { error: 'no' }, 401));
  const r = await createClient({ config: s.config }).call('GET', '/v1/state');
  assert.deepEqual([r.status, r.body.reason], [0, 'wrong_token']);
});
test('an answer that is not JSON is an error, not a crash', async (t) => {
  const s = await server(t, (q, r) => r.end('<h1>hi'));
  const r = await createClient({ config: s.config }).call('GET', '/v1/state');
  assert.equal(r.status, 502);
});
test('events: ready connects, split chunks still parse, a drop reconnects', async (t) => {
  let n = 0;
  const s = await server(t, (q, r) => {
    n++; r.writeHead(200, { 'content-type': 'text/event-stream' });
    r.write('event: ready\ndata: {}\n\n'); r.write('event: chan'); setTimeout(() => { r.write('ged\ndata: {}\n\n'); setTimeout(() => r.destroy(), 20); }, 20);
  });
  const got = [];
  const c = createClient({ config: s.config, onEvent: (e) => got.push(e), wait: () => 5 });
  c.start(); t.after(() => c.stop());
  await until(() => n >= 2 && got.filter((e) => e.type === 'connection' && e.connected).length >= 2);
  assert.deepEqual(got.slice(0, 3), [{ type: 'connection', connected: true, reason: null }, { type: 'changed' }, { type: 'connection', connected: false, reason: 'not_running' }]);
  assert.equal(s.seen[0].headers.origin, undefined);
});
test('events: the same failure is reported once', async (t) => {
  const got = []; let tries = 0;
  const c = createClient({ config: () => { tries++; return { error: 'no_config' }; }, onEvent: (e) => got.push(e), wait: () => 2 });
  c.start(); t.after(() => c.stop());
  await until(() => tries > 5);
  assert.deepEqual(got, [{ type: 'connection', connected: false, reason: 'no_config' }]);
});
test('backoff grows and stops at 30 seconds', () => {
  assert.deepEqual([0, 1, 2, 3, 4, 5, 50].map(backoff), [1000, 2000, 4000, 8000, 16000, 30000, 30000]);
});

test("a run's changes come back byte for byte, only for a plain run id", async (t) => {
  const bytes = Buffer.concat([Buffer.from('diff --git a/x b/x\n+caf'), Buffer.from([0xe9, 0x0d, 0x0a, 0xff, 0x00])]);
  const s = await server(t, (q, r) => { r.writeHead(200, { 'content-type': 'text/plain' }); r.end(bytes); });
  const c = createClient({ config: s.config });
  const got = await c.patch('run_a-1');
  assert.equal(got.status, 200); assert.ok(bytes.equals(got.data));
  assert.equal(s.seen[0].url, '/v1/runs/run_a-1/patch');
  for (const bad of ['../state', 'a/b', '', null, 'a%2Fb', 'x'.repeat(100)]) assert.equal((await c.patch(bad)).status, 403);
  assert.equal(s.seen.length, 1);
});
test("a run's changes that can't be read say why", async (t) => {
  const s = await server(t, (q, r) => json(r, { error: 'no such run' }, 404));
  assert.deepEqual(await createClient({ config: s.config }).patch('run_x'), { status: 404, body: { error: 'no such run' } });
});
