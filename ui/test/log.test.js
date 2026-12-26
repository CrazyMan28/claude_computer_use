import test from 'node:test';
import assert from 'node:assert/strict';
import { details, filterLog, logLine } from '../js/log.js';
import { normalize } from '../js/view.js';
import { base } from './sample.js';

const s = normalize({ ...base(), phones: [{ id: 'dev_a', name: 'Pixel' }] });
const line = (client, tool, outcome, reason = '', more = {}) => { const l = logLine(s, { client, tool, outcome, reason, args: {}, ...more }); return [l.title, l.sub]; };

test('a message: asked, allowed by a rule, or answered', () => {
  assert.deepEqual(line('grok', 'agent_start', 'approved', 'claude'), ['Grok bot messaged Claude Code', 'You approved it.']);
  assert.deepEqual(line('grok', 'agent_send', 'denied', 'claude'), ['Grok bot asked to message Claude Code', 'You denied it.']);
  assert.deepEqual(line('grok', 'agent_start', 'expired', 'claude')[1], 'Nobody answered in time.');
  assert.deepEqual(line('claude-code', 'agent_start', 'allowed', 'pair is set to allow', { target: 'codex-1' }), ['Claude Code messaged Codex (work)', 'Your rule allows it.']);
  assert.deepEqual(line('claude-code', 'agent_start', 'allowed', 'pair is set to allow'), ['Claude Code messaged an agent', 'Your rule allows it.']);
  assert.deepEqual(line('@claude-code', 'agent_message', 'approved', '@codex'), ['Your Claude Code window messaged your Codex window', 'You approved it.']);
});

test('a message that arrived: who got it, and never what it says', () => {
  const sent = (client, to) => line(client, 'agent_message', 'sent', '', { args: { to, length: 41 } });
  assert.deepEqual(sent('@claude-code', '@codex win_1f'), ['Your Claude Code window messaged your Codex window', 'Sent. The window shows it after its current turn.']);
  assert.deepEqual(sent('claude', 'codex-1 run_7'), ['Claude Code messaged Codex (work)', 'It was sent.']);
  assert.deepEqual(sent('claude', 'claude run_7')[0], 'Claude Code messaged another Claude Code');
  assert.deepEqual(sent('helper', '@codex win_1f')[0], 'helper messaged your Codex window', 'a name stays as it is');
  assert.deepEqual(details({ args: { to: '@codex win_1f', message: 'The bank code is 4471', length: 41 } }), { to: '@codex win_1f', length: 41 });
  assert.equal(details({ args: { message: 'x' } }), null);
  assert.equal(details({}), null);
});

test('internet access: every way it can end or warn has words', () => {
  const at = (outcome) => line('ccu', 'remote', outcome, 'why');
  assert.deepEqual(at('warning'), ['Something odd came from the internet', 'why']);
  assert.deepEqual(at('alarm'), ['Internet access was closed for safety', 'why']);
  assert.deepEqual(at('signed out'), ['Grok bot was signed out', 'why']);
});

test('each entry has a mark for how it ended', () => {
  const mark = (tool, outcome) => logLine(s, { client: 'grok', tool, outcome }).mark;
  for (const o of ['approved', 'allowed', 'done', 'sent', 'on']) assert.equal(mark('remote', o), 'allow', o);
  for (const o of ['denied', 'rejected', 'expired', 'voided', 'off', 'turned off']) assert.equal(mark('remote', o), 'off', o);
  for (const o of ['failed', 'alarm', 'warning']) assert.equal(mark('remote', o), 'bad', o);
  assert.equal(mark('change', 'awaiting_approval'), 'ask');
  assert.equal(mark('odd', 'brand new'), null);
});

test('how a run ended', () => {
  assert.deepEqual(line('claude-code', 'agent_run', 'done', 'nothing more to do', { target: 'codex-1' }), ['Codex (work) finished', 'Started by Claude Code. Nothing more to do']);
  assert.deepEqual(line('grok', 'agent_run', 'stopped', 'stopped by the owner', { target: 'claude' }), ['Claude Code was stopped', 'Started by Grok bot. Stopped by the owner']);
  assert.deepEqual(line('grok', 'agent_run', 'failed'), ['An agent failed', 'Started by Grok bot.']);
});

