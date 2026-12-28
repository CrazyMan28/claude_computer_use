// What the owner needs once: one row for each subject, and each opens a page of its own.

import { h } from '../dom.js';
import { missing, toolView, toSignIn } from '../rules.js';
import { enc, hm, nameOf, visible } from '../view.js';
import { btn, copyable, group, note, row, says, seg, sheet, said, switchRow, text, toggle, val } from '../parts.js';
import { addFolder, editFolder } from '../sheets.js';
import { OLD } from './agent.js';
import phones from './phones.js';

export const PARTS = {
  phones: { name: 'Phones', about: 'They approve what your agents ask for.', view: phones, now: (c) => c.st.phones.map((p) => visible(p.name)).join(', ') || 'None is paired yet' },
  folders: { name: 'Folders agents may work in', about: 'Claude Code and Codex get their own copy of the last commit. Forge works in the real folder.', view: folders, now: (c) => (c.st.hub?.any_folder ? 'Any of your Git projects. Whoever starts an agent picks one' : '') || Object.entries(c.st.hub?.projects || {}).filter(([, p]) => p.enabled).map(([n]) => visible(n)).join(', ') || 'None yet' },
  limits: { name: 'Messages and limits', about: 'An agent stops by itself when its time is up.', view: limits, now: (c) => { const v = c.st.hub; return !v ? 'Needs a newer ccu' : !v.enabled ? 'Messages between agents are off' : `${v.limits.runs} at the same time, ${hm(v.limits.minutes * 60)} each`; } },
  protection: { name: 'Protection', about: 'How the agents that ccu starts run: as you, or as a separate user.', view: protection, now: (c) => (c.st.hub?.isolated ? 'Agents run as a separate user' : c.st.hub?.renew ? 'The separate user has to be renewed' : c.st.hub?.reduced_protection ? 'Agents run as you' : 'Not chosen yet') },
  tools: { name: 'Tools on this computer', about: 'What ccu found, and what it can install.', view: tools, now: (c) => { const n = wrong(c).length; return !c.s.setup ? 'Looking' : c.s.setup.error ? "Can't be read right now" : n ? `${n} need${n === 1 ? 's' : ''} something` : 'All good'; } },
  app: { name: 'This app', about: 'Closing the window keeps it running next to the clock.', view: app, now: (c) => ['ccu ', text(c.st.computer.version || 'version unknown')] },
};

export default function settings(c) {
  const part = Object.hasOwn(PARTS, c.ui.id ?? '') && PARTS[c.ui.id];
  if (part) return h('div', { class: 'one' }, part.view(c));
  return h('div', { class: 'one' }, h('div', { class: 'rows' }, missing(c.st).length > 0 && row({ key: 'setup', title: 'Finish the setup', sub: 'With Claude or by hand', href: '#setup' }),
    !missing(c.st).length && row({ key: 'claude', title: 'Set up with Claude', sub: c.s.setup?.open ? 'Claude Code is open. Answer its questions there' : 'Claude Code opens and asks what to connect or change' }, !c.s.setup?.open && btn('Open', () => openClaude(c), { 'aria-label': 'Open Claude Code for the setup', disabled: c.offline || c.s.busy.has(claudeKey) })),
    Object.entries(PARTS).map(([id, p]) => row({ key: id, title: p.name, sub: p.now(c), href: `#settings/${id}` }))), said(c, claudeKey), noClaude(c));
}

// ---- Claude Code goes through the setup with the owner

export const claudeKey = 'setup:setup_claude';
export async function openClaude(c) {
  const r = await c.s.ask(claudeKey, 'POST', '/v1/setup/setup_claude');
  if (!r?.ok) return;
  c.s.setup = { items: [], ...c.s.setup, open: true }; // the server says when it is closed
  c.set({});
}
export function noClaude(c) {
  const it = c.s.setup?.items?.find((i) => i.id === 'claude'), get = it?.found === false && it.actions?.[0];
  if (it?.busy) return note('claude', '', 'Installing Claude Code. Its window shows how far it is.');
  return get && note('claude', '', "Claude Code isn't on this computer yet. ", resultOf(it) && [text(resultOf(it)), '. '], btn('Install it', () => c.open({ kind: 'install', name: 'Claude Code', action: get })));
}

// ---- folders

