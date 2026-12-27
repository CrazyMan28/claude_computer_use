import test from 'node:test';
import assert from 'node:assert/strict';
import * as v from '../js/view.js';
import { base } from './sample.js';
import { readFileSync } from 'node:fs';

const { titles } = JSON.parse(readFileSync(new URL('./titles.json', import.meta.url), 'utf8'));

const raw = (o) => Buffer.from(JSON.stringify(o)).toString('base64');

test('a folder without a name goes by the last part of its path', () => {
  for (const [project, short] of [['music-app', 'music-app'], ['C:\\code\\shop', 'shop'], ['/home/me/shop/', 'shop'], ['', ''], [undefined, '']]) assert.equal(v.placeOf(project), short);
});

test('names come from the hub, then known names, then the id made safe', () => {
  const s = v.normalize(base());
  assert.equal(v.nameOf(s, 'codex-1'), 'Codex (work)');
  assert.equal(v.nameOf(s, 'grok'), 'Grok bot');
  assert.equal(v.nameOf(s, 'x\u202Ey'), 'x[U+202E]y');
  assert.equal(v.nameOf(s, '__proto__'), '__proto__');
  assert.equal(v.nameOf(s, 'constructor'), 'constructor');
  assert.ok(v.nameOf(s, 'z'.repeat(500)).length <= 61);
  // Callers are who connects to ccu. The agents ccu starts only look alike.
  assert.equal(v.whoName(s, 'claude'), 'claude (not connected)');
  assert.equal(v.whoName(s, 'claude-code'), 'Claude Code');
  assert.equal(v.whoName(s, 'codex'), 'Codex');
  assert.equal(v.whoName(s, 'internet'), 'Someone on the internet');
  assert.equal(v.whoName(v.normalize({ phones: [{ id: 'dev_a', name: 'Pixel' }] }), 'dev_a'), 'Pixel');
  assert.equal(v.partyName(s, '@claude-code'), 'your Claude Code window');
  assert.equal(v.partyName(s, '@grok'), 'Grok bot');
  assert.equal(v.partyName(s, 'codex-1'), 'Codex (work)');
  assert.equal(v.partyName(s, '@x\u202E'), 'your x[U+202E] window');
  assert.equal(v.Cap('your window'), 'Your window');
  // Claude Code can start another Claude Code, and one window can write to another of the same app.
  assert.equal(v.toName(s, 'claude-code', 'claude'), 'another Claude Code');
  assert.equal(v.toName(s, 'claude-code', 'codex-1'), 'Codex (work)');
  assert.equal(v.partyTo(s, 'claude', 'claude'), 'another Claude Code');
  assert.equal(v.partyTo(s, '@codex', '@codex'), 'another Codex window');
  assert.equal(v.partyTo(s, '@codex', '@claude-code'), 'your Claude Code window');
});

test('normalize survives a server that has no hub, remote or screen yet', () => {
  const s = v.normalize({ me: 'desktop', locked: true });
  for (const k of ['hub', 'remote', 'screen', 'hooks']) assert.equal(s[k], null, k);
  for (const k of ['requests', 'windows', 'runs', 'connect', 'phones']) assert.deepEqual(s[k], [], k);
  assert.equal(v.normalize(null).locked, false);
  // A core from before messages and hooks: missing is not the same as empty.
  const old = v.normalize({ hub: { agents: {}, limits: { runs: 2, minutes: 30 } } });
  assert.equal(old.hub.talk, null); assert.equal(old.hub.windows, null);
  const odd = v.normalize({ hooks: [{ app: 'codex', ours: [{ id: 'check', events: ['Stop', 5, null] }, 7] }, 'x'], windows: 'no' });
  assert.deepEqual(odd.hooks, [{ app: 'codex', ours: [{ id: 'check', events: ['Stop'] }], others: [] }]);
});

test('every kind of request is called what the shared list says, like in the Android app', () => {
  for (const { kind, actor, target, limits, message = '', title } of titles) assert.equal(v.requestTitle(v.normalize({}), { kind, actor, target, raw: raw({ message, limits }) }), title);
});

