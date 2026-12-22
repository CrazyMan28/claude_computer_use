import { h } from '../dom.js';
import { apart, callers, connection, hookState, idle, modesFor, pairMode, talkAgents, talkMode, talkModes, targets, tierMode, TIERS, toRule, TRUST, windowApps, windowMode } from '../rules.js';
import { Cap, enc, HOOK, nameOf, OWN_WINDOW, own, partyName, partyTo, TIER, timeLeft, whoName, WORD } from '../view.js';
import { glyph, group, icon, modes, status } from '../parts.js';
import { hubRow, limits, projects, tierModes, tooOld } from '../pieces.js';

/** The parts of this page, for the links that stay in sight above it. */
export const PARTS = [['Messages', 'h-hub'], ['This computer', 'h-tiers'], ['Your windows', 'h-own'], ['Projects and limits', 'h-projects']];

export default function permissions(c) {
  const parts = [who(c), between(c), into(c), doing(c), ownWindows(c)].filter(Boolean), cells = parts.flatMap((p) => cellsOf(p));
  // One rule is open on the whole page. Until the owner picks one, it is the first that lets anything through.
  const open = c.ui.sel === null ? cells.find((x) => x.mode !== 'off') || cells[0] : cells.find((x) => x.key === c.ui.sel);
  return [group('hub', 'Messages between agents', null, hubRow(c)), parts.map((p) => (p.rows ? grid(c, p, open) : p)),
    h('div', { class: 'two', key: 'rest' }, h('div', { class: 'cl' }, projects(c)), h('div', { class: 'cl' }, limits(c)))];
}

const cellsOf = (p) => (p.rows || []).flatMap((r) => r.cells || []);

/** One Tab stop for a whole grid. The arrow keys, Home and End move inside it. */
function move(e, rows, x) {
  const list = rows.filter((r) => r.cells), at = list.findIndex((r) => r.cells.includes(x)), col = list[at].cells.indexOf(x), last = list[at].cells.length - 1;
  const [r, k] = { ArrowLeft: [at, col - 1], ArrowRight: [at, col + 1], ArrowUp: [at - 1, col], ArrowDown: [at + 1, col], Home: [at, 0], End: [at, last] }[e.key] || [];
  const next = list[r]?.cells[k];
  if (r === undefined) return;
  e.preventDefault();
  if (next) document.getElementById(`cell-${next.key}`).focus();
}

/**
 * Rules as a table. A cell shows its rule, and pressing it opens the choices in
 * a strip right under its row. `rows` are {id, name, sub, cells} or {.., na}.
 */
function grid(c, { id, title, about, corner, cols, rows, foot, warn, strip }, open) {
  const all = cellsOf({ rows }), mine = all.includes(open) && open, stop = all.find((x) => x.key === c.ui.at) || mine || all[0], wide = 164 + cols.length * 106;
  const cell = (x) => h('button', {
    id: `cell-${x.key}`, class: `m on ${x.mode}${c.pending(x.key) ? ' wt' : ''}`, tabindex: x === stop ? '0' : '-1', 'aria-expanded': String(x === open), 'aria-controls': x === open ? 'strip' : null,
    'aria-label': `${x.name}: ${WORD[x.mode]}${x.but ? `, except ${x.but}` : ''}${c.pending(x.key) ? ', a change is waiting' : ''}`,
    on: { click: (e) => { if (e.detail < 2) c.set({ sel: x === open ? '' : x.key, at: x.key }); }, focus: () => c.set({ at: x.key }), keydown: (e) => move(e, rows, x) },
  }, glyph(x.mode), WORD[x.mode], x.but && h('span', { class: 'but' }, `+${parseInt(x.but, 10)}`));
  return h('section', { class: 'grp', key: id, 'aria-labelledby': `h-${id}` }, h('h2', { id: `h-${id}` }, title), h('p', { class: 'ab' }, about), warn,
    h('div', { class: 'gdw' }, h('table', { class: 'gd', 'aria-labelledby': `h-${id}`, box: cols.length > 3 ? { 'min-width': wide } : {} },
      h('thead', {}, h('tr', {}, h('td', { class: 'c0' }, h('span', { class: 'sb' }, corner)), cols.map((x, i) => h('th', { class: 'ct', scope: 'col', key: i }, x)))),
      h('tbody', {}, rows.map((r) => [h('tr', { key: r.id }, h('th', { class: 'c0', scope: 'row' }, r.name, r.sub && h('span', { class: 'sb' }, r.sub)),
        r.na ? h('td', { colspan: cols.length }, h('div', { class: 'na' }, r.na)) : r.cells.map((x) => h('td', { key: x.key }, cell(x)))),
      mine && r.cells?.includes(mine) && h('tr', { key: 'strip' }, h('td', { colspan: cols.length + 1 }, h('div', { class: 'insp', id: 'strip', role: 'group', 'aria-label': `Change: ${mine.name}` },
        h('div', { class: 'tx', 'aria-live': 'polite' }, h('b', {}, mine.name), h('p', { class: 'sb' }, mine.says), status(c, mine.key)), strip(mine))))])))),
    foot && h('p', { class: 'ab', key: 'foot' }, foot));
}