function folders(c) {
  if (!c.st.hub) return h('p', { class: 'lead' }, OLD);
  const all = Object.entries(c.st.hub.projects);
  const any = Boolean(c.st.hub.any_folder);
  return h('div', { class: 'rows' }, switchRow(c, { key: 'any', title: 'Agents pick the folder themselves', sub: any ? 'Whoever starts an agent names one of your Git projects. Grok bot and Forge only get the folders below' : 'Off. Agents only get the folders below', room: 'Whoever starts an agent names one of your Git projects. Grok bot and Forge only get the folders below' },
    { key: 'any-folder', label: 'Agents pick the folder themselves', on: any, flip: (on) => c.s.change('any-folder', { op: 'any_folder', on }) }), all.map(([name, p]) => {
    const key = `project:${name}`;
    return switchRow(c, { key: name, title: text(name), sub: h('code', {}, text(p.path)), room: visible(p.path) }, { key, label: `Agents may work in ${visible(name)}`, on: p.enabled, flip: (on) => c.s.change(key, { op: 'project_set', name, enabled: on }) },
      btn(says('', c.pending(`folder:${name}`) ? 'Waiting' : 'Edit', 'Waiting'), () => editFolder(c, name), { id: `folder-${name}`, 'aria-label': `Edit ${visible(name)}`, disabled: c.offline }));
  }), row({ key: 'add', id: 'add-folder', title: 'Add a folder', sub: all.length || any ? null : 'Agents have nowhere to work until you add one', off: c.offline, on: () => addFolder(c) }, c.pending('project-new') && val('off', true)));
}

// ---- messages and limits

export function hubRow(c) {
  const v = c.st.hub;
  if (!v) return h('p', { class: 'note in' }, OLD);
  const words = !v.enabled ? 'Off. Nobody can message anyone' : v.running === false ? "On, but it isn't running" : v.problem ? "On, but it doesn't work right now" : 'On, following the rules of each agent';
  return [switchRow(c, { key: 'hub', title: 'Messages between agents', sub: words }, { key: 'hub', label: 'Messages between agents', on: v.enabled, flip: (on) => c.s.change('hub', { op: 'hub', enabled: on }) }),
    v.problem && h('p', { class: 'note bad in', key: 'why', role: 'status' }, text(v.problem))];
}

const LIMITS = [['runs', 'Agents at the same time', [1, 2, 4, 6], String], ['minutes', 'Time for each', [15, 30, 60, 120], (n) => hm(n * 60)], ['messages', 'Messages each may send', [5, 20, 50, 100], String]];
function limits(c) {
  const v = c.st.hub;
  return h('div', { class: 'rows' }, hubRow(c), v && LIMITS.filter(([id]) => Number.isFinite(v.limits[id])).map(([id, title, list, say]) => {
    const now = v.limits[id], key = `limit:${id}`, p = c.pending(key);
    return row({ key: id, title, cls: 'wrap', sub: id === 'messages' && 'An open window also stops taking messages after this many, until you type in it' },
      seg({ label: title, value: now, wait: p?.mode, options: [...new Set([...list, now, ...(Number.isFinite(p?.mode) ? [p.mode] : [])])].sort((a, b) => a - b).map((n) => [n, say(n)]), disabled: (n) => c.offline || Boolean(p && n > now && n !== p.mode),
        pick: (n) => (p && n === p.mode ? c.waits(key, p) : n === now && !p && !c.s.busy.has(key) ? null : c.s.change(key, { op: 'limits', [id]: n })) }));
  }));
}

// ---- where agents run

/** Windows asks for its own permission. Then a window opens to sign in. */
export const isolating = (c) => c.ui.isolating && typeof c.ui.isolating !== 'object';
export const isolateButton = (c, words = 'Set it up', agent) => btn(isolating(c) && c.ui.isolating === (agent || true) ? 'Waiting for the window that opened' : words, () => c.isolate(agent), { cls: 'y', key: agent || 'all', disabled: c.offline || isolating(c) });
/** Each Codex has a sign-in of its own. A separate user signs in through ccu's window, and the owner in their browser. */
const signInAction = (agent) => `signin_codex:${agent}`;
export const signInButton = (c, agent) => { const id = signInAction(agent), key = `setup:${id}`; return c.st.hub?.isolated ? isolateButton(c, 'Sign in', agent) : btn('Sign in', () => c.s.ask(key, 'POST', `/v1/setup/${enc(id)}`), { cls: 'y', key: agent, disabled: c.offline || c.s.busy.has(key) }); };
export const signInProblem = (c, agent) => [isolateProblem(c, agent), said(c, `setup:${signInAction(agent)}`)];
/** What went wrong, until it is solved another way. `only` is the agent it is asked for; without it, the agent is named. */
export function isolateProblem(c, only) {
  const { problem, agent } = c.ui.isolating || {}, over = agent === true ? c.st.hub?.isolated : !toSignIn(c.st).includes(agent);
  return typeof problem === 'string' && !over && (!only || only === agent) && note('isolate', 'bad', !only && agent !== true && `${agentName(c, agent)}: `, text(problem));
}
export const agentName = (c, a) => (a === 'claude' ? 'Claude Code' : nameOf(c.st, a));

