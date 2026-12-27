// Everything about one agent: what it may do, whom it may message, and, on the
// computer, its hooks, its connection and the ones ccu starts.

import { h } from '../dom.js';
import { agentsOf, callers, connection, hooksOff, hookView, kindsToAdd, KINDS, level, levelOps, moreName, moreRules, OPEN, rulesOf, together, toSignIn, TRUST } from '../rules.js';
import { ago, clock, Cap, enc, nameOf, own, timeLeft, toSeconds, visible, whoName } from '../view.js';
import { btn, choices, group, note, row, sure, switchRow, text, toggle, val, waitWords } from '../parts.js';
import { showHook, startAgent } from '../sheets.js';

const ABOUT = {
  grok: 'You talk to it in its own app. It comes in over the internet, only while you let it.', 'claude-code': 'The Claude Code windows on this computer.',
  codex: 'The Codex windows on this computer.', cursor: 'The Cursor windows on this computer. In Cursor, ccu has to be on under Settings, MCP.', forge: 'The Forge app on this computer.',
};
export function about(c, id) {
  const at = connection(c.st, id, c.now), client = own(c.st.clients, id), until = client?.expires_at && toSeconds(client.expires_at) > c.now && `Its key works until ${clock(client.expires_at, c.now)}.`;
  // How it is doing. On the computer the list at the side has a dot for it, so only what is wrong is said.
  return [(c.phone || (!at.live && id !== 'grok' && !c.st.locked)) && `${at.words}.`, c.phone ? null : own(ABOUT, id) || (client?.loopback_only ? 'On this computer only, with a key of its own.' : 'With a key of its own, from this computer or another one.'), until].filter(Boolean).join(' ');
}

