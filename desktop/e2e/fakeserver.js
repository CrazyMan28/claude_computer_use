// Stands in for the ccu server: just enough of docs/api.md for one launch.
import http from 'node:http';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { NONCE, PROOF, answer } from '../src/proof.js';
import { say, signed } from '../test/ccu.js';

const hook = (id, installed) => ({ id, events: id === 'check' ? ['PreToolUse'] : ['SessionStart', 'UserPromptSubmit', 'Stop'], installed, outdated: false, pending: false, last_ran: null });

export async function fakeServer(listen = true) {
  const token = 'fake-desktop-token-0123456789', seen = [], streams = new Set();
  const state = {
    me: 'desktop', computer: { id: 'pc_t', version: 'test' }, locked: false, requests: [{ id: 'req_1', kind: 'agent_start', actor: 'grok', target: 'claude', expires: Date.now() / 1000 + 500, raw: '' }], phones: [{ id: 'd', name: 'Pixel', added: 1 }], clients: {}, tools: {}, runs: [],
    hub: { enabled: true, isolated: true, reduced_protection: false, running: true, problem: null, projects: {}, limits: { runs: 2, minutes: 30, messages: 20 }, pairs: { 'grok>claude': 'ask' }, talk: {},
      agents: { claude: { kind: 'claude', label: 'Claude Code', enabled: true, can: [] }, 'codex-1': { kind: 'codex', label: 'Codex (work)', enabled: true, can: [] } }, windows: { codex: { read: 'allow', change: 'allow', run: 'ask' } } },
    windows: [{ id: 'win_1', app: 'codex', folder: 'home lab', busy: false, seen: 1, waiting: 0 }], hooks: [{ app: 'codex', label: 'Codex', found: true, file: 'hooks.json', problem: null, ours: [hook('check', false), hook('messages', false)], others: [] }],
  };
  const patch = Buffer.concat([Buffer.from('diff --git a/x b/x\r\n+caf'), Buffer.from([0xe9, 0xff, 0x0a])]);
  const changed = () => streams.forEach((s) => s.write('event: changed\ndata: {}\n\n'));
  const answers = {
    'GET /v1/state': () => state,
    'GET /v1/audit': () => ({ entries: [] }),
    'GET /v1/hooks/codex/messages': () => ({ file: 'hooks.json', entry: '"Stop": "ccu hook messages"' }),
    'POST /v1/hooks'() {
      state.hooks[0].ours[1].pending = true;
      state.requests = [{ id: 'req_2', kind: 'hook_on', actor: 'desktop', target: 'codex/messages', expires: Date.now() / 1000 + 500, raw: '' }];
      changed();
      return { status: 'awaiting_approval', id: 'req_2' };
    },
    'POST /v1/folder': (body) => ({ path: body.path, name: body.path.split('\\').at(-1), problem: null }),
    'POST /v1/stop'() { state.locked = true; state.requests = []; changed(); return { status: 'done' }; },
  };
  const srv = http.createServer(async (q, r) => {
    let body = ''; for await (const part of q) body += part;
    if (!signed(token, q, body) || q.headers.origin) { r.writeHead(401); return r.end('{}'); }
    if (q.url === '/v1/hello') return say(token, r);
    seen.push({ method: q.method, url: q.url, headers: q.headers, body });
    if (q.url === '/v1/events') { r.writeHead(200, { 'content-type': 'text/event-stream', [PROOF]: answer(token, q.headers[NONCE], 200, '') }); r.write('event: ready\ndata: {}\n\n'); streams.add(r); return; }
    if (q.url === '/v1/runs/run_1/patch') return say(token, r, patch, 200, { 'content-type': 'text/plain' });
    say(token, r, JSON.stringify(answers[`${q.method} ${q.url}`]?.(body && JSON.parse(body)) || { status: 'done' }), 200, { 'content-type': 'application/json' });
  });
  await new Promise((ok) => srv.listen(0, '127.0.0.1', ok));
  const { port } = srv.address(), home = mkdtempSync(join(tmpdir(), 'ccu-app-')), data = mkdtempSync(join(tmpdir(), 'ccu-data-'));
  writeFileSync(join(home, 'config.yaml'), `port: ${port}\ndesktop_token: ${token}\n`);
  const close = () => { srv.closeAllConnections(); srv.close(); };
  if (!listen) close();
  return { token, seen, patch, state, home, data, port, close };
}
