// Pieces of a page that show one part of the state and change it. The computer
// and the phone use the same ones, and more than one page can hold each.

import { h } from './dom.js';
import { apart, blocked, callers, KINDS, modesFor, needsSignIn, pairMode, targets, tierMode, TIERS, toolMode, toolsByTier, toRule } from './rules.js';
import { clock, hm, nameOf, own, TIER, timeLeft, toName, toolWords, Cap, visible, whoName, WORD } from './view.js';
import { code, confirm, copyable, group, modes, note, row, seg, status, text, toggle } from './parts.js';

export const tooOld = (key, what) => h('p', { class: 'ab', key }, `This version of ccu has no ${what} yet. Update ccu on your computer to use it.`);

/** Why messages between agents can't arrive at all now, or nothing. */
export const hubStop = (v) => (!v.enabled ? 'messages between agents are off' : v.problem || v.running === false ? "messages between agents don't work right now" : '');

export function hubRow(c) {
  const v = c.st.hub;
  if (!v) return tooOld('hub', 'messages between agents');
  const words = !v.enabled ? 'Off. Nobody can message anyone.' : v.running === false ? "On, but it isn't running." : v.problem ? "On, but it doesn't work right now." : 'On. Agents can message each other.';
  return row({ key: 'hub', title: c.phone ? 'Messages between agents' : 'Agents may message each other', sub: words, under: [status(c, 'hub'), v.problem && note('hub-problem', 'bad', text(v.problem))] },
    toggle(c, { key: 'hub', label: 'Messages between agents', on: v.enabled, flip: (on) => c.s.change('hub', { op: 'hub', enabled: on }) }));
}

// ---- Grok's timed access

function timed(c, key, { title, until, about, extra, open }) {
  const send = (body) => c.s.ask(key, 'POST', `/v1/${key}`, body), left = until && timeLeft(until, c.now);
  return h('section', { class: 'time', key, 'aria-labelledby': `h-${key}` },
    h('div', { class: 'hd' }, h('div', { class: 'tx' }, h('h2', { id: `h-${key}` }, title), h('p', { class: `cl0${until ? '' : ' shut'}` }, left || 'Closed')),
      until && h('button', { class: 'btn r2', 'aria-label': `Close ${title.toLowerCase()} now`, disabled: c.offline || c.s.busy.has(key), on: { click: () => send({ on: false }) } }, 'Close now')),
    h('p', { class: 'ab' }, about), extra,
    open && h('div', { class: 'acts' }, h('button', { class: 'btn w', disabled: c.offline || c.st.locked || c.s.busy.has(key) || Boolean(c.pending(key)), on: { click: () => send(open.body) } }, open.words)),
    status(c, key));
}
const why = (v) => [v.blocked && note('blocked', '', text(v.blocked)), v.problem && note('problem', 'bad', text(v.problem))];

export function remote(c) {
  const v = c.st.remote, m = c.ui.minutes, off = c.offline || c.st.locked || Boolean(c.pending('remote')), key = own(c.st.clients, 'grok');
  if (!v) return tooOld('remote', 'internet access');
  if (v.on) return timed(c, 'remote', { title: 'Internet access', until: v.until, extra: why(v),
    about: `${v.connected ? 'Open, and Grok bot is signed in. It closes by itself.' : "Open, but Grok bot isn't signed in yet."}${c.st.screen?.on ? ' Closing this also closes screen access.' : ''}` });
  return timed(c, 'remote', {
    title: 'Internet access', about: `${key ? "From the internet, Grok bot can't come in while this is closed." : "Grok bot can't reach ccu while this is closed."} Opening it needs your fingerprint, and it closes by itself.`,
    extra: [why(v), !v.blocked && seg({ label: 'How long internet access stays open', value: m, options: [30, 60, 240, 480].map((x) => [x, hm(x * 60)]), disabled: off, pick: (x) => c.set({ minutes: x }) })],
    open: !v.blocked && { words: `Open for ${hm(m * 60)}`, body: { on: true, minutes: m } },
  });
}

