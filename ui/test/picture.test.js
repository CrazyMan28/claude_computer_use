import test from 'node:test';
import assert from 'node:assert/strict';
import { picture } from '../js/picture.js';
import { normalize } from '../js/view.js';
import { base } from './sample.js';

const draw = (change = () => {}) => { const s = normalize({ ...base(), phones: [{ id: 'd', name: 'Pixel' }] }); s.hub.talk = {}; change(s); return picture(s, 0); };

test('one line for each rule that lets a message through', () => {
  const p = draw();
  assert.deepEqual(p.from.map((n) => n.id), ['grok', 'claude-code', 'codex', 'forge']);
  assert.deepEqual(p.to.map((n) => n.id), ['claude', 'codex-1', 'forge']);
  assert.deepEqual(p.lines.map((l) => [l.a, l.b, l.mode]), [['grok', 'claude', 'ask'], ['claude-code', 'codex-1', 'allow']]);
});

test('a window the owner opened is there once somebody may message it', () => {
  const p = draw((s) => { s.hub.talk = { '@grok>@codex': 'ask', '@claude-code>@claude-code': 'off', 'codex-1>@claude-code': 'ask' }; });
  assert.deepEqual(p.to.map((n) => [n.id, n.name]).slice(3), [['@codex', 'Your Codex window']], 'what agents in the background may do is not in the picture');
  assert.deepEqual(p.lines.at(1), { ...p.lines[1], a: 'grok', b: '@codex', mode: 'ask' });
});

test('nothing overlaps, and every line starts and ends inside its own node', () => {
  for (const many of [0, 1, 3, 9]) {
    const p = draw((s) => { s.hub.agents = Object.fromEntries(Array.from({ length: many }, (_, i) => [`codex-${i}`, { kind: 'codex', label: `C${i}`, enabled: true }])); s.hub.pairs = Object.fromEntries(Array.from({ length: many }, (_, i) => [`claude-code>codex-${i}`, 'ask'])); });
    for (const side of [p.from, p.to]) for (let i = 1; i < side.length; i++) assert.ok(side[i].y >= side[i - 1].y + p.node + 8, `${many} agents, node ${i}`);
    for (const l of p.lines) { const a = p.from.find((n) => n.id === l.a), b = p.to.find((n) => n.id === l.b); assert.ok(l.y > a.y && l.y < a.y + p.node && l.y2 > b.y && l.y2 < b.y + p.node); }
    assert.ok(p.height >= Math.max(...[...p.from, ...p.to].map((n) => n.y + p.node)), `${many} agents fit`);
    assert.equal(p.lines.length, many);
  }
});

test('a line that can carry nothing right now is faded', () => {
  const dead = (change) => draw(change).lines[1].dead;
  assert.equal(draw().lines[0].dead, true, 'Grok is not connected');
  assert.equal(dead(), true, 'Codex (work) is turned off');
  const on = (s) => { s.hub.enabled = true; s.hub.agents['codex-1'].enabled = true; };
  assert.equal(dead(on), false);
  assert.equal(dead((s) => { on(s); s.hub.enabled = false; }), true);
  assert.equal(dead((s) => { on(s); s.locked = true; }), true);
});

test('what the agents are doing', () => {
  const p = draw((s) => { s.runs = [{ id: 'r', target: 'claude', status: 'working', ends: 900 }]; s.hub.agents.claude.enabled = true; s.hub.agents.forge.enabled = true; });
  assert.deepEqual(p.to.map((n) => n.words), ['Working, 15 min left', 'Turned off', 'In your real folder']);
  assert.equal(draw((s) => { s.locked = true; }).to[0].words, 'Stopped');
});

test('an older core without a hub still gives a picture', () => {
  const p = picture(normalize({}), 0);
  assert.deepEqual(p.from.map((n) => n.id), ['grok']);
  assert.deepEqual(p.to, []); assert.deepEqual(p.lines, []);
});
