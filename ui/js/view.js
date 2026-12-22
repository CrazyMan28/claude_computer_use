// State in, words and lists out. No DOM here, so node can test all of it, and
// the desktop app uses the same words in its notifications.

// The phone's own screen has the same list. Whatever has no name here yet, or is only a gap, is spelled out too.
const ODD = /(?<=^|\n)(?:[ \t]*\n){4,}|(?![\n\t ])[\p{C}\p{Z}]|[\u034F\u115F\u1160\u17B4\u17B5\u180B-\u180F\u2800\u3164\uFE00-\uFE0F\uFFA0\u{1D159}\u{E0100}-\u{E01EF}]|(?<=[\p{Mn}\p{Me}]{3})[\p{Mn}\p{Me}]/gu;

/** Text from outside in pieces. A `hidden` one stands for what hides, reorders or covers text, or for a long gap. */
export function shown(value) {
  const text = (typeof value === 'string' ? value : JSON.stringify(value ?? undefined) ?? '').replace(/\r\n/g, '\n'), out = [];
  const add = (words, hidden) => { const last = out.at(-1); if (last && last.hidden === hidden && !hidden) last.text += words; else if (words) out.push({ text: words, hidden }); };
  let at = 0;
  for (const m of text.matchAll(ODD)) {
    const [odd] = m, gap = odd.endsWith('\n');
    add(text.slice(at, m.index), false);
    add(gap ? `[${odd.split('\n').length - 1} empty lines]` : `[U+${odd.codePointAt(0).toString(16).toUpperCase().padStart(4, '0')}]`, true);
    if (gap) add('\n', false);
    at = m.index + odd.length;
  }
  add(text.slice(at), false);
  return out;
}
export const visible = (value) => shown(value).map((p) => p.text).join('');

export const own = (o, k) => (o && Object.hasOwn(o, k) ? o[k] : undefined);
export const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : null);
export const list = (v) => (Array.isArray(v) ? v.filter(obj) : []);
/** For an address. Half a character would stop encodeURIComponent, and the page with it. */
export const enc = (id) => encodeURIComponent(String(id ?? '').toWellFormed());

/** What an older core doesn't have yet is null, so a page can say so instead of showing it as empty. */
export function normalize(raw) {
  const s = obj(raw) || {}, hub = obj(s.hub);
  const hooks = (v) => list(v).map((x) => ({ ...x, events: Array.isArray(x.events) ? x.events.filter((e) => typeof e === 'string') : [] }));
  return {
    me: s.me, computer: obj(s.computer) || {}, locked: s.locked === true, revision: s.revision,
    requests: list(s.requests), clients: obj(s.clients) || {}, tools: obj(s.tools) || {}, phones: list(s.phones),
    hub: hub && { ...hub, agents: obj(hub.agents) || {}, projects: obj(hub.projects) || {}, pairs: obj(hub.pairs) || {}, limits: obj(hub.limits) || {}, talk: obj(hub.talk), windows: obj(hub.windows) },
    runs: list(s.runs), windows: list(s.windows), remote: obj(s.remote), screen: obj(s.screen), connect: list(s.connect),
    hooks: Array.isArray(s.hooks) ? list(s.hooks).map((x) => ({ ...x, ours: hooks(x.ours), others: hooks(x.others) })) : null,
  };
}

// ---- names

const NAMES = {
  grok: 'Grok bot', claude: 'Claude Code', 'claude-code': 'Claude Code', codex: 'Codex', forge: 'Forge',
  desktop: 'This computer', phone: 'Your phone', cli: 'The ccu command', cursor: 'Cursor', internet: 'Someone on the internet',
};
const cap = (name) => (name.length > 60 ? `${name.slice(0, 60)}…` : name);
export const Cap = (words) => words.charAt(0).toUpperCase() + words.slice(1);

/** An agent ccu starts, by the label the owner gave it. */
export function nameOf(s, id) {
  const key = String(id ?? '');
  return cap(visible(own(s.hub?.agents, key)?.label || s.phones.find((p) => p.id === key)?.name || own(NAMES, key) || key));
}

