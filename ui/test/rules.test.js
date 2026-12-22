import test from 'node:test';
import assert from 'node:assert/strict';
import * as r from '../js/rules.js';
import { normalize } from '../js/view.js';
import { base } from './sample.js';

const state = (more) => normalize({ ...base(), ...more });

test('callers: the four known ones in order, then others, then whoever still has a rule', () => {
  const s = state();
  assert.deepEqual(r.callers(s), ['grok', 'claude-code', 'codex', 'forge']);
  s.clients.cursor = { enabled: true }; s.hub.pairs['old>claude'] = 'ask'; s.hub.pairs['gone>claude'] = 'off';
  assert.deepEqual(r.callers(s), ['grok', 'claude-code', 'codex', 'forge', 'cursor', 'old']);
  assert.deepEqual(r.callers(normalize({})), ['grok']);
  assert.deepEqual(r.targets(s), ['claude', 'codex-1', 'forge']);
});

test('a pair is off unless the server says ask or allow', () => {
  const s = state();
  assert.equal(r.pairMode(s, 'grok', 'claude'), 'ask');
  assert.equal(r.pairMode(s, 'claude-code', 'codex-1'), 'allow');
  s.hub.pairs['claude-code>claude'] = 'surprise';
  assert.equal(r.pairMode(s, 'claude-code', 'claude'), 'off');
  assert.deepEqual(r.modesFor('grok'), ['off', 'ask']);
  assert.deepEqual(r.modesFor('codex'), ['off', 'ask', 'allow']);
});

test('messages between agents: only the pairs and choices the contract has', () => {
  const s = state();
  assert.deepEqual(r.talkAgents(s), ['claude', 'codex-1']); // Forge neither sends nor receives
  assert.deepEqual(r.talkModes('claude', 'codex-1'), ['off', 'ask', 'allow']);
  assert.deepEqual(r.talkModes('claude', 'claude'), ['off', 'ask', 'allow']);
  assert.deepEqual(r.talkModes('@grok', '@codex'), ['off', 'ask']);
  assert.deepEqual(r.talkModes('claude', '@codex'), ['off', 'ask']); // ccu started it, so never without asking
  assert.deepEqual(r.talkModes('@codex', '@claude-code'), ['off', 'ask', 'allow']);
  assert.equal(r.talkMode(s, 'claude', 'codex-1'), 'allow');
  assert.equal(r.talkMode(s, '@grok', '@codex'), 'ask');
  assert.equal(r.talkMode(s, '@codex', '@grok'), 'off');
  const old = state(); old.hub.talk = null;
  assert.equal(r.talkMode(old, 'claude', 'codex-1'), 'off');
});

test('rules for the windows the owner opens, and whether they count', () => {
  const s = state();
  assert.equal(r.windowMode(s, 'claude-code', 'run'), 'ask');
  assert.equal(r.windowMode(s, 'codex', 'read'), 'allow');
  s.hub.windows.codex.read = 'deny';
  assert.equal(r.windowMode(s, 'codex', 'read'), 'off');
  assert.deepEqual(r.windowApps(s), ['claude-code', 'codex']);
  const hook = (app, id) => r.hookState(s, app, id);
  assert.equal(hook('claude-code', 'check'), 'in');
  assert.equal(hook('claude-code', 'messages'), 'no');
  assert.equal(hook('codex', 'check'), 'bad');
  assert.equal(hook('codex', 'messages'), 'trust', 'Codex runs it only after its owner trusts it');
  assert.equal(r.hookState(normalize({}), 'codex', 'check'), 'unknown');
  s.hooks[0].problem = 'This file switches all hooks off (disableAllHooks), so none of these run';
  assert.deepEqual([hook('claude-code', 'check'), hook('claude-code', 'messages')], ['off', 'no']);
  s.hooks[0].problem = "ccu can't read this file: not valid JSON";
  assert.equal(hook('claude-code', 'messages'), 'unknown', 'nobody knows what is in it');
  assert.deepEqual(r.windowApps(normalize({ hub: {} })), []);
});

