// Starts the app's page: frame, routing, connection states and the stop button.

import { h, patch } from './dom.js';
import { createStore } from './store.js';
import { marks, steps, targets } from './rules.js';
import { clock, enc, isLive, isOwn, preview, requestTitle, saysAll, timeLeft, visible, waitingNow, whoName } from './view.js';
import { dialog, icon, status, text } from './parts.js';
import { keyShows } from './pieces.js';
import activity from './screens/activity.js';
import approvals, { says } from './screens/approvals.js';
import connection from './screens/connection.js';
import connections from './screens/connections.js';
import hooks, { hookDialog } from './screens/hooks.js';
import modes, { whose } from './screens/modes.js';
import permissions, { PARTS } from './screens/permissions.js';
import phones, { codeShows } from './screens/phones.js';
import run, { runTitle } from './screens/run.js';
import setup from './screens/setup.js';

/** The computer sets things up, the phone says yes or no and changes modes. Name, one line about it, the page. */
const PAGES = {
  desktop: {
    connections: ['Connections', 'Everything that talks through ccu. Open one to see or change what it may do.', connections],
    permissions: ['Permissions', 'Turning something down works at once. Anything looser waits for your fingerprint on the phone.', permissions],
    hooks: ['Hooks', 'Small commands that Claude Code and Codex run at set moments, in the windows you open yourself. Agents that ccu starts run without hooks.', hooks],
    phones: ['Phones', 'Only a paired phone can approve, with your fingerprint. This computer can only deny.', phones],
    activity: ['Activity', 'What was asked, allowed and done. Never what the messages say.', activity],
    setup: ['Setup', 'What is on this computer, and what agents need to work together.', setup],
  },
  phone: { approvals: ['Approvals', null, approvals], modes: ['Modes', null, modes] },
};
const root = document.getElementById('app');

if (!window.ccu) {
  patch(root, [h('main', { class: 'pg' }, h('h1', { class: 'big' }, 'Open this in the ccu app'), h('p', { class: 'lead' }, 'This page only works inside the ccu app on your computer or phone.'))]);
} else start(window.ccu);