const SAYS = { off: "can't message", ask: 'has to ask you before each message to', allow: 'can message' };
const says = (from, to, mode, why) => [`${from} ${SAYS[mode]} ${to}${mode === 'allow' ? ' without asking you' : ''}.`, mode !== 'off' && why].filter(Boolean).join(' ');
const FROM_NET = "Allow isn't offered, because it comes in from the internet.";

/** Under a name: why its rules may not count right now. */
function where(c, a) {
  if (a === 'grok') return 'Internet';
  const s = connection(c.st, a, c.now);
  return s.live || c.st.locked ? null : s.words;
}

function who(c) {
  if (!c.st.hub) return null; // the first part of the page says it already
  const to = targets(c.st), s = c.st;
  if (!to.length) return group('pairs', 'Who may message whom', ['There is no agent to message yet. ', h('a', { href: '#setup' }, 'Add one in Setup')]);
  /** Claude Code and Codex can be both: the one the owner opens, and the one ccu starts. */
  const mine = (a) => (['claude-code', 'codex'].includes(a) ? `Your ${whoName(s, a)}` : whoName(s, a));
  return {
    id: 'pairs', title: 'Who may message whom', about: 'Covers starting the agent and every message after that.', corner: 'From (down), to (across)', cols: to.map((b) => [nameOf(s, b), h('span', { class: 'sb' }, 'Started by ccu')]),
    rows: callers(s).map((a) => ({ id: a, name: mine(a), sub: where(c, a), cells: to.map((b) => {
      const mode = pairMode(s, a, b), name = nameOf(s, b);
      return { key: `pair:${a}>${b}`, a, b, mode, name: `${mine(a)} to ${name}`, says: says(mine(a), name === whoName(s, a) ? `${name}, the one ccu starts` : name, mode, idle(s, b)) + (a === 'grok' ? ` ${FROM_NET}` : '') };
    }) })),
    strip: (x) => modes(c, { key: x.key, label: x.name, mode: x.mode, modes: modesFor(x.a), pick: (mode) => c.s.change(x.key, { op: 'pair_set', caller: x.a, target: x.b, mode }) }),
    foot: "Nobody can message Grok bot. An agent that ccu started can't start others.",
  };
}

/** Rules in hub.talk. The choices that don't exist are left out, and the strip says why. */
function talk(c, { from, to, ...rest }) {
  const s = c.st, off = s.hub.enabled ? '' : idle(s, '');
  return {
    corner: 'From (down), to (across)', ...rest, cols: to.map((b) => Cap(partyName(s, b))),
    rows: from.map((a) => ({ id: a, name: Cap(partyName(s, a)), sub: a === '@grok' ? 'Internet' : null, cells: to.map((b) => {
      const mode = talkMode(s, a, b), name = partyTo(s, a, b), some = !talkModes(a, b).includes('allow');
      return { key: `talk:${a}>${b}`, a, b, mode, name: `${Cap(partyName(s, a))} to ${name}`, says: says(Cap(partyName(s, a)), name, mode, off) + (!some ? '' : a === '@grok' ? ` ${FROM_NET}` : " Allow isn't offered, because ccu started it and the window is yours.") };
    }) })),
    strip: (x) => modes(c, { key: x.key, label: x.name, mode: x.mode, modes: talkModes(x.a, x.b), pick: (mode) => c.s.change(x.key, { op: 'talk_set', sender: x.a, receiver: x.b, mode }) }),
  };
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
    warn: [needs(c, apps, 'messages', ['gets no messages', 'may get no messages', 'gets messages']), alone(c, apps)],
  });
}

const warn = (key, lines, href, label) => lines.length > 0 && h('div', { class: 'warn', key }, icon('bad'), h('div', { class: 'tx' }, lines.map((x) => h('p', { key: x }, x))), h('a', { class: 'btn sm', href }, label));

