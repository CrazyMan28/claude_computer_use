// Who may do what, read from the state. The server decides; this only finds the
// rule, the choices that exist for it, and the request that waits to change it.

import { Cap, commandIn, hm, HOOK, nameOf, obj, opsOf, own, OWN_WINDOW, partyTo, preview, TIER, toName, toSeconds, visible, whoName } from './view.js';

export const MODES = ['off', 'ask', 'allow'];
const isMode = (m) => (m === 'ask' || m === 'allow' ? m : 'off');

// ---- who may message whom. Callers connect to ccu; targets are the agents it starts.

/** Grok comes in from the internet, so the server never lets it go ahead without asking. */
export const modesFor = (caller) => (caller === 'grok' ? ['off', 'ask'] : MODES);
/** While a looser rule waits for the phone, what is stricter than the rule now can still be picked. */
export const blocked = (mode, now, wait) => Boolean(wait) && mode !== now && MODES.indexOf(mode) >= MODES.indexOf(now);
export const targets = (s) => Object.keys(s.hub?.agents || {});
export const pairMode = (s, caller, target) => isMode(own(s.hub?.pairs, `${caller}>${target}`));

/** Why a rule for messaging this agent doesn't count right now. */
export const idle = (s, target) => (!s.hub.enabled ? "It doesn't count while messages between agents are off." : s.hub.agents[target]?.enabled ? '' : `It doesn't count while ${nameOf(s, target)} is turned off.`);

const here = (s, app) => Boolean(s.hooks?.some((h) => h.app === app && (h.found || h.ours.some((o) => o.installed))));
/** The apps whose open windows can send and get messages. Cursor only where it is, because most people don't have it. */
export const OPEN = ['claude-code', 'codex', 'cursor'];
export const openApps = (s) => OPEN.filter((a) => a !== 'cursor' || here(s, a));

/** The known ones first, then others with a key, then whoever still has a rule from before. */
export function callers(s) {
  const known = ['claude-code', 'codex', 'cursor', 'forge'].filter((n) => s.connect.some((c) => c.name === n && (n !== 'cursor' || c.found || c.connected)) || own(s.clients, n) || here(s, n));
  const left = Object.keys(s.hub?.pairs || {}).filter((p) => isMode(s.hub.pairs[p]) !== 'off').map((p) => p.split('>')[0]);
  return [...new Set(['grok', ...known, ...Object.keys(s.clients), ...left])];
}

const KIND_OF = { 'claude-code': 'claude', codex: 'codex', forge: 'forge' };
/** The agents ccu starts that belong to one connection's page, and back. */
export const agentsOf = (s, caller) => targets(s).filter((t) => own(KIND_OF, caller) && s.hub.agents[t]?.kind === KIND_OF[caller]);
export const pageOf = (s, agent) => Object.keys(KIND_OF).find((k) => KIND_OF[k] === s.hub.agents[agent]?.kind) || 'claude-code';

/** How one connection is doing. `dot` is only ever shown next to the words. */
export function connection(s, id, now) {
  const say = (dot, words) => ({ dot, words, live: dot === 'on' });
  if (s.locked) return say('shut', 'Stopped');
  if (id === 'grok') {
    if (!s.remote?.on) return say('shut', "Can't reach your computer");
    return s.remote.connected ? say('on', `Connected, ${hm((toSeconds(s.remote.until) ?? now) - now)} left`) : say('off', 'Open, not signed in');
  }
  const client = own(s.clients, id), app = s.connect.find((c) => c.name === id);
  if (!client || (app && !app.connected)) return say('off', app && !app.found ? 'Not found here' : 'Not connected');
  if (client.enabled === false) return say('off', 'Paused');
  if (toSeconds(client.expires_at) !== null && toSeconds(client.expires_at) <= now) return say('off', 'Its key ran out');
  return say('on', 'Connected');
}

// ---- messages between agents, and into windows the owner opened

export const talkAgents = (s) => targets(s).filter((t) => ['claude', 'codex'].includes(s.hub.agents[t]?.kind));
export const talkMode = (s, sender, receiver) => isMode(own(s.hub?.talk, `${sender}>${receiver}`));
export const talkModes = (sender, receiver) => (sender === '@grok' || (!sender.startsWith('@') && receiver.startsWith('@')) ? ['off', 'ask'] : MODES);

