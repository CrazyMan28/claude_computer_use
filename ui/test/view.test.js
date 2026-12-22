import test from 'node:test';
import assert from 'node:assert/strict';
import * as v from '../js/view.js';

const raw = (o) => Buffer.from(JSON.stringify(o)).toString('base64');
const base = () => ({
  me: 'desktop', locked: false, requests: [], phones: [],
  clients: { grok: { enabled: true, tiers: { read: 'ask', control: 'ask', dangerous: 'deny' }, tools: { type_text: 'deny' } } },
  tools: { type_text: 'control', screen_ocr: 'read', app_launch: 'dangerous' },
  hub: { enabled: true, running: true, agents: { claude: { label: 'Claude Code', enabled: true, can: ['Edit files'] }, 'codex-1': { label: 'Codex (work)', enabled: false } },
    projects: {}, pairs: { 'grok>claude': 'ask', 'claude>codex-1': 'allow' }, limits: { runs: 2, minutes: 30 } },
  runs: [], remote: { on: false }, screen: { on: false },
});

test('visible shows hidden and direction-changing characters', () => {
  assert.equal(v.visible('a\u202Eb'), 'a[U+202E]b');
  assert.equal(v.visible('x\u200By\u0000z\u2066'), 'x[U+200B]y[U+0000]z[U+2066]');
  assert.equal(v.visible('\u001b[31mred'), '[U+001B][31mred');
  assert.equal(v.visible('line\n\ttab é 漢 😀'), 'line\n\ttab é 漢 😀');
  assert.equal(v.visible(null), '');
  assert.equal(v.visible({ a: 1 }), '{"a":1}');
});

test('names come from the hub, then known names, then the id made safe', () => {
  const s = v.normalize(base());
  assert.equal(v.nameOf(s, 'codex-1'), 'Codex (work)');
  assert.equal(v.nameOf(s, 'grok'), 'Grok');
  assert.equal(v.nameOf(s, 'desktop'), 'This desktop app');
  assert.equal(v.nameOf(s, 'x\u202Ey'), 'x[U+202E]y');
  assert.equal(v.nameOf(s, '__proto__'), '__proto__');
  assert.equal(v.nameOf(s, 'constructor'), 'constructor');
  assert.ok(v.nameOf(s, 'z'.repeat(500)).length <= 61);
});

test('normalize survives a server that has no hub, remote or screen yet', () => {
  const s = v.normalize({ me: 'desktop', locked: true });
  assert.equal(s.hub, null);
  assert.equal(s.remote, null);
  assert.equal(s.screen, null);
  assert.deepEqual(s.requests, []);
  assert.deepEqual(v.callers(s), ['grok']);
  assert.deepEqual(v.targets(s), []);
  assert.equal(v.normalize(null).locked, false);
});

test('request titles say who wants what', () => {
  const s = v.normalize(base());
  const t = (kind, actor, target) => v.requestTitle(s, { kind, actor, target });
  assert.equal(t('agent_start', 'grok', 'claude'), 'Grok wants to start Claude Code');
  assert.equal(t('agent_send', 'claude', 'codex-1'), 'Claude Code wants to text Codex (work)');
  assert.equal(t('tool', 'grok', 'type_text'), 'Grok wants to use type_text');
  assert.equal(t('remote_on', 'desktop', 'remote'), 'Turn on remote access for Grok');
  assert.equal(t('screen_on', 'desktop', 'screen'), 'Turn on screen control for Grok');
  assert.equal(t('grok_sign_in', 'grok', 'x'), 'Grok wants to sign in');
  assert.equal(t('change', 'desktop', 'unlock'), 'Let agents work again');
  assert.equal(t('change', 'desktop', 'pair_set'), 'Change who may start whom');
  assert.equal(t('brand_new', 'grok', 'claude'), 'Grok asks for brand_new');
});

test('request preview decodes utf-8 and gives up quietly on junk', () => {
  assert.deepEqual(v.preview({ raw: raw({ project: 'music-app', message: 'Fix é' }) }), { project: 'music-app', message: 'Fix é' });
  assert.equal(v.preview({ raw: '%%%' }), null);
  assert.equal(v.preview({ raw: raw([1]) }), null);
  assert.equal(v.preview({}), null);
  assert.deepEqual(v.preview({ raw: raw({ message: { a: 1 }, project: null }) }), { project: '', message: '' });
});

