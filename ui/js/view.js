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
  desktop: 'This desktop app', phone: 'Your phone', cli: 'The ccu command', cursor: 'Cursor',
};

export function normalize(raw) {
  const s = obj(raw) || {};
  const hub = obj(s.hub);
  return {
    me: s.me, computer: obj(s.computer) || {}, locked: s.locked === true, revision: s.revision,
    requests: list(s.requests), clients: obj(s.clients) || {}, tools: obj(s.tools) || {}, phones: list(s.phones),
    hub: hub && { ...hub, agents: obj(hub.agents) || {}, projects: obj(hub.projects) || {}, pairs: obj(hub.pairs) || {}, limits: obj(hub.limits) || {} },
    runs: list(s.runs), remote: obj(s.remote), screen: obj(s.screen),
  };
}

export function nameOf(s, id) {
  const key = String(id ?? '');
  const phone = s.phones.find((p) => p.id === key);
  const name = visible(own(s.hub?.agents, key)?.label || phone?.name || own(NAMES, key) || key);
  return name.length > 60 ? `${name.slice(0, 60)}…` : name;
}

const CHANGES = {
  unlock: 'Let agents work again', lock: 'Stop everything', client_rules: 'Change what an agent may use',
  client_remove: 'Remove an agent', client_add: 'Let a new agent connect', hub: 'Turn the agent hub on',
  agent_set: 'Change an agent', agent_remove: 'Remove an agent', project_set: 'Change a project',
  project_remove: 'Remove a project', pair_set: 'Change who may start whom', limits: 'Raise the run limits',
  reduced_protection: 'Turn on reduced protection',
};

export function requestTitle(s, r) {
  const who = nameOf(s, r.actor), what = nameOf(s, r.target);
  switch (r.kind) {
    case 'agent_start': return `${who} wants to start ${what}`;
    case 'agent_send': return `${who} wants to text ${what}`;
    case 'agent_ask': return `${who} wants to do something that needs your OK`;
    case 'tool': return `${who} wants to use ${what}`;
    case 'pair_phone': return 'Pair another phone';
    case 'remove_phone': return 'Remove a phone';
    case 'remote_on': return 'Turn on remote access for Grok';
    case 'screen_on': return 'Turn on screen control for Grok';
    case 'grok_sign_in': return 'Grok wants to sign in';
    case 'change': return own(CHANGES, r.target) || `Change ${what}`;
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

export function callers(s) {
  const from = Object.keys(s.hub?.pairs || {}).map((p) => p.split('>')[0]);
  return [...new Set(['grok', ...targets(s), ...from])];
}

export function pairMode(s, caller, target) {
  const m = own(s.hub?.pairs, `${caller}>${target}`);
  return m === 'ask' || m === 'allow' ? m : 'off';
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

export const RUN_WORDS = { starting: 'Starting', working: 'Working', waiting: 'Waiting for you', done: 'Done', failed: 'Failed', stopped: 'Stopped' };
export const isLive = (run) => ['starting', 'working', 'waiting'].includes(run.status);

export function splitRuns(runs) {
  const sorted = [...runs].sort((a, b) => (toSeconds(b.started) || 0) - (toSeconds(a.started) || 0));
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
    && (!q || [nameOf(s, e.client), e.client, e.tool, e.outcome, e.reason].some((v) => String(v ?? '').toLowerCase().includes(q))));
}

export function pairLink(p) {
  const q = { h: p.host, p: p.port, f: p.fingerprint, c: p.code, i: p.computer };
  return `ccu://pair?${Object.entries(q).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&')}`;
}