export const windowApps = (s) => openApps(s).filter((a) => obj(own(s.hub?.windows, a)));
export const windowMode = (s, app, what) => isMode(own(own(s.hub?.windows, app), what));

// ---- hooks

/** ccu knows the file, but Claude Code is told in it to run no hooks at all. */
export const hooksOff = (h) => /\bdisableAllHooks\b/.test(h.problem || '');

/** in, no, bad (needs repair), off (the app's own settings), trust (Codex may not run it yet) or unknown. */
export function hookState(s, app, id) {
  const h = s.hooks?.find((x) => x.app === app), o = h?.ours.find((x) => x.id === id);
  if (!h || (h.problem && !hooksOff(h))) return 'unknown';
  if (!o?.installed) return 'no';
  return h.problem ? 'off' : o.outdated ? 'bad' : app === 'codex' && toSeconds(o.last_ran) === null ? 'trust' : 'in';
}

/** Codex asks its owner once about each hook, and until then nobody can see whether it did. */
export const TRUST = 'Codex runs it only after you trust it: type /hooks in Codex.';
const HOOK_WORDS = { in: ['Installed', 'Remove'], no: ['Not installed', 'Install'], bad: ['Needs repair', 'Repair'], off: ['Installed, but switched off', 'Remove'], unknown: ["Can't tell", 'Install'] };
export function hookView(h, id) {
  const o = h.ours.find((x) => x.id === id), at = hookState({ hooks: [h] }, h.app, id), state = at === 'trust' ? 'in' : at, [words, act] = HOOK_WORDS[state];
  return { id, name: own(HOOK, id) || visible(id), state, words, act, ran: toSeconds(o.last_ran), trust: at === 'trust', events: o.events };
}

export function hooksWords(h) {
  if (hooksOff(h)) return 'Switched off';
  if (h.problem) return "Can't be read";
  const on = h.ours.filter((o) => o.installed), bad = on.filter((o) => o.outdated).length;
  if (bad) return `${bad} need${bad === 1 ? 's' : ''} repair`;
  if (!on.length) return 'None installed';
  return on.length < h.ours.length ? `${on.length} of ${h.ours.length} installed` : on.length === 2 ? 'Both installed' : 'Installed';
}

// ---- tool rules. The server says "deny"; every page says "off".

export const TIERS = ['read', 'control', 'dangerous'];
export const toRule = (mode) => (mode === 'off' ? 'deny' : mode);
export const tierMode = (client, tier) => isMode(own(client.tiers, tier));
export const toolMode = (client, tool) => (own(client.tools, tool) === undefined ? 'default' : isMode(client.tools[tool]));

/** The tools whose own rule says something else than their group. */
export function apart(s, who, tier) {
  const client = s.clients[who];
  return toolsByTier(s)[tier].filter((t) => !['default', tierMode(client, tier)].includes(toolMode(client, t)));
}

export function toolsByTier(s) {
  const out = { read: [], control: [], dangerous: [] };
  for (const [tool, tier] of Object.entries(s.tools)) (own(out, tier) || out.dangerous).push(tool);
  return out;
}

/** What a switch shows. "on" only ever comes from the server. */
export function switchView({ on, pending, blocked, offline, busy }) {
  const waiting = Boolean(pending);
  return { on: Boolean(on), waiting, disabled: Boolean(offline || busy || ((waiting || blocked) && !on)) };
}

// ---- every rule of one connection, ready to show and to change

/** `says` has the choices that exist, each with what it means. `why` is why the rule doesn't count right now,
 * and `room` the longest that can say, for rules that a hook on the same page can switch off. `needs` is that hook, if it is off. */
const rule = (key, title, about, mode, says, op, why = '', to = '', room = '', needs = null) => ({ key, title, about, mode, says, modes: Object.keys(says), op, why, to, room, needs });
/** The receiver as the name of a row. The label that the owner gave it stays as it was written. */
const rowName = (s, to, b) => (to === nameOf(s, b) ? to : Cap(to));
const each = (modes, says) => Object.fromEntries(modes.map((m) => [m, says[m]]));
const MESSAGE = { off: "It can't send any", ask: 'You approve each message on your phone', allow: 'It goes ahead without asking you' };
const USE = { off: "It can't do this", ask: 'You approve each time on your phone', allow: 'It goes ahead without asking you' };
/** Its own questions still come up in the window, so ccu's yes is not the last word there. */
const FILES = { ...USE, allow: 'ccu lets it go ahead' };