/** Whoever asks. These are the names things connect with, not the agents ccu starts. */
export function whoName(s, id) {
  const key = String(id ?? ''), agent = own(s.hub?.agents, key) && !own(s.clients, key);
  if (agent && !['grok', 'forge'].includes(key)) return `${cap(visible(key))} (not connected)`;
  return cap(visible(s.phones.find((p) => p.id === key)?.name || own(NAMES, key) || key));
}

/** Either side of a rule in hub.talk: an agent ccu started, a window the owner opened, or Grok. */
export function partyName(s, id) {
  const key = String(id ?? '');
  if (key === '@grok') return NAMES.grok;
  return key.startsWith('@') ? `your ${whoName(s, key.slice(1))} window` : nameOf(s, key);
}

/** The receiving side. The same name on both sides is another one of it. */
export function toName(s, caller, target) { const to = nameOf(s, target); return whoName(s, caller) === to ? `another ${to}` : to; }
export function partyTo(s, sender, receiver) {
  if (sender !== receiver) return partyName(s, receiver);
  return String(receiver).startsWith('@') ? `another ${whoName(s, receiver.slice(1))} window` : `another ${nameOf(s, receiver)}`;
}

// ---- what can be allowed, in words

export const WORD = { off: 'Off', ask: 'Ask me', allow: 'Allow' };
export const TIER = {
  read: { name: 'Look', short: 'Look', about: 'Sees the screen, windows and pages. Changes nothing.', verb: 'look at your screen, windows and pages' },
  control: { name: 'Click and type', short: 'Click', about: 'Moves the mouse, types, switches windows and tabs.', verb: 'click and type' },
  dangerous: { name: 'Run and change', short: 'Run', about: 'Runs programs, uses the clipboard, writes files.', verb: 'run programs, use the clipboard and write files' },
};
export const OWN_WINDOW = {
  read: { name: 'Read files', about: 'Opens and searches files.', verb: 'read files' },
  change: { name: 'Change files', about: 'Edits, adds and deletes files.', verb: 'change files' },
  run: { name: 'Run commands and everything else', about: "Also skills, agents that the window starts, and ccu's own screen tools that aren't allowed without asking.", verb: 'run commands and do everything else' },
};
export const HOOK = { check: 'Permission check', messages: 'Incoming messages' };

const TOOLS = {
  desktop_screenshot: 'take a screenshot', window_screenshot: 'take a picture of a window', window_list: 'see which windows are open', screen_find_text: 'find text on your screen',
  screen_ocr: 'read the text on your screen', ui_tree: 'read what is in a window', mouse_move: 'move the mouse', mouse_click: 'click', mouse_drag: 'drag with the mouse', scroll: 'scroll',
  key_press: 'press keys', type_text: 'type text', window_activate: 'switch to a window', window_close: 'close a window', app_list: 'see which programs you have', app_launch: 'open a program',
  clipboard_get: 'read your clipboard', clipboard_set: 'change your clipboard', browser_tabs: 'see your browser tabs', browser_navigate: 'open a web page', browser_snapshot: 'read a web page',
  browser_screenshot: 'take a picture of a web page', browser_click: 'click on a web page', browser_type: 'type on a web page', browser_console: "read a web page's error messages",
  browser_eval: 'run code on a web page', browser_cdp: 'take full control of your browser', excel_read_range: 'read an Excel sheet', excel_write_range: 'change an Excel sheet', excel_run: 'run a program in Excel',
};
export const toolWords = (tool) => own(TOOLS, tool) || null;
export const toolDoes = (tool) => toolWords(tool) || `use the tool ${cap(visible(tool))}`;

// ---- requests

/** A request that ran out is not waiting any more, even if nobody said so yet. */
export const waitingNow = (s, now) => s.requests.filter((r) => (toSeconds(r.expires) ?? Infinity) > now);

/** Asked for by the owner, here or on a phone. */
export const isOwn = (r) => r.actor === 'desktop' || String(r.actor ?? '').startsWith('dev_');

