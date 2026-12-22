// Starts the page: shell, routing, connection states and the stop button.

import { h, patch } from './dom.js';
import { createStore } from './store.js';
import { clock, isLive, marks, waitingNow } from './view.js';
import { icon, signal, status, text } from './parts.js';
import approvals from './screens/approvals.js';
import runs from './screens/runs.js';
import agents from './screens/agents.js';
import access from './screens/access.js';
import log from './screens/log.js';
import setup from './screens/setup.js';

const SCREENS = { approvals: ['Approvals', approvals], runs: ['Runs', runs], agents: ['Agents', agents], access: ['Access', access], log: ['Log', log], setup: ['Setup', setup] };
const root = document.getElementById('app');

if (!window.ccu) {
  patch(root, [h('main', { class: 'alone' }, h('h1', {}, 'Open this in the ccu app'), h('p', {}, 'This page only works inside the ccu app on your computer or phone.'))]);
} else start(window.ccu);

function start(ccu) {
  const s = createStore(ccu);
  const ui = { screen: 'approvals', id: null, dialog: null, confirm: null, minutes: 60, level: 'look', screenMinutes: 5, client: null, query: '', show: 'all', project: null, agent: null, rename: null, pair: null, forge: null, patch: null, copied: null, starting: null, login: null };
  let queued = false, ticks = 0, wish = null, unsay = null;

  const c = {
    s, ui, ccu, phone: s.platform === 'phone', wanted: new Map(),
    get st() { return s.state; }, get offline() { return !s.conn.connected; }, now: s.now(), waiting: [], marks: new Map(),
    /** `focus` is the id of what should have the focus once this is drawn. */
    set(change, focus) { Object.assign(ui, change); wish = focus || wish; draw(); },
    pending: (key) => c.marks.get(key) || s.pending.get(key) || null,
    async copy(value) {
      if (c.phone) ccu.copy(value); else if (!(await s.call('POST', '/host/copy', { text: value })).ok) return;
      c.set({ copied: value });
      clearTimeout(unsay); unsay = setTimeout(() => c.set({ copied: null }), 4000);
    },
    async cancel(key, id) {
      s.pending.delete(key);
      await s.ask(key, 'POST', `/v1/requests/${encodeURIComponent(id)}/deny`);
    },
  };

  function draw() {
    if (queued) return;
    queued = true;
    queueMicrotask(() => {
      queued = false; c.now = s.now();
      const want = wish; wish = null;
      c.waiting = s.state ? waitingNow(s.state, c.now) : [];
      c.marks = s.state ? marks({ ...s.state, requests: c.waiting }) : new Map();
      const path = []; for (let e = document.activeElement; e && e !== document.body; e = e.parentElement) path.push(e);
      const out = root.querySelector('.output'), follow = !out || out.scrollHeight - out.scrollTop - out.clientHeight < 60;
      patch(root, shell(c));
      const after = root.querySelector('.output');
      if (after && follow) after.scrollTop = after.scrollHeight;
      queueMicrotask(() => keepFocus(path, want)); // after anything new has taken it
    });
  }

  /** What had the focus may be gone now. Then the nearest control that is still there gets it. */
  function keepFocus(path, want) {
    const el = want && document.getElementById(want);
    if (el) return el.focus();
    if (document.activeElement !== document.body) return;
    for (const e of path) {
      const next = e.isConnected && e.querySelector('button:enabled, a[href], input:enabled, select:enabled, textarea:enabled, [tabindex="0"]');
      if (next) return next.focus({ preventScroll: true });
    }
  }

  /** Each Codex has its own account, and only Setup knows which ones are signed in. */
  function accounts() {
    if (ui.screen === 'agents' && !c.phone && Object.values(s.state?.hub?.agents || {}).some((a) => a?.kind === 'codex')) s.readSetup();
  }

  function route(first) {
    const [screen, id] = location.hash.slice(1).split('/');
    const known = Object.hasOwn(SCREENS, screen) ? screen : 'approvals';
    Object.assign(ui, { screen: known, id: id ? decodeURIComponent(id) : null, confirm: null, rename: null, patch: null });
    if (known !== 'setup' && ui.pair && s.state?.phones.length > ui.pair.had) ui.pair = null;
    document.title = `${SCREENS[known][0]} - ccu`;
    load();
    draw();
    if (!first) { scrollTo(0, 0); queueMicrotask(() => root.querySelector('main')?.focus({ preventScroll: true })); }
  }

  function load() {
    if (ui.screen === 'log') s.readAudit();
    if (ui.screen === 'setup' && !c.phone) { s.readSetup(); readLogin(); }
    accounts();
    if (ui.screen === 'runs' && ui.id) s.readOutput(ui.id);
  }
  async function readLogin() {
    const r = await s.call('GET', '/host/login-item');
    if (r.ok) c.set({ login: Boolean(r.body.on) });
  }

  s.watch(draw);
  s.listen();
  ccu.onEvent((e) => { if (e?.type === 'changed' && ui.screen !== 'runs') load(); });
  addEventListener('hashchange', () => route(false));
  setInterval(() => {
    if (document.hidden) return;
    ticks++;
    // One failed call must not leave this offline, and nobody may tell us that a request ran out.
    if (ticks % 3 === 0 && (c.offline || c.waiting.length < (s.state?.requests.length || 0))) s.refresh();
    if (ui.screen === 'runs' && ui.id && s.state) {
      const run = s.state.runs.find((r) => r.id === ui.id), o = s.output.get(ui.id);
      if (!c.offline && (o?.more || (run && isLive(run) && ticks % 2))) s.readOutput(ui.id);
    }
    if (ui.screen === 'setup' && !c.phone && ticks % 2 && (s.setup?.busy || s.setup?.items?.some((i) => i.busy))) s.readSetup();
    draw();
  }, 1000);
  const measure = () => document.documentElement.classList.toggle('big', textScale() >= 1.3);
  addEventListener('resize', measure);
  document.addEventListener('visibilitychange', measure); // the owner may come back from the phone's settings
  if (document.readyState === 'complete') measure(); else addEventListener('load', measure);
  route(true);
  s.refresh().then(accounts);
}