test('tool rules: deny reads as off, and a tool falls back to its group', () => {
  const s = state(), c = s.clients['claude-code'];
  assert.equal(r.tierMode(c, 'dangerous'), 'off');
  assert.equal(r.tierMode(c, 'control'), 'ask');
  assert.equal(r.toolMode(c, 'type_text'), 'off');
  assert.equal(r.toolMode(c, 'screen_ocr'), 'default');
  assert.equal(r.toRule('off'), 'deny');
  assert.equal(r.toRule('default'), 'default');
  assert.deepEqual(r.toolsByTier(s), { read: ['screen_ocr'], control: ['type_text'], dangerous: ['app_launch'] });
  assert.deepEqual(r.toolsByTier(normalize({ tools: { odd: 'new_tier' } })).dangerous, ['odd'], 'an unknown group counts as the riskiest one');
});

test('how each connection is doing, in words as well as a mark', () => {
  const s = state(), at = (id, now = 0) => { const { dot, words, live } = r.connection(s, id, now); return [dot, words, live]; };
  assert.deepEqual(at('grok'), ['shut', 'Closed', false]);
  s.remote = { on: true, until: 9000, connected: false };
  assert.deepEqual(at('grok'), ['off', 'Open, not signed in', false]);
  s.remote.connected = true;
  assert.deepEqual(at('grok'), ['on', 'Connected, 2 h 30 min left', true]);
  assert.deepEqual(at('claude-code'), ['on', 'Connected', true]);
  assert.deepEqual(at('codex'), ['off', 'Not connected', false]);
  assert.deepEqual(at('forge'), ['off', 'Not found here', false]);
  s.connect[0].connected = true; s.clients.codex = { enabled: true };
  assert.deepEqual(at('codex'), ['on', 'Connected', true]);
  s.clients.codex.enabled = false;
  assert.deepEqual(at('codex'), ['off', 'Paused', false]);
  s.clients['claude-code'].expires_at = '2020-01-01T00:00:00+00:00';
  assert.deepEqual(at('claude-code', 1.7e9), ['off', 'Its key ran out', false]);
  s.locked = true;
  assert.deepEqual(at('grok'), ['shut', 'Stopped', false]);
});

test('what a hook row says, and what its button does', () => {
  const s = state(), see = (app, id) => r.hookView(s.hooks.find((h) => h.app === app), id);
  assert.deepEqual(see('claude-code', 'check'), { id: 'check', name: 'Permission check', state: 'in', words: 'Installed', act: 'Remove', ran: 5, trust: false, events: ['PreToolUse'] });
  assert.deepEqual([see('claude-code', 'messages').state, see('claude-code', 'messages').act], ['no', 'Install']);
  assert.deepEqual([see('codex', 'check').words, see('codex', 'check').act], ['Needs repair', 'Repair']);
  assert.equal(see('codex', 'messages').trust, true, 'Codex runs it only after its owner trusts it');
  s.hooks[1].ours[1].last_ran = 9;
  assert.equal(see('codex', 'messages').trust, false);
  s.hooks[1].problem = "ccu can't read this file: no";
  assert.deepEqual([see('codex', 'check').state, see('codex', 'check').words], ['unknown', "Can't tell"]);
  s.hooks[1].problem = 'This file switches all hooks off (disableAllHooks), so none of these run';
  assert.deepEqual([see('codex', 'messages').state, see('codex', 'messages').words, see('codex', 'messages').act], ['off', 'Installed, but switched off', 'Remove']);
  s.hooks[1].problem = null;
  assert.equal(r.hooksWords(s.hooks[0]), '1 of 2 installed');
  assert.equal(r.hooksWords(s.hooks[1]), '1 needs repair');
  s.hooks[1].ours[0].outdated = false;
  assert.equal(r.hooksWords(s.hooks[1]), 'Both installed');
  s.hooks[1].ours.forEach((o) => { o.installed = false; });
  assert.equal(r.hooksWords(s.hooks[1]), 'None installed');
});