function start(ccu) {
  const s = createStore(ccu), pages = PAGES[s.platform], home = Object.keys(pages)[0];
  const ui = { screen: home, id: null, dialog: null, confirm: null, hot: null, sel: null, at: null, minutes: 60, level: 'look', screenMinutes: 5, who: 'grok', open: null, waits: false, kept: [], read: null, news: '', query: '', show: 'all', allRuns: false, project: null, agent: null, rename: null, pair: null, forge: null, patch: null, said: '', starting: null, install: null, installing: null, login: null };
  let queued = false, theirs = false, ticks = 0, wish = null, unsay = null, drawn = null, asked = null, known = null, hush = null, held = null;
  document.documentElement.classList.add(s.platform === 'phone' ? 'ph' : 'dk');

  const c = {
    s, ui, ccu, pages, arrive, phone: s.platform === 'phone', thin: false, safe: false,
    get st() { return s.state; }, get offline() { return !s.conn.connected; }, now: s.now(), waiting: [], marks: new Map(),
    /** `focus` is the id of what should have the focus once this is drawn. */
    set(change, focus) { Object.assign(ui, change); wish = focus || wish; draw(true); },
    pending: (key) => c.marks.get(key) || s.pending.get(key) || null,
    say(words) { c.set({ said: words }); clearTimeout(unsay); unsay = setTimeout(() => c.set({ said: '' }), 4000); },
    async copy(value, words) {
      if (c.phone) ccu.copy(value); else if (!(await s.call('POST', '/host/copy', { text: value })).ok) return;
      c.say(words);
    },
    async cancel(key, id) {
      s.pending.delete(key);
      await s.ask(key, 'POST', `/v1/requests/${enc(id)}/deny`);
    },
    deny: (r) => s.ask(`deny:${r.id}`, 'POST', `/v1/requests/${enc(r.id)}/deny`),
    stopRun: (id) => s.ask(`stop:${id}`, 'POST', `/v1/runs/${enc(id)}/stop`),
  };

  /** `mine` is a draw that the owner's own press or typing asked for. */
  function draw(mine) {
    theirs ||= mine !== true;
    if (queued) return;
    queued = true;
    queueMicrotask(() => {
      const page = location.hash, was = theirs && page === drawn && places();
      queued = theirs = false; drawn = page; c.now = s.now();
      const want = wish; wish = null;
      c.waiting = s.state ? waitingNow(s.state, c.now) : [];
      c.marks = s.state ? marks({ ...s.state, requests: c.waiting }) : new Map();
      const path = []; for (let e = document.activeElement; e && e !== document.body; e = e.parentElement) path.push(e);
      const out = root.querySelector('.output'), follow = !out || out.scrollHeight - out.scrollTop - out.clientHeight < 60;
      if (s.state) { news(); if (ui.waits) ui.kept = [...ui.kept, ...c.waiting.filter((r) => !ui.kept.some((k) => k.id === r.id))]; }
      if (s.notes.has('connect:forge') && !s.state?.connect.find((x) => x.name === 'forge')?.connected) ui.forge = null; // that key will never work
      cover(Boolean(s.state) && ((ui.screen === 'phones' && codeShows(c)) || (keyShows(c, 'forge') && (ui.screen === 'setup' || (ui.screen === 'connections' && ui.id === 'forge')))));
      patch(root, shell(c));
      if ((was && moved(was)) || (ui.confirm && ui.confirm !== asked)) hold();
      asked = ui.confirm;
      bounds();
      const after = root.querySelector('.output');
      if (after && follow) after.scrollTop = after.scrollHeight;
      queueMicrotask(() => keepFocus(path, want)); // after anything new has taken it
    });
  }

  // A press that was on its way when the page moved would land on something else. So for a moment
  // the pointer can't press anything. The keyboard can, because its focus doesn't move.
  const places = () => new Map([...root.querySelectorAll('main :is(button:not(#stop), a, select, input, summary)')].map((e) => [e, { r: e.getBoundingClientRect(), words: e.classList.contains('btn') && e.textContent }]));
  function moved(was) {
    const old = [...was.values()].map((x) => x.r).filter((r) => r.width);
    return [...places()].some(([e, { r, words }]) => {
      const before = was.get(e);
      if (!r.width || r.bottom < 0 || r.top > innerHeight) return false;
      return before ? before.words !== words || Math.abs(before.r.x - r.x) > 4 || Math.abs(before.r.y - r.y) > 4 : old.some((o) => o.left < r.right && o.right > r.left && o.top < r.bottom && o.bottom > r.top);
    });
  }
  function hold() {
    root.classList.add('held');
    clearTimeout(held); held = setTimeout(() => root.classList.remove('held'), 500);
  }

  /** Pictures of the screen, Grok bot's too, must not show a pairing code or a key. So the window is kept out of them first, and only then drawn with it. */
  let covered = false, turn = Promise.resolve();
  function cover(on) {
    if (covered === on) return;
    covered = on; c.safe = false;
    turn = turn.then(() => s.call('POST', '/host/private', { on })).then(() => { if (on && covered) { c.safe = true; draw(true); } });
  }

  /** Read out to who can't see the bar. Not what the owner asks for here, nor what already waited when the page opened. */
  function news() {
    const fresh = c.waiting.filter((r) => known && !known.has(r.id) && r.actor !== s.state.me);
    known = new Set(s.state.requests.map((r) => r.id));
    if (!fresh.length) return;
    ui.news = fresh.length > 1 ? `${fresh.length} new requests are waiting.` : `New request: ${requestTitle(s.state, fresh[0])}.${c.phone ? '' : ' Approve on your phone.'}`;
    clearTimeout(hush); hush = setTimeout(() => c.set({ news: '' }), 5000);
  }

  /** How much of the window the bars cover, so that nothing gets the focus behind them. */
  function bounds() {
    for (const name of ['top', 'dock']) {
      const el = root.querySelector(`.${name}`), px = `${el && getComputedStyle(el).position === 'sticky' ? el.offsetHeight : 0}px`, { style } = document.documentElement;
      if (style.getPropertyValue(`--${name}`) !== px) style.setProperty(`--${name}`, px);
    }
  }

  /** What had the focus may be gone now. Then the next row gets it, or else the nearest control that is still there. */
  function keepFocus(path, want) {
    const el = want && document.getElementById(want);
    if (el) return el.focus();
    if (document.activeElement !== document.body) return;
    for (const e of path) {
      for (let at = e.isConnected && e; at; at = e.dataset?.id ? at.nextElementSibling : null) {
        const next = at.querySelector('button:enabled, a[href], input:enabled, select:enabled, textarea:enabled, [tabindex="0"]');
        if (next) return next.focus({ preventScroll: true });
      }
    }
  }

  /** #page, #connections/<who>, #connections/<who>/<part to open>, #permissions/<who>whom>, #activity/<run>, #<page>/at/<part>. */
  function route(first) {
    if (!first) s.leave();
    const [screen, id = null, part] = location.hash.slice(1).split('/').map(decode), at = Object.hasOwn(pages, screen) ? screen : home, rule = at === 'permissions' && id && id !== 'at';
    Object.assign(ui, { screen: at, id, confirm: null, hot: null, rename: null, patch: null, agent: at === 'setup' ? ui.agent : null, project: null, pair: null, at: null, kept: c.waiting });
    if (rule) ui.sel = `pair:${id}`;
    document.title = `${title(c)[0]} - ccu`;
    load();
    draw();
    if (first) return;
    scrollTo(0, 0);
    queueMicrotask(() => arrive(rule ? `cell-pair:${id}` : part));
  }

  /** A link can point at one part of a page: open it, show it and put the focus there. Otherwise the page itself gets it. */
  function arrive(part) {
    const el = part && document.getElementById(part);
    if (!el) return root.querySelector('main')?.focus({ preventScroll: true });
    if (el.tagName === 'DETAILS') el.open = true;
    if (el.tagName === 'H2') el.tabIndex = -1;
    el.scrollIntoView({ block: el.tagName === 'H2' ? 'start' : 'center' });
    (el.querySelector('summary') || el).focus({ preventScroll: true });
  }

  function load() {
    if (ui.screen === 'activity') { if (ui.id) s.readOutput(ui.id); else s.readAudit(); }
    if (ui.screen === 'setup') readLogin();
    // Each Codex has its own account, and only this knows which ones are signed in.
    if (ui.screen === 'setup' || (ui.screen === 'connections' && ui.id === 'codex')) s.readSetup();
  }
  async function readLogin() {
    const r = await s.call('GET', '/host/login-item');
    if (r.ok) c.set({ login: Boolean(r.body.on) });
  }

  s.watch(draw);
  s.listen();
  ccu.onEvent((e) => { if (e?.type === 'changed' && !(ui.screen === 'activity' && ui.id)) load(); });
  addEventListener('hashchange', () => route(false));
  setInterval(() => {
    if (document.hidden) return;
    ticks++;
    // One failed call must not leave this offline, and nobody may tell us that a request ran out.
    if (ticks % 3 === 0 && (c.offline || c.waiting.length < (s.state?.requests.length || 0))) s.refresh();
    if (ui.screen === 'activity' && ui.id && s.state) {
      const run = s.state.runs.find((r) => r.id === ui.id), o = s.output.get(ui.id);
      if (!c.offline && run && !o?.done && (o?.more || ticks % 2)) s.readOutput(ui.id);
    }
    if (ui.screen === 'setup' && ticks % 2 && (s.setup?.busy || s.setup?.items?.some((i) => i.busy))) s.readSetup();
    draw();
  }, 1000);
  const thin = matchMedia('(max-width: 760px)');
  const measure = () => { document.documentElement.classList.toggle('big-text', textScale() >= 1.3); if (c.thin !== thin.matches) { c.thin = thin.matches; draw(true); } bounds(); };
  addEventListener('resize', measure);
  document.addEventListener('visibilitychange', measure); // the owner may come back from the phone's settings
  if (document.readyState === 'complete') measure(); else addEventListener('load', measure);
  route(true);
  readInstall(c);
  s.refresh().then(() => { document.title = `${title(c)[0]} - ccu`; });
}

