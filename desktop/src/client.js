// The one place that talks to ccu, always on 127.0.0.1 and with the desktop
// token. Node's http client sends no Origin header and follows no redirects.

import http from 'node:http';
import { allowed } from './allowlist.js';

const MAX_ANSWER = 16 * 1024 * 1024;
const QUIET = 60_000; // the server sends something every 25 s

export const backoff = (n) => Math.min(30_000, 1000 * 2 ** Math.min(n, 10));

export function createClient({ config, onEvent = () => {}, wait = backoff }) {
  let stream = null, timer = null, stopped = true, tries = 0, last = null;

  function open(method, path, body, headers = {}) {
    const cfg = config();
    if (cfg.error) return { error: cfg.error };
    const data = body === undefined || body === null ? null : JSON.stringify(body);
    const req = http.request({
      host: '127.0.0.1', port: cfg.port, method, path, agent: false,
      headers: {
        authorization: `Bearer ${cfg.token}`, ...headers,
        ...(data === null ? {} : { 'content-type': 'application/json', 'content-length': Buffer.byteLength(data) }),
      },
    });
    req.end(data ?? undefined);
    return { req };
  }

  const refused = () => Promise.resolve({ status: 403, body: { error: 'The app does not allow that call' } });
  const call = (method, path, body) => (allowed(method, path, body) ? send(method, path, body) : refused());
  /** A finished run's changes as {status, data}, untouched: git needs the exact bytes. */
  const patch = (run) => (typeof run === 'string' && /^[A-Za-z0-9_-]{1,80}$/.test(run) ? send('GET', `/v1/runs/${run}/patch`, null, true) : refused());

  function send(method, path, body, bytes) {
    return new Promise((done) => {
      const down = (reason) => done({ status: 0, body: { error: "can't reach ccu", reason } });
      const { req, error } = open(method, path, body);
      if (error) return down(error);
      req.setTimeout(30_000, () => req.destroy(new Error('timeout')));
      req.on('error', (e) => down(e.code === 'ECONNREFUSED' ? 'not_running' : 'no_answer'));
      req.on('response', (res) => {
        const parts = []; let size = 0;
        res.on('error', () => down('no_answer'));
        res.on('data', (c) => { size += c.length; if (size > MAX_ANSWER) req.destroy(new Error('too big')); else parts.push(c); });
        res.on('end', () => {
          if (res.statusCode === 401) return down('wrong_token');
          if (bytes && res.statusCode === 200) return done({ status: 200, data: Buffer.concat(parts) });
          const text = Buffer.concat(parts).toString('utf8');
          try { done({ status: res.statusCode, body: text ? JSON.parse(text) : {} }); } catch { done({ status: 502, body: { error: 'ccu sent an answer the app does not understand' } }); }
        });
      });
    });
  }

  function report(connected, reason) {
    const now = `${connected} ${reason}`;
    if (now === last) return;
    last = now;
    onEvent({ type: 'connection', connected, reason });
  }

  function connect() {
    if (stopped) return;
    let over = false;
    const retry = (reason) => {
      if (over || stopped) return;
      over = true; stream?.destroy(); stream = null;
      report(false, reason);
      timer = setTimeout(connect, wait(tries++));
    };
    const { req, error } = open('GET', '/v1/events', null, { accept: 'text/event-stream' });
    if (error) return retry(error);
    stream = req;
    req.setTimeout(QUIET, () => req.destroy());
    req.on('error', () => retry('not_running'));
    req.on('close', () => retry('not_running'));
    req.on('response', (res) => {
      if (res.statusCode !== 200) return retry(res.statusCode === 401 ? 'wrong_token' : 'no_answer');
      let rest = '';
      res.setEncoding('utf8');
      res.on('error', () => retry('not_running'));
      res.on('end', () => retry('not_running'));
      res.on('data', (chunk) => {
        const blocks = (rest + chunk).split(/\r?\n\r?\n/);
        rest = blocks.pop().slice(-4096);
        for (const b of blocks) {
          const name = /^event: ?(.*)$/m.exec(b)?.[1].trim();
          if (name === 'ready') { tries = 0; report(true, null); }
          if (name === 'changed') onEvent({ type: 'changed' });
        }
      });
    });
  }

  return {
    call, patch,
    start() { if (stopped) { stopped = false; connect(); } },
    retryNow() { if (!stopped && !stream) { clearTimeout(timer); tries = 0; connect(); } },
    stop() { stopped = true; clearTimeout(timer); stream?.destroy(); stream = null; },
  };
}
