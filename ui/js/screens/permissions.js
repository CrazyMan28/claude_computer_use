import { h } from '../dom.js';
import { callers, connection, hookOn, modesFor, pairMode, talkAgents, talkMode, talkModes, targets, tierMode, TIERS, windowApps, windowMode, toRule } from '../rules.js';
import { Cap, nameOf, OWN_WINDOW, own, partyName, partyTo, TIER, timeLeft, toName, whoName, WORD } from '../view.js';
import { glyph, group, icon, modes, status } from '../parts.js';
import { hubRow, limits, projects, tierModes, tooOld } from '../pieces.js';

export default function permissions(c) {
  return [who(c), between(c), into(c), doing(c), ownWindows(c),
    h('div', { class: 'two', key: 'rest' }, h('div', { class: 'cl' }, projects(c)), h('div', { class: 'cl' }, limits(c), group('hub', 'Agent hub', null, hubRow(c))))];
}

/**
 * Rules as a table. A cell shows its rule and opens it in the strip below,
 * which has the choices. `rows` are {id, name, sub, cells} or {.., na}.
 */
function grid(c, { id, title, about, corner, cols, rows, foot, warn, strip }) {
  const all = rows.flatMap((r) => r.cells || []), picked = all.find((x) => x.key === c.ui.sel[id]) || all.find((x) => x.mode !== 'off') || all[0], wide = 164 + cols.length * 92;
  return h('section', { class: 'grp', key: id, 'aria-labelledby': `h-${id}` }, h('h2', { id: `h-${id}` }, title), h('p', { class: 'ab' }, about), warn,
    h('div', { class: 'gdw' }, h('table', { class: 'gd', 'aria-labelledby': `h-${id}`, box: cols.length > 5 ? { 'min-width': wide } : {} },
      h('thead', {}, h('tr', {}, h('td', { class: 'c0' }, h('span', { class: 'sb' }, corner)), cols.map((x, i) => h('th', { class: 'ct', scope: 'col', key: i }, x)))),
      h('tbody', {}, rows.map((r) => h('tr', { key: r.id }, h('th', { class: 'c0', scope: 'row' }, r.name, r.sub && h('span', { class: 'sb' }, r.sub)),
        r.na ? h('td', { colspan: cols.length }, h('div', { class: 'na' }, r.na)) : r.cells.map((x) => h('td', { key: x.key }, h('button', {
          id: `cell-${x.key}`, class: `m on ${x.mode}${c.pending(x.key) ? ' wt' : ''}`, 'aria-pressed': String(x === picked), 'aria-label': `${x.name}: ${WORD[x.mode]}${c.pending(x.key) ? ', a change is waiting' : ''}`, on: { click: () => c.set({ sel: { ...c.ui.sel, [id]: x.key } }) },
        }, glyph(x.mode), WORD[x.mode])))))))),
    picked && h('div', { class: 'insp', key: 'strip' }, h('div', { class: 'tx', 'aria-live': 'polite' }, h('b', {}, picked.name), h('p', { class: 'sb' }, picked.says), status(c, picked.key)), strip(picked)),
    foot && h('p', { class: 'ab', key: 'foot' }, foot));
}

const SAYS = { off: "can't message", ask: 'has to ask you before each message to', allow: 'can message' };
const says = (from, to, mode) => `${from} ${SAYS[mode]} ${to}${mode === 'allow' ? ' without asking you' : ''}.`;

/** Under a name: why its rules may not count right now. */
function where(c, a) {
  if (a === 'grok') return 'Internet';
  const s = connection(c.st, a, c.now);
  return s.live || c.st.locked ? null : s.words;
}

function who(c) {
  if (!c.st.hub) return h('div', { key: 'pairs' }, tooOld('hub', 'agent hub'));
  const to = targets(c.st), s = c.st;
  if (!to.length) return group('pairs', 'Who may message whom', ['There is no agent to message yet. ', h('a', { href: '#setup' }, 'Add one in Setup')]);
  return grid(c, {
    id: 'pairs', title: 'Who may message whom', about: 'Covers starting the agent and every message after that.', corner: 'Asks', cols: to.map((b) => nameOf(s, b)),
    rows: callers(s).map((a) => ({ id: a, name: whoName(s, a), sub: where(c, a), cells: to.map((b) => {
      const mode = pairMode(s, a, b), name = toName(s, a, b);
      return { key: `pair:${a}>${b}`, a, b, mode, name: `${whoName(s, a)} to ${name}`, says: says(whoName(s, a), name, mode) + (a === 'grok' ? " Allow isn't offered, because it comes in from the internet." : '') };
    }) })),
    strip: (x) => modes(c, { key: x.key, label: x.name, mode: x.mode, modes: modesFor(x.a), pick: (mode) => c.s.change(x.key, { op: 'pair_set', caller: x.a, target: x.b, mode }) }),
    foot: "Nobody can message Grok bot. An agent that ccu started can't start others.",
  });
}

