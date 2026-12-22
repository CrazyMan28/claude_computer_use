// State in, words and lists out. No DOM here, so node can test all of it, and
// the desktop app uses the same words in its notifications.

const HIDDEN = /[\u0000-\u0008\u000B-\u001F\u007F-\u009F\u00AD\u061C\u115F\u1160\u17B4\u17B5\u180B-\u180F\u200B-\u200F\u2028-\u202E\u2060-\u206F\u3164\uFEFF\uFFA0\uFFF9-\uFFFB\u{E0000}-\u{E0FFF}]/gu;

/** Text from outside, with characters that hide or reorder it spelled out. */
export function visible(value) {
  if (value === null || value === undefined) return '';
  const text = typeof value === 'string' ? value : JSON.stringify(value) ?? '';
  return text.replace(/\r\n/g, '\n')
    .replace(HIDDEN, (c) => `[U+${c.codePointAt(0).toString(16).toUpperCase().padStart(4, '0')}]`);
}

const own = (o, k) => (o && Object.hasOwn(o, k) ? o[k] : undefined);
const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : null);
const list = (v) => (Array.isArray(v) ? v.filter(obj) : []);

const NAMES = {
  grok: 'Grok', claude: 'Claude Code', 'claude-code': 'Claude Code', codex: 'Codex', forge: 'Forge',
  desktop: 'This desktop app', phone: 'Your phone', cli: 'The ccu command', cursor: 'Cursor', internet: 'Someone on the internet',
};
const cap = (name) => (name.length > 60 ? `${name.slice(0, 60)}…` : name);

export function normalize(raw) {
  const s = obj(raw) || {};
  const hub = obj(s.hub);
  return {
    me: s.me, computer: obj(s.computer) || {}, locked: s.locked === true, revision: s.revision,
    requests: list(s.requests), clients: obj(s.clients) || {}, tools: obj(s.tools) || {}, phones: list(s.phones),
    hub: hub && { ...hub, agents: obj(hub.agents) || {}, projects: obj(hub.projects) || {}, pairs: obj(hub.pairs) || {}, limits: obj(hub.limits) || {} },
    runs: list(s.runs), remote: obj(s.remote), screen: obj(s.screen), connect: list(s.connect),
  };
}

/** An agent ccu starts, by the label the owner gave it. */
export function nameOf(s, id) {
  const key = String(id ?? '');
  return cap(visible(own(s.hub?.agents, key)?.label || s.phones.find((p) => p.id === key)?.name || own(NAMES, key) || key));
}

/** Whoever asks. These are the names things connect with, not the agents ccu starts. */
export function whoName(s, id) {
  const key = String(id ?? ''), gone = own(s.hub?.agents, key) && !own(s.clients, key);
  if (gone && key !== 'grok') return `${cap(visible(key))} (not connected)`;
  return cap(visible(s.phones.find((p) => p.id === key)?.name || own(NAMES, key) || key));
}

/** A request that ran out is not waiting any more, even if nobody said so yet. */
export const waitingNow = (s, now) => s.requests.filter((r) => (toSeconds(r.expires) ?? Infinity) > now);

const CHANGES = {
  unlock: 'Let agents work again', lock: 'Stop everything', client_rules: 'Change what an agent may use',
  client_remove: 'Remove an agent', client_add: 'Let a new agent connect', hub: 'Turn the agent hub on',
  agent_set: 'Change an agent', agent_remove: 'Remove an agent', project_set: 'Change a project',
  project_remove: 'Remove a project', pair_set: 'Change who may start whom', limits: 'Raise the run limits',
  reduced_protection: 'Turn on reduced protection',
};

const TOOLS = {
  desktop_screenshot: 'take a screenshot', window_screenshot: 'take a picture of a window', window_list: 'see which windows are open', screen_find_text: 'find text on your screen',
  screen_ocr: 'read the text on your screen', ui_tree: 'read what is in a window', mouse_move: 'move the mouse', mouse_click: 'click', mouse_drag: 'drag with the mouse', scroll: 'scroll',
  key_press: 'press keys', type_text: 'type text', window_activate: 'switch to a window', window_close: 'close a window', app_list: 'see which programs you have', app_launch: 'open a program',
  clipboard_get: 'read your clipboard', clipboard_set: 'change your clipboard', browser_tabs: 'see your browser tabs', browser_navigate: 'open a web page', browser_snapshot: 'read a web page',
  browser_screenshot: 'take a picture of a web page', browser_click: 'click on a web page', browser_type: 'type on a web page', browser_console: "read a web page's error messages",
  browser_eval: 'run code on a web page', browser_cdp: 'take full control of your browser', excel_read_range: 'read an Excel sheet', excel_write_range: 'change an Excel sheet', excel_run: 'run a program in Excel',
};

