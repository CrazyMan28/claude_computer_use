import test from 'node:test';
import assert from 'node:assert/strict';
import { allowed } from '../src/allowlist.js';

const yes = [
  ['GET', '/v1/state'], ['GET', '/v1/audit?limit=200'], ['GET', '/v1/audit'], ['GET', '/v1/requests/req_x-1'],
  ['GET', '/v1/runs/run_x/output'], ['GET', '/v1/runs/run_x/output?after=abc%3D1'], ['GET', '/v1/setup'],
  ['POST', '/v1/stop'], ['POST', '/v1/runs/run_x/stop'], ['POST', '/v1/requests/req_x/deny'],
  ['POST', '/v1/pair/start'], ['POST', '/v1/devices/dev_x/remove'], ['POST', '/v1/setup/install_codex'], ['POST', '/v1/setup/setup_claude'],
  ['POST', '/v1/setup/signin_codex:codex-1'], ['POST', '/v1/setup/signin_codex%3Acodex-1'],
  ['POST', '/v1/change', { changes: [{ op: 'hub', enabled: true }, { op: 'agent_set', name: 'claude' }] }],
  ['POST', '/v1/connect', { name: 'codex' }], ['POST', '/v1/connect', { name: 'cursor' }], ['POST', '/v1/connect', { name: 'forge', on: false }],
  ['POST', '/v1/change', { op: 'lock' }], ['POST', '/v1/remote', { on: true, minutes: 60 }],
  ['POST', '/v1/screen', { on: true, level: 'look', minutes: 5 }],
  ['POST', '/v1/remote/pairing', {}], ['POST', '/v1/remote/disconnect', {}],
  ['POST', '/v1/change', { op: 'talk_set', sender: '@grok', receiver: '@codex', mode: 'ask' }], ['POST', '/v1/change', { op: 'window_rules', app: 'codex', run: 'deny' }],
  ['GET', '/v1/hooks/claude-code/check'], ['GET', '/v1/hooks/codex/messages'], ['GET', '/v1/hooks/cursor/check'], ['POST', '/v1/hooks', { app: 'cursor', hook: 'check', on: true }],
  ['POST', '/v1/hooks', { app: 'codex', hook: 'check', on: true }], ['POST', '/v1/hooks', { app: 'claude-code', hook: 'messages', on: false }],
  ['POST', '/v1/team', { kinds: ['codex'], windows: true }], ['POST', '/v1/team', { kinds: ['codex', 'claude'], windows: true }], ['POST', '/v1/team', { kinds: ['codex'], windows: true, run_as: 'me' }], ['POST', '/v1/team', { kinds: ['codex'], windows: true, run_as: 'separate' }], ['POST', '/v1/change', { op: 'any_folder', on: true }],
];
const no = [
  ['POST', '/v1/team'], ['POST', '/v1/team', {}], ['POST', '/v1/team', { kinds: [], windows: true }], ['POST', '/v1/team', { kinds: ['forge'], windows: true }], ['POST', '/v1/team', { kinds: 'codex', windows: true }],
  ['POST', '/v1/team', { kinds: ['codex'] }], ['POST', '/v1/team', { kinds: ['codex'], windows: 1 }], ['POST', '/v1/team', { kinds: ['codex'], windows: true, run_as: 'root' }], ['POST', '/v1/team', { kinds: ['codex'], windows: true, run_as: null }], ['POST', '/v1/team', { kinds: ['codex'], run_as: 'me' }], ['POST', '/v1/team', { kinds: ['codex'], windows: true, rule: 'allow' }], ['POST', '/v1/team', { kinds: ['codex'], folder: '/x' }], ['POST', '/v1/team', { kinds: ['codex', 'codex', 'codex'], windows: true }],
  ['POST', '/v1/folder', { path: '/x' }], // only the app itself asks that, about what the owner picked
  ['POST', '/v1/requests/req_x/resolve', {}], ['POST', '/v1/pair', {}], ['POST', '/v1/login', {}], ['POST', '/v1/login/challenge', {}],
  ['POST', '/v1/signin/lookup', {}], ['GET', '/v1/events'], ['GET', '/health'], ['GET', '/mcp'], ['POST', '/v1/state'], ['DELETE', '/v1/state'],
  ['GET', '/v1/state?x=1'], ['GET', '/v1/audit?limit=1&x=2'], ['GET', '/v1/audit?limit=99999'], ['GET', '/v1/state/'], ['GET', '//evil.test/v1/state'],
  ['GET', 'http://evil.test/v1/state'], ['GET', '/v1/requests/../state'], ['GET', '/v1/requests/%2e%2e'], ['GET', '/v1/requests/a%2Fb'],
  ['GET', '/v1/requests/..'], ['GET', '/v1/state\r\nX: y'], ['GET', '/v1/state#x'], ['get', '/v1/state'], ['GET', null], [null, '/v1/state'],
  ['POST', '/v1/change', { op: 'client_add', name: 'x' }], ['POST', '/v1/change', {}], ['POST', '/v1/change'], ['POST', '/v1/change', []],
  ['POST', '/v1/change', { op: 'constructor' }], ['POST', '/v1/remote', 'on'], ['POST', '/v1/remote/other', {}], ['GET', '/v1/requests/' + 'a'.repeat(200)],
  ['POST', '/v1/change', { op: 'limits', pad: 'x'.repeat(70000) }],
  ['POST', '/v1/setup/a:b:c'], ['POST', '/v1/setup/a%2Fb'], ['POST', '/v1/setup/:'], ['POST', '/v1/devices/a:b/remove'], ['GET', '/v1/requests/a%3Ab'],
  ['POST', '/v1/change', { changes: [] }], ['POST', '/v1/change', { changes: [{ op: 'hub' }, { op: 'client_add', name: 'x' }] }], ['POST', '/v1/change', { changes: 'hub' }],
  ['POST', '/v1/change', { op: 'hub', changes: [{ op: 'client_add' }] }], ['POST', '/v1/change', { changes: Array(21).fill({ op: 'lock' }) }], ['POST', '/v1/change', { changes: [null] }],
  ['POST', '/v1/connect', { name: 'evil' }], ['POST', '/v1/connect'], ['POST', '/v1/connect', { name: 'codex', path: 'x' }], ['POST', '/v1/connect', { name: 'codex', on: 'no' }],
  ['GET', '/v1/hooks'], ['GET', '/v1/hooks/forge/check'], ['GET', '/v1/hooks/codex/other'], ['GET', '/v1/hooks/codex/check/x'], ['GET', '/v1/hooks/codex/check?x=1'], ['POST', '/v1/hooks/codex/check', {}],
  ['POST', '/v1/hooks'], ['POST', '/v1/hooks', { app: 'codex', hook: 'check' }], ['POST', '/v1/hooks', { app: 'forge', hook: 'check', on: true }], ['POST', '/v1/hooks', { app: 'codex', hook: 'x', on: true }],
  ['POST', '/v1/hooks', { app: 'codex', hook: 'check', on: 'yes' }], ['POST', '/v1/hooks', { app: 'codex', hook: 'check', on: true, entry: 'rm' }],
  // The page gets a run's changes from the app, which shows or saves them, never from the server itself.
  ['GET', '/v1/runs/run_x/patch'],
];
for (const c of yes) test(`allows ${c[0]} ${c[1]}`, () => assert.equal(allowed(...c), true));
for (const c of no) test(`refuses ${c[0]} ${JSON.stringify(c[1])?.slice(0, 50)} ${JSON.stringify(c[2])?.slice(0, 40) ?? ''}`, () => assert.equal(allowed(...c), false));
test('refuses a body that cannot be JSON', () => { const a = { op: 'lock' }; a.a = a; assert.equal(allowed('POST', '/v1/change', a), false); });