export const opsOf = (r) => (Array.isArray(r.changes) ? list(r.changes) : obj(r.op) ? [r.op] : typeof r.op === 'string' ? [r] : []);

const CHANGES = {
  unlock: 'Unlock ccu', lock: 'Stop everything', client_rules: 'Change what an agent may use',
  client_remove: 'Remove a connection', client_add: 'Let a new agent connect', hub: 'Turn on messages between agents',
  agent_set: 'Change an agent', agent_remove: 'Remove an agent', project_set: 'Change a project',
  project_remove: 'Remove a project', pair_set: 'Change who may message whom', talk_set: 'Change who may message whom', limits: 'Raise the limits',
  window_rules: 'Change what an app may do in your own windows', reduced_protection: 'Turn on reduced protection',
};
const how = (mode, each) => own({ ask: `, after you approve each ${each}`, allow: ' without asking you' }, mode);

/** One change in full. Nothing if it does more than these words would say. */
function changeWords(s, o) {
  const { op, name, app, ...rest } = o, keys = Object.keys(rest), one = keys.length === 1 && keys[0];
  if (op === 'pair_set' && how(o.mode)) return `Let ${whoName(s, o.caller)} message ${toName(s, o.caller, o.target)}${how(o.mode, 'message')}`;
  if (op === 'talk_set' && how(o.mode)) return `Let ${partyName(s, o.sender)} message ${partyTo(s, o.sender, o.receiver)}${how(o.mode, 'message')}`;
  if (op === 'window_rules' && own(OWN_WINDOW, one) && how(o[one])) return `Let ${whoName(s, app)} ${OWN_WINDOW[one].verb} in your own windows${how(o[one], 'time')}`;
  if (op === 'client_add') return `Let ${whoName(s, name)} connect to ccu`;
  if (op === 'client_rules' && ['tiers', 'tools', 'enabled'].includes(one)) {
    if (one === 'enabled') return o.enabled === true && `Let ${whoName(s, name)} use ccu again`;
    const rules = Object.entries(obj(o[one]) || {}), [what, mode] = rules[0] || [];
    if (rules.length !== 1) return null;
    if (one === 'tiers') return own(TIER, what) && how(mode) && `Let ${whoName(s, name)} ${TIER[what].verb}${how(mode, 'time')}`;
    return own(WORD, mode) && `Set “${Cap(toolWords(what) || cap(visible(what)))}” to ${WORD[mode]} for ${whoName(s, name)}`;
  }
  if (op === 'limits' && Number.isInteger(o[one])) return own({ runs: `Let ${o.runs} agents work at the same time`, minutes: `Let each agent work for ${hm(o.minutes * 60)}`, messages: `Let each agent send ${o.messages} messages` }, one);
  if (op === 'agent_set' && o.enabled === true) return `Let agents message ${o.label ? cap(visible(o.label)) : nameOf(s, name)}`;
  if (op === 'project_set' && one === 'enabled' && o.enabled === true) return `Let agents work in ${cap(visible(name))}`;
  return null;
}

const MORE = ['client_add', 'project_set']; // the server adds rules, an end date, a folder or commands to these
/** Whether the title already is the whole change, so its message would only repeat it. */
export const saysAll = (s, r) => { const ops = opsOf(r); return r.kind === 'change' && ops.length === 1 && !MORE.includes(ops[0].op) && Boolean(changeWords(s, ops[0])); };

const BY_CCU = ['change', 'hook_on', 'hook_off', 'pair_phone', 'remove_phone', 'remote_on', 'screen_on', 'grok_sign_in'];
/** Whose words a request's message is. An agent can write as if ccu had said it, so this stands above every message. */
export function wrote(s, r) {
  if (BY_CCU.includes(r.kind)) return 'ccu wrote:';
  const who = r.kind === 'agent_message' ? Cap(partyName(s, r.actor)) : r.kind === 'agent_ask' ? nameOf(s, r.actor) : whoName(s, r.actor);
  return `${/^ccu$/i.test(who) ? `Something called ${who}` : who} wrote:`;
}