function decode(v) { try { return decodeURIComponent(v); } catch { return v; } }

/** How much bigger than normal the phone shows text. The layout can't ask, so measure 16 px of it. */
function textScale() {
  const el = document.body.appendChild(Object.assign(document.createElement('span'), { className: 'probe', textContent: 'x' }));
  const { height } = el.getBoundingClientRect();
  el.remove();
  return height / 16;
}

// ---- frame

const REASONS = {
  not_running: ["ccu isn't running", 'Your agents are not running either. Start ccu to see and change anything here.', true],
  no_config: ["ccu isn't set up yet", 'Start ccu once to set it up on this computer.', true],
  bad_config: ["ccu's settings can't be read", 'Run "ccu doctor" on this computer to see what is wrong with the settings file.'],
  wrong_token: ["ccu didn't accept this app", 'Its key was changed. Restart ccu, then reopen this app.'],
  stranger: ["Another program is using ccu's port", 'The app sent it nothing. Close that program or restart ccu.'],
  no_answer: ["ccu isn't answering", 'It may be busy. This page will catch up when it answers.'],
};
function down(c) {
  const need = c.phone ? null : c.ui.install?.need, act = (words, main) => h('button', { key: 'install', class: `btn sm${main ? ' w' : ''}`, on: { click: () => installCcu(c) } }, words);
  if (!c.phone && c.ui.installing === true) return { title: { update: 'Updating ccu', repair: 'Repairing ccu' }[need] || 'Installing ccu', about: 'This can take a few minutes.', acts: null, problem: null };
  if (need === 'install') return { title: "ccu isn't installed yet", about: 'It comes with this app. It is installed for your account only, and needs the internet for a few minutes.', acts: [act('Install ccu', true)], problem: failed(c) };
  if (need === 'repair') return { title: 'ccu is damaged', about: 'This app can put it right. Your settings stay as they are.', acts: [act('Repair ccu', true)], problem: failed(c) };
  const known = REASONS[c.s.conn.reason], [title, about, start] = known || (c.phone ? ["Can't reach your computer", "Check that Tailscale is on, here and on your computer. Until then you can't approve or change modes from this phone. Grok bot's access still closes on time."] : ["Can't reach ccu", c.s.conn.reason || 'It may have stopped. This page will catch up when it answers.']);
  return { title, about: start && c.phone ? 'Your agents are not running either. Start ccu on your computer.' : about, acts: [
    start && !c.phone && h('button', { key: 'start', class: 'btn sm w', disabled: c.ui.starting === true, on: { click: () => startServer(c) } }, c.ui.starting === true ? 'Starting ccu' : 'Start ccu'),
    need === 'update' && act('Update ccu'),
    h('button', { key: 'again', class: 'btn sm', on: { click: () => c.s.refresh() } }, 'Try again')],
  problem: failed(c) || typeof c.ui.starting === 'string' && h('p', { class: 'note bad', role: 'status' }, text(c.ui.starting)) };
}
const failed = (c) => typeof c.ui.installing === 'string' && h('p', { class: 'note bad', role: 'status' }, text(c.ui.installing));
/** Whether the app carries a ccu that this computer doesn't have yet. Only the desktop app does. */
async function readInstall(c) {
  if (c.phone) return;
  const r = await c.s.call('GET', '/host/install');
  if (r.ok) c.set({ install: r.body });
}
async function installCcu(c) {
  c.set({ installing: true });
  const r = await c.s.call('POST', '/host/install');
  await readInstall(c);
  c.set({ installing: r.ok ? null : r.body.error || "ccu couldn't be installed." });
  await c.s.refresh();
}
async function startServer(c) {
  c.set({ starting: true });
  const r = await c.s.call('POST', '/host/start');
  if (!r.ok) await readInstall(c); // it may be damaged by now
  c.set({ starting: r.ok ? null : r.body.error || "ccu couldn't be started.", installing: null });
  await c.s.refresh();
}