export function requestTitle(s, r) {
  const who = whoName(s, r.actor), what = nameOf(s, r.target);
  switch (r.kind) {
    case 'agent_start': return `${who} wants to start ${what}`;
    case 'agent_send': return `${who} wants to text ${what}`;
    case 'agent_ask': return `${who} wants to do something that needs your OK`;
    case 'tool': return `${who} wants to ${own(TOOLS, r.target) || `use the tool ${what}`}`;
    case 'pair_phone': return 'Pair another phone';
    case 'remove_phone': return 'Remove a phone';
    case 'remote_on': return 'Turn on remote access for Grok';
    case 'screen_on': return 'Turn on screen control for Grok';
    case 'grok_sign_in': return 'Someone on the internet wants to sign in as Grok';
    case 'change': return own(CHANGES, r.target) || (/^\d+ changes$/.test(r.target) ? `Make ${r.target}` : `Change ${what}`);
    default: return `${who} asks for ${nameOf(s, r.kind)}`;
  }
}

/** Project and message out of a request, for reading only. */
export function preview(r) {
  try {
    const bytes = Uint8Array.from(atob(r.raw), (c) => c.charCodeAt(0));
    const o = obj(JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes)));
    const text = (v) => (typeof v === 'string' ? visible(v) : '');
    return o && { project: text(o.project), message: text(o.message) };
  } catch { return null; }
}

// ---- time

export function minutes(n) {
  const h = Math.floor(n / 60), m = n % 60;
  return [h && `${h} hour${h > 1 ? 's' : ''}`, (m || !h) && `${m} minute${m === 1 ? '' : 's'}`].filter(Boolean).join(' ');
}

export function toSeconds(v) {
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  const t = typeof v === 'string' ? Date.parse(v) : NaN;
  return Number.isNaN(t) ? null : t / 1000;
}

export function timeLeft(until, now) {
  const t = toSeconds(until);
  if (t === null) return '';
  const s = Math.floor(t - now);
  if (s <= 0) return 'Expired';
  if (s < 60) return `${s} s left`;
  if (s < 3600) return `${Math.floor(s / 60)} min left`;
  const m = Math.floor((s % 3600) / 60);
  return `${Math.floor(s / 3600)} h${m ? ` ${m} min` : ''} left`;
}

export function clock(v, now = Date.now() / 1000) {
  const t = toSeconds(v);
  if (t === null) return '';
  const d = new Date(t * 1000), time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
  return d.toDateString() === new Date(now * 1000).toDateString() ? time
    : `${d.toLocaleDateString([], { day: 'numeric', month: 'short' })}, ${time}`;
}

// ---- who may start whom

/** Grok comes in from the internet, so the server never lets it go ahead without asking. */
export const modesFor = (caller) => (caller === 'grok' ? ['off', 'ask'] : ['off', 'ask', 'allow']);

export const targets = (s) => Object.keys(s.hub?.agents || {});

/** Whoever connects to ccu, and anyone who still has a right from before. */
export function callers(s) {
  const left = Object.keys(s.hub?.pairs || {}).filter((p) => own(s.hub.pairs, p) !== 'off').map((p) => p.split('>')[0]);
  return [...new Set(['grok', ...Object.keys(s.clients), ...left])];
}

export function pairMode(s, caller, target) {
  const m = own(s.hub?.pairs, `${caller}>${target}`);
  return m === 'ask' || m === 'allow' ? m : 'off';
}

// ---- adding and removing agents

const KINDS = { claude: 'Claude Code', codex: 'Codex', forge: 'Forge' };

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