/** How much bigger than normal the phone shows text. The layout can't ask, so measure 16 px of it. */
function textScale() {
  const el = document.body.appendChild(Object.assign(document.createElement('span'), { className: 'probe', textContent: 'x' }));
  const { height } = el.getBoundingClientRect();
  el.remove();
  return height / 16;
}

// ---- shell

const REASONS = {
  not_running: ["ccu isn't running", 'Your agents are not running either. Start ccu to see and change anything here.', true],
  no_config: ["ccu isn't set up yet", 'Start ccu once to set it up on this computer.', true],
  bad_config: ["ccu's settings can't be read", 'Run "ccu doctor" on this computer to see what is wrong with the settings file.'],
  wrong_token: ["ccu didn't accept this app", 'Its key was changed. Restart ccu, then reopen this app.'],
  no_answer: ["ccu isn't answering", 'It may be busy. This page will catch up when it answers.'],
};
function down(c) {
  const [title, about, start] = REASONS[c.s.conn.reason] || ["Can't reach ccu", c.s.conn.reason || 'Check that your computer is on and connected.'];
  const away = start && c.phone;
  const again = h('button', { key: 'again', on: { click: () => c.s.refresh() } }, 'Try again');
  const button = start && !c.phone && h('button', { class: 'main', disabled: c.ui.starting === true, on: { click: () => startServer(c) } }, c.ui.starting === true ? 'Starting ccu' : 'Start ccu');
  const problem = typeof c.ui.starting === 'string' && h('p', { class: 'note bad', role: 'status' }, text(c.ui.starting));
  return { title, about: away ? 'Your agents are not running either. Start ccu on your computer.' : about, button, again, problem };
}
async function startServer(c) {
  c.set({ starting: true });
  const r = await c.s.call('POST', '/host/start');
  c.set({ starting: r.ok ? null : r.body.error || "ccu couldn't be started." });
  await c.s.refresh();
}