export function screen(c) {
  const v = c.st.screen, m = c.ui.screenMinutes, can = v?.can_control !== false, level = can ? c.ui.level : 'look', look = level === 'look', off = c.offline || c.st.locked || Boolean(c.pending('screen'));
  if (!v) return tooOld('screen', 'screen access');
  if (v.on) return timed(c, 'screen', { title: 'Screen access', until: v.until, about: v.level === 'control' ? 'Open. Grok bot sees your screen, clicks and types. Stay and watch.' : "Open. Grok bot sees everything on your screen. It can't click or type." });
  return timed(c, 'screen', {
    title: 'Screen access', about: look ? 'It would see everything on your screen, private messages and passwords included.' : "It could act as you in any app you're signed in to. ccu blocks terminals and password managers, but can't catch everything.",
    extra: [why(v), !v.blocked && [can && seg({ label: 'What Grok bot may do', value: level, options: [['look', 'Look only'], ['control', 'Look, click and type']], disabled: off, pick: (x) => c.set({ level: x }) }),
      seg({ label: 'How long screen access stays open', value: m, options: [5, 10, 15].map((x) => [x, hm(x * 60)]), disabled: off, pick: (x) => c.set({ screenMinutes: x }) })]],
    open: !v.blocked && { words: `Open for ${m} minutes`, body: { on: true, level, minutes: m } },
  });
}

/** Where Grok finds ccu, and the ten minutes in which a new sign-in counts. The code itself is typed in a native screen on the phone. */
export function finding(c) {
  const v = c.st.remote, open = v?.pairing_until > c.now;
  if (!v?.on) return null;
  return group('finding', 'How it finds ccu', v.connected ? 'You added this address in Grok.' : 'In Grok, add a connector with this address. Grok then shows a code to type on your phone.',
    v.url && copyable(c, v.url, 'address'),
    open ? h('div', { class: 'acts', key: 'open' }, h('p', { class: 'ab' }, `It can sign in now, ${timeLeft(v.pairing_until, c.now)}.`), c.phone && h('button', { class: 'btn y', on: { click: () => c.ccu.openSignIn() } }, "Enter Grok bot's code"))
      : h('div', { class: 'acts', key: 'pairing' }, h('button', { class: 'btn', disabled: c.offline || c.s.busy.has('pairing'), on: { click: () => c.s.ask('pairing', 'POST', '/v1/remote/pairing', {}) } }, v.connected ? 'Let it sign in again' : 'Let it sign in'), h('span', { class: 'sb' }, 'For 10 minutes')),
    status(c, 'pairing'));
}
export const signOut = (c) => confirm(c, { key: 'signout', ask: 'Sign out', label: 'Sign Grok bot out', lost: 'It has to sign in again with a code before it can come back.', no: 'Keep it signed in', run: () => c.s.ask('signout', 'POST', '/v1/remote/disconnect', {}) });

// ---- who may message whom, seen from one side

function pairModes(c, a, b) {
  const key = `pair:${a}>${b}`;
  return modes(c, { key, label: `${whoName(c.st, a)} to ${toName(c.st, a, b)}`, mode: pairMode(c.st, a, b), modes: modesFor(a), pick: (mode) => c.s.change(key, { op: 'pair_set', caller: a, target: b, mode }) });
}
const pairRow = (c, a, b, title, sub) => row({ key: `${a}>${b}`, title, sub, wrap: true, under: status(c, `pair:${a}>${b}`) }, pairModes(c, a, b));

export const mayMessage = (c, a, title, about) => group('may', title, about, targets(c.st).length
  ? targets(c.st).map((b) => pairRow(c, a, b, toName(c.st, a, b) === nameOf(c.st, b) ? nameOf(c.st, b) : Cap(toName(c.st, a, b)), !c.st.hub.agents[b]?.enabled && 'Turned off, so nobody can message it'))
  : h('p', { class: 'ab' }, 'There is no agent to message yet. ', !c.phone && h('a', { href: '#setup' }, 'Add one in Setup')));

const senders = (c, b) => callers(c.st).map((a) => pairRow(c, a, b, whoName(c.st, a) === nameOf(c.st, b) ? `Another ${whoName(c.st, a)}` : whoName(c.st, a)));
export function inbox(c, all) {
  if (all.length < 3) return all.map((b) => group(`inbox-${b}`, `Who may message ${nameOf(c.st, b)}`, null, senders(c, b)));
  return group('inbox', 'Who may message them', null, all.map((b) => {
    const may = callers(c.st).filter((a) => pairMode(c.st, a, b) !== 'off').length, wait = callers(c.st).filter((a) => c.pending(`pair:${a}>${b}`)).length;
    return h('details', { class: 'fold', key: b }, h('summary', {}, `${nameOf(c.st, b)}: ${may ? `${may} may` : 'nobody'}${wait ? `, ${wait} waiting for your phone` : ''}`), senders(c, b));
  }));
}