function pairRule(s, a, b) {
  const to = toName(s, a, b);
  return { ...rule(`pair:${a}>${b}`, `Message ${to}`, s.hub.agents[b]?.kind === 'forge' ? 'Forge works in your real folder' : 'ccu starts it on a copy of your folder',
    pairMode(s, a, b), each(modesFor(a), MESSAGE), (mode) => ({ op: 'pair_set', caller: a, target: b, mode }), idle(s, b), to), name: rowName(s, to, b) };
}

const HOOK_WHY = {
  no: (hook, app) => `It doesn't count, because ${hook} is off in ${app}.`, bad: (hook, app) => `It may not count, because ${hook} in ${app} needs repair.`,
  off: (_, app) => `It doesn't count, because hooks are switched off in the settings of ${app}.`, trust: (hook, app) => `It may not count yet. Type /hooks in ${app} and trust ${hook}.`,
  unknown: (_, app) => `ccu can't read the settings of ${app}, so it can't tell whether this counts.`,
};
const hookRoom = (s, app, id) => HOOK_WHY.no(HOOK[id], whoName(s, app));
const hookOff = (s, app, id) => (hookState(s, app, id) === 'no' ? { app, id } : null);
const hookWhy = (s, app, id) => own(HOOK_WHY, hookState(s, app, id))?.(HOOK[id], whoName(s, app)) || '';

function talkRule(s, a, b) {
  const to = partyTo(s, a, b), window = b.startsWith('@'), modes = talkModes(a, b);
  return { ...rule(`talk:${a}>${b}`, `Message ${to}`, window ? 'It shows up in the window you have open' : 'While both are working', talkMode(s, a, b), each(modes, MESSAGE),
    (mode) => ({ op: 'talk_set', sender: a, receiver: b, mode }), !s.hub.enabled ? idle(s, '') : window ? hookWhy(s, b.slice(1), 'messages') : '', to, window ? hookRoom(s, b.slice(1), 'messages') : '', window ? hookOff(s, b.slice(1), 'messages') : null), name: rowName(s, to, b) };
}
const tierRule = (s, who, t) => rule(`tier:${who}:${t}`, TIER[t].name, TIER[t].about, tierMode(s.clients[who], t), USE, (mode) => ({ op: 'client_rules', name: who, tiers: { [t]: toRule(mode) } }));
const windowRule = (s, app, k) => rule(`window:${app}:${k}`, OWN_WINDOW[k].name, OWN_WINDOW[k].about, windowMode(s, app, k), FILES, (mode) => ({ op: 'window_rules', app, [k]: toRule(mode) }), hookWhy(s, app, 'check'), '', hookRoom(s, app, 'check'), hookOff(s, app, 'check'));

export function rulesOf(s, who) {
  const windows = s.hub?.talk && ['grok', ...openApps(s)].includes(who) ? openApps(s).map((b) => talkRule(s, `@${who}`, `@${b}`)) : [];
  return { computer: own(s.clients, who) ? TIERS.map((t) => tierRule(s, who, t)) : [], messages: [...targets(s).map((b) => pairRule(s, who, b)), ...windows] };
}

/** What most people never change: its own tools in windows the owner opens, and messages of the agents ccu started. */
export function moreRules(s, who) {
  const mine = s.hub?.talk ? agentsOf(s, who).filter((a) => talkAgents(s).includes(a)) : [];
  return { windows: windowApps(s).includes(who) ? Object.keys(OWN_WINDOW).map((k) => windowRule(s, who, k)) : [],
    background: mine.flatMap((a) => [...talkAgents(s), ...openApps(s).map((x) => `@${x}`)].map((b) => talkRule(s, a, b))) };
}

/** The tools of one connection whose own rule isn't `mode`. */
const odd = (client, mode) => Object.keys(obj(client.tools) || {}).filter((t) => !['default', mode].includes(toolMode(client, t)));

/** What the page with the rest of a connection's rules is called. The commands are what people look for. */
export const moreName = (s, who) => (moreRules(s, who).windows.length ? 'Its own files and commands' : 'More settings');