const calm = (title, about, ...more) => h('section', { class: 'calm', role: 'status' }, h('h2', { class: 'big' }, title), h('p', { class: 'lead' }, about), more);
/** `ticks`: its time left counts down, and nobody wants every second read out. */
const bar = (key, tone, mark, title, about, acts, ticks) => h('section', { class: `bar tell ${tone}`, key, ...(ticks ? { 'aria-label': title } : { role: 'status' }) },
  h('div', { class: 'wr' }, icon(mark), h('b', {}, title), h('span', { class: 'nm' }, about), acts && h('div', { class: 'acts' }, acts)));

/** What holds everywhere: ccu can't be reached, it is stopped, no phone can approve, Grok can come in, or something waits. */
function bars(c) {
  const out = [], s = c.st, v = s.hub, { screen, id } = c.ui, unlocking = Boolean(c.pending('lock')), guided = screen === 'setup' || (screen === 'connections' && !id && v && !targets(s).length); // "First steps" is on the page itself
  if (c.offline) { const d = down(c); out.push(bar('down', 'bad', 'bad', d.title, [text(d.about), ` This is how things were at ${clock(c.s.seen, c.now)}.`, d.problem], d.acts)); }
  if (c.s.error) out.push(bar('error', 'bad', 'bad', 'ccu reported a problem', text(c.s.error), h('button', { class: 'btn sm', on: { click: () => c.s.refresh() } }, 'Try again')));
  if (!c.phone && !c.offline && c.ui.install?.need === 'update') out.push(bar('update', 'plain', 'setup', `ccu can be updated to ${c.ui.install.offer}`, ['Agents stop while it updates.', failed(c)], h('button', { class: 'btn sm', disabled: c.ui.installing === true, on: { click: () => installCcu(c) } }, c.ui.installing === true ? 'Updating' : 'Update')));
  if (s.locked) out.push(bar('locked', 'bad', 'stopped', 'Everything is stopped', ['Nobody can message or use anything until you unlock ccu with your phone.', !unlocking && status(c, 'lock')], h('button', { class: 'btn y sm', disabled: c.offline || unlocking, on: { click: () => c.s.change('lock', { op: 'unlock' }) } }, unlocking ? 'Waiting for your phone' : 'Ask my phone')));
  if (!s.phones.length && screen !== 'phones' && !guided) out.push(bar('nophone', '', 'phones', 'No phone is paired', 'Only a paired phone can approve, so nothing can be opened up yet.', h('a', { class: 'btn y sm', href: '#phones' }, 'Pair a phone')));
  out.push(access(c));
  if (screen === 'connections' && v && !guided && !s.locked) {
    const all = steps(s), left = all.filter((x) => !x.done), asked = Boolean(c.pending('hub'));
    if (!v.enabled) out.push(bar('huboff', 'plain', 'bad', 'Messages between agents are off', ['The rules for messages count again when you turn them on.', !asked && status(c, 'hub')], h('button', { class: 'btn sm', disabled: c.offline || asked, on: { click: () => c.s.change('hub', { op: 'hub', enabled: true }) } }, asked ? 'Waiting for your phone' : 'Turn on')));
    else if (v.problem || v.running === false) out.push(bar('hubbad', 'bad', 'bad', "Messages between agents don't work right now", v.problem ? text(v.problem) : 'Restart ccu to try again.'));
    if (s.phones.length && left.length) out.push(bar('steps', 'plain', 'setup', 'ccu needs a little more', `Next: ${left[0].title.toLowerCase()}. ${all.length - left.length} of ${all.length} first steps are done.`, h('a', { class: 'btn sm', href: '#setup' }, 'Open Setup')));
  }
  if (s.phones.length || c.waiting.length) out.push(waiting(c));
  return out;
}