function banners(c) {
  const out = [];
  if (c.offline && c.st) {
    const d = down(c);
    out.push(h('div', { class: 'banner', role: 'status', key: 'down' }, h('div', {}, h('strong', {}, d.title), h('p', {}, text(d.about), ` Showing how things were at ${clock(c.s.seen)}.`), d.problem), h('div', { class: 'row' }, d.button, d.again)));
  }
  if (c.s.error && c.st) out.push(h('div', { class: 'banner', role: 'status', key: 'error' }, h('div', {}, h('strong', {}, 'ccu reported a problem'), h('p', {}, text(c.s.error))), h('button', { on: { click: () => c.s.refresh() } }, 'Try again')));
  if (c.st?.locked) {
    out.push(h('div', { class: 'banner stopped', role: 'status', key: 'locked' }, h('div', {}, h('strong', {}, 'Everything is stopped'), h('p', {}, 'No agent can run or use this computer.'), status(c, 'lock')),
      !c.pending('lock') && h('button', { disabled: c.offline, on: { click: () => c.s.change('lock', { op: 'unlock' }) } }, 'Let agents work again')));
  }
  return out;
}

function body(c, title, screen) {
  if (c.st) return screen(c);
  if (c.offline) {
    const d = down(c);
    return h('div', { class: 'blank' }, signal('off', 72), h('h1', {}, d.title), h('p', {}, text(d.about)), h('div', { class: 'row' }, d.button, d.again), d.problem);
  }
  if (c.s.error) return h('div', { class: 'blank' }, signal('off', 72), h('h1', {}, 'ccu reported a problem'), h('p', {}, text(c.s.error)), h('button', { class: 'main', on: { click: () => c.s.refresh() } }, 'Try again'));
  return [h('h1', {}, title), h('p', { class: 'loading', role: 'status' }, 'Getting the latest'), h('div', { class: 'bones', 'aria-hidden': 'true' }, [1, 2, 3].map(() => h('div', {})))];
}

function shell(c) {
  const [title, screen] = SCREENS[c.ui.screen], waiting = c.waiting.length;
  const link = c.offline ? 'Not connected' : c.st?.locked ? 'Stopped' : c.st ? 'Connected' : 'Connecting';
  return [
    h('a', { class: 'skip', href: '#main', on: { click: (e) => { e.preventDefault(); document.querySelector('main').focus(); } } }, 'Skip to content'),
    h('div', { class: 'rail' },
      h('div', { class: 'brand' }, signal(c.offline || c.st?.locked ? 'off' : waiting || !c.st ? 'ask' : 'allow', 30), h('div', {}, h('b', {}, 'ccu'), h('span', {}, link))),
      h('nav', { 'aria-label': 'Screens' }, Object.entries(SCREENS).map(([id, [name]]) => h('a', { href: `#${id}`, 'aria-current': id === c.ui.screen ? 'page' : null, key: id },
        icon(id), h('span', {}, name), id === 'approvals' && waiting > 0 && h('span', { class: 'count' }, waiting, h('span', { class: 'sr' }, ' waiting'))))),
      h('button', { class: 'stop', on: { click: () => c.set({ dialog: { text: null } }) } }, 'Stop everything')),
    h('main', { id: 'main', tabindex: '-1', key: c.ui.screen }, banners(c), body(c, title, screen)),
    c.ui.dialog && stopDialog(c),
  ];
}

function stopDialog(c) {
  const { text: problem, going } = c.ui.dialog;
  const close = () => c.set({ dialog: null });
  return h('dialog', { 'aria-labelledby': 'stop-title', key: 'stop', mount: (el) => el.showModal(), on: { cancel: (e) => { e.preventDefault(); close(); } } },
    h('h2', { id: 'stop-title' }, 'Stop everything?'),
    h('p', {}, 'This ends every run, turns off remote access and screen control, and cancels waiting requests. Agents stay stopped until you approve it on your phone.'),
    problem && h('p', { class: 'note bad', role: 'alert' }, text(problem)),
    h('div', { class: 'row' },
      h('button', { class: 'stop', disabled: going, mount: (el) => el.focus(), on: { click: async () => {
        c.set({ dialog: { going: true } });
        const r = await c.s.stopAll();
        c.set({ dialog: r.ok ? null : { text: r.text } });
      } } }, going ? 'Stopping' : 'Stop everything now'),
      h('button', { class: 'quiet', on: { click: close } }, 'Go back')));
}