export const removeAgent = (s, name) => [
  ...Object.keys(s.hub?.pairs || {}).filter((p) => p.split('>')[1] === name).map((p) => ({ op: 'pair_set', caller: p.split('>')[0], target: name, mode: 'off' })),
  { op: 'agent_remove', name },
];

// ---- what is waiting, for each control

const opsOf = (r) => (Array.isArray(r.changes) ? list(r.changes) : obj(r.op) ? [r.op] : typeof r.op === 'string' ? [r] : []);
const OWNER = { hub: 'hub', limits: 'limits', reduced_protection: 'reduced', unlock: 'lock' };

function controls(s, o) {
  switch (o.op) {
    case 'pair_set': return [[`pair:${o.caller}>${o.target}`, o.mode]];
    case 'agent_set': return [[`agent:${o.name}`], ...(own(s.hub?.agents, o.name) ? [] : [['agent-new']])];
    case 'project_set': return [[`project:${o.name}`], ...(own(s.hub?.projects, o.name) ? [] : [['project-new']])];
    case 'client_add': return [[`connect:${o.name}`]];
    case 'client_rules': return [
      ...('enabled' in o ? [[`client:${o.name}`]] : []),
      ...Object.entries(obj(o.tiers) || {}).map(([t, m]) => [`tier:${o.name}:${t}`, toMode(m)]),
      ...Object.entries(obj(o.tools) || {}).map(([t, m]) => [`tool:${o.name}:${t}`, m === 'default' ? m : toMode(m)]),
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
    else if (r.kind === 'change') {
      if (r.target === 'unlock') mark(r, 'lock');
      for (const o of opsOf(r)) for (const [key, mode] of controls(s, o)) mark(r, key, mode);
    }
  }
  return out;
}

// ---- first steps

export function steps(s) {
  const h = s.hub;
  if (!h) return [];
  const on = (a) => own(h.agents, a)?.enabled === true;
  return [
    { id: 'phone', title: 'Pair your phone', about: 'It approves what agents ask for, with your fingerprint.', done: s.phones.length > 0 },
    { id: 'account', title: 'Give agents their own account', about: "It keeps them out of your own files. Do this again after ccu is updated.", done: h.isolated === true || h.reduced_protection === true },
    { id: 'agents', title: 'Add an agent', about: 'Claude Code, Codex or Forge.', done: targets(s).some(on) },
    { id: 'project', title: 'Add a project', about: 'A folder agents may work on. They get their own copy of it.', done: Object.values(h.projects).some((p) => p?.enabled === true) },
    { id: 'pairs', title: 'Choose who may start whom', about: 'Nobody can start an agent until you say so.', done: Object.entries(h.pairs).some(([p, m]) => m !== 'off' && on(p.split('>')[1])) },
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
    mode: !i.found ? 'off' : i.signed_in === false ? 'ask' : 'allow', facts, words: facts.includes(words) ? '' : words, command,
    add: i.found && kind && s.hub && !Object.values(s.hub.agents).some((a) => a?.kind === kind) ? kind : null,
    optional: app && !i.found && !i.detail && !i.actions?.length, // an app you don't have is not something to fix
  };
}

const LINES = 1500;
/** A run's changes, line by line. `more` means there is too much to show. */
export function diffLines(patch) {
  const all = String(patch ?? '').trimEnd().split('\n');
  const kind = (l) => (/^(diff |index |@@ |\+\+\+ |--- )/.test(l) ? 'mark' : l[0] === '+' ? 'plus' : l[0] === '-' ? 'minus' : null);
  return { lines: all.slice(0, LINES).map((l) => ({ kind: kind(l), text: l })), more: all.length > LINES };
}

/** What puts a saved file into a project. The owner may have picked a folder with any name. */
export const applyCommand = (file) => `git apply ${file.startsWith('/') ? `'${file.replaceAll("'", "'\\''")}'` : `"${file}"`}`;

/** The server ends some explanations with a command to run. */
export function commandIn(detail) {
  const m = /^(.*\brun(?: as administrator)?:) (ccu .+)$/s.exec(String(detail ?? ''));
  return m ? { text: m[1], command: m[2] } : { text: String(detail ?? ''), command: null };
}

// ---- tool rules. The server says "deny"; every screen says "off".

export const TIERS = ['read', 'control', 'dangerous'];
export const toRule = (mode) => (mode === 'off' ? 'deny' : mode);
const toMode = (rule) => (rule === 'ask' || rule === 'allow' ? rule : 'off');
export const tierMode = (client, tier) => toMode(own(client.tiers, tier));
export const toolMode = (client, tool) => (own(client.tools, tool) === undefined ? 'default' : toMode(client.tools[tool]));

export function toolsByTier(s) {
  const out = { read: [], control: [], dangerous: [] };
  for (const [tool, tier] of Object.entries(s.tools)) (own(out, tier) || out.dangerous).push(tool);
  return out;
}

// ---- controls

/** What a switch shows. "on" only ever comes from the server. */
export function switchView({ on, pending, blocked, offline, busy }) {
  const waiting = Boolean(pending);
  return { on: Boolean(on), waiting, disabled: Boolean(waiting || offline || busy || (blocked && !on)) };
}

const RUN_WORDS = { awaiting_approval: 'Needs your OK', starting: 'Starting', working: 'Working', done: 'Done', failed: 'Failed', stopped: 'Stopped', denied: 'Not started' };
export const isLive = (run) => ['awaiting_approval', 'starting', 'working', 'waiting'].includes(run.status);
// "waiting" is an agent that has answered and waits for whoever started it, not for the owner.
export const runWord = (s, r) => (r.status === 'waiting' ? `Waiting for ${whoName(s, r.caller)}` : own(RUN_WORDS, r.status) || visible(r.status));

export function runCounts(s) {
  const n = (...on) => s.runs.filter((r) => on.includes(r.status)).length;
  const working = n('starting', 'working'), asked = n('awaiting_approval'), idle = n('waiting');
  return [working && `${working} working`, asked && `${asked} need${asked === 1 ? 's' : ''} your OK`, idle && `${idle} waiting for another agent`].filter(Boolean).join(', ') || 'None';
}

const NOT_APPROVED = { denied: 'You said no.', expired: 'It got no answer in time.', voided: 'It was cancelled because something else changed.' };
export function whyWords(why) {
  const m = /^not approved \((.*)\)$/s.exec(String(why ?? ''));
  return m ? own(NOT_APPROVED, m[1]) || `Not approved: ${m[1]}` : String(why ?? '');
}

export function splitRuns(runs) {
  const at = (r) => toSeconds(r.started) ?? (isLive(r) ? Infinity : 0); // one that waits for an OK has no start yet
  const sorted = [...runs].sort((a, b) => (at(b) === at(a) ? 0 : at(b) - at(a)));
  return { now: sorted.filter(isLive), finished: sorted.filter((r) => !isLive(r)) };
}

const ACTIONS = {
  agent_start: 'Start an agent', agent_send: 'Text an agent', agent_ask: 'Agent asked for OK', change: 'Change a setting', stop: 'Stop everything',
  pair_phone: 'Pair a phone', remove_phone: 'Remove a phone', remote_on: 'Turn on remote access', screen_on: 'Turn on screen control',
  grok_sign_in: 'Sign Grok in', pairing: 'Phone pairing', resolve: 'Answer a request', reset_phones: 'Remove every phone',
};
const OUTCOMES = { awaiting_approval: 'waiting', voided: 'cancelled' };
export function logWords(e) {
  const action = own(ACTIONS, e.tool);
  return { action: action || visible(e.tool), known: Boolean(action), outcome: own(OUTCOMES, e.outcome) || visible(e.outcome) };
}

const REFUSED = ['denied', 'rejected', 'refused', 'expired', 'voided'];
export const isRefused = (entry) => REFUSED.includes(entry.outcome);

export function filterLog(s, entries, text, show) {
  const q = text.trim().toLowerCase();
  return entries.filter((e) => (show === 'all' || (show === 'refused') === isRefused(e))
    && (!q || [whoName(s, e.client), e.client, e.tool, e.outcome, e.reason].some((v) => String(v ?? '').toLowerCase().includes(q))));
}

export function pairLink(p) {
  const q = { h: p.host, p: p.port, f: p.fingerprint, c: p.code, i: p.computer };
  return `ccu://pair?${Object.entries(q).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&')}`;
}