/** A message rule that is off does what it says in any case, so why it wouldn't count is of no use there. */
const reason = (x) => (x.mode === 'off' && !x.key.startsWith('window:') ? '' : x.why);
const ruleRow = (c, who, x, said) => row({ key: x.key, id: `r-${x.key}`, title: x.name || x.title, sub: (!said && reason(x)) || (c.phone || (x.name && !x.room) ? null : x.about), room: c.phone ? null : x.room, on: () => c.open({ kind: 'rule', who, key: x.key }) }, val(x.mode, c.pending(x.key)));
/** On the phone, what is the same for all of them is said once, above them. */
function rules(c, who, id, title, first, list) {
  const why = c.phone && list.length > 1 && list.every((x) => reason(x) === reason(list[0])) && reason(list[0]);
  return list.length > 0 && group(id, title, [first, why && h('p', { class: 'note', key: 'why' }, why.replace(/^It (doesn't|may)/, (_, x) => `They ${x === 'may' ? x : "don't"}`))], list.map((x) => ruleRow(c, who, x, Boolean(why))));
}

export default function agent(c) {
  const id = c.ui.id, s = c.st;
  if (!callers(s).includes(id)) return h('p', { class: 'lead' }, 'This agent is no longer there.');
  const { computer, messages } = rulesOf(s, id), grok = id === 'grok', app = s.connect.find((x) => x.name === id);
  const here = [rules(c, id, 'here', c.phone ? 'On your computer' : 'On this computer', grok && "With its own key from this computer, also while it can't come in from the internet.", computer),
    !s.hub ? group('messages', 'Messages', OLD) : rules(c, id, 'messages', 'Agents it may message', grok ? 'You approve each message, because it comes in from the internet.' : 'ccu starts them when a message comes in.', messages.filter((x) => !x.key.startsWith('talk:'))) || group('messages', 'Agents it may message', 'There is no agent to message yet.'),
    rules(c, id, 'windows', 'Open windows it may message', c.phone && 'The message shows up in the window you have open.', messages.filter((x) => x.key.startsWith('talk:')))];
  const alone = !grok && !app && !own(s.clients, id) && OPEN.includes(id);
  const main = grok ? access(c) : alone ? byHand(c, id) : app && !app.connected ? connect(c, app) : all(c, id);
  if (c.phone) return [main, moreRow(c, id), here];
  return h('div', { class: 'cols' }, h('div', { class: 'cl' }, main, moreRow(c, id), hooks(c, id), messaged(c, id)), h('div', { class: 'cl' }, here));
}
export const OLD = 'This version of ccu is too old for this. Update ccu on your computer.';

// ---- the one choice over everything

const means = (c) => { const pc = c.phone ? 'your computer' : 'this computer'; return { off: `No messages, no use of ${pc} through ccu`, ask: `You approve each message and each use of ${pc}`, allow: `Messages and use of ${pc} go ahead without asking you` }; };
function all(c, who) {
  const mode = level(c.st, who), key = `level:${who}`, { computer, messages } = rulesOf(c.st, who);
  if (!mode) return null;
  const sets = `one sets all ${computer.length + messages.length} rules for messages and ${c.phone ? 'your' : 'this'} computer`, mixed = `Mixed now. Pressing ${sets}`;
  return h('section', { class: 'grp', key: 'all', 'aria-labelledby': 'h-all' }, h('h2', { id: 'h-all' }, 'What may it do?'), h('p', { class: 'ab says', 'data-room': mixed }, h('span', {}, mode === 'mix' ? mixed : `Pressing ${sets}`)),
    choices(c, { key, label: `What ${whoName(c.st, who)} may do`, mode, means: means(c), pick: (m) => setAll(c, who, m) }));
}
/** What gets stricter counts at once. The rest is one question on the phone. Another press meanwhile replaces this one. */
async function setAll(c, who, mode) {
  const key = `level:${who}`, { now, ask } = levelOps(c.st, who, mode, (k) => Boolean(c.pending(k))), mine = c.ui.setting = {};
  if (now.length) { const r = await c.s.change(key, now); if (!r?.ok || c.ui.setting !== mine) return; }
  if (ask.length) await c.s.change(key, ask, now.length > 0);
}

// ---- Grok bot, which has times instead

function access(c) {
  const s = c.st, timed = (k, title, shut) => {
    const v = s[k], on = Boolean(v?.on);
    if (!v) return row({ key: k, title, sub: OLD });
    return switchRow(c, { key: k, title, sub: on ? `${k === 'screen' ? (v.level === 'control' ? 'Sees it, clicks and types. ' : 'Sees it, and nothing more. ') : ''}${Cap(timeLeft(v.until, c.now))}` : shut, room: 'Sees it, clicks and types. 15:00 left' },
      { key: k, label: title, on, off: s.locked, flip: (to) => (to ? c.open({ kind: 'open', what: k }) : c.s.ask(k, 'POST', `/v1/${k}`, { on: false })) });
  };
  const v = s.remote;
  return group('access', 'What may it do now?', null,
    timed('remote', 'Let Grok bot in', "Off. It can't reach your computer"), timed('screen', 'Your screen', 'Closed'),
    row({ key: 'signin', id: 'signin', title: v?.connected ? 'Signed in' : 'Sign in', sub: v?.connected ? 'Its address, or sign it out' : 'The address Grok needs, and its code', on: () => c.open({ kind: 'signin' }) }),
    [v?.problem, v?.blocked].filter(Boolean).map((x, i) => h('p', { class: 'note in bad', key: `why${i}`, role: 'status' }, text(x))));
}

// ---- its connection

/** Connecting makes a key, so it waits for the phone. Forge's key is shown once, to paste. */
function connect(c, x) {
  const key = `connect:${x.name}`, label = visible(x.label || x.name), p = c.pending(key), waits = Boolean(p || x.pending);
  if (c.phone) return h('p', { class: 'lead', key: 'connect' }, 'You can connect it on your computer. What you set here counts once it is.');
  const go = async () => {
    if (p) return c.waits(key, p);
    const r = await c.s.ask(key, 'POST', '/v1/connect', { name: x.name });
    if (r?.ok && r.body.token) c.open({ kind: 'forge', url: r.body.url, token: r.body.token });
  };
  return group('connect', `Connect ${label}`, x.found ? `Then ${label} can ask ccu before it messages others. It may do nothing until you say so.` : `ccu didn't find ${label} on this computer. Install it first.`,
    x.found && h('div', { class: 'pad' }, btn(waits ? 'Waiting for your phone' : 'Connect', go, { cls: 'y wide', 'aria-label': waits ? null : `Connect ${label}`, disabled: c.offline || c.s.busy.has(key) || (waits && !p) })));
}
/** Claude Code is connected by `ccu setup`, which knows how. */
function byHand(c, id) {
  const name = whoName(c.st, id);
  if (c.phone) return h('p', { class: 'lead', key: 'connect' }, 'Run "ccu setup" on your computer to connect it.');
  return group('connect', `Connect ${name}`, `Then ${name} can ask ccu before it messages others.`, row({ key: 'how', title: 'Run one command', sub: 'ccu setup', on: () => c.open({ kind: 'command', title: `Connect ${name}`, words: 'Open a terminal and run this. It keeps your settings.', command: 'ccu setup' }) }));
}
function key(c, id, app) {
  const client = own(c.st.clients, id), name = whoName(c.st, id), k = `client:${id}`;
  if (!client || (app && !app.connected)) return null;
  const out = toSeconds(client.expires_at) !== null && toSeconds(client.expires_at) <= c.now, gone = `${name}'s key stops working, and its rules are deleted: whom it may message and what it may do here.`;
  return group('key', 'Connection', null, switchRow(c, { key: 'on', title: `${name} may use ccu`, sub: out ? `Its key ran out ${clock(client.expires_at, c.now)}` : client.enabled ? 'On' : 'Paused. Its key and its rules are kept' },
    { key: k, label: `${name} may use ccu`, on: client.enabled, flip: (on) => c.s.change(k, { op: 'client_rules', name: id, enabled: on }) }),
  // The phone's page may not do these.
  c.phone ? null : app ? row({ key: 'off', title: 'Disconnect it', sub: 'Deletes its key and its rules' }, sure(c, { words: 'Disconnect', label: `Disconnect ${name}`, lost: gone, no: 'Keep it connected', run: () => c.s.ask(`off:${id}`, 'POST', '/v1/connect', { name: id, on: false }) }))
    : id !== 'claude-code' && row({ key: 'rm', title: 'Remove it', sub: 'Deletes its key and its rules' }, sure(c, { words: 'Remove', label: `Remove ${name}`, lost: gone, run: () => c.s.change(`rm:client:${id}`, { op: 'client_remove', name: id }) })));
}

// ---- hooks: how an open window asks ccu, and gets messages

const DOES = { check: 'Asks ccu before it uses a tool of its own', messages: 'Shows messages from other agents in the window' };
function hooks(c, id) {
  const s = c.st, name = whoName(s, id), app = s.hooks?.find((x) => x.app === id), open = s.windows.filter((w) => w.app === id);
  if (!OPEN.includes(id)) return null;
  if (!app) return group('hooks', `In the ${name} windows you open`, OLD);
  const shut = Boolean(app.problem) && !hooksOff(app);
  return group('hooks', `In the ${name} windows you open`, app.problem && h('p', { class: 'note bad', key: 'problem' }, text(app.problem), shut && '. Until that is fixed, nothing in it can be changed here.'),
    app.ours.map((o) => {
      const v = hookView(app, o.id), k = `hook:${id}/${v.id}`, on = v.act === 'Remove' || v.state === 'bad', ran = v.ran ? `Last ran ${ago(v.ran, c.now)}` : 'Not used yet';
      const sub = on && c.pending(k)?.mode === 'off' ? `${waitWords(c)} to turn it off` : v.trust ? TRUST : ['bad', 'off', 'unknown'].includes(v.state) ? `${v.words}${v.state === 'bad' ? '. It may not work now' : ''}` : on ? `${own(DOES, v.id)}. ${ran}` : own(DOES, v.id);
      return row({ key: v.id, id: `row-${k}`, title: v.name, sub, room: [`${own(DOES, v.id)}. Last ran 59 minutes ago`, TRUST] },
        v.state === 'bad' && btn('Repair', () => showHook(c, id, v, name), { 'aria-label': `Repair ${v.name} in ${name}`, disabled: c.offline || shut || Boolean(c.pending(k)) }),
        toggle(c, { key: k, label: `${v.name} in ${name}`, on, off: shut || app.found === false || o.pending, flip: (to) => (to ? showHook(c, id, v, name) : c.s.ask(k, 'POST', '/v1/hooks', { app: id, hook: v.id, on: false })) }));
    }),
    open.map((w) => row({ key: w.id, title: ['A window is open in ', text(w.folder)], sub: [w.busy ? 'Working' : 'Ready for you to type', w.waiting > 0 && `${w.waiting} message${w.waiting > 1 ? 's' : ''} not shown yet`].filter(Boolean).join('. ') })));
}

// ---- the ones ccu starts when somebody messages it

function messaged(c, id) {
  const s = c.st, name = whoName(s, id), kind = id === 'claude-code' ? 'claude' : id, mine = s.hub ? agentsOf(s, id) : [], todo = toSignIn(s);
  if (id === 'grok') return s.hub && group('messaged', 'When it is messaged', 'Nobody can message Grok bot. It sends messages and never gets any.');
  if (!s.hub || !own(KINDS, kind)) return null;
  return group('messaged', 'When it is messaged', kind === 'forge' ? 'Forge has to be open. It works in your real folder.' : 'ccu starts it in the background, on its own copy of one of your folders.',
    mine.map((b) => {
      const a = s.hub.agents[b], sign = kind !== 'forge' && todo.includes(kind === 'claude' ? 'claude' : b);
      return row({ key: b, id: `mine-${b}`, title: nameOf(s, b), sub: a.blocked ? text(a.blocked) : sign ? 'Needs you to sign in' : !s.hub.enabled ? 'Messages between agents are off' : a.enabled ? 'On. It can be messaged' : 'Off, so nobody can message it', on: () => c.open({ kind: 'agent', id: b }) });
    }),
    kindsToAdd(s).includes(kind) && row({ key: 'add', id: 'add-agent', title: mine.length ? `Add another ${KINDS[kind]}` : `Let others message ${name}`, sub: mine.length ? 'Each has an account of its own' : 'Nobody can message it yet', on: () => startAgent(c, kind) }, c.pending(`agent-new:${kind}`) && val('off', true)));
}

// ---- the rest, on a page of its own

const foreign = (c, id) => !c.phone && c.st.hooks?.find((x) => x.app === id)?.others || [];
/** Right under the one choice, because that doesn't change any of these. */
function moreRow(c, id) {
  const { windows, background } = moreRules(c.st, id), list = [...windows, ...background], held = key(c, id, c.st.connect.find((x) => x.name === id));
  if (!list.length && !held && !foreign(c, id).length) return null;
  const what = [background.length && 'background messages', held && 'its connection'].filter(Boolean).join(' and '), all0 = level(c.st, id) && list.length > 0;
  return h('div', { class: 'rows', key: 'more' }, row({ key: 'more', id: 'more', title: moreName(c.st, id), sub: [what && (windows.length ? `Also ${what}` : Cap(what)), all0 && 'The choice above leaves these alone'].filter(Boolean).join('. ') || (windows.length ? 'What it may do with its own tools' : 'Hooks from other tools'), href: `#agents/${enc(id)}/more` }, list.length > 0 && val(together(list))));
}

/** What most people never change. */
export function more(c) {
  const id = c.ui.id, name = whoName(c.st, id), { windows, background } = moreRules(c.st, id), others = foreign(c, id), held = key(c, id, c.st.connect.find((x) => x.name === id));
  if (!callers(c.st).includes(id)) return h('p', { class: 'lead' }, 'This agent is no longer there.');
  if (!windows.length && !background.length && !held && !others.length) return h('p', { class: 'lead' }, 'There is nothing more to set here.');
  const left = [rules(c, id, 'own', `In the ${name} windows you open`, "What it may do with its own tools. Its own questions still come up in the window.", windows), held,
    others.length > 0 && group('others', 'Hooks from other tools', null, row({ key: 'others', title: 'ccu shows these and never changes them', sub: others.map((o, i) => [i > 0 && ', ', text(o.name)]), on: () => c.open({ kind: 'others', app: id }) }))];
  const right = [...Map.groupBy(background, (x) => x.key.slice(5).split('>')[0])].map(([a, list]) => rules(c, id, `bg-${a}`, `${nameOf(c.st, a)} in the background`, 'When ccu starts one, that one may message these. Two that ccu started can only talk if the same app started both.', list));
  return c.phone ? [left, right] : h('div', { class: 'cols' }, h('div', { class: 'cl' }, left), right.length > 0 && h('div', { class: 'cl' }, right));
}
