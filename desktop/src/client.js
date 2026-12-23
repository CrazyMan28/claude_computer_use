// The one place that talks to ccu, always on 127.0.0.1. It never sends the desktop
// token, only signs with it, and believes only what is signed with it (proof.js).
// Node's http client sends no Origin header and follows no redirects.

import http from 'node:http';
import { allowed } from './allowlist.js';
import { NONCE, PROOF, answer, same, sign } from './proof.js';

const MAX_ANSWER = 16 * 1024 * 1024;
const QUIET = 60_000; // the server sends something every 25 s

export const backoff = (n) => Math.min(30_000, 1000 * 2 ** Math.min(n, 10));

/** A connection that is made once: a second one could end at someone else. */
class Line extends http.Agent {
  constructor() { super({ keepAlive: true, maxSockets: 1 }); }
  createConnection(options, done) {
    if (this.used) { done(new Error('ccu closed the connection')); return undefined; }
    this.used = true;
    return super.createConnection(options, done);
  }
}

/** One signed request: {status, raw}, or for a stream the response itself. Rejects with a `reason` unless ccu itself answered. */
function ask(line, { port, token }, method, path, data = '', stream = false) {
  return new Promise((ok, no) => {
    const mine = sign(token, method, path, data);
    const fail = (reason) => { no(Object.assign(new Error(reason), { reason })); line.destroy(); };
    const req = http.request({
      host: '127.0.0.1', port, method, path, agent: line,
      headers: { ...mine, ...(stream ? { accept: 'text/event-stream' } : {}), ...(data ? { 'content-type': 'application/json', 'content-length': Buffer.byteLength(data) } : {}) },
    });
    req.setTimeout(stream ? QUIET : 30_000, () => req.destroy(new Error('timeout')));
    req.on('error', (e) => fail(e.code === 'ECONNREFUSED' ? 'not_running' : /^HPE_/.test(e.code) ? 'stranger' : 'no_answer'));
    req.on('response', (res) => {
      const status = res.statusCode, parts = []; let size = 0;
      const give = (raw, result) => {
        if (same(res.headers[PROOF], answer(token, mine[NONCE], status, raw))) ok(result); else fail(status === 401 ? 'wrong_token' : 'stranger');
      };
      res.on('error', () => fail('no_answer'));
      if (stream && status === 200) return give('', res); // it never ends, so ccu signs its start
      res.on('data', (c) => { size += c.length; if (size > MAX_ANSWER) fail('no_answer'); else parts.push(c); });
      res.on('end', () => { const raw = Buffer.concat(parts); give(raw, { status, raw }); });
    });
    req.end(data || undefined);
  });
}

/** Says hello first, so that a stranger doesn't get to see the request. */
async function speak(line, cfg, ...request) {
  if (cfg.error) throw Object.assign(new Error(cfg.error), { reason: cfg.error });
  await ask(line, cfg, 'POST', '/v1/hello');
  return ask(line, cfg, ...request);
}

export function createClient({ config, onEvent = () => {}, wait = backoff }) {
  let stream = null, timer = null, stopped = true, tries = 0, last = null;

  const refused = () => Promise.resolve({ status: 403, body: { error: 'The app does not allow that call' } });
  const call = (method, path, body) => (allowed(method, path, body) ? send(method, path, body) : refused());
  /** A finished run's changes as {status, data}, untouched: git needs the exact bytes. */
  const patch = (run) => (typeof run === 'string' && /^[A-Za-z0-9_-]{1,80}$/.test(run) ? send('GET', `/v1/runs/${run}/patch`, null, true) : refused());

  /** What ccu says about a folder that the owner picked. The page can't ask this itself. */
  const folder = (path) => send('POST', '/v1/folder', { path });

  async function send(method, path, body, bytes) {
    const line = new Line();
    try {
      const { status, raw } = await speak(line, config(), method, path, body === undefined || body === null ? '' : JSON.stringify(body));
      if (bytes && status === 200) return { status, data: raw };
      try { return { status, body: raw.length ? JSON.parse(raw.toString('utf8')) : {} }; } catch { return { status: 502, body: { error: 'ccu sent an answer the app does not understand' } }; }
    } catch (e) {
      return { status: 0, body: { error: "can't reach ccu", reason: e.reason ?? 'no_answer' } };
    } finally { line.destroy(); }
  }

  function report(connected, reason) {
    const now = `${connected} ${reason}`;
    if (now === last) return;
    last = now;
    onEvent({ type: 'connection', connected, reason });
  }

  async function connect() {
    if (stopped) return;
    const line = stream = new Line();
    const retry = (reason) => {
      if (stream !== line) return; // stopped, or already on its way
      stream = null; line.destroy();
      report(false, reason);
      timer = setTimeout(connect, wait(tries++));
    };
    try {
      const res = await speak(line, config(), 'GET', '/v1/events', '', true);
      if (stream !== line) return;
      if (res.statusCode !== 200) return retry('no_answer');
      let rest = '';
      res.setEncoding('utf8');
      res.on('close', () => retry('not_running'));
      res.on('data', (chunk) => {
        const blocks = (rest + chunk).split(/\r?\n\r?\n/);
        rest = blocks.pop().slice(-4096);
        for (const b of blocks) {
          const name = /^event: ?(.*)$/m.exec(b)?.[1].trim();
          if (name === 'ready') { tries = 0; report(true, null); }
          if (name === 'changed') onEvent({ type: 'changed' });
        }
      });
    } catch (e) { retry(e.reason ?? 'no_answer'); }
  }

  return {
    call, patch, folder,
    start() { if (stopped) { stopped = false; connect(); } },
    retryNow() { if (!stopped && !stream) { clearTimeout(timer); tries = 0; connect(); } },
    stop() { stopped = true; clearTimeout(timer); stream?.destroy(); stream = null; },
  };
}