/** Rules in hub.talk. The choices that don't exist are left out, and the strip says why. */
function talk(c, more) {
  const { from, to, ...rest } = more, s = c.st;
  return grid(c, {
    corner: 'Sends', ...rest, cols: to.map((b) => Cap(partyName(s, b))),
    rows: from.map((a) => ({ id: a, name: Cap(partyName(s, a)), sub: a === '@grok' ? 'Internet' : null, cells: to.map((b) => {
      const mode = talkMode(s, a, b), name = partyTo(s, a, b), some = !talkModes(a, b).includes('allow');
      return { key: `talk:${a}>${b}`, a, b, mode, name: `${Cap(partyName(s, a))} to ${name}`, says: says(Cap(partyName(s, a)), name, mode) + (!some ? '' : a === '@grok' ? " Allow isn't offered, because it comes in from the internet." : " Allow isn't offered, because ccu started it and the window is yours.") };
    }) })),
    strip: (x) => modes(c, { key: x.key, label: x.name, mode: x.mode, modes: talkModes(x.a, x.b), pick: (mode) => c.s.change(x.key, { op: 'talk_set', sender: x.a, receiver: x.b, mode }) }),
  });
}

function between(c) {
  const all = c.st.hub?.talk ? talkAgents(c.st) : [];
  return all.length > 0 && talk(c, { id: 'talk', title: 'Between agents ccu started', about: 'Messages while they work. Two can only talk if the same app started both.', from: all, to: all });
}

function into(c) {
  if (!c.st.hub?.talk) return c.st.hub && group('windows', 'Into windows you have open', null, tooOld('old', 'messages between windows'));
  const apps = ['claude-code', 'codex'], open = apps.map((a) => `@${a}`);
  return talk(c, {
    id: 'windows', title: 'Into windows you have open', about: 'Claude Code and Codex that you opened yourself. The message shows up in the window.', from: ['@grok', ...open, ...talkAgents(c.st)], to: open,
    warn: needs(c, apps, 'messages', 'get no messages, because their Incoming messages hook is not installed', "gets no messages, because its Incoming messages hook isn't installed"),
  });
}

/** The rules below count only while a hook is there, so say which ones don't. */
function needs(c, apps, hook, many, one) {
  const out = apps.filter((a) => !hookOn(c.st, a, hook));
  return out.length > 0 && h('div', { class: 'warn', key: 'warn' }, icon('bad'), h('p', {}, `${out.map((a) => whoName(c.st, a)).join(' and ')} ${out.length > 1 ? many : one}.`), h('a', { class: 'btn sm', href: '#hooks' }, 'Go to Hooks'));
}

function doing(c) {
  const s = c.st, names = callers(s).filter((a) => a !== 'grok' || own(s.clients, a)), eyes = s.screen;
  return grid(c, {
    id: 'tiers', title: 'What each may do on this computer', about: 'Through ccu, with your screen, mouse, keyboard and files.', corner: '', cols: TIERS.map((t) => TIER[t].name),
    rows: [...names.map((a) => {
      const client = own(s.clients, a), name = whoName(s, a);
      if (!client) return { id: a, name, sub: 'Not connected', na: ['Nothing until it is connected.', h('a', { class: 'btn sm', href: `#connections/${encodeURIComponent(a)}`, 'aria-label': `Open the page of ${name}` }, 'Open its page')] };
      return { id: a, name, sub: where(c, a), cells: TIERS.map((t) => {
        const mode = tierMode(client, t);
        return { key: `tier:${a}:${t}`, a, t, mode, name: `${name}, ${TIER[t].name}`, says: `${TIER[t].about} ${{ off: `${name} can't do any of it.`, ask: 'You approve each time.', allow: 'Goes ahead without asking you.' }[mode]}` };
      }) };
    }), { id: '@screen', name: whoName(s, 'grok'), sub: 'Internet', na: [eyes?.on ? `Screen access is open, ${timeLeft(eyes.until, c.now)}.` : "Screen access is closed. It's timed, 15 minutes at most.", h('a', { class: 'btn sm', href: '#connections/grok', 'aria-label': 'Open the page of Grok bot' }, 'Open its page')] }],
    strip: (x) => [tierModes(c, x.a, x.t), h('a', { class: 'btn sm', key: 'single', href: `#connections/${encodeURIComponent(x.a)}/tools-${x.t}` }, 'Single tools')],
  });
}

function ownWindows(c) {
  const s = c.st, apps = windowApps(s), kinds = Object.entries(OWN_WINDOW);
  if (!apps.length) return s.hub && group('own', 'What Claude Code and Codex may do in your own windows', null, tooOld('old', 'rules for your own windows'));
  return grid(c, {
    id: 'own', title: 'What Claude Code and Codex may do in your own windows', about: 'With their own tools, in windows you opened yourself. This only works while the Permission check hook is installed.', corner: '', cols: kinds.map(([, w]) => w.name),
    warn: needs(c, apps, 'check', "don't follow these rules, because their Permission check hook is not installed", "doesn't follow these rules, because its Permission check hook isn't installed"),
    rows: apps.map((a) => ({ id: a, name: whoName(s, a), cells: kinds.map(([k, w]) => {
      const mode = windowMode(s, a, k), name = whoName(s, a);
      return { key: `window:${a}:${k}`, a, k, mode, name: `${name}, ${w.name}`, says: `${w.about} ${{ off: `ccu says no to ${name}.`, ask: 'You approve each time.', allow: 'ccu lets it go ahead. Its own questions still come up in the window.' }[mode]}` };
    }) })),
    strip: (x) => modes(c, { key: x.key, label: x.name, mode: x.mode, pick: (m) => c.s.change(x.key, { op: 'window_rules', app: x.a, [x.k]: toRule(m) }) }),
  });
}