function hookTitle(s, r, verb) {
  const [app, id] = String(r.target ?? '').split('/');
  return `${verb} ${own(HOOK, id) || 'a hook'} ${verb === 'Remove' ? 'from' : 'in'} ${whoName(s, app)}`;
}

export function requestTitle(s, r) {
  const who = whoName(s, r.actor), ops = opsOf(r);
  switch (r.kind) {
    case 'agent_start': case 'agent_send': return `${who} wants to message ${toName(s, r.actor, r.target)}`;
    case 'agent_message': return `${Cap(partyName(s, r.actor))} wants to message ${partyTo(s, r.actor, r.target)}`;
    case 'agent_ask': return `${nameOf(s, r.actor)} wants to do something that needs your OK`;
    case 'window_tool': return `${Cap(partyName(s, `@${r.actor}`))} wants to use ${nameOf(s, r.target)}`;
    case 'tool': return `${who} wants to ${toolDoes(r.target)}`;
    case 'hook_on': return hookTitle(s, r, 'Install');
    case 'hook_off': return hookTitle(s, r, 'Remove');
    case 'pair_phone': return `Add another phone${r.target ? `, ${nameOf(s, r.target)}` : ''}`;
    case 'remove_phone': return `Remove a phone${r.target ? `, ${nameOf(s, r.target)}` : ''}`;
    case 'remote_on': return 'Open ccu to the internet for Grok bot';
    case 'screen_on': return `Let Grok bot ${own({ look: 'see your screen', control: 'see your screen, click and type' }, obj(signed(r)?.limits)?.level) || 'use your screen'}`;
    case 'grok_sign_in': return 'Someone on the internet wants to sign in as Grok bot';
    case 'change': return (ops.length === 1 && changeWords(s, ops[0])) || own(CHANGES, r.target) || (/^\d+ changes$/.test(r.target) ? `Make ${r.target}` : `Change ${nameOf(s, r.target)}`);
    default: return `${who} asks for ${nameOf(s, r.kind)}`;
  }
}

const KIND = {
  agent_start: 'Message', agent_send: 'Message', agent_message: 'Message', agent_ask: 'Needs your OK', window_tool: 'Your own window', tool: 'Use this computer',
  change: 'Permission change', hook_on: 'Hook', hook_off: 'Hook', pair_phone: 'New phone', remove_phone: 'Remove a phone', remote_on: 'Internet access', screen_on: 'Screen access', grok_sign_in: 'Sign in',
};
export const kindWords = (r) => own(KIND, r.kind) || 'Request';

function signed(r) {
  try { return obj(JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Uint8Array.from(atob(r.raw), (c) => c.charCodeAt(0))))); } catch { return null; }
}
/** Project, message and time limit out of a request as they are, for reading only. What gets signed is shown by the phone itself. */
export function preview(r) {
  const o = signed(r), text = (v) => (typeof v === 'string' ? v : ''), n = obj(o?.limits)?.minutes;
  return o && { project: text(o.project), message: text(o.message), minutes: Number.isFinite(n) ? n : null };
}

// ---- time

export function toSeconds(v) {
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  const t = typeof v === 'string' ? Date.parse(v) : NaN;
  return Number.isNaN(t) ? null : t / 1000;
}

export function hm(seconds) {
  const m = Math.max(0, Math.ceil(seconds / 60)), h = Math.floor(m / 60);
  return h ? `${h} h${m % 60 ? ` ${m % 60} min` : ''}` : `${m} min`;
}

export function timeLeft(until, now) {
  const t = toSeconds(until);
  if (t === null) return '';
  const s = Math.floor(t - now);
  if (s <= 0) return 'Time is up';
  return s < 3600 ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')} left` : `${hm(s)} left`;
}

