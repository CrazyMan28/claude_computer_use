// The picture on Connections: who is where, and one line for each rule. Only
// numbers and words come out of here; the page turns them into boxes and lines.

import { hm, nameOf, own, TIER, timeLeft, toName, toSeconds, whoName, WORD } from './view.js';
import { callers, connection, pairMode, targets, tierMode, TIERS } from './rules.js';

const ROW = 34, CARD = 90, TOP = 82, SPREAD = 15;

const eyes = (s, now) => (s.screen?.on ? ['allow', `${s.screen.level === 'control' ? 'Uses' : 'Sees'} the screen, ${timeLeft(s.screen.until, now)}`] : ['off', 'Screen closed']);

/** `thin` is the narrow window, where a card needs a second line. */
export function picture(s, now, thin) {
  const TO = thin ? 86 : 74, all = targets(s), from = [], lines = [];
  let y = TOP, wall = TOP;
  callers(s).forEach((a, i) => {
    if (i === 1) { wall = y + 8; y += 46; }
    const on = all.filter((b) => pairMode(s, a, b) !== 'off'), off = all.filter((b) => !on.includes(b)), name = whoName(s, a);
    const rows = on.map((b) => { const mode = pairMode(s, a, b); return { a, b, mode, words: WORD[mode], to: `${a}>${b}`, label: `${name} to ${toName(s, a, b)}: ${WORD[mode]}` }; });
    if (off.length) rows.push({ a, b: null, mode: 'off', words: on.length ? `${off.length} off` : 'All off', to: `${a}>${off[0]}`, label: `${name} can't message ${on.length ? off.map((b) => toName(s, a, b)).join(', ') : 'anyone'}` });
    const c = connection(s, a, now), h = Math.max(rows.length * ROW, CARD), pad = (h - rows.length * ROW) / 2, client = own(s.clients, a);
    rows.forEach((l, j) => lines.push({ ...l, y: y + pad + j * ROW + ROW / 2, stop: !l.b || s.locked, dead: s.locked || !c.live || !s.hub.enabled || Boolean(l.b && !s.hub.agents[l.b]?.enabled) }));
    from.push({ id: a, name, ...c, y, h, can: !c.live ? [] : a === 'grok' ? [eyes(s, now)] : client ? TIERS.map((t) => [tierMode(client, t), TIER[t].short]) : [] });
    y += h + (i ? 16 : 14);
  });
  if (from.length < 2) { wall = y + 8; y += 46; }

  const top = wall + 38, end = Math.max(y - 16, top + (all.length ? all.length * TO + (all.length - 1) * 10 : CARD)), gap = all.length > 1 ? (end - top - all.length * TO) / (all.length - 1) : 0;
  const to = all.map((id, i) => {
    const a = s.hub.agents[id], run = s.runs.find((r) => r.target === id && ['starting', 'working'].includes(r.status)), left = run && toSeconds(run.ends);
    const words = s.locked ? 'Stopped' : !a?.enabled ? 'Turned off' : run ? `Working${left ? `, ${hm(left - now)} left` : ''}` : a.kind === 'forge' ? 'Uses the real folder' : 'Uses its own copy';
    return { id, name: nameOf(s, id), words, live: Boolean(a?.enabled) && !s.locked, y: top + i * (TO + gap), h: TO };
  });
  // Lines into one card are spread, so each arrow can be told apart, but stay inside it.
  for (const t of to) {
    const into = lines.filter((l) => l.b === t.id), step = Math.min(SPREAD, (TO - 16) / Math.max(1, into.length));
    into.forEach((l, i) => { l.y2 = t.y + TO / 2 + (i - (into.length - 1) / 2) * step; });
  }
  return { height: end + 18, card: CARD, wall, from, to, lines, gate: s.locked ? 'is stopped' : s.hub && !s.hub.enabled ? 'messages are off' : 'checks each one' };
}
