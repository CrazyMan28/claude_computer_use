// Who may do what, read from the state. The server decides; this only finds the
// rule, the choices that exist for it, and the request that waits to change it.

import { commandIn, hm, HOOK, obj, opsOf, own, toSeconds, visible } from './view.js';

export const MODES = ['off', 'ask', 'allow'];
const isMode = (m) => (m === 'ask' || m === 'allow' ? m : 'off');

// ---- who may message whom. Callers connect to ccu; targets are the agents it starts.

/** Grok comes in from the internet, so the server never lets it go ahead without asking. */
export const modesFor = (caller) => (caller === 'grok' ? ['off', 'ask'] : MODES);
export const targets = (s) => Object.keys(s.hub?.agents || {});
export const pairMode = (s, caller, target) => isMode(own(s.hub?.pairs, `${caller}>${target}`));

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
  if (client.enabled === false) return say('off', 'Turned off');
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

const hookOf = (s, app, id) => s.hooks?.find((h) => h.app === app)?.ours.find((o) => o.id === id);
/** Whether this hook does its job now. One that needs repair can't be counted on. */
export const hookOn = (s, app, id) => { const o = hookOf(s, app, id); return Boolean(o?.installed && !o.outdated); };

export function hookView(h, id) {
  const o = h.ours.find((x) => x.id === id), state = !o.installed ? 'no' : o.outdated ? 'bad' : 'in';
  return {
    id, name: own(HOOK, id) || visible(id), state, words: { in: 'Installed', no: 'Not installed', bad: 'Needs repair' }[state], act: { in: 'Remove', no: 'Install', bad: 'Repair' }[state],
    ran: toSeconds(o.last_ran), trust: h.app === 'codex' && o.installed === true && toSeconds(o.last_ran) === null, events: o.events,
  };
}

export function hooksWords(h) {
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

export function toolsByTier(s) {
  const out = { read: [], control: [], dangerous: [] };
  for (const [tool, tier] of Object.entries(s.tools)) (own(out, tier) || out.dangerous).push(tool);
  return out;
}

/** What a switch shows. "on" only ever comes from the server. */
export function switchView({ on, pending, blocked, offline, busy }) {
  const waiting = Boolean(pending);
  return { on: Boolean(on), waiting, disabled: Boolean(waiting || offline || busy || (blocked && !on)) };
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

/** Each Codex has an account of its own. `items` is what Setup found, or nothing if it hasn't looked yet. */
export const needsSignIn = (agent, id, items) => agent?.kind === 'codex' && Array.isArray(items) && items.find((i) => i.id === `codex:${id}`)?.signed_in !== true;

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
    else if (r.kind === 'change') {
      if (r.target === 'unlock') mark(r, 'lock');
      for (const o of opsOf(r)) for (const [key, mode] of controls(s, o)) mark(r, key, mode);
    }
  }
  return out;
}

// ---- first steps and what Setup found

export function steps(s) {
  const h = s.hub;
  if (!h) return [];
  const on = (a) => own(h.agents, a)?.enabled === true;
  return [
    { id: 'phone', title: 'Pair your phone', about: 'It approves what agents ask for, with your fingerprint.', done: s.phones.length > 0 },
    { id: 'account', title: 'Give agents their own account', about: 'It keeps them out of your own files. Do this again after ccu is updated.', done: h.isolated === true || h.reduced_protection === true },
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