export const isToday = (t, now) => new Date(t * 1000).toDateString() === new Date(now * 1000).toDateString();
export const dateOf = (t) => new Date(t * 1000).toLocaleDateString([], { day: 'numeric', month: 'short' });
export const timeOf = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
export function clock(v, now = Date.now() / 1000) {
  const t = toSeconds(v);
  if (t === null) return '';
  return isToday(t, now) ? timeOf(t) : `${dateOf(t)}, ${timeOf(t)}`;
}

export function ago(v, now) {
  const t = toSeconds(v), m = t === null ? null : Math.floor((now - t) / 60);
  if (m === null) return '';
  return m < 1 ? 'just now' : m < 60 ? `${m} minute${m === 1 ? '' : 's'} ago` : `${isToday(t, now) ? 'at ' : ''}${clock(t, now)}`;
}

// ---- runs

const RUN_WORDS = { awaiting_approval: 'Needs your OK', starting: 'Starting', working: 'Working', done: 'Done', failed: 'Failed', stopped: 'Stopped', denied: 'Not started' };
export const isLive = (run) => ['awaiting_approval', 'starting', 'working', 'waiting'].includes(run.status);
// "waiting" is an agent that has answered and waits for whoever started it, not for the owner.
export const runWord = (s, r) => (r.status === 'waiting' ? `Waiting for ${whoName(s, r.caller)}` : own(RUN_WORDS, r.status) || visible(r.status));

const NOT_APPROVED = { denied: 'You said no.', expired: 'It got no answer in time.', voided: 'It was cancelled because something else changed.' };
export function whyWords(why) {
  const m = /^not approved \((.*)\)$/s.exec(String(why ?? ''));
  return m ? own(NOT_APPROVED, m[1]) || `Not approved: ${m[1]}` : String(why ?? '');
}

/** Why a run ended, with the agent's own words apart: it could write as if it were ccu. */
export function whySaid(why) {
  const m = /^((?:Claude Code|Codex) said): (.*)$/s.exec(String(why ?? ''));
  return m ? { words: '', said: { by: m[1], text: m[2] } } : { words: whyWords(why), said: null };
}

export function splitRuns(runs) {
  const at = (r) => toSeconds(r.started) ?? (isLive(r) ? Infinity : 0); // one that waits for an OK has no start yet
  const sorted = [...runs].sort((a, b) => (at(b) === at(a) ? 0 : at(b) - at(a)));
  return { now: sorted.filter(isLive), finished: sorted.filter((r) => !isLive(r)) };
}

const LINES = 1500;
/** A run's changes, line by line. `more` means there is too much to show. */
export function diffLines(patch) {
  const all = String(patch ?? '').trimEnd().split('\n');
  const kind = (l) => (/^(diff |index |@@ |\+\+\+ |--- )/.test(l) ? 'mark' : l[0] === '+' ? 'plus' : l[0] === '-' ? 'minus' : null);
  return { lines: all.slice(0, LINES).map((l) => ({ kind: kind(l), text: l })), more: all.length > LINES };
}

/** What puts a saved file into a project. The owner may have picked a folder with any name, and a shell acts on some characters. */
export function applyCommand(file) {
  if (file.startsWith('/')) return `git apply '${file.replaceAll("'", "'\\''")}'`;
  return /^[\p{L}\p{N}\\ :._()-]+$/u.test(file) ? `git apply "${file}"` : `git apply '${file.replace(/['\u2018-\u201B]/g, '$&$&')}'`; // PowerShell
}

/** The server ends some explanations with a command to run. Only these can be copied, whoever answers. */
const COMMAND = /^(.*\brun(?: as administrator)?:) (ccu (?:pair|pair-forge <link>|isolate(?: --sign-in [a-z0-9][a-z0-9_-]{0,31})?))$/s;
export function commandIn(detail) {
  const m = COMMAND.exec(String(detail ?? ''));
  return m ? { text: m[1], command: m[2] } : { text: String(detail ?? ''), command: null };
}

export function pairLink(p) {
  const q = { h: p.host, p: p.port, f: p.fingerprint, c: p.code, i: p.computer };
  return `ccu://pair?${Object.entries(q).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&')}`;
}