/** The rules below count only while a hook does its work, so say for which app that isn't so, and why. */
function needs(c, apps, hook, [no, maybe, yes]) {
  const name = HOOK[hook];
  return c.st.hooks && warn('hooks', apps.map((a) => {
    const app = whoName(c.st, a);
    return {
      no: `${app} ${no}, because its ${name} hook isn't installed.`,
      bad: `${app} ${maybe}, because its ${name} hook needs repair.`,
      off: `${app} ${no}: ${app} runs no hooks at all, because its settings file switches them off (disableAllHooks).`,
      trust: `${app} ${maybe} yet: its ${name} hook hasn't run since ccu started. ${TRUST}`,
      unknown: `ccu can't read ${app}'s settings, so it can't tell whether ${app} ${yes}.`,
    }[hookState(c.st, a, hook)];
  }).filter(Boolean), '#hooks', 'Go to Hooks');
}

/** Reading takes only the hook. Sending goes through ccu, and that takes a connection. */
function alone(c, apps) {
  const s = c.st, off = s.locked ? [] : apps.filter((a) => !connection(s, a, c.now).live);
  return warn('alone', off.map((a) => {
    const app = whoName(s, a), has = own(s.clients, a) && s.connect.find((x) => x.name === a)?.connected !== false, gets = !has && ['in', 'trust'].includes(hookState(s, a, 'messages'));
    return `Your ${app} window ${gets ? "gets messages but can't send any" : has ? "gets no messages and can't send any" : "can't send messages"}, because ${!has ? `${app} isn't connected` : s.clients[a].enabled === false ? `${app} is paused` : 'its key ran out'}.`;
  }), `#connections/${enc(off[0])}`, 'Open its page');
}

function doing(c) {
  const s = c.st, names = callers(s).filter((a) => a !== 'grok' || own(s.clients, a)), eyes = s.screen;
  return {
    id: 'tiers', title: 'What each may do on this computer', about: 'Through ccu, with your screen, mouse, keyboard and files.', corner: '', cols: TIERS.map((t) => TIER[t].name),
    rows: [...names.map((a) => {
      const client = own(s.clients, a), name = whoName(s, a);
      if (!client) return { id: a, name, sub: 'Not connected', na: ['Nothing until it is connected.', h('a', { class: 'btn sm', href: `#connections/${enc(a)}`, 'aria-label': `Open the page of ${name}` }, 'Open its page')] };
      return { id: a, name, sub: where(c, a), cells: TIERS.map((t) => {
        const mode = tierMode(client, t), n = apart(s, a, t).length, but = n > 0 && `${n} tool${n === 1 ? '' : 's'}`;
        return { key: `tier:${a}:${t}`, a, t, mode, but, name: `${name}, ${TIER[t].name}`, says: `${TIER[t].about} ${{ off: `${name} can't do any of it`, ask: 'You approve each time', allow: 'Goes ahead without asking you' }[mode]}${but ? `, except ${but} set separately` : ''}.` };
      }) };
    }), { id: '@screen', name: whoName(s, 'grok'), sub: 'Internet', na: [eyes?.on ? `Screen access is open, ${timeLeft(eyes.until, c.now)}.` : "Screen access is closed. It's timed, 15 minutes at most.", h('a', { class: 'btn sm', href: '#connections/grok', 'aria-label': 'Open the page of Grok bot' }, 'Open its page')] }],
    strip: (x) => [tierModes(c, x.a, x.t), h('a', { class: 'btn sm', key: 'single', href: `#connections/${enc(x.a)}/tools-${x.t}` }, 'Set tools one by one')],
  };
}

function ownWindows(c) {
  const s = c.st, apps = windowApps(s), kinds = Object.entries(OWN_WINDOW), title = 'Files and commands in your own windows';
  if (!apps.length) return s.hub && group('own', title, null, tooOld('old', 'rules for your own windows'));
  return {
    id: 'own', title, about: 'What Claude Code and Codex may do with their own tools, in windows you opened yourself. This only works while the Permission check hook is installed.', corner: '', cols: kinds.map(([, w]) => w.name),
    warn: needs(c, apps, 'check', ["doesn't follow these rules", 'may not follow these rules', 'follows these rules']),
    rows: apps.map((a) => ({ id: a, name: whoName(s, a), cells: kinds.map(([k, w]) => {
      const mode = windowMode(s, a, k), name = whoName(s, a);
      return { key: `window:${a}:${k}`, a, k, mode, name: `${name}, ${w.name}`, says: `${w.about} ${{ off: `ccu says no to ${name}.`, ask: 'You approve each time.', allow: 'ccu lets it go ahead. Its own questions still come up in the window.' }[mode]}` };
    }) })),
    strip: (x) => modes(c, { key: x.key, label: x.name, mode: x.mode, pick: (m) => c.s.change(x.key, { op: 'window_rules', app: x.a, [x.k]: toRule(m) }) }),
  };
}