/** Grok's open access, on every page that doesn't show it anyway, with the way to close it. */
function access(c) {
  const { remote, screen } = c.st, at = c.phone ? c.ui.screen === 'modes' && whose(c) : c.ui.screen === 'connections' && c.ui.id;
  const key = at === 'grok' ? null : screen?.on ? 'screen' : remote?.on ? 'remote' : null;
  if (!key) return null;
  const words = key === 'remote' ? 'Internet access is open' : screen.level === 'control' ? `Grok bot can click and type on ${c.phone ? 'your' : 'this'} computer` : 'Grok bot can see your screen';
  return bar(`open-${key}`, key === 'screen' ? 'warn' : 'plain', key === 'screen' ? 'bad' : 'connections', words, [timeLeft(c.st[key].until, c.now), remote?.problem && ['. ', text(remote.problem)], status(c, key)],
    h('button', { class: 'btn sm', disabled: c.offline || c.s.busy.has(key), on: { click: () => c.s.ask(key, 'POST', `/v1/${key}`, { on: false }) } }, 'Close now'), true);
}

/** Always there, so a request that arrives moves nothing. While the list is open, one that ended keeps its place too. */
function waiting(c) {
  const { waits: open, read } = c.ui, list = open ? c.ui.kept : c.waiting, still = c.waiting.length, words = still ? `${still} waiting on your phone` : 'Nothing is waiting for you', many = open || list.length > 1;
  return h('section', { class: `bar${still || open ? '' : ' quiet'}`, key: 'waiting', 'aria-label': words },
    (many || !still) && h('div', { class: 'wr', key: 'many' }, icon('phones'), h(still ? 'b' : 'span', { class: 'nm' }, words), many && h('button', { class: 'btn sm', 'aria-expanded': String(open), on: { click: () => c.set({ waits: !open, kept: c.waiting }) } }, open ? 'Hide' : 'Show them')),
    (!many || open) && list.map((r) => {
      const title = requestTitle(c.st, r), said = !saysAll(c.st, r) && preview(r), key = `deny:${r.id}`, no = isOwn(r) ? 'Cancel' : 'Deny', shown = read === r.id, over = !c.waiting.some((x) => x.id === r.id);
      return [h('div', { class: `wr${many ? ' in' : ''}`, key: r.id, 'data-id': r.id }, !many && [icon('phones'), h('b', {}, words)], h('span', { class: 'nm' }, title), over ? h('span', { class: 'left over' }, 'Not waiting any more') : [h('span', { class: 'left' }, timeLeft(r.expires, c.now)),
        said?.message && h('button', { class: 'btn sm', 'aria-expanded': String(shown), 'aria-label': `Read: ${title}`, on: { click: () => c.set({ read: shown ? null : r.id }) } }, shown ? 'Close' : 'Read'),
        h('button', { class: 'btn sm', 'aria-label': `${no}: ${title}`, disabled: c.offline || c.s.busy.has(key), on: { click: () => c.deny(r) } }, no)]),
      status(c, key), shown && !over && said?.message && h('div', { class: 'say', key: `say-${r.id}`, tabindex: '0', role: 'group', 'aria-label': 'What it says' }, said.project && h('p', { class: 'sb' }, 'Project ', text(said.project)), says(c, r, said.message))];
    }));
}