function protection(c) {
  const v = c.st.hub, todo = toSignIn(c.st);
  if (!v) return h('p', { class: 'lead' }, OLD);
  return [h('div', { class: 'rows', key: 'rows' },
    (!(v.isolated || v.renew) || v.reduced_protection) && switchRow(c, { key: 'reduced', title: 'Run agents as me', sub: v.isolated || v.renew ? "You don't need this any more" : "The simplest, and everything works. They could read and change all your files and ccu's settings" }, { key: 'reduced', label: 'Run agents as me', on: v.reduced_protection, flip: (on) => c.s.change('reduced', { op: 'reduced_protection', on }) }),
    row({ key: 'own', title: `A ${SEPARATE}`, sub: v.isolated ? "On. Claude Code and Codex can't reach your files" : v.renew ? `ccu was updated, so this has to be renewed before agents can start. ${WINDOWS ? 'Windows' : 'Your computer'} asks you once` : `Optional. Agents can't open your files then. ${WINDOWS ? 'Windows' : 'Your computer'} asks you once` }, !v.isolated && isolateButton(c, v.renew ? 'Renew it' : undefined)),
    todo.map((a) => row({ key: a, title: `Sign in to ${agentName(c, a)}`, sub: v.isolated ? 'As the separate user, so your own sign-in stays as it is' : 'It has a sign-in of its own, so your other Codex stays as it is' }, signInButton(c, a)))),
  said(c, 'reduced'), isolateProblem(c), !v.isolated && todo.map((a) => signInProblem(c, a)), h('p', { class: 'ab', key: 'forge' }, 'Forge always works as you, in your real folders.')];
}
export const WINDOWS = /^Win/.test(navigator.platform);
export const SEPARATE = WINDOWS ? 'separate Windows user' : 'separate user';

// ---- what is on this computer

const views = (c) => (c.s.setup?.items || []).map((i) => [i, toolView(c.st, i)]);
const wrong = (c) => views(c).filter(([, t]) => t.state !== 'in' && !t.optional);
function tools(c) {
  const v = c.s.setup, all = views(c).filter(([, t]) => !t.optional), spare = views(c).filter(([, t]) => t.optional).map(([i]) => visible(i.name));
  return [v?.error && note('error', 'bad', text(v.error)), !v && h('p', { class: 'lead', role: 'status', key: 'reading' }, 'Looking at what is here'),
    all.length > 0 && h('div', { class: 'rows', key: 'all' }, all.sort(([, a], [, b]) => (a.state === 'in') - (b.state === 'in')).map(([i, t]) => tool(c, i, t))),
    spare.length > 0 && h('p', { class: 'ab', key: 'spare' }, `Not on this computer: ${spare.join(', ')}.`)];
}
const resultOf = (i) => i.last_result && (typeof i.last_result === 'object' ? i.last_result.text || i.last_result.detail || i.last_result.error : i.last_result);
function tool(c, i, t) {
  const actions = Array.isArray(i.actions) ? i.actions : [], busy = i.busy || (c.s.setup.busy && actions.some((a) => a.id === c.s.setup.busy)), words = [t.facts.map((x, k) => (k ? x[0].toLowerCase() + x.slice(1) : x)).join(', '), t.state !== 'in' && t.words && !t.command && ['. ', text(t.words)], resultOf(i) && ['. ', text(resultOf(i))]];
  return row({ key: i.id, title: text(i.name), sub: busy ? 'Working on it' : words }, h('div', { class: 'acts' },
    t.command && btn('How', () => c.open({ kind: 'command', words: t.words, command: t.command, title: visible(i.name) }), { 'aria-label': `How to connect ${visible(i.name)}` }),
    actions.map((a) => btn(text(a.label), () => c.open({ kind: 'install', name: visible(i.name), action: a }), { key: a.id, 'aria-label': `${visible(a.label)}: ${visible(i.name)}`, disabled: c.offline || Boolean(busy) || c.s.busy.has(`setup:${a.id}`) }))));
}
/** Only what is shown here runs. */
export function installSheet(c, { name, action }) {
  const key = `setup:${action.id}`;
  return sheet(c, { id: 'install', title: `${visible(action.label)}: ${name}`, wide: true }, h('p', {}, 'ccu runs this command and nothing else:'), h('pre', { tabindex: '0', 'aria-label': 'The command' }, text(action.command || '')),
    btn(`${visible(action.label)} now`, async () => { const at = c.mine(), r = await c.s.ask(key, 'POST', `/v1/setup/${enc(action.id)}`); if (r?.ok) at.close(); c.s.readSetup(); }, { cls: 'w wide', disabled: c.offline || c.s.busy.has(key) }), said(c, key));
}
export const commandSheet = (c, { title, words, command }) => sheet(c, { id: 'command', title, wide: true }, h('p', {}, text(words)), copyable(c, command, 'command'));

// ---- the app itself

function app(c) {
  return h('div', { class: 'rows' }, c.ui.login !== null && row({ key: 'login', title: 'Open when I sign in to this computer', sub: 'So you hear about requests' }, toggle(c, { key: 'login', label: 'Open when I sign in to this computer', on: c.ui.login, flip: async (on) => {
    const r = await c.s.ask('login', 'POST', '/host/login-item', { on });
    if (r?.ok) c.set({ login: Boolean(r.body.on) });
  } })), row({ key: 'version', title: 'Version', sub: ['ccu ', text(c.st.computer.version || 'version unknown')] }));
}