test('a new agent gets the first free name', () => {
  const s = state(), none = normalize({ hub: { agents: {} } });
  assert.deepEqual(r.newAgent(s, 'codex'), { name: 'codex-2', label: 'Codex 2' });
  assert.deepEqual(r.kindsToAdd(s), ['codex']);
  assert.deepEqual(r.newAgent(none, 'codex'), { name: 'codex-1', label: 'Codex' });
  assert.deepEqual(r.newAgent(none, 'claude'), { name: 'claude', label: 'Claude Code' });
  assert.deepEqual(r.agentsOf(s, 'codex'), ['codex-1']);
  assert.deepEqual(r.agentsOf(s, 'claude-code'), ['claude']);
  assert.deepEqual(r.agentsOf(s, 'grok'), []);
});

test('adding an agent is one list of changes: the hub, the agent, and who may message it', () => {
  const s = normalize({ clients: { 'claude-code': {} }, hub: { enabled: false, agents: {} } });
  assert.deepEqual(r.addAgent(s, { kind: 'codex', label: ' Codex (work) ', modes: { 'claude-code': 'ask', grok: 'off' } }), [
    { op: 'hub', enabled: true },
    { op: 'agent_set', name: 'codex-1', kind: 'codex', label: 'Codex (work)', enabled: true },
    { op: 'pair_set', caller: 'claude-code', target: 'codex-1', mode: 'ask' },
  ]);
  s.hub.enabled = true;
  assert.equal(r.addAgent(s, { kind: 'claude', label: '', modes: {} })[0].label, 'Claude Code');
  assert.deepEqual(r.draftAgent(s, 'codex'), { kind: 'codex', label: 'Codex', modes: { 'claude-code': 'ask' } });
  assert.deepEqual(r.draftAgent(normalize({ hub: { agents: {} } }), 'claude').modes, {}, 'nobody to give that right to');
});

test('waiting changes mark the controls they belong to, even after a reload', () => {
  const m = r.marks(state({ requests: [
    { id: 'r1', kind: 'change', target: 'pair_set', op: { op: 'pair_set', caller: 'claude-code', target: 'claude', mode: 'ask' } },
    { id: 'r2', kind: 'change', target: 'changes', changes: [{ op: 'hub', enabled: true }, { op: 'agent_set', name: 'codex-9', kind: 'codex' }, { op: 'project_set', name: 'new' }] },
    { id: 'r3', kind: 'change', target: 'client_rules', op: { op: 'client_rules', name: 'codex', tiers: { read: 'allow' }, tools: { type_text: 'default' }, enabled: true } },
    { id: 'r4', kind: 'remote_on' }, { id: 'r5', kind: 'screen_on' }, { id: 'r6', kind: 'change', target: 'unlock' },
    { id: 'r7', kind: 'change', target: 'client_add', op: { op: 'client_add', name: 'codex' } }, { id: 'r8', kind: 'agent_start', op: 'hub' }, { id: 'r9', kind: 'change', op: { op: 'constructor' } },
    { id: 'ra', kind: 'change', changes: [{ op: 'talk_set', sender: '@grok', receiver: '@codex', mode: 'ask' }, { op: 'window_rules', app: 'codex', run: 'deny' }, { op: 'limits', runs: 4, messages: 50 }] },
    { id: 'rb', kind: 'hook_on', target: 'codex/check' }, { id: 'rc', kind: 'hook_off', target: 'claude-code/check' },
  ] }));
  assert.deepEqual(m.get('pair:claude-code>claude'), { id: 'r1', mode: 'ask' });
  for (const k of ['hub', 'agent:codex-9', 'agent-new', 'project-new']) assert.equal(m.get(k).id, 'r2', k);
  assert.deepEqual(m.get('tier:codex:read'), { id: 'r3', mode: 'allow' });
  assert.deepEqual(m.get('tool:codex:type_text'), { id: 'r3', mode: 'default' });
  assert.equal(m.get('client:codex').id, 'r3');
  assert.equal(m.get('remote').id, 'r4'); assert.equal(m.get('screen').id, 'r5'); assert.equal(m.get('lock').id, 'r6');
  assert.equal(m.get('connect:codex').id, 'r7');
  assert.deepEqual(m.get('talk:@grok>@codex'), { id: 'ra', mode: 'ask' });
  assert.deepEqual(m.get('window:codex:run'), { id: 'ra', mode: 'off' });
  assert.deepEqual(m.get('limit:runs'), { id: 'ra', mode: 4 }); assert.deepEqual(m.get('limit:messages'), { id: 'ra', mode: 50 });
  assert.equal(m.has('limit:minutes'), false);
  assert.equal(m.get('hook:codex/check').id, 'rb'); assert.equal(m.get('hook:claude-code/check').id, 'rc');
  // An op can also come flat on the request itself.
  assert.deepEqual(r.marks(normalize({ requests: [{ id: 'f', kind: 'change', target: 'limits', op: 'limits', runs: 4 }] })).get('limit:runs'), { id: 'f', mode: 4 });
});

