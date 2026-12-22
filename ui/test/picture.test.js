import test from 'node:test';
import assert from 'node:assert/strict';
import { picture } from '../js/picture.js';
import { normalize } from '../js/view.js';
import { base } from './sample.js';

const draw = (change = () => {}) => { const s = normalize({ ...base(), phones: [{ id: 'd', name: 'Pixel' }] }); change(s); return picture(s, 0); };

test('one line per rule, and one for everything that is off', () => {
  const p = draw();
  assert.deepEqual(p.from.map((c) => c.id), ['grok', 'claude-code', 'codex', 'forge']);
  assert.deepEqual(p.lines.map((l) => [l.a, l.b, l.mode, l.words]), [
    ['grok', 'claude', 'ask', 'Ask me'], ['grok', null, 'off', '2 off'],
    ['claude-code', 'codex-1', 'allow', 'Allow'], ['claude-code', null, 'off', '2 off'],
    ['codex', null, 'off', 'All off'], ['forge', null, 'off', 'All off']]);
  assert.equal(p.lines[0].label, 'Grok bot to Claude Code: Ask me');
  assert.equal(p.lines[1].label, "Grok bot can't message Codex (work), Forge");
  assert.equal(p.lines[5].label, "Forge can't message anyone");
  assert.equal(p.lines[1].to, 'grok>codex-1', 'the line for what is off opens the first of those rules');
});

test('nothing overlaps, and every line starts inside its own card', () => {
  for (const many of [0, 1, 3, 9]) {
    const p = draw((s) => { s.hub.agents = Object.fromEntries(Array.from({ length: many }, (_, i) => [`codex-${i}`, { kind: 'codex', label: `C${i}`, enabled: true }])); s.hub.pairs = Object.fromEntries(Array.from({ length: many }, (_, i) => [`claude-code>codex-${i}`, 'ask'])); });
    for (const side of [p.from, p.to]) for (let i = 1; i < side.length; i++) assert.ok(side[i].y >= side[i - 1].y + side[i - 1].h + 8, `${many} agents, card ${i}`);
    for (const l of p.lines) { const c = p.from.find((x) => x.id === l.a); assert.ok(l.y > c.y && l.y < c.y + c.h); if (l.b) { const t = p.to.find((x) => x.id === l.b); assert.ok(l.y2 > t.y && l.y2 < t.y + t.h); } }
    assert.ok(many || p.height > p.wall + 38 + p.card, 'the card that says nobody can be messaged fits');
    const last = Math.max(...[...p.from, ...p.to].map((c) => c.y + c.h));
    assert.ok(p.height > last, `${many} agents fit`);
    assert.equal(p.lines.length > 0, many > 0);
  }
});

test('a line that can carry nothing right now is faded, and a stopped ccu lets nothing through', () => {
  const p = draw();
  assert.equal(p.lines[0].dead, true, 'Grok is not connected');
  assert.equal(p.lines[2].dead, true, 'Codex (work) is turned off');
  assert.equal(draw((s) => { s.hub.agents['codex-1'].enabled = true; }).lines[2].dead, false);
  assert.equal(draw((s) => { s.hub.enabled = false; }).gate, 'messages are off');
  const stopped = draw((s) => { s.locked = true; });
  assert.equal(stopped.gate, 'is stopped');
  assert.ok(stopped.lines.every((l) => l.stop && l.dead));
});

test('what the agents are doing', () => {
  const p = draw((s) => { s.runs = [{ id: 'r', target: 'claude', status: 'working', ends: 900 }]; });
  assert.deepEqual(p.to.map((t) => t.words), ['Working, 15 min left', 'Turned off', 'Uses the real folder']);
  assert.equal(p.from[1].id, 'claude-code');
  assert.deepEqual(p.from[1].can, [['allow', 'Look'], ['ask', 'Click'], ['off', 'Run']]);
  assert.deepEqual(p.from[0].can, []);
  const grok = (screen) => draw((s) => { s.remote = { on: true, connected: true, until: 900 }; s.screen = screen; }).from[0].can;
  assert.deepEqual(grok({ on: false }), [['off', 'Screen closed']]);
  assert.deepEqual(grok({ on: true, level: 'look', until: 400 }), [['allow', 'Sees the screen, 6:40 left']]);
});

test('an older core without a hub still gives a picture', () => {
  const p = picture(normalize({}), 0);
  assert.deepEqual(p.from.map((c) => c.id), ['grok']);
  assert.deepEqual(p.to, []); assert.deepEqual(p.lines, []);
});

test('with an older ccu, which has no hub, the frame still holds what is in it', () => {
  const p = draw((s) => { s.hub = null; s.clients = {}; s.connect = []; });
  assert.ok(p.height > p.wall + 38 + p.card);
});