/** One word for a few rules: what all of them are set to, or `mix`. */
export const together = (list) => { const modes = new Set(list.map((x) => x.mode)); return modes.size > 1 ? 'mix' : [...modes][0] || null; };

/** What everything one connection may do is set to: a mode, `mix`, or null where one choice for all of it makes no sense. */
export function level(s, who, at = (x) => x.mode) {
  const client = own(s.clients, who), app = s.connect.find((x) => x.name === who);
  if (who === 'grok' || !client || app?.connected === false) return null;
  const { computer, messages } = rulesOf(s, who), modes = new Set([...computer, ...messages].map(at)), [mode] = modes;
  return modes.size > 1 || odd(client, mode).some((t) => at({ key: `tool:${who}:${t}`, mode: '' }) !== 'default') ? 'mix' : mode;
}

const MOST = 20; // changes in one approval. The rest stays as it is, and then the choice still says "mixed".
/** The changes that set all of it to one mode. What gets stricter doesn't have to wait for the phone, so it goes first.
 * A rule that `waits` for something else is said again: that ends the request. */
export function levelOps(s, who, mode, waits = () => false) {
  const { computer, messages } = rulesOf(s, who), client = s.clients[who], rank = (m) => MODES.indexOf(m), looser = (m) => rank(m) < rank(mode);
  const part = (mine) => {
    const tiers = computer.filter((x) => mine(x.mode) && (x.mode !== mode || waits(x.key))).map((x) => [x.key.split(':').at(-1), toRule(mode)]), tools = odd(client, mode).filter((t) => mine(toolMode(client, t))).map((t) => [t, 'default']);
    const rules = { ...(tiers.length && { tiers: Object.fromEntries(tiers) }), ...(tools.length && { tools: Object.fromEntries(tools) }) };
    return [...(Object.keys(rules).length ? [{ op: 'client_rules', name: who, ...rules }] : []), ...messages.filter((x) => mine(x.mode) && (x.mode !== mode || waits(x.key))).map((x) => x.op(mode))].slice(0, MOST);
  };
  return { now: part((m) => !looser(m)), ask: part(looser) };
}

const list = (l) => (l.length > 1 ? `${l.slice(0, -1).join(', ')} and ${l.at(-1)}` : l[0]);
const AWAY = { "Can't reach your computer": "can't come in", 'Open, not signed in': "isn't signed in", 'Not found here': "isn't on this computer", 'Not connected': "isn't connected", Paused: 'is paused', 'Its key ran out': 'has a key that ran out' };
/** The longest of these sentences, so the page can keep room for it. */
export const longestSentence = (s, now) => callers(s).map((x) => sentence(s, x, now)).reduce((a, b) => (b.length > a.length ? b : a), '');
/** Whom one connection may message, as one sentence. Only what counts right now. */
export function sentence(s, who, now) {
  const name = whoName(s, who), at = connection(s, who, now);
  if (s.locked) return 'Everything is stopped, so nobody can message anyone now.';
  if (s.hub && !s.hub.enabled) return 'Messages between agents are off, so nobody can message anyone now.';
  if (s.hub?.running === false) return "Messages between agents are on, but that isn't running, so nobody can message anyone now.";
  if (!at.live) return `${name} ${own(AWAY, at.words) || "isn't connected"}, so it can't message anyone now.`;
  const to = (mode) => rulesOf(s, who).messages.filter((x) => x.mode === mode && !x.why).map((x) => x.to), free = to('allow'), ask = to('ask');
  const words = [free.length && `may message ${list(free)} without asking you`, ask.length && `asks you before each message to ${list(ask)}`].filter(Boolean);
  return `${name} ${words.length ? words.join(', and ') : "can't message anyone"}.`;
}

// ---- adding agents

export const KINDS = { claude: 'Claude Code', codex: 'Codex', forge: 'Forge' };

/** Only Codex can be added again, because each one can use another account. */
export const kindsToAdd = (s) => Object.keys(KINDS).filter((k) => k === 'codex' || !Object.values(s.hub?.agents || {}).some((a) => a?.kind === k));

export function newAgent(s, kind) {
  const taken = targets(s), many = kind === 'codex';
  let n = 1; while (taken.includes(many || n > 1 ? `${kind}-${n}` : kind)) n++;
  return { name: many || n > 1 ? `${kind}-${n}` : kind, label: n > 1 ? `${KINDS[kind]} ${n}` : KINDS[kind] };
}