// ---- what one connection may do on this computer

export function tierModes(c, who, t) {
  const key = `tier:${who}:${t}`, mode = tierMode(c.st.clients[who], t);
  return modes(c, { key, label: `${TIER[t].name} for ${whoName(c.st, who)}`, mode, pick: (m) => c.s.change(key, { op: 'client_rules', name: who, tiers: { [t]: toRule(m) } }) });
}

export function mayDo(c, who, title) {
  const client = own(c.st.clients, who), groups = toolsByTier(c.st);
  if (!client) return group('do', title, c.phone ? 'Nothing until it is connected. You can connect it on your computer.' : 'Nothing until it is connected.');
  return group('do', title, c.phone && 'You can set tools one by one on your computer.', TIERS.map((t) => {
    const changed = apart(c.st, who, t).length;
    return [row({ key: t, title: TIER[t].name, sub: TIER[t].about, wrap: true, under: status(c, `tier:${who}:${t}`) }, tierModes(c, who, t)),
      !c.phone && groups[t].length > 0 && h('details', { key: `tools-${t}`, id: `tools-${t}`, class: 'fold' }, h('summary', { 'aria-label': `Set tools one by one in ${TIER[t].name}${changed ? `, ${changed} set separately` : ''}` }, 'Set tools one by one', changed > 0 && `, ${changed} set separately`),
        h('ul', { class: 'tl' }, groups[t].map((x) => tool(c, who, client, x))))];
  }));
}

function tool(c, who, client, x) {
  const key = `tool:${who}:${x}`, mode = toolMode(client, x), words = toolWords(x), wait = c.pending(key), group = tierMode(client, own(c.st.tools, x));
  return h('li', { key: x }, h('span', { class: 'tx' }, words && Cap(words), code(x), status(c, key)), h('select', {
    'aria-label': `${words ? Cap(words) : visible(x)} for ${whoName(c.st, who)}`, value: mode, disabled: c.offline,
    // Put the server's answer back at once: the new one shows when the server confirms it.
    on: { change: (e) => { const m = e.target.value; e.target.value = mode; c.s.change(key, { op: 'client_rules', name: who, tools: { [x]: toRule(m) } }); } },
  }, [['default', 'Same as group'], ...Object.entries(WORD)].map(([m, w]) => h('option', { value: m, disabled: wait && m !== mode && blocked(m === 'default' ? group : m, mode === 'default' ? group : mode, wait) }, w))));
}

export const PAUSED = 'Paused. Its key and its rules are kept.';
/** For whatever has a key and can't be disconnected as a whole. */
export function pause(c, who) {
  const client = own(c.st.clients, who), key = `client:${who}`, off = client.enabled === false, name = whoName(c.st, who);
  return h('button', { class: `btn sm ${off ? 'w' : ''}`, key, 'aria-label': `${off ? 'Resume' : 'Pause'} ${name}`, disabled: c.offline || (off && Boolean(c.pending(key))) || c.s.busy.has(key), on: { click: () => c.s.change(key, { op: 'client_rules', name: who, enabled: off }) } }, off ? 'Resume' : 'Pause');
}

/** Pausing one connection: its key and its rules stay. */
export function clientSwitch(c, who) {
  const client = own(c.st.clients, who), key = `client:${who}`;
  return client && row({ key: 'client', title: 'May use ccu', sub: client.enabled ? 'On' : PAUSED, under: status(c, key) },
    toggle(c, { key, label: `${whoName(c.st, who)} may use ccu`, on: client.enabled, flip: (on) => c.s.change(key, { op: 'client_rules', name: who, enabled: on }) }));
}

// ---- the agents ccu starts