function title(c) {
  const [name, about] = c.pages[c.ui.screen], { screen, id } = c.ui;
  if (screen === 'connections' && id) return [c.st ? whoName(c.st, id) : name, null, true];
  if (screen === 'activity' && id) return [c.st ? runTitle(c) : name, null, true];
  return [name, about, false];
}

function content(c) {
  const { screen, id } = c.ui, view = c.pages[screen][2];
  if (!c.st || (c.phone && c.offline)) {
    // A phone whose computer is gone for good has no other way to a new one.
    if (c.offline) { const d = down(c); return calm(d.title, text(d.about), h('div', { class: 'acts' }, d.acts, c.phone && h('button', { key: 'pair', class: 'btn sm', on: { click: () => c.ccu.pair() } }, 'Pair with a computer')), d.problem); }
    if (c.s.error) return calm('ccu reported a problem', text(c.s.error), h('button', { class: 'btn', on: { click: () => c.s.refresh() } }, 'Try again'));
    return [h('p', { class: 'note', role: 'status' }, 'Getting the latest'), h('div', { class: 'bones', 'aria-hidden': 'true' }, [1, 2, 3].map(() => h('div', {})))];
  }
  // The phone shows this instead of the page, except for what still waits: that may be the unlocking itself.
  if (c.phone && c.st.locked && !(screen === 'approvals' && c.waiting.length)) {
    return calm('Everything is stopped', 'Nobody can message or use anything. Your rules are saved and count again once you unlock.', status(c, 'lock') || h('button', { class: 'btn y wide', disabled: c.s.busy.has('lock'), on: { click: () => c.s.change('lock', { op: 'unlock' }) } }, 'Unlock'));
  }
  return screen === 'connections' && id ? connection(c) : screen === 'activity' && id ? run(c) : view(c);
}