test('tools, in plain words where ccu has them', () => {
  assert.deepEqual(line('claude-code', 'app_launch', 'approved', 'approved'), ['Claude Code asked to open a program', 'You approved it.']);
  assert.deepEqual(line('claude-code', 'app_launch', 'rejected', 'denied'), ['Claude Code asked to open a program', 'You denied it.']);
  assert.deepEqual(line('claude-code', 'app_launch', 'rejected', 'permissions changed'), ['Claude Code asked to open a program', 'Not done: permissions changed']);
  assert.deepEqual(line('claude-code', 'odd_tool', 'denied', 'tier rule read=deny'), ['Claude Code asked to use the tool odd_tool', 'Your rules don\'t allow it (tier rule read=deny).']);
  assert.deepEqual(line('grok', 'mouse_click', 'allowed', 'screen: control'), ['Grok bot asked to click', 'Screen access was open.']);
  assert.deepEqual(line('codex', 'window_tool', 'denied', 'Bash'), ['Your Codex window asked to run a command', 'You denied it.']);
  assert.deepEqual(line('codex', 'window_tool', 'denied', 'something_new'), ['Your Codex window asked to use something_new', 'You denied it.']);
  const now = { target: 'Bash', request: 'r1', args: { folder: 'C:/work/site' } };
  assert.deepEqual(line('codex', 'window_tool', 'voided', 'Bash', now), ['Your Codex window asked to run a command', 'It was cancelled.']);
  assert.deepEqual(details(now), { folder: 'C:/work/site' });
});

test('what the owner did reads as you', () => {
  assert.deepEqual(line('desktop', 'change', 'done', 'pair_set', { args: { op: 'pair_set', caller: 'claude-code', target: 'forge', mode: 'off' } }), ['You changed who may message whom', 'Claude Code to Forge is Off. It didn\'t need your approval.']);
  assert.deepEqual(line('dev_a', 'change', 'approved', 'limits'), ['You changed the limits', 'You approved it.']);
  assert.deepEqual(line('desktop', 'change', 'denied', '3 changes'), ['You asked to change 3 things', 'You denied it.']);
  assert.deepEqual(line('cli', 'stop', 'done'), ['You stopped everything', '']);
  assert.deepEqual(line('desktop', 'remote', 'turned off'), ['You shut Grok bot out', '']);
  assert.deepEqual(line('ccu', 'remote', 'failed', 'Tailscale is off'), ['Grok bot could not be let in', 'Tailscale is off']);
  assert.deepEqual(line('ccu', 'screen', 'on', 'look'), ['Screen access opened', 'Grok bot could look.']);
  assert.deepEqual(line('desktop', 'hook_on', 'approved', 'codex/check'), ['You asked to turn on Permission check in Codex', 'You approved it.']);
  assert.deepEqual(line('internet', 'grok_sign_in', 'approved', 'Grok'), ['Grok bot signed in', 'You approved it.']);
});

test('anything new is shown as it is, made safe', () => {
  assert.deepEqual(line('x\u202Ey', 'constructor', 'odd', 'why\u200B'), ['x[U+202E]y asked to use the tool constructor', 'odd: why[U+200B]']);
  assert.deepEqual(line(undefined, undefined, undefined), [' did something', '']);
});

test('the filter matches names, tools and words, and the same ask is not listed twice', () => {
  const e = [{ client: 'grok', tool: 'type_text', outcome: 'denied', reason: 'rule' }, { client: 'claude-code', tool: 'screen_ocr', outcome: 'allowed' }, { client: 'claude-code', tool: 'tool', outcome: 'approved', reason: 'screen_ocr' }];
  e.forEach((x) => { x.ts = '2026-01-02T03:04:05+00:00'; });
  assert.equal(filterLog(s, e, '', 'all').length, 2);
  // An ask that its agent stopped waiting for is logged only once, and that one has to show.
  e[2].reason = 'app_launch';
  assert.equal(filterLog(s, e, '', 'all').length, 3);
  assert.deepEqual(line('claude-code', 'tool', 'expired', 'app_launch'), ['Claude Code asked to open a program', 'Nobody answered in time.']);
  e.pop();
  assert.equal(filterLog(s, e, 'claude code', 'all').length, 1);
  assert.equal(filterLog(s, e, '', 'denied').length, 1);
  assert.equal(filterLog(s, e, 'TYPE', 'all').length, 1);
  assert.equal(filterLog(s, e, 'type', 'allowed').length, 0);
  assert.equal(filterLog(s, e, 'read the text', 'all').length, 1);
});
