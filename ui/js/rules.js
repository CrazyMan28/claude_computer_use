// Who may do what, read from the state. The server decides; this only finds the
// rule, the choices that exist for it, and the request that waits to change it.

import { commandIn, hm, HOOK, nameOf, obj, opsOf, own, preview, toSeconds, visible } from './view.js';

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

/** The known ones first, then others with a key, then whoever still has a rule from before. */
export function callers(s) {
  const known = ['codex', 'forge'].filter((n) => s.connect.some((c) => c.name === n) || own(s.clients, n));
  const left = Object.keys(s.hub?.pairs || {}).filter((p) => isMode(s.hub.pairs[p]) !== 'off').map((p) => p.split('>')[0]);
  return [...new Set(['grok', ...(own(s.clients, 'claude-code') ? ['claude-code'] : []), ...known, ...Object.keys(s.clients), ...left])];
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
    if (!s.remote?.on) return say('shut', 'Closed');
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

export const windowApps = (s) => ['claude-code', 'codex'].filter((a) => obj(own(s.hub?.windows, a)));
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

const OWNER = { hub: 'hub', reduced_protection: 'reduced', unlock: 'lock' };

function controls(s, o) {
  switch (o.op) {
    case 'pair_set': return [[`pair:${o.caller}>${o.target}`, o.mode]];
    case 'talk_set': return [[`talk:${o.sender}>${o.receiver}`, o.mode]];
    case 'window_rules': return ['read', 'change', 'run'].filter((k) => k in o).map((k) => [`window:${o.app}:${k}`, isMode(o[k])]);
    case 'limits': return ['runs', 'minutes', 'messages'].filter((k) => k in o).map((k) => [`limit:${k}`, o[k]]);
    case 'agent_set': return [[`agent:${o.name}`], ...(own(s.hub?.agents, o.name) ? [] : [['agent-new']])];
    case 'project_set': return [[`project:${o.name}`], ...(own(s.hub?.projects, o.name) ? [] : [['project-new']])];
    case 'client_add': return [[`connect:${o.name}`]];
    case 'client_rules': return [
      ...('enabled' in o ? [[`client:${o.name}`]] : []),
      ...Object.entries(obj(o.tiers) || {}).map(([t, m]) => [`tier:${o.name}:${t}`, isMode(m)]),
      ...Object.entries(obj(o.tools) || {}).map(([t, m]) => [`tool:${o.name}:${t}`, m === 'default' ? m : isMode(m)]),
    ];
    default: { const key = own(OWNER, o.op); return key ? [[key]] : []; }
  }
}

/** Control -> the request it waits for. Read from the server, so a reload loses nothing. */
export function marks(s) {
  const out = new Map();
  const mark = (r, key, mode) => { if (!out.has(key)) out.set(key, mode === undefined ? { id: r.id } : { id: r.id, mode }); };
  for (const r of s.requests) {
    if (r.kind === 'remote_on') mark(r, 'remote');
    else if (r.kind === 'screen_on') mark(r, 'screen');
    else if (r.kind === 'hook_on' || r.kind === 'hook_off') mark(r, `hook:${r.target}`);
    else if (r.kind === 'remove_phone') { // it only has the phone's name, and the check code in its words
      const named = s.phones.filter((p) => p.name === r.target);
      for (const p of named) if (named.length === 1 || (p.mark && preview(r)?.message.includes(p.mark))) mark(r, `phone:${p.id}`);
    } else if (r.kind === 'change') {
      if (r.target === 'unlock') mark(r, 'lock');
      for (const o of opsOf(r)) for (const [key, mode] of controls(s, o)) mark(r, key, mode);
    }
  }
  return out;
}

/** What one control shows, to tell whether it changed. A phone can be what a refusal asked for. */
export function settingOf(s, key) {
  const [kind] = key.split(':'), rest = key.slice(kind.length + 1), cut = rest.lastIndexOf(':'), a = rest.slice(0, cut), b = rest.slice(cut + 1), client = own(s.clients, rest);
  const value = own({
    pair: () => own(s.hub?.pairs, rest), talk: () => own(s.hub?.talk, rest), window: () => windowMode(s, a, b), tier: () => own(s.clients, a)?.tiers?.[b], tool: () => own(s.clients, a)?.tools?.[b],
    client: () => client?.enabled, connect: () => s.connect.find((x) => x.name === rest)?.connected, agent: () => own(s.hub?.agents, rest)?.enabled, project: () => own(s.hub?.projects, rest), limit: () => own(s.hub?.limits, rest),
    hub: () => s.hub?.enabled, reduced: () => s.hub?.reduced_protection, lock: () => s.locked, remote: () => s.remote?.on, screen: () => s.screen?.on, hook: () => { const [app, id] = rest.split('/'); return hookState(s, app, id); },
  }, kind)?.();
  return JSON.stringify([value ?? null, s.phones.length > 0]);
}

// ---- first steps and what Setup found

export function steps(s) {
  const h = s.hub;
  if (!h) return [];
  const on = (a) => own(h.agents, a)?.enabled === true;
  return [
    { id: 'phone', title: 'Pair your phone', about: 'It approves what agents ask for, with your fingerprint.', done: s.phones.length > 0 },
    { id: 'account', title: 'Give agents their own account', about: 'It keeps Claude Code and Codex out of your own files. Do this again after ccu is updated.', done: h.isolated === true || h.reduced_protection === true },
    { id: 'agents', title: 'Add an agent', about: 'Claude Code, Codex or Forge.', done: targets(s).some(on) },
    { id: 'project', title: 'Add a project', about: 'A folder agents may work on. Claude Code and Codex get their own copy of it.', done: Object.values(h.projects).some((p) => p?.enabled === true) },
    { id: 'pairs', title: 'Choose who may message whom', about: 'Nobody can start an agent until you say so.', done: Object.entries(h.pairs).some(([p, m]) => m !== 'off' && on(p.split('>')[1])) },
  ];
}

const ADDS = { claude: 'claude', codex: 'codex', forge_app: 'forge' }; // what Setup calls it -> the kind of agent it can be

/** One thing Setup found, ready to show. `add` is the kind of agent it could become. */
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