function shell(c) {
  const [name, about, inner] = title(c), { screen } = c.ui, waits = c.waiting.length, locked = c.st?.locked;
  const at = (id) => (id !== screen ? null : inner ? 'true' : 'page');
  const stop = (cls) => h('button', { class: cls, id: 'stop', 'aria-label': 'Stop everything', on: { click: () => c.set({ dialog: { kind: 'stop' } }) } }, icon('stop'), h('span', {}, 'Stop', h('span', { class: 'rest' }, ' everything')));
  const links = Object.entries(c.pages).map(([id, [words]]) => h('a', { href: `#${id}`, class: c.phone ? null : 'nav', 'aria-current': at(id), key: id }, icon(id), h('span', {}, words),
    c.phone && id === 'approvals' && waits > 0 && h('span', { class: 'count' }, waits, h('span', { class: 'sr' }, ' waiting'))));
  return [
    h('a', { class: 'skip', href: '#main', key: 'skip', on: { click: (e) => { e.preventDefault(); document.querySelector('main').focus(); } } }, 'Skip to content'),
    !c.phone && h('div', { class: 'side', key: 'side' }, h('p', { class: 'brand' }, 'ccu'), h('nav', { 'aria-label': 'Pages' }, links), stop('nav stop')),
    h('main', { id: 'main', tabindex: '-1', class: locked ? 'halt' : null, key: `${screen}/${inner ? c.ui.id : ''}` },
      h('div', { class: 'top' }, h('header', { class: 'head' }, h('div', {}, inner && h('a', { class: 'back', href: `#${screen}`, key: 'back' }, icon('back', true), c.pages[screen][0]), h('h1', { class: inner ? 'big' : null }, name), about && h('p', {}, about)), c.phone && !locked && stop('ic')),
        !c.phone && c.st && bars(c), screen === 'permissions' && c.st && h('nav', { class: 'jump', 'aria-label': 'On this page' }, PARTS.filter((_, i) => c.st.hub || i < 2).map(([words, part]) => h('a', { key: part, href: `#permissions/at/${part}`, on: { click: (e) => { e.preventDefault(); c.arrive(part); } } }, words)))),
      h('div', { class: 'pg' }, c.phone && c.st && !c.offline && access(c), content(c))),
    c.phone && h('nav', { class: 'dock', 'aria-label': 'Pages', key: 'dock' }, links),
    h('p', { class: 'sr', role: 'status', id: 'news', key: 'news' }, c.ui.news),
    h('p', { class: 'toast', role: 'status', key: 'toast' }, visible(c.ui.said)),
    c.ui.dialog && (c.ui.dialog.kind === 'hook' ? hookDialog(c) : stopDialog(c)),
  ];
}

function stopDialog(c) {
  const { text: problem, going } = c.ui.dialog, close = () => c.set({ dialog: null }, 'stop');
  const go = async () => {
    c.set({ dialog: { kind: 'stop', going: true } });
    const r = await c.s.stopAll();
    c.set({ dialog: r.ok ? null : { kind: 'stop', text: r.text } });
  };
  return dialog({ id: 'stop-dialog', title: 'Stop everything?', close },
    h('p', {}, "Every agent that ccu started stops, and waiting requests are cancelled. Grok bot's internet and screen access close."),
    h('p', {}, "Claude Code and Codex windows with the Permission check hook can't use their tools either, until you unlock ccu."),
    h('p', {}, h('b', {}, c.st && !c.st.phones.length ? 'Only a phone can unlock it, and none is paired yet. You would have to pair one first.' : 'Only your phone can unlock it.')),
    problem && h('p', { class: 'note bad', role: 'alert' }, text(problem)),
    h('div', { class: 'acts' }, h('button', { class: 'btn', on: { click: close } }, 'Go back'),
      h('button', { class: 'btn r2', disabled: going, autofocus: true, on: { click: go } }, going ? 'Stopping' : 'Stop everything now')));
}