/** What the form for a new agent starts with. */
export const draftAgent = (s, kind) => ({ kind, label: newAgent(s, kind).label, modes: own(s.clients, 'claude-code') ? { 'claude-code': 'ask' } : {} });

/** Each Codex has an account of its own. `items` is what Setup found. It can't always tell, and then nothing is said. */
export const needsSignIn = (agent, id, items) => agent?.kind === 'codex' && items?.find((i) => i.id === `codex:${id}`)?.signed_in === false;

/** Everything one new agent needs, so it takes one approval. */
export function addAgent(s, { kind, label, modes }) {
  const a = newAgent(s, kind);
  return [
    ...(s.hub?.enabled ? [] : [{ op: 'hub', enabled: true }]),
    { op: 'agent_set', name: a.name, kind, label: label.trim() || a.label, enabled: true },
    ...Object.entries(modes).filter(([, mode]) => mode !== 'off').map(([caller, mode]) => ({ op: 'pair_set', caller, target: a.name, mode })),
  ];
}

// ---- what is waiting, for each control

const OWNER = { hub: 'hub', reduced_protection: 'reduced', any_folder: 'any-folder', unlock: 'lock' };

function controls(s, o) {
  switch (o.op) {
    case 'pair_set': return [[`pair:${o.caller}>${o.target}`, o.mode]];
    case 'talk_set': return [[`talk:${o.sender}>${o.receiver}`, o.mode]];
    case 'window_rules': return ['read', 'change', 'run'].filter((k) => k in o).map((k) => [`window:${o.app}:${k}`, isMode(o[k])]);
    case 'limits': return ['runs', 'minutes', 'messages'].filter((k) => k in o).map((k) => [`limit:${k}`, o[k]]);
    case 'agent_set': return own(s.hub?.agents, o.name) ? [['enabled' in o ? `agent:${o.name}` : `name:${o.name}`]] : [[`agent-new:${o.kind}`]];
    case 'project_set': return own(s.hub?.projects, o.name) ? [['enabled' in o ? `project:${o.name}` : `folder:${o.name}`]] : [['project-new']];
    case 'client_add': return [[`connect:${o.name}`]];
    case 'client_rules': return [
      ...('enabled' in o ? [[`client:${o.name}`]] : []),
      ...Object.entries(obj(o.tiers) || {}).map(([t, m]) => [`tier:${o.name}:${t}`, isMode(m)]),
      ...Object.entries(obj(o.tools) || {}).map(([t, m]) => [`tool:${o.name}:${t}`, m === 'default' ? m : isMode(m)]),
    ];
    default: { const key = own(OWNER, o.op); return key ? [[key]] : []; }
  }
}

/** Whether somebody could be messaged once this is approved: the second step of the setup. */
function makesTeam(s, ops) {
  const agents = { ...s.hub?.agents }, pairs = { ...s.hub?.pairs }, folders = { ...s.hub?.projects }, any = s.hub?.any_folder || ops.some((o) => o.op === 'any_folder' && o.on);
  for (const o of ops) {
    if (o.op === 'agent_set') agents[o.name] = { ...own(agents, o.name), ...o };
    else if (o.op === 'pair_set') pairs[`${o.caller}>${o.target}`] = o.mode;
    else if (o.op === 'project_set') folders[o.name] = { ...own(folders, o.name), ...o };
  }
  if (ops.some((o) => o.op === 'talk_set' && isMode(o.mode) !== 'off')) return true; // windows the owner opens need no folder
  return ops.some((o) => ['agent_set', 'pair_set', 'project_set', 'any_folder'].includes(o.op)) && (any || Object.values(folders).some((f) => f?.enabled))
    && Object.entries(agents).some(([n, a]) => ['claude', 'codex'].includes(a?.kind) && a.enabled && isMode(own(pairs, `claude-code>${n}`)) !== 'off');
}

