// The picture on Home: who is there, and one line for each rule that lets a
// message through. Only numbers and words come out of here.

import { hm, nameOf, PartyName, toSeconds, whoName } from './view.js';
import { callers, connection, hookState, OPEN, rulesOf, targets } from './rules.js';

const NODE = 58, STEP = 70, PAD = 16, SPREAD = 9;

function doing(s, id, now) {
  if (id.startsWith('@') && !s.locked) {
    const app = id.slice(1), open = s.windows.filter((w) => w.app === app).length;
    return ['no', 'off'].includes(hookState(s, app, 'messages')) ? "Can't get messages yet" : open ? `${open} open now` : 'None is open now';
  }
  const a = s.hub.agents[id], run = s.runs.find((r) => r.target === id && ['starting', 'working'].includes(r.status)), left = run && toSeconds(run.ends);
  if (s.locked) return 'Stopped';
  if (!a?.enabled) return 'Turned off';
  return run ? `Working${left ? `, ${hm(left - now)} left` : ''}` : a.kind === 'forge' ? 'In your real folder' : 'On a copy';
}

export function picture(s, now) {
  const lines = callers(s).flatMap((a) => rulesOf(s, a).messages.filter((x) => x.mode !== 'off').map((x) => ({ a, b: x.key.split('>').at(-1), mode: x.mode, dead: s.locked || Boolean(x.why) || !connection(s, a, now).live })));
  const seen = targets(s).concat(OPEN.map((w) => `@${w}`).filter((w) => lines.some((l) => l.b === w)));
  const from = callers(s).map((id, i) => ({ id, name: whoName(s, id), ...connection(s, id, now), y: PAD + i * STEP }));
  const to = seen.map((id, i) => ({ id, name: id.startsWith('@') ? PartyName(s, id) : nameOf(s, id), words: doing(s, id, now), y: PAD + i * STEP }));
  // Lines at one node are spread, so each can be told apart, but stay inside it.
  const spread = (side, end, y) => side.forEach((n) => {
    const mine = lines.filter((l) => l[end] === n.id), step = Math.min(SPREAD, (NODE - 16) / Math.max(1, mine.length));
    mine.forEach((l, i) => { l[y] = n.y + NODE / 2 + (i - (mine.length - 1) / 2) * step; });
  });
  spread(from, 'a', 'y'); spread(to, 'b', 'y2');
  return { node: NODE, height: PAD * 2 + Math.max(from.length, to.length) * STEP - (STEP - NODE), from, to, lines };
}