export function agentRow(c, id, more) {
  const a = c.st.hub.agents[id], key = `agent:${id}`, can = Array.isArray(a.can) ? a.can : [], name = nameOf(c.st, id), stop = hubStop(c.st.hub);
  return h('div', { key: id, class: 'agent' }, row({ key: 'on', title: name, sub: !a.enabled ? 'Off, so nobody can message it.' : stop ? `On, but ${stop}.` : 'On. It can be messaged.', under: [status(c, key), a.blocked && note('blocked', 'bad', text(a.blocked)),
    !c.phone && needsSignIn(a, id, c.s.setup?.items) && h('p', { class: 'note', key: 'account' }, 'Its account is not signed in. ', c.ui.screen === 'setup' ? 'Sign in under “Needs attention”.' : h('a', { href: '#setup' }, 'Sign in under Setup'))] },
  toggle(c, { key, label: `${name} can be messaged`, on: a.enabled, flip: (on) => c.s.change(key, { op: 'agent_set', name: id, enabled: on }) })),
  (can.length > 0 || more) && h('details', { class: 'fold', key: 'can' }, h('summary', { 'aria-label': `${name}: ${more ? 'details, rename or remove' : 'what it can do'}` }, more ? 'Details, rename or remove' : 'What it can do'), h('ul', { class: 'plain' }, can.map((x, i) => h('li', { key: i }, text(x)))), more));
}

/** Connecting makes a key, so it waits for the phone. Forge's key is shown once, to paste. */
export function connecting(c, x) {
  const k = `connect:${x.name}`, label = visible(x.label || x.name), wait = c.offline || c.s.busy.has(k) || Boolean(x.pending || c.pending(k));
  const go = async () => { const r = await c.s.ask(k, 'POST', '/v1/connect', { name: x.name }); if (r?.ok && r.body.token) c.set({ forge: { url: r.body.url, token: r.body.token } }); };
  if (x.connected) return confirm(c, { key: `off:${x.name}`, ask: 'Disconnect', label: `Disconnect ${label}`, lost: `${label}'s key stops working, and its rules are deleted: whom it may message and what it may do here.`, no: 'Keep it connected', run: () => c.s.ask(`off:${x.name}`, 'POST', '/v1/connect', { name: x.name, on: false }) });
  return x.found && h('button', { class: 'btn sm w', key: k, 'aria-label': `Connect ${label}`, disabled: wait, on: { click: go } }, 'Connect');
}
/** What connecting and disconnecting have to say. */
export const connectStatus = (c, name) => [status(c, `connect:${name}`), status(c, `off:${name}`)];
/** The one place that decides whether Forge's key is on the page now. */
export const keyShows = (c, name) => name === 'forge' && Boolean(c.ui.forge);
export const forgeKey = (c, name) => keyShows(c, name) && h('div', { class: 'time', key: 'once', role: 'status' }, h('p', {}, 'In Forge, open Settings, Connectors, add one, and paste both of these. The key is shown only once.'),
  c.safe && [copyable(c, c.ui.forge.url, 'address'), copyable(c, c.ui.forge.token, 'key')], h('div', { class: 'acts' }, h('button', { class: 'btn w', on: { click: () => c.set({ forge: null }) } }, 'I have pasted both')));

// ---- projects and limits

export function projects(c) {
  if (!c.st.hub) return null;
  const all = Object.entries(c.st.hub.projects), f = c.ui.project;
  return group('projects', 'Projects', "The only folders agents can be sent to work in. Claude Code and Codex get their own copy of the last commit, without changes you haven't committed.",
    all.map(([name, p]) => {
      const key = `project:${name}`;
      if (f?.old === name) return projectForm(c);
      return h('div', { key: name, class: 'agent' }, row({ key: 'on', title: text(name), under: [status(c, key), status(c, `rm:${key}`)], sub: [p.enabled ? 'On. ' : 'Off. ', code(p.path), p.tests?.length ? ['. May run ', p.tests.map((t, i) => [i > 0 && ', ', code(t)]), ' without asking.'] : '. No test commands.'] },
        toggle(c, { key, label: visible(name), on: p.enabled, flip: (on) => c.s.change(key, { op: 'project_set', name, enabled: on }) })),
      h('div', { class: 'acts', key: 'acts' }, h('button', { class: 'btn sm', disabled: c.offline, id: `edit-${name}`, 'aria-label': `Edit ${visible(name)}`, on: { click: () => c.set({ project: { old: name, name, path: p.path || '', tests: (p.tests || []).join('\n') } }) } }, 'Edit'),
        confirm(c, { key: `rm:${key}`, ask: 'Remove', label: `Remove ${visible(name)}`, lost: `Agents can't work in ${visible(name)} any more. The folder itself stays.`, run: () => c.s.change(`rm:${key}`, { op: 'project_remove', name }) })));
    }),
    f && !f.old ? projectForm(c) : !f && row({ key: 'add', title: all.length ? 'Another project' : 'No projects yet', sub: !all.length && 'Agents have nowhere to work until you add one.', under: status(c, 'project-new') },
      h('button', { class: 'btn sm', id: 'add-project', disabled: c.offline, on: { click: () => c.set({ project: { name: '', path: '', tests: '' } }) } }, 'Add a project')));
}