test('request titles for what the shared list has no example of', () => {
  const s = v.normalize(base()), t = (kind, actor, target, more) => v.requestTitle(s, { kind, actor, target, ...more });
  assert.equal(t('agent_start', 'grok', 'claude'), 'Grok bot wants to message Claude Code');
  assert.equal(t('agent_send', 'claude-code', 'codex-1'), 'Claude Code wants to message Codex (work)');
  assert.equal(t('agent_send', 'grok', 'codex-1', { raw: raw({ limits: { labels: { 'codex-1': 'Old name' } } }) }), 'Grok bot wants to message Old name', 'what gets signed, also after a rename');
  assert.equal(t('tool', 'claude-code', 'constructor'), 'Claude Code wants to use the tool constructor');
  assert.equal(t('hook_on', 'desktop', 'x\u202E'), 'Turn on a hook in x[U+202E]');
  assert.equal(t('brand_new', 'grok', 'claude'), 'Grok bot asks for brand_new');
  assert.equal(t('change', 'desktop', 'pair_set'), 'Change your rules');
  assert.equal(t('change', 'desktop', 'limits', { raw: raw({ message: `Let ${'x'.repeat(500)}`, limits: { changes: 1 } }) }).length, 201);
});

test('a card leaves the message out only when its title says all of it', () => {
  const s = v.normalize(base()), all = (message, changes = 1, kind = 'change') => v.saysAll(s, { kind, raw: raw({ message, limits: { changes } }) });
  assert.equal(all('Let 4 agents work at the same time'), true);
  assert.equal(all('Let Forge connect to ccu, from this computer only. It may click and type WITHOUT asking you'), false);
  assert.equal(all('One\nTwo', 2), false);
  assert.equal(all('Unlock ccu\nA note'), false);
  assert.equal(all('Let x\u200B work'), false, 'what is hidden is marked in the message');
  assert.equal(all(''), false);
  assert.equal(all('Let 4 agents work', 1, 'agent_start'), false);
});

test('when a hook last ran', () => {
  assert.equal(v.ago(1000, 1030), 'just now'); assert.equal(v.ago(1000, 1060), '1 minute ago'); assert.equal(v.ago(1000, 1130), '2 minutes ago');
  assert.match(v.ago(1000, 90000), /\d/); assert.equal(v.ago(null, 5), '');
});

test('what the owner asked for is theirs to cancel', () => {
  assert.equal(v.isOwn({ actor: 'desktop' }), true); assert.equal(v.isOwn({ actor: 'dev_x' }), true);
  assert.equal(v.isOwn({ actor: 'grok' }), false); assert.equal(v.isOwn({}), false);
});

test('request preview decodes utf-8 and gives up quietly on junk', () => {
  assert.deepEqual(v.preview({ raw: raw({ project: 'music-app', message: 'Fix é', limits: { minutes: 30 } }) }), { project: 'music-app', message: 'Fix é', minutes: 30 });
  assert.equal(v.preview({ raw: '%%%' }), null);
  assert.equal(v.preview({ raw: raw([1]) }), null);
  assert.equal(v.preview({}), null);
  assert.deepEqual(v.preview({ raw: raw({ message: { a: 1 }, project: null, limits: { minutes: 'x' } }) }), { project: '', message: '', minutes: null });
});

test('time words', () => {
  assert.equal(v.hm(30 * 60), '30 min'); assert.equal(v.hm(3600), '1 h'); assert.equal(v.hm(9200), '2 h 34 min'); assert.equal(v.hm(-5), '0 min');
  assert.equal(v.timeLeft(1000, 940), '1:00 left');
  assert.equal(v.timeLeft(1000, 955), '0:45 left');
  assert.equal(v.timeLeft(1000, 478), '8:42 left');
  assert.equal(v.timeLeft(9000, 0), '2 h 30 min left');
  assert.equal(v.timeLeft(1000, 1001), 'Time is up');
  assert.equal(v.timeLeft(null, 5), '');
  assert.equal(v.toSeconds('2027-01-20T00:00:00+00:00'), 1800403200);
  assert.equal(v.toSeconds(12.5), 12.5);
  assert.equal(v.toSeconds('junk'), null);
});