/** Control -> the request it waits for. Read from the server, so a reload loses nothing. */
export function marks(s) {
  const out = new Map();
  const mark = (r, key, mode) => { if (!out.has(key)) out.set(key, mode === undefined ? { id: r.id } : { id: r.id, mode }); };
  for (const r of s.requests) {
    if (r.kind === 'remote_on') mark(r, 'remote');
    else if (r.kind === 'screen_on') mark(r, 'screen');
    else if (r.kind === 'hook_on' || r.kind === 'hook_off') mark(r, `hook:${r.target}`, r.kind === 'hook_on' ? 'on' : 'off');
    else if (r.kind === 'remove_phone') { // it only has the phone's name, and the check code in its words
      const named = s.phones.filter((p) => p.name === r.target);
      for (const p of named) if (named.length === 1 || (p.mark && preview(r)?.message.includes(p.mark))) mark(r, `phone:${p.id}`);
    } else if (r.kind === 'change') {
      if (r.target === 'unlock') mark(r, 'lock');
      if (makesTeam(s, opsOf(r))) mark(r, 'team');
      const mine = new Map(opsOf(r).flatMap((o) => controls(s, o)));
      for (const [key, mode] of mine) mark(r, key, mode);
      // It is the one choice over everything if it leaves everything the same.
      for (const who of Object.keys(s.clients)) {
        const now = level(s, who), then = now && level(s, who, (x) => (mine.has(x.key) ? mine.get(x.key) : x.mode));
        if (then !== now && then !== 'mix') mark(r, `level:${who}`, then);
      }
    }
  }
  return out;
}

/** What one control shows, to tell whether it changed. A phone can be what a refusal asked for. */
export function settingOf(s, key) {
  const [kind] = key.split(':'), rest = key.slice(kind.length + 1), cut = rest.lastIndexOf(':'), a = rest.slice(0, cut), b = rest.slice(cut + 1), client = own(s.clients, rest);
  const value = own({
    pair: () => own(s.hub?.pairs, rest), talk: () => own(s.hub?.talk, rest), window: () => windowMode(s, a, b), tier: () => own(s.clients, a)?.tiers?.[b], tool: () => own(s.clients, a)?.tools?.[b],
    client: () => client?.enabled, level: () => level(s, rest), connect: () => s.connect.find((x) => x.name === rest)?.connected, agent: () => own(s.hub?.agents, rest)?.enabled, project: () => own(s.hub?.projects, rest), folder: () => own(s.hub?.projects, rest), limit: () => own(s.hub?.limits, rest),
    hub: () => s.hub?.enabled, reduced: () => s.hub?.reduced_protection, 'any-folder': () => s.hub?.any_folder, lock: () => s.locked, remote: () => s.remote?.on, screen: () => s.screen?.on, hook: () => { const [app, id] = rest.split('/'); return hookState(s, app, id); },
  }, kind)?.();
  return JSON.stringify([value ?? null, s.phones.length > 0]);
}

// ---- what is missing, and what is on this computer

/** What the server says is still missing, of what the setup knows how to do. */
const STEPS = ['phone', 'agent', 'account', 'signin'];
export const missing = (s) => STEPS.filter((id) => s.steps.some((x) => x.id === id && x.done === false));
/** The agents that still have to sign in: all of them as a separate user, and each Codex when they run as the owner. */
export const toSignIn = (s) => (s.steps.find((x) => x.id === 'signin')?.agents || []).filter((a) => typeof a === 'string');

const ADDS = { claude: 'claude', codex: 'codex', forge_app: 'forge' }; // what Setup calls it -> the kind of agent it can be

/** One thing that was looked for, ready to show. `add` is the kind of agent it could become. */
export function toolView(s, i) {
  const app = i.type === 'app', apart = !i.found && /^Not connected\b/.test(i.detail || '');
  const facts = [
    i.found ? (i.version ? `Version ${visible(i.version)}` : 'Installed') : apart ? 'Not connected' : 'Not installed',
    i.found && i.signed_in === true && (app ? 'Connected' : 'Signed in'), i.found && i.signed_in === false && (app ? 'Not connected' : 'Not signed in'),
  ].filter(Boolean);
  const { text, command } = commandIn(i.detail), kind = own(ADDS, i.id);
  const words = facts.includes('Not connected') ? text.replace(/^Not connected\. /, '') : text;
  return {
    state: !i.found ? 'no' : i.signed_in === false ? 'bad' : 'in', facts, words: facts.includes(words) ? '' : words, command,
    add: i.found && kind && s.hub && !Object.values(s.hub.agents).some((a) => a?.kind === kind) ? kind : null,
    optional: app && !i.found && !i.detail && !i.actions?.length, // an app you don't have is not something to fix
  };
}