export const field = ({ id, label, hint, tag = 'input', ...props }) => h('label', { class: 'field', key: id }, h('span', {}, label), h(tag, { name: id, 'aria-label': label, 'aria-describedby': hint && `hint-${id}`, autocomplete: 'off', spellcheck: 'false', ...props }), hint && h('small', { id: `hint-${id}` }, hint));

function projectForm(c) {
  const f = c.ui.project, key = f.old ? `project:${f.old}` : 'project-new', back = f.old ? `edit-${f.old}` : 'add-project';
  const typed = (id) => ({ id, value: f[id], mount: id === (f.old ? 'path' : 'name') ? (el) => el.focus() : null, on: { input: (e) => { f[id] = e.target.value; } } });
  return h('form', { class: 'form', key: `form-${f.old || 'new'}`, 'aria-label': f.old ? `Edit ${visible(f.old)}` : 'Add a project', on: { submit: async (e) => {
    e.preventDefault();
    const r = await c.s.change(key, { op: 'project_set', name: f.name.trim(), path: f.path.trim(), tests: f.tests.split('\n').map((t) => t.trim()).filter(Boolean), ...(f.old ? {} : { enabled: true }) });
    if (r?.ok) c.set({ project: null }, back);
  } } },
  field({ ...typed('name'), label: 'Name', hint: 'Lowercase letters, digits, - and _', disabled: Boolean(f.old) }), field({ ...typed('path'), label: 'Folder', hint: 'The full path on your computer' }),
  field({ ...typed('tests'), label: 'Test commands', hint: 'One per line. Agents may run these without asking.', tag: 'textarea', rows: 3 }), status(c, key),
  h('div', { class: 'acts' }, h('button', { class: 'btn w', type: 'submit', disabled: c.offline || c.s.busy.has(key) }, f.old ? 'Save project' : 'Add project'), h('button', { class: 'btn', on: { click: () => c.set({ project: null }, back) } }, 'Cancel')));
}

const LIMITS = [['runs', 'Working at the same time', [1, 2, 4, 6], String], ['minutes', 'Time for each', [15, 30, 60, 120], (n) => hm(n * 60)], ['messages', 'Messages each may send', [5, 20, 50, 100], String]];
export function limits(c) {
  if (!c.st.hub) return null;
  return group('limits', 'Limits', `An agent stops by itself when its time is up.${c.st.hub.limits.messages ? ' A window you have open stops taking messages after this many, until you type in it.' : ''}`, LIMITS.filter(([id]) => Number.isFinite(c.st.hub.limits[id])).map(([id, title, list, say]) => {
    const now = c.st.hub.limits[id], key = `limit:${id}`, p = c.pending(key);
    return row({ key: id, title, wrap: true, sub: p && Number.isFinite(p.mode) && `${say(p.mode)} is waiting for your phone`, under: !p && status(c, key) },
      seg({ label: title, value: now, options: [...new Set([...list, now])].sort((a, b) => a - b).map((n) => [n, say(n)]), disabled: (n) => c.offline || Boolean(p && n > now), pick: (n) => c.s.change(key, { op: 'limits', [id]: n }) }));
  }));
}

export const KIND_ABOUT = { claude: 'Works with the account you signed in with.', codex: 'Each one has an account of its own.', forge: 'Needs the Forge app to be open.' };
export const kindName = (k) => KINDS[k];
export const keyUntil = (c, client) => client?.expires_at && `Its key works until ${clock(client.expires_at, c.now)}.`;