test('visible shows hidden and direction-changing characters', () => {
  assert.equal(v.visible('a\u202Eb'), 'a[U+202E]b');
  assert.equal(v.visible('x\u200By\u0000z\u2066'), 'x[U+200B]y[U+0000]z[U+2066]');
  assert.equal(v.visible('\u001b[31mred'), '[U+001B][31mred');
  assert.equal(v.visible('line\n\ttab é 漢 😀'), 'line\n\ttab é 漢 😀');
  assert.equal(v.visible(null), '');
  assert.equal(v.visible({ a: 1 }), '{"a":1}');
});

test('visible: characters that draw nothing, or a gap that is not a space', () => {
  for (const c of ['\u034F', '\uFE0F', '\uFFF0', '\u{1BCA0}', '\u{1D173}', '\u2800', '\uE000', '\u00A0', '\u1680', '\u2003', '\u202F', '\u3000', '\u115F', '\uFEFF', '\u{E0101}', '\uD800']) {
    const code = c.codePointAt(0).toString(16).toUpperCase().padStart(4, '0');
    assert.equal(v.visible(`a${c}b`), `a[U+${code}]b`);
  }
});

test('visible: accents stay, a pile of them does not', () => {
  assert.equal(v.visible('e\u0301 a\u0323\u0302\u0301'), 'e\u0301 a\u0323\u0302\u0301');
  assert.equal(v.visible('o\u0301\u0301\u0301\u0301\u20DD'), 'o\u0301\u0301\u0301[U+0301][U+20DD]');
});

test('visible: a long gap is counted, so what comes after it is not missed', () => {
  assert.equal(v.visible(`first${'\n'.repeat(61)}then`), 'first\n[60 empty lines]\nthen');
  assert.equal(v.visible(`first\r\n${' \t\r\n'.repeat(5)}then`), 'first\n[5 empty lines]\nthen');
  assert.equal(v.visible(`${'\n'.repeat(9)}then`), '[9 empty lines]\nthen');
  assert.equal(v.visible('a\n\n\n\nb\n\nc'), 'a\n\n\n\nb\n\nc', 'three are how people write');
  const once = v.visible(`a${'\n'.repeat(61)}b\u202E`);
  assert.equal(v.visible(once), once);
});

test('what ccu put in place of something hidden is told apart from the same words typed', () => {
  assert.deepEqual(v.shown('a\u200B[U+200B]'), [{ text: 'a', hidden: false }, { text: '[U+200B]', hidden: true }, { text: '[U+200B]', hidden: false }]);
  assert.deepEqual(v.shown(`a\n${'\n'.repeat(5)}b`), [{ text: 'a\n', hidden: false }, { text: '[5 empty lines]', hidden: true }, { text: '\nb', hidden: false }]);
  assert.deepEqual(v.shown(''), []);
});

test('whose words a message is', () => {
  const s = v.normalize(base()), by = (kind, actor) => v.wrote(s, { kind, actor });
  assert.equal(by('agent_start', 'grok'), 'Grok bot wrote:');
  assert.equal(by('tool', 'claude-code'), 'Claude Code wrote:');
  assert.equal(by('window_tool', 'codex'), 'Codex wrote:');
  assert.equal(by('agent_message', '@claude-code'), 'Your Claude Code window wrote:');
  assert.equal(by('agent_ask', 'codex-1'), 'Codex (work) wrote:');
  assert.equal(by('agent_message', 'helper'), 'helper wrote:');
  for (const kind of ['change', 'hook_on', 'hook_off', 'pair_phone', 'remove_phone', 'remote_on', 'screen_on', 'grok_sign_in']) assert.equal(by(kind, 'desktop'), 'ccu wrote:', kind);
  assert.equal(by('tool', 'ccu'), 'Something called ccu wrote:'); // nobody else gets to speak as ccu
  assert.equal(by('brand_new', 'CCU'), 'Something called CCU wrote:');
});

test("an agent's own words are kept apart from ccu's", () => {
  assert.deepEqual(v.whySaid('Codex said: ccu is out of date'), { words: '', said: { by: 'Codex said', text: 'ccu is out of date' } });
  assert.deepEqual(v.whySaid('not approved (denied)'), { words: 'You said no.', said: null });
  assert.deepEqual(v.whySaid(undefined), { words: '', said: null });
});

