import test from 'node:test';
import assert from 'node:assert/strict';
import * as v from '../js/view.js';

const raw = (o) => Buffer.from(JSON.stringify(o)).toString('base64');
const base = () => ({
  me: 'desktop', locked: false, requests: [], phones: [],
  clients: { grok: { enabled: true, tiers: { read: 'ask', control: 'ask', dangerous: 'deny' }, tools: { type_text: 'deny' } }, 'claude-code': { enabled: true, tiers: { read: 'allow', control: 'allow', dangerous: 'ask' }, tools: {} } },
  tools: { type_text: 'control', screen_ocr: 'read', app_launch: 'dangerous' },
  hub: { enabled: true, running: true, agents: { claude: { kind: 'claude', label: 'Claude Code', enabled: true, can: ['Edit files'] }, 'codex-1': { kind: 'codex', label: 'Codex (work)', enabled: false } },
    projects: {}, pairs: { 'grok>claude': 'ask', 'claude-code>codex-1': 'allow' }, limits: { runs: 2, minutes: 30 } },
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
  assert.equal(t('agent_send', 'claude-code', 'codex-1'), 'Claude Code wants to text Codex (work)');
  assert.equal(t('tool', 'grok', 'type_text'), 'Grok wants to type text');
  assert.equal(t('tool', 'grok', 'desktop_screenshot'), 'Grok wants to take a screenshot');
  assert.equal(t('tool', 'grok', 'odd_new_tool'), 'Grok wants to use the tool odd_new_tool');
  assert.equal(t('tool', 'grok', 'constructor'), 'Grok wants to use the tool constructor');
  assert.equal(t('remote_on', 'desktop', 'remote'), 'Turn on remote access for Grok');
  assert.equal(t('screen_on', 'desktop', 'screen'), 'Turn on screen control for Grok');
  assert.equal(t('grok_sign_in', 'internet', 'Grok'), 'Someone on the internet wants to sign in as Grok');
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
  // Callers are who connects to ccu. Targets are the agents ccu starts. They only look alike.
  assert.deepEqual(v.callers(s), ['grok', 'claude-code']);
  assert.deepEqual(v.targets(s), ['claude', 'codex-1']);
  assert.equal(v.pairMode(s, 'grok', 'claude'), 'ask');
  assert.equal(v.pairMode(s, 'claude-code', 'codex-1'), 'allow');
  s.hub.pairs['claude-code>claude'] = 'surprise';
  assert.equal(v.pairMode(s, 'claude-code', 'claude'), 'off');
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
  const e = [{ client: 'grok', tool: 'type_text', outcome: 'denied', reason: 'rule' }, { client: 'claude-code', tool: 'screen_ocr', outcome: 'allowed' }];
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

test('a caller that is no longer connected still shows while it has rights', () => {
  const s = v.normalize(base());
  s.hub.pairs['claude>codex-1'] = 'allow'; s.hub.pairs['old>claude'] = 'off';
  assert.deepEqual(v.callers(s), ['grok', 'claude-code', 'claude']);
  assert.equal(v.whoName(s, 'claude'), 'claude (not connected)');
  assert.equal(v.whoName(s, 'claude-code'), 'Claude Code');
  assert.equal(v.whoName(s, 'internet'), 'Someone on the internet');
  assert.equal(v.whoName(v.normalize({ phones: [{ id: 'dev_a', name: 'Pixel' }] }), 'dev_a'), 'Pixel');
});

test('expired requests are not waiting', () => {
  const s = v.normalize({ requests: [{ id: 'a', expires: 100 }, { id: 'b', expires: 200 }, { id: 'c' }] });
  assert.deepEqual(v.waitingNow(s, 100).map((r) => r.id), ['b', 'c']);
});

test('real run statuses: asked for is live, denied never started, waiting is about the other agent', () => {
  const s = v.normalize(base()), run = (status, more) => ({ caller: 'claude-code', target: 'codex-1', status, ...more });
  assert.equal(v.isLive(run('awaiting_approval')), true);
  assert.equal(v.isLive(run('denied')), false);
  assert.equal(v.runWord(s, run('awaiting_approval')), 'Needs your OK');
  assert.equal(v.runWord(s, run('denied')), 'Not started');
  assert.equal(v.runWord(s, run('waiting')), 'Waiting for Claude Code');
  assert.equal(v.runWord(s, run('working')), 'Working');
  assert.equal(v.runWord(s, run('new_status')), 'new_status');
  const r = v.splitRuns([run('done', { id: 'a', started: 5 }), run('awaiting_approval', { id: 'b', started: null }), run('working', { id: 'c', started: 3 })]);
  assert.deepEqual(r.now.map((x) => x.id), ['b', 'c']);
  assert.deepEqual(r.finished.map((x) => x.id), ['a']);
});

test('a new agent gets the first free name', () => {
  const s = v.normalize(base());
  assert.deepEqual(v.newAgent(s, 'codex'), { name: 'codex-2', label: 'Codex 2' });
  assert.deepEqual(v.newAgent(s, 'forge'), { name: 'forge', label: 'Forge' });
  assert.deepEqual(v.kindsToAdd(s), ['codex', 'forge']);
  assert.deepEqual(v.newAgent(v.normalize({ hub: { agents: {} } }), 'codex'), { name: 'codex-1', label: 'Codex' });
  assert.deepEqual(v.newAgent(v.normalize({ hub: { agents: {} } }), 'claude'), { name: 'claude', label: 'Claude Code' });
});

test('adding an agent is one list of changes: the hub, the agent, and who may start it', () => {
  const s = v.normalize({ clients: { 'claude-code': {} }, hub: { enabled: false, agents: {} } });
  assert.deepEqual(v.addAgent(s, { kind: 'codex', label: ' Codex (work) ', modes: { 'claude-code': 'ask', grok: 'off' } }), [
    { op: 'hub', enabled: true },
    { op: 'agent_set', name: 'codex-1', kind: 'codex', label: 'Codex (work)', enabled: true },
    { op: 'pair_set', caller: 'claude-code', target: 'codex-1', mode: 'ask' },
  ]);
  s.hub.enabled = true;
  assert.equal(v.addAgent(s, { kind: 'claude', label: '', modes: {} })[0].label, 'Claude Code');
});

test('removing an agent also takes back who may start it', () => {
  const s = v.normalize(base());
  assert.deepEqual(v.removeAgent(s, 'codex-1'), [{ op: 'pair_set', caller: 'claude-code', target: 'codex-1', mode: 'off' }, { op: 'agent_remove', name: 'codex-1' }]);
});

test('waiting changes mark the controls they belong to, even after a reload', () => {
  const s = v.normalize({ ...base(), requests: [
    { id: 'r1', kind: 'change', target: 'pair_set', op: { op: 'pair_set', caller: 'claude-code', target: 'claude', mode: 'ask' } },
    { id: 'r2', kind: 'change', target: 'changes', changes: [{ op: 'hub', enabled: true }, { op: 'agent_set', name: 'codex-9', kind: 'codex' }, { op: 'project_set', name: 'new' }] },
    { id: 'r3', kind: 'change', target: 'client_rules', op: { op: 'client_rules', name: 'grok', tiers: { read: 'allow' }, tools: { type_text: 'default' }, enabled: true } },
    { id: 'r4', kind: 'remote_on' }, { id: 'r5', kind: 'screen_on' }, { id: 'r6', kind: 'change', target: 'unlock' },
    { id: 'r7', kind: 'change', target: 'client_add', op: { op: 'client_add', name: 'codex' } }, { id: 'r8', kind: 'agent_start', op: 'hub' }, { id: 'r9', kind: 'change', op: { op: 'constructor' } },
  ] });
  const m = v.marks(s);
  assert.deepEqual(m.get('pair:claude-code>claude'), { id: 'r1', mode: 'ask' });
  assert.equal(m.get('hub').id, 'r2'); assert.equal(m.get('agent:codex-9').id, 'r2'); assert.equal(m.get('agent-new').id, 'r2'); assert.equal(m.get('project-new').id, 'r2');
  assert.deepEqual(m.get('tier:grok:read'), { id: 'r3', mode: 'allow' });
  assert.deepEqual(m.get('tool:grok:type_text'), { id: 'r3', mode: 'default' });
  assert.equal(m.get('client:grok').id, 'r3');
  assert.equal(m.get('remote').id, 'r4'); assert.equal(m.get('screen').id, 'r5'); assert.equal(m.get('lock').id, 'r6');
  assert.equal(m.get('connect:codex').id, 'r7');
  // An op can also come flat on the request itself.
  const flat = v.marks(v.normalize({ requests: [{ id: 'f', kind: 'change', target: 'limits', op: 'limits', runs: 4 }] }));
  assert.equal(flat.get('limits').id, 'f');
});

test('the first steps, in order, with what is done', () => {
  const none = v.steps(v.normalize({ hub: { agents: {}, projects: {}, pairs: {} } }));
  assert.deepEqual(none.map((x) => [x.id, x.done]), [['phone', false], ['account', false], ['agents', false], ['project', false], ['pairs', false]]);
  const s = v.normalize({ ...base(), phones: [{ id: 'd' }] });
  s.hub.isolated = true; s.hub.projects.a = { path: '/a', enabled: true };
  assert.ok(v.steps(s).every((x) => x.done));
  s.hub.isolated = false; s.hub.reduced_protection = true;
  assert.equal(v.steps(s)[1].done, true);
  // A right for an agent that is off, or a project that is off, gets nobody anywhere.
  s.hub.agents.claude.enabled = false;
  assert.deepEqual(v.steps(s).filter((x) => !x.done).map((x) => x.id), ['agents', 'pairs']);
  assert.deepEqual(v.steps(v.normalize({})), []);
});

test('a command inside a sentence can be pulled out to copy', () => {
  assert.deepEqual(v.commandIn('Not connected. Open Chrome, or run: ccu pair'), { text: 'Not connected. Open Chrome, or run:', command: 'ccu pair' });
  assert.deepEqual(v.commandIn('To sign in, run as administrator: ccu isolate --sign-in claude'), { text: 'To sign in, run as administrator:', command: 'ccu isolate --sign-in claude' });
  assert.deepEqual(v.commandIn('Connected'), { text: 'Connected', command: null });
  assert.deepEqual(v.commandIn('please run: del C:\\'), { text: 'please run: del C:\\', command: null });
});

test('why a run did not start, in plain words', () => {
  assert.equal(v.whyWords('not approved (denied)'), 'You said no.');
  assert.equal(v.whyWords('not approved (no phone is paired)'), 'Not approved: no phone is paired');
  assert.equal(v.whyWords('not approved (constructor)'), 'Not approved: constructor');
  assert.equal(v.whyWords('It ran out of time'), 'It ran out of time');
});

test('a saved file goes into the command in one piece', () => {
  assert.equal(v.applyCommand('C:\\My files\\a.patch'), 'git apply "C:\\My files\\a.patch"');
  assert.equal(v.applyCommand("/home/me/$(x) it's/a.patch"), "git apply '/home/me/$(x) it'\\''s/a.patch'");
});

test('several changes at once read as one request', () => {
  const s = v.normalize(base()), t = (target) => v.requestTitle(s, { kind: 'change', actor: 'desktop', target });
  assert.equal(t('3 changes'), 'Make 3 changes');
  assert.equal(t('hub'), 'Turn the agent hub on');
});

test('a new agent starts as something Claude Code must ask for', () => {
  const s = v.normalize({ clients: { 'claude-code': {} }, hub: { agents: {} } });
  assert.deepEqual(v.draftAgent(s, 'codex'), { kind: 'codex', label: 'Codex', modes: { 'claude-code': 'ask' } });
  // Without Claude Code connected there is nobody to give that right to.
  assert.deepEqual(v.draftAgent(v.normalize({ hub: { agents: {} } }), 'claude').modes, {});
});

test('what Setup says about a tool', () => {
  const hub = { hub: { agents: { claude: { kind: 'claude' } } } }, s = v.normalize(hub), see = (i) => v.toolView(s, { actions: [], ...i });
  assert.deepEqual(see({ id: 'claude', type: 'cli', found: true, version: '2.1', signed_in: true, detail: 'C:\\x' }), { mode: 'allow', facts: ['Version 2.1', 'Signed in'], words: 'C:\\x', command: null, add: null, optional: false });
  assert.equal(see({ id: 'codex', type: 'cli', found: true }).add, 'codex');
  const forge = see({ id: 'forge_app', type: 'app', found: true, signed_in: false, detail: 'Not connected. In Forge, copy the link, then run: ccu pair-forge <link>' });
  assert.deepEqual(forge, { mode: 'ask', facts: ['Installed', 'Not connected'], words: 'In Forge, copy the link, then run:', command: 'ccu pair-forge <link>', add: 'forge', optional: false });
  assert.deepEqual(see({ id: 'extension', type: 'app', found: false, detail: 'Not connected. Open Chrome, or run: ccu pair' }).facts, ['Not connected']);
  assert.equal(see({ id: 'grok_app', type: 'app', found: false }).optional, true);
  assert.equal(see({ id: 'git', type: 'cli', found: false, actions: [{ id: 'install_git' }] }).optional, false);
  assert.equal(see({ id: 'constructor', type: 'cli', found: true }).add, null);
});

test('a Codex account that is not signed in is known by the id Setup gives it', () => {
  const items = [{ id: 'codex:codex-1', signed_in: false }, { id: 'codex:codex-2', signed_in: true }];
  assert.equal(v.needsSignIn({ kind: 'codex' }, 'codex-1', items), true);
  assert.equal(v.needsSignIn({ kind: 'codex' }, 'codex-2', items), false);
  assert.equal(v.needsSignIn({ kind: 'codex' }, 'codex-3', items), true);
  assert.equal(v.needsSignIn({ kind: 'codex' }, 'codex-1', undefined), false); // not known yet
  assert.equal(v.needsSignIn({ kind: 'claude' }, 'claude', items), false);
});

test('how many runs are doing what', () => {
  const s = (list) => v.normalize({ runs: list.map((status) => ({ status })) });
  assert.equal(v.runCounts(s([])), 'None');
  assert.equal(v.runCounts(s(['done', 'denied'])), 'None');
  assert.equal(v.runCounts(s(['working', 'starting', 'awaiting_approval', 'waiting'])), '2 working, 1 needs your OK, 1 waiting for another agent');
  assert.equal(v.runCounts(s(['awaiting_approval', 'awaiting_approval'])), '2 need your OK');
});

test('lines of a change, each with what it is', () => {
  const d = v.diffLines('diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n same\n');
  assert.deepEqual(d.lines.map((l) => l.kind), ['mark', 'mark', 'mark', 'mark', 'minus', 'plus', null]);
  assert.equal(d.more, false);
  const long = v.diffLines('+x\n'.repeat(3000));
  assert.equal(long.lines.length, 1500); assert.equal(long.more, true);
});
