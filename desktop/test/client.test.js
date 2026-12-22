import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { once } from 'node:events';
import { createClient, backoff } from '../src/client.js';
import { answer } from '../src/proof.js';
import { say as answers, signed } from './ccu.js';

const TOKEN = 'T'.repeat(43);
async function server(t, handler, polite = true) {
  const seen = []; // everything but the greetings, unless the server isn't polite
  const srv = http.createServer((q, r) => { let b = ''; q.on('data', (c) => (b += c)); q.on('end', () => { if (polite && q.url === '/v1/hello') return say(r, ''); seen.push({ method: q.method, url: q.url, headers: q.headers, body: b, from: q.socket.remoteAddress }); q.body = b; handler(q, r); }); });
  srv.listen(0, '127.0.0.1'); await once(srv, 'listening');
  t.after(() => { srv.closeAllConnections(); srv.close(); });
  return { seen, srv, config: () => ({ port: srv.address().port, token: TOKEN }) };
}
/** What ccu does with an answer: prove that it has the token too. */
const say = (r, raw, s, head) => answers(TOKEN, r, raw, s, head);
const json = (r, o, s = 200) => say(r, JSON.stringify(o), s, { 'content-type': 'application/json' });
const until = async (fn) => { for (let i = 0; i < 200; i++) { if (fn()) return; await new Promise((r) => setTimeout(r, 10)); } throw new Error('timed out'); };

test('signs what it sends and never sends the token', async (t) => {
  const s = await server(t, (q, r) => json(r, { ok: 1 }));
  const c = createClient({ config: s.config });
  assert.deepEqual(await c.call('POST', '/v1/change', { op: 'lock' }), { status: 200, body: { ok: 1 } });
  const q = s.seen[0];
  assert.ok(!JSON.stringify(s.seen).includes(TOKEN));
  assert.ok(signed(TOKEN, q, q.body) && !signed('x'.repeat(43), q, q.body) && !signed(TOKEN, q, '{"op":"unlock"}'));
  assert.equal(q.headers.origin, undefined);
  assert.equal(q.headers.host, `127.0.0.1:${s.config().port}`);
  assert.equal(q.body, '{"op":"lock"}');
  assert.equal(q.from, '127.0.0.1');
});
test('believes only what ccu signed', async (t) => {
  let how; // a program that took ccu's port while ccu was away, before the greeting or after it
  for (const polite of [false, true]) {
    const s = await server(t, (q, r) => how(q, r), polite), c = createClient({ config: s.config });
    const raw = '{"locked":false}', nonce = (q) => q.headers['x-ccu-nonce'];
    for (const proof of [() => undefined, () => '0'.repeat(64), (q) => answer('x'.repeat(43), nonce(q), 200, raw), () => answer(TOKEN, 'f'.repeat(32), 200, raw), (q) => answer(TOKEN, nonce(q), 200, '{}'), (q) => answer(TOKEN, nonce(q), 404, raw)]) {
      how = (q, r) => { const p = proof(q); r.writeHead(200, p ? { 'x-ccu-proof': p } : {}); r.end(raw); };
      assert.deepEqual(await c.call('GET', '/v1/state'), { status: 0, body: { error: "can't reach ccu", reason: 'stranger' } });
      assert.equal((await c.patch('run_x')).body.reason, 'stranger');
    }
    if (!polite) assert.ok(s.seen.every((q) => q.url === '/v1/hello' && q.body === '')); // it never got to see a request
  }
});
test('speaks the same language as ccu', () => {
  assert.equal(answer(TOKEN, 'a'.repeat(32), 200, '{}'), 'e9cccd83c3e42d9bf3fd643981aa31d1c71a4250daf29414a58bff3b10dc0a9c');
});
test('a connection that ends after the greeting is not made again', async (t) => {
  let greeted = 0;
  const s = await server(t, (q, r) => { if (q.url === '/v1/hello') { greeted++; r.setHeader('connection', 'close'); return say(r, ''); } json(r, {}); }, false);
  const r = await createClient({ config: s.config }).call('POST', '/v1/change', { op: 'lock' });
  assert.equal(r.status, 0); assert.equal(greeted, 1);
  assert.ok(s.seen.every((q) => q.url === '/v1/hello')); // who answers the second one could be someone else
});
test('events: a stranger is not taken for ccu', async (t) => {
  const s = await server(t, (q, r) => { r.writeHead(200, { 'content-type': 'text/event-stream' }); r.write('event: ready\ndata: {}\n\nevent: changed\ndata: {}\n\n'); });
  const got = [], c = createClient({ config: s.config, onEvent: (e) => got.push(e), wait: () => 5 });
  c.start(); t.after(() => c.stop());
  await until(() => s.seen.length >= 3);
  assert.deepEqual(got, [{ type: 'connection', connected: false, reason: 'stranger' }]);
});
test('a refused path never reaches the network', async (t) => {
  const s = await server(t, (q, r) => json(r, {}));
  const r = await createClient({ config: s.config }).call('POST', '/v1/requests/x/resolve', {});
  assert.equal(r.status, 403); assert.equal(s.seen.length, 0);
});
test('does not follow redirects', async (t) => {
  const s = await server(t, (q, r) => say(r, '', 302, { location: 'http://127.0.0.1:1/' }));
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
  const s = await server(t, (q, r) => { r.writeHead(401); r.end('{"error": "no"}'); }); // ccu can't sign for a token it doesn't know
  const r = await createClient({ config: s.config }).call('GET', '/v1/state');
  assert.deepEqual([r.status, r.body.reason], [0, 'wrong_token']);
});
test('an answer that is not JSON is an error, not a crash', async (t) => {
  const s = await server(t, (q, r) => say(r, '<h1>hi'));
  const r = await createClient({ config: s.config }).call('GET', '/v1/state');
  assert.equal(r.status, 502);
});
test('events: ready connects, split chunks still parse, a drop reconnects', async (t) => {
  let n = 0;
  const s = await server(t, (q, r) => {
    n++; r.writeHead(200, { 'content-type': 'text/event-stream', 'x-ccu-proof': answer(TOKEN, q.headers['x-ccu-nonce'], 200, '') });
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
  const s = await server(t, (q, r) => say(r, bytes, 200, { 'content-type': 'text/plain' }));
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
