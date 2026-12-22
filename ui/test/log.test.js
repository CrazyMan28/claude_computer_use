import test from 'node:test';
import assert from 'node:assert/strict';
import { filterLog, logLine } from '../js/log.js';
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

test('how a run ended', () => {
  assert.deepEqual(line('claude-code', 'agent_run', 'done', 'nothing more to do', { target: 'codex-1' }), ['Codex (work) finished', 'Started by Claude Code. nothing more to do']);
  assert.deepEqual(line('grok', 'agent_run', 'stopped', 'stopped by the owner', { target: 'claude' }), ['Claude Code was stopped', 'Started by Grok bot. stopped by the owner']);
  assert.deepEqual(line('grok', 'agent_run', 'failed'), ['An agent failed', 'Started by Grok bot.']);
});

test('tools, in plain words where ccu has them', () => {
  assert.deepEqual(line('claude-code', 'app_launch', 'approved', 'approved'), ['Claude Code asked to open a program', 'You approved it.']);
  assert.deepEqual(line('claude-code', 'app_launch', 'rejected', 'denied'), ['Claude Code asked to open a program', 'You denied it.']);
  assert.deepEqual(line('claude-code', 'app_launch', 'rejected', 'permissions changed'), ['Claude Code asked to open a program', 'Not done: permissions changed']);
  assert.deepEqual(line('claude-code', 'odd_tool', 'denied', 'tier rule read=deny'), ['Claude Code asked to use the tool odd_tool', 'Your rules don\'t allow it (tier rule read=deny).']);
  assert.deepEqual(line('grok', 'mouse_click', 'allowed', 'screen: control'), ['Grok bot asked to click', 'Screen access was open.']);
  assert.deepEqual(line('codex', 'window_tool', 'denied', 'Bash'), ['Your Codex window asked to use Bash', 'You denied it.']);
});

test('what the owner did reads as you', () => {
  assert.deepEqual(line('desktop', 'change', 'done', 'pair_set', { args: { op: 'pair_set', caller: 'claude-code', target: 'forge', mode: 'off' } }), ['You changed who may message whom', 'Claude Code to Forge is Off. It worked at once.']);
  assert.deepEqual(line('dev_a', 'change', 'approved', 'limits'), ['You changed the limits', 'You approved it.']);
  assert.deepEqual(line('desktop', 'change', 'denied', '3 changes'), ['You asked to change 3 things', 'You denied it.']);
  assert.deepEqual(line('cli', 'stop', 'done'), ['You stopped everything', '']);
  assert.deepEqual(line('desktop', 'remote', 'turned off'), ['You closed internet access', '']);
  assert.deepEqual(line('ccu', 'remote', 'failed', 'Tailscale is off'), ['Internet access could not open', 'Tailscale is off']);
  assert.deepEqual(line('ccu', 'screen', 'on', 'look'), ['Screen access opened', 'Grok bot could look.']);
  assert.deepEqual(line('desktop', 'hook_on', 'approved', 'codex/check'), ['You asked to install Permission check in Codex', 'You approved it.']);
  assert.deepEqual(line('internet', 'grok_sign_in', 'approved', 'Grok'), ['Grok bot signed in', 'You approved it.']);
});

test('anything new is shown as it is, made safe', () => {
  assert.deepEqual(line('x\u202Ey', 'constructor', 'odd', 'why\u200B'), ['x[U+202E]y asked to use the tool constructor', 'odd: why[U+200B]']);
  assert.deepEqual(line(undefined, undefined, undefined), [' did something', '']);
});

test('the filter matches names, tools and words, and the same ask is not listed twice', () => {
  const e = [{ client: 'grok', tool: 'type_text', outcome: 'denied', reason: 'rule' }, { client: 'claude-code', tool: 'screen_ocr', outcome: 'allowed' }, { client: 'claude-code', tool: 'tool', outcome: 'approved', reason: 'screen_ocr' }];
  assert.equal(filterLog(s, e, '', 'all').length, 2);
  assert.equal(filterLog(s, e, 'claude code', 'all').length, 1);
  assert.equal(filterLog(s, e, '', 'denied').length, 1);
  assert.equal(filterLog(s, e, 'TYPE', 'all').length, 1);
  assert.equal(filterLog(s, e, 'type', 'allowed').length, 0);
  assert.equal(filterLog(s, e, 'read the text', 'all').length, 1);
});