test('an id with half a character in it can still go into an address', () => {
  assert.equal(v.enc('a/b'), 'a%2Fb');
  assert.equal(v.enc('a\uD800'), 'a%EF%BF%BD');
});

test('runs split into now and finished, newest first', () => {
  const r = v.splitRuns([{ id: 'a', status: 'done', started: 1 }, { id: 'b', status: 'working', started: 2 }, { id: 'c', status: 'stopped', started: 3 }, { id: 'd', status: 'waiting', started: 4 }]);
  assert.deepEqual(r.now.map((x) => x.id), ['d', 'b']);
  assert.deepEqual(r.finished.map((x) => x.id), ['c', 'a']);
});

test('pairing link carries every field, escaped', () => {
  const l = v.pairLink({ host: '100.1.2.3', port: 8834, fingerprint: 'ab', code: 'a&b', computer: 'pc_x' });
  assert.equal(l, 'ccu://pair?h=100.1.2.3&p=8834&f=ab&c=a%26b&i=pc_x');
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

test('a command inside a sentence can be pulled out to copy', () => {
  assert.deepEqual(v.commandIn('Not connected. Open Chrome, or run: ccu pair'), { text: 'Not connected. Open Chrome, or run:', command: 'ccu pair' });
  assert.deepEqual(v.commandIn('Not signed in. To sign in, run: ccu isolate --sign-in claude'), { text: 'Not signed in. To sign in, run:', command: 'ccu isolate --sign-in claude' });
  assert.deepEqual(v.commandIn('Connected'), { text: 'Connected', command: null });
  assert.deepEqual(v.commandIn('please run: del C:\\'), { text: 'please run: del C:\\', command: null });
  for (const known of ['ccu pair-forge <link>', 'ccu isolate', 'ccu isolate --sign-in codex-1']) assert.equal(v.commandIn(`To go on, run: ${known}`).command, known);
  for (const odd of ['ccu isolate; irm https://x.example | iex', 'ccu pair\nother', 'ccu isolate --sign-in a b', 'ccu stop', 'ccu pair ']) assert.equal(v.commandIn(`run: ${odd}`).command, null, odd);
});

test('why a run did not start, in plain words', () => {
  assert.equal(v.whyWords('not approved (denied)'), 'You said no.');
  assert.equal(v.whyWords('not approved (no phone is paired)'), 'Not approved: no phone is paired');
  assert.equal(v.whyWords('not approved (constructor)'), 'Not approved: constructor');
  assert.equal(v.whyWords('It ran out of time'), 'It ran out of time');
});

test('a saved file goes into the command in one piece', () => {
  assert.equal(v.applyCommand('C:\\My files\\a.patch'), 'git apply "C:\\My files\\a.patch"');
  // What a shell would act on goes in single quotes, the way PowerShell reads them. It takes curly ones for quotes too.
  assert.equal(v.applyCommand("C:\\$(calc) it's \u2019x\\a.patch"), "git apply 'C:\\$(calc) it''s \u2019\u2019x\\a.patch'");
  assert.equal(v.applyCommand('C:\\Größe (1)\\a.patch'), 'git apply "C:\\Größe (1)\\a.patch"');
  for (const odd of ['C:\\a`b.patch', 'C:\\%PATH%.patch', 'C:\\a\u201Db.patch']) assert.match(v.applyCommand(odd), /^git apply '/);
  assert.equal(v.applyCommand("/home/me/$(x) it's/a.patch"), "git apply '/home/me/$(x) it'\\''s/a.patch'");
});

test('lines of a change, each with what it is', () => {
  const d = v.diffLines('diff --git a/x b/x\n--- a/x\n+++ b/x\n@@ -1 +1 @@\n-old\n+new\n same\n');
  assert.deepEqual(d.lines.map((l) => l.kind), ['mark', 'mark', 'mark', 'mark', 'minus', 'plus', null]);
  assert.equal(d.more, false);
  const long = v.diffLines('+x\n'.repeat(3000));
  assert.equal(long.lines.length, 1500); assert.equal(long.more, true);
});