test('a phone that waits to be removed is found by its name, and by its check code if two share it', () => {
  const raw = (message) => Buffer.from(JSON.stringify({ message })).toString('base64'), ask = (message) => ({ id: 'r1', kind: 'remove_phone', target: 'Pixel', raw: raw(message) });
  const two = [{ id: 'a', name: 'Pixel', mark: 'aaaa1111' }, { id: 'b', name: 'Pixel', mark: 'bbbb2222' }, { id: 'c', name: 'Galaxy', mark: 'cccc3333' }];
  assert.deepEqual([...r.marks(state({ phones: two, requests: [ask('Remove the phone Pixel (key bbbb2222, added 2026-01-02 03:04).')] })).keys()], ['phone:b']);
  assert.deepEqual([...r.marks(state({ phones: [two[0], two[2]], requests: [ask('')] })).keys()], ['phone:a']);
});

test('while a looser rule waits, only what is stricter than the rule now can be picked', () => {
  const free = (now, wait) => r.MODES.filter((m) => !r.blocked(m, now, wait));
  assert.deepEqual(free('ask', { mode: 'allow' }), ['off', 'ask']);
  assert.deepEqual(free('off', { mode: 'ask' }), ['off']);
  assert.deepEqual(free('allow', { mode: 'allow' }), ['off', 'ask', 'allow']);
  assert.deepEqual(free('ask', null), ['off', 'ask', 'allow']);
});

test('tools set separately are counted when they differ from their group', () => {
  const s = state({ tools: { a: 'read', b: 'read', c: 'read', d: 'control' }, clients: { x: { enabled: true, tiers: { read: 'allow' }, tools: { a: 'deny', b: 'allow', d: 'allow' } } } });
  assert.deepEqual(r.apart(s, 'x', 'read'), ['a']); // b says what its group says
  assert.deepEqual(r.apart(s, 'x', 'control'), ['d']);
  assert.deepEqual(r.apart(s, 'x', 'dangerous'), []);
});

test('why a message rule does not count right now', () => {
  const s = state();
  s.hub.enabled = s.hub.agents['codex-1'].enabled = true;
  assert.equal(r.idle(s, 'codex-1'), '');
  s.hub.agents['codex-1'].enabled = false;
  assert.match(r.idle(s, 'codex-1'), /Codex \(work\) is turned off/);
  s.hub.enabled = false;
  assert.match(r.idle(s, 'codex-1'), /messages between agents are off/);
});

test('what one control shows, to tell whether it changed', () => {
  const s = state(), was = (k) => r.settingOf(s, k);
  const keys = ['pair:grok>claude', 'talk:claude>codex-1', 'window:codex:run', 'tier:claude-code:read', 'tool:claude-code:type_text', 'client:claude-code', 'agent:claude', 'limit:runs', 'hub', 'lock', 'remote'], before = keys.map(was);
  s.runs = []; s.revision = 'other';
  assert.deepEqual(keys.map(was), before);
  s.hub.pairs['grok>claude'] = 'off'; s.hub.talk['claude>codex-1'] = 'off'; s.hub.windows.codex.run = 'deny'; Object.assign(s.clients['claude-code'], { tiers: {}, tools: {}, enabled: false });
  s.hub.agents.claude.enabled = !s.hub.agents.claude.enabled; s.hub.limits.runs = 99; s.hub.enabled = !s.hub.enabled; s.locked = true; s.remote = { on: true };
  keys.map(was).forEach((now, i) => assert.notEqual(now, before[i], keys[i]));
  assert.notEqual(was('constructor'), undefined);
});