test('time words', () => {
  assert.equal(v.minutes(60), '1 hour');
  assert.equal(v.minutes(480), '8 hours');
  assert.equal(v.minutes(90), '1 hour 30 minutes');
  assert.equal(v.minutes(1), '1 minute');
  assert.equal(v.minutes(15), '15 minutes');
  assert.equal(v.timeLeft(1000, 940), '1 min left');
  assert.equal(v.timeLeft(1000, 955), '45 s left');
  assert.equal(v.timeLeft(1000, 400), '10 min left');
  assert.equal(v.timeLeft(9000, 0), '2 h 30 min left');
  assert.equal(v.timeLeft(1000, 1001), 'Expired');
  assert.equal(v.timeLeft(null, 5), '');
  assert.equal(v.toSeconds('2027-01-20T00:00:00+00:00'), 1800403200);
  assert.equal(v.toSeconds(12.5), 12.5);
  assert.equal(v.toSeconds('junk'), null);
});

test('callers and targets for the signal board', () => {
  const s = v.normalize(base());
  assert.deepEqual(v.callers(s), ['grok', 'claude', 'codex-1']);
  assert.deepEqual(v.targets(s), ['claude', 'codex-1']);
  assert.equal(v.pairMode(s, 'grok', 'claude'), 'ask');
  assert.equal(v.pairMode(s, 'codex-1', 'claude'), 'off');
  s.hub.pairs['codex-1>claude'] = 'surprise';
  assert.equal(v.pairMode(s, 'codex-1', 'claude'), 'off');
});

test('tool rules: deny reads as off, and a tool falls back to its group', () => {
  const s = v.normalize(base());
  assert.equal(v.tierMode(s.clients.grok, 'dangerous'), 'off');
  assert.equal(v.tierMode(s.clients.grok, 'read'), 'ask');
  assert.equal(v.toolMode(s.clients.grok, 'type_text'), 'off');
  assert.equal(v.toolMode(s.clients.grok, 'screen_ocr'), 'default');
  assert.equal(v.toRule('off'), 'deny');
  assert.equal(v.toRule('default'), 'default');
  assert.deepEqual(v.toolsByTier(s), { read: ['screen_ocr'], control: ['type_text'], dangerous: ['app_launch'] });
});

test('an unknown tool group counts as the riskiest one', () => {
  const s = v.normalize({ tools: { odd: 'new_tier' } });
  assert.deepEqual(v.toolsByTier(s).dangerous, ['odd']);
});

test('a switch never reads as on while it is only asked for', () => {
  assert.deepEqual(v.switchView({ on: false, pending: { id: 'r' } }), { on: false, waiting: true, disabled: true });
  assert.deepEqual(v.switchView({ on: true }), { on: true, waiting: false, disabled: false });
  // Blocked means it can't be turned on, but it can always be turned off.
  assert.equal(v.switchView({ on: false, blocked: 'why' }).disabled, true);
  assert.equal(v.switchView({ on: true, blocked: 'why' }).disabled, false);
  assert.equal(v.switchView({ on: true, offline: true }).disabled, true);
  assert.equal(v.switchView({ on: true, busy: true }).disabled, true);
});

test('runs split into now and finished, newest first', () => {
  const r = v.splitRuns([{ id: 'a', status: 'done', started: 1 }, { id: 'b', status: 'working', started: 2 }, { id: 'c', status: 'stopped', started: 3 }, { id: 'd', status: 'waiting', started: 4 }]);
  assert.deepEqual(r.now.map((x) => x.id), ['d', 'b']);
  assert.deepEqual(r.finished.map((x) => x.id), ['c', 'a']);
});

test('the log filter matches names, tools and outcome', () => {
  const s = v.normalize(base());
  const e = [{ client: 'grok', tool: 'type_text', outcome: 'denied', reason: 'rule' }, { client: 'claude', tool: 'screen_ocr', outcome: 'allowed' }];
  assert.equal(v.filterLog(s, e, 'claude code', 'all').length, 1);
  assert.equal(v.filterLog(s, e, '', 'refused').length, 1);
  assert.equal(v.filterLog(s, e, 'TYPE', 'all').length, 1);
  assert.equal(v.filterLog(s, e, 'type', 'allowed').length, 0);
});

test('pairing link carries every field, escaped', () => {
  const l = v.pairLink({ host: '100.1.2.3', port: 8834, fingerprint: 'ab', code: 'a&b', computer: 'pc_x' });
  assert.equal(l, 'ccu://pair?h=100.1.2.3&p=8834&f=ab&c=a%26b&i=pc_x');
});

test('the log uses plain words for what ccu itself does', () => {
  assert.deepEqual(v.logWords({ tool: 'agent_start', outcome: 'awaiting_approval' }), { action: 'Start an agent', known: true, outcome: 'waiting' });
  assert.deepEqual(v.logWords({ tool: 'type_text', outcome: 'allowed' }), { action: 'type_text', known: false, outcome: 'allowed' });
  assert.deepEqual(v.logWords({ tool: 'constructor', outcome: 'voided' }), { action: 'constructor', known: false, outcome: 'cancelled' });
});