test('a switch never reads as on while it is only asked for', () => {
  assert.deepEqual(r.switchView({ on: false, pending: { id: 'r' } }), { on: false, waiting: true, disabled: true });
  assert.deepEqual(r.switchView({ on: true }), { on: true, waiting: false, disabled: false });
  assert.equal(r.switchView({ on: true, pending: { id: 'r' } }).disabled, false, 'turning off never has to wait for anything');
  // Blocked means it can't be turned on, but it can always be turned off.
  assert.equal(r.switchView({ on: false, blocked: 'why' }).disabled, true);
  assert.equal(r.switchView({ on: true, blocked: 'why' }).disabled, false);
  assert.equal(r.switchView({ on: true, offline: true }).disabled, true);
  assert.equal(r.switchView({ on: true, busy: true }).disabled, true);
});

test('the first steps, in order, with what is done', () => {
  const none = r.steps(normalize({ hub: { agents: {}, projects: {}, pairs: {} } }));
  assert.deepEqual(none.map((x) => [x.id, x.done]), [['phone', false], ['account', false], ['agents', false], ['project', false], ['pairs', false]]);
  const s = state({ phones: [{ id: 'd' }] });
  s.hub.isolated = true; s.hub.projects.a = { path: '/a', enabled: true };
  assert.ok(r.steps(s).every((x) => x.done));
  s.hub.isolated = false; s.hub.reduced_protection = true;
  assert.equal(r.steps(s)[1].done, true);
  // A right for an agent that is off, or a project that is off, gets nobody anywhere.
  Object.values(s.hub.agents).forEach((a) => { a.enabled = false; });
  assert.deepEqual(r.steps(s).filter((x) => !x.done).map((x) => x.id), ['agents', 'pairs']);
  assert.deepEqual(r.steps(normalize({})), []);
});

test('what Setup says about a tool', () => {
  const s = normalize({ hub: { agents: { claude: { kind: 'claude' } } } }), see = (i) => r.toolView(s, { actions: [], ...i });
  assert.deepEqual(see({ id: 'claude', type: 'cli', found: true, version: '2.1', signed_in: true, detail: '/usr/bin/x' }), { state: 'in', facts: ['Version 2.1', 'Signed in'], words: '/usr/bin/x', command: null, add: null, optional: false });
  assert.equal(see({ id: 'codex', type: 'cli', found: true }).add, 'codex');
  assert.deepEqual(see({ id: 'forge_app', type: 'app', found: true, signed_in: false, detail: 'Not connected. In Forge, copy the link, then run: ccu pair-forge <link>' }),
    { state: 'bad', facts: ['Installed', 'Not connected'], words: 'In Forge, copy the link, then run:', command: 'ccu pair-forge <link>', add: 'forge', optional: false });
  assert.deepEqual(see({ id: 'extension', type: 'app', found: false, detail: 'Not connected. Open Chrome, or run: ccu pair' }).facts, ['Not connected']);
  assert.equal(see({ id: 'grok_app', type: 'app', found: false }).optional, true);
  assert.equal(see({ id: 'git', type: 'cli', found: false, actions: [{ id: 'install_git' }] }).optional, false);
  assert.equal(see({ id: 'constructor', type: 'cli', found: true }).add, null);
});

test('a Codex account that is not signed in is known by the id Setup gives it', () => {
  const items = [{ id: 'codex:codex-1', signed_in: false }, { id: 'codex:codex-2', signed_in: true }];
  assert.equal(r.needsSignIn({ kind: 'codex' }, 'codex-1', items), true);
  assert.equal(r.needsSignIn({ kind: 'codex' }, 'codex-2', items), false);
  assert.equal(r.needsSignIn({ kind: 'codex' }, 'codex-3', items), false); // nobody can tell
  assert.equal(r.needsSignIn({ kind: 'codex' }, 'codex-1', [{ id: 'codex:codex-1', signed_in: null }]), false);
  assert.equal(r.needsSignIn({ kind: 'codex' }, 'codex-1', undefined), false); // not known yet
  assert.equal(r.needsSignIn({ kind: 'claude' }, 'claude', items), false);
});
