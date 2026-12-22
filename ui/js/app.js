// Starts the app's page: frame, routing, connection states and the stop button.

import { h, patch } from './dom.js';
import { createStore } from './store.js';
import { marks, steps } from './rules.js';
import { clock, isLive, isOwn, preview, requestTitle, timeLeft, visible, waitingNow, whoName } from './view.js';
import { dialog, icon, status, text } from './parts.js';
import activity from './screens/activity.js';
import approvals from './screens/approvals.js';
import connection from './screens/connection.js';
import connections from './screens/connections.js';
import hooks, { hookDialog } from './screens/hooks.js';
import modes from './screens/modes.js';
import permissions from './screens/permissions.js';
import phones from './screens/phones.js';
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
  const ui = { screen: home, id: null, dialog: null, confirm: null, hot: null, sel: {}, minutes: 60, level: 'look', screenMinutes: 5, who: 'grok', open: null, waits: false, read: null, query: '', show: 'all', allRuns: false, project: null, agent: null, rename: null, pair: null, forge: null, patch: null, said: '', starting: null, login: null };
  let queued = false, ticks = 0, wish = null, unsay = null;
  document.documentElement.classList.add(s.platform === 'phone' ? 'ph' : 'dk');

  const c = {
    s, ui, ccu, pages, phone: s.platform === 'phone', thin: false,
    get st() { return s.state; }, get offline() { return !s.conn.connected; }, now: s.now(), waiting: [], marks: new Map(),
    /** `focus` is the id of what should have the focus once this is drawn. */
    set(change, focus) { Object.assign(ui, change); wish = focus || wish; draw(); },
    pending: (key) => c.marks.get(key) || s.pending.get(key) || null,
    say(words) { c.set({ said: words }); clearTimeout(unsay); unsay = setTimeout(() => c.set({ said: '' }), 4000); },
    async copy(value, words) {
      if (c.phone) ccu.copy(value); else if (!(await s.call('POST', '/host/copy', { text: value })).ok) return;
      c.say(words);
    },
    async cancel(key, id) {
      s.pending.delete(key);
      await s.ask(key, 'POST', `/v1/requests/${encodeURIComponent(id)}/deny`);
    },
    deny: (r) => s.ask(`deny:${r.id}`, 'POST', `/v1/requests/${encodeURIComponent(r.id)}/deny`),
    stopRun: (id) => s.ask(`stop:${id}`, 'POST', `/v1/runs/${encodeURIComponent(id)}/stop`),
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

  /** #page, #connections/<who>, #connections/<who>/<part to open>, #permissions/<who>whom>, #activity/<run>. */
  function route(first) {
    const [screen, id = null, part] = location.hash.slice(1).split('/').map(decode), known = Object.hasOwn(pages, screen) ? screen : home;
    Object.assign(ui, { screen: known, id, confirm: null, hot: null, rename: null, patch: null, agent: known === 'setup' ? ui.agent : null, project: null });
    if (ui.pair && s.state?.phones.length > ui.pair.had) ui.pair = null;
    if (known === 'permissions' && id) ui.sel = { ...ui.sel, pairs: `pair:${id}` };
    document.title = `${title(c)[0]} - ccu`;
    load();
    draw();
    if (first) return;
    scrollTo(0, 0);
    queueMicrotask(() => arrive(known === 'permissions' && id ? `cell-pair:${id}` : part));
  }

  /** A link can point at one part of a page: open it, show it and put the focus there. Otherwise the page itself gets it. */
  function arrive(part) {
    const el = part && document.getElementById(part);
    if (!el) return root.querySelector('main')?.focus({ preventScroll: true });
    if (el.tagName === 'DETAILS') el.open = true;
    el.scrollIntoView({ block: 'center' });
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
      if (!c.offline && (o?.more || (run && isLive(run) && ticks % 2))) s.readOutput(ui.id);
    }
    if (ui.screen === 'setup' && ticks % 2 && (s.setup?.busy || s.setup?.items?.some((i) => i.busy))) s.readSetup();
    draw();
  }, 1000);
  const thin = matchMedia('(max-width: 760px)');
  const measure = () => { document.documentElement.classList.toggle('big-text', textScale() >= 1.3); if (c.thin !== thin.matches) { c.thin = thin.matches; draw(); } };
  addEventListener('resize', measure);
  document.addEventListener('visibilitychange', measure); // the owner may come back from the phone's settings
  if (document.readyState === 'complete') measure(); else addEventListener('load', measure);
  route(true);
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
  no_answer: ["ccu isn't answering", 'It may be busy. This page will catch up when it answers.'],
};
function down(c) {
  const known = REASONS[c.s.conn.reason], [title, about, start] = known || (c.phone ? ["Can't reach your computer", "Check that Tailscale is on, here and on your computer. Until then you can't approve or change modes from this phone. Grok bot's access still closes on time."] : ["Can't reach ccu", c.s.conn.reason || 'It may have stopped. This page will catch up when it answers.']);
  return { title, about: start && c.phone ? 'Your agents are not running either. Start ccu on your computer.' : about, acts: [
    start && !c.phone && h('button', { key: 'start', class: 'btn sm w', disabled: c.ui.starting === true, on: { click: () => startServer(c) } }, c.ui.starting === true ? 'Starting ccu' : 'Start ccu'),
    h('button', { key: 'again', class: 'btn sm', on: { click: () => c.s.refresh() } }, 'Try again')],
  problem: typeof c.ui.starting === 'string' && h('p', { class: 'note bad', role: 'status' }, text(c.ui.starting)) };
}
async function startServer(c) {
  c.set({ starting: true });
  const r = await c.s.call('POST', '/host/start');
  c.set({ starting: r.ok ? null : r.body.error || "ccu couldn't be started." });
  await c.s.refresh();
}

const calm = (title, about, ...more) => h('section', { class: 'calm', role: 'status' }, h('h2', { class: 'big' }, title), h('p', { class: 'lead' }, about), more);
const bar = (key, tone, mark, title, about, ...acts) => h('section', { class: `bar ${tone}`, role: 'status', key }, h('div', { class: 'wr' }, icon(mark), h('b', {}, title), h('span', { class: 'nm' }, about), acts));

/** What holds everywhere: ccu can't be reached, it is stopped, no phone can approve, or something waits. */
function bars(c) {
  const out = [], s = c.st, unlocking = Boolean(c.pending('lock'));
  if (c.offline) { const d = down(c); out.push(bar('down', 'bad', 'bad', d.title, [text(d.about), ` This is how things were at ${clock(c.s.seen, c.now)}.`, d.problem], d.acts)); }
  if (c.s.error) out.push(bar('error', 'bad', 'bad', 'ccu reported a problem', text(c.s.error), h('button', { class: 'btn sm', on: { click: () => c.s.refresh() } }, 'Try again')));
  if (s.locked) out.push(bar('locked', 'bad', 'stopped', 'Everything is stopped', ['Nobody can message or use anything until you unlock ccu with your phone.', !unlocking && status(c, 'lock')], h('button', { class: 'btn sm', disabled: c.offline || unlocking, on: { click: () => c.s.change('lock', { op: 'unlock' }) } }, unlocking ? 'Waiting for your phone' : 'Ask my phone')));
  if (!s.phones.length && c.ui.screen !== 'phones') out.push(bar('nophone', '', 'phones', 'No phone is paired', 'Only a paired phone can approve, so nothing can be opened up yet.', h('a', { class: 'btn y sm', href: '#phones' }, 'Pair a phone')));
  if (s.phones.length && c.ui.screen === 'connections' && !s.locked) {
    const all = steps(s), left = all.filter((x) => !x.done);
    if (left.length) out.push(bar('steps', 'plain', 'setup', 'ccu needs a little more', `Next: ${left[0].title.toLowerCase()}. ${all.length - left.length} of ${all.length} first steps are done.`, h('a', { class: 'btn sm', href: '#setup' }, 'Open Setup')));
  }
  if (c.waiting.length) out.push(waiting(c));
  return out;
}

function waiting(c) {
  const list = c.waiting, many = list.length > 1, open = c.ui.waits, words = `${list.length} waiting on your phone`;
  return h('section', { class: 'bar', key: 'waiting', 'aria-label': words },
    many && h('div', { class: 'wr', key: 'many' }, icon('phones'), h('b', {}, words), h('span', { class: 'nm' }), h('button', { class: 'btn sm', 'aria-expanded': String(open), on: { click: () => c.set({ waits: !open }) } }, open ? 'Hide' : 'Show them')),
    (!many || open) && list.map((r) => {
      const title = requestTitle(c.st, r), p = preview(r), key = `deny:${r.id}`, no = isOwn(r) ? 'Cancel' : 'Deny', shown = c.ui.read === r.id;
      return [h('div', { class: 'wr', key: r.id }, !many && [icon('phones'), h('b', {}, words)], h('span', { class: 'nm' }, title), h('span', { class: 'left' }, timeLeft(r.expires, c.now)),
        p?.message && h('button', { class: 'btn sm', 'aria-expanded': String(shown), 'aria-label': `Read: ${title}`, on: { click: () => c.set({ read: shown ? null : r.id }) } }, shown ? 'Close' : 'Read'),
        h('button', { class: 'btn sm', 'aria-label': `${no}: ${title}`, disabled: c.offline || c.s.busy.has(key), on: { click: () => c.deny(r) } }, no)),
      status(c, key), shown && p?.message && h('div', { class: 'say', key: `say-${r.id}`, tabindex: '0', role: 'group', 'aria-label': 'What it says' }, p.project && h('p', { class: 'sb' }, 'Project ', text(p.project)), h('p', {}, text(p.message)))];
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
    return calm('Everything is stopped', 'Nobody can message or use anything. Your rules are saved and count again once you unlock.', status(c, 'lock') || h('button', { class: 'btn y', disabled: c.s.busy.has('lock'), on: { click: () => c.s.change('lock', { op: 'unlock' }) } }, 'Unlock'));
  }
  return screen === 'connections' && id ? connection(c) : screen === 'activity' && id ? run(c) : view(c);
}

function shell(c) {
  const [name, about, inner] = title(c), { screen } = c.ui, waits = c.waiting.length;
  const at = (id) => (id !== screen ? null : inner ? 'true' : 'page');
  const stop = (cls, small) => h('button', { class: cls, id: 'stop', on: { click: () => c.set({ dialog: { kind: 'stop' } }) } }, icon('stop', small), 'Stop everything');
  const links = Object.entries(c.pages).map(([id, [words]]) => h('a', { href: `#${id}`, class: c.phone ? null : 'nav', 'aria-current': at(id), key: id }, icon(id), h('span', {}, words),
    c.phone && id === 'approvals' && waits > 0 && h('span', { class: 'count' }, waits, h('span', { class: 'sr' }, ' waiting'))));
  return [
    h('a', { class: 'skip', href: '#main', key: 'skip', on: { click: (e) => { e.preventDefault(); document.querySelector('main').focus(); } } }, 'Skip to content'),
    !c.phone && h('div', { class: 'side', key: 'side' }, h('p', { class: 'brand' }, 'ccu'), h('nav', { 'aria-label': 'Pages' }, links), stop('nav stop')),
    h('main', { id: 'main', tabindex: '-1', key: `${screen}/${inner ? c.ui.id : ''}` },
      h('div', { class: 'top' }, h('header', { class: 'head' }, h('div', {}, inner && h('a', { class: 'back', href: `#${screen}`, key: 'back' }, icon('back', true), c.pages[screen][0]), h('h1', { class: inner ? 'big' : null }, name), about && h('p', {}, about)), c.phone && stop('ic')),
        !c.phone && c.st && bars(c)),
      h('div', { class: 'pg' }, content(c))),
    c.phone && h('nav', { class: 'dock', 'aria-label': 'Pages', key: 'dock' }, links),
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
    h('p', {}, "This stops every agent that ccu started, closes Grok bot's access and locks ccu. Only your phone can unlock it."),
    problem && h('p', { class: 'note bad', role: 'alert' }, text(problem)),
    h('div', { class: 'acts' }, h('button', { class: 'btn', on: { click: close } }, 'Keep going'),
      h('button', { class: 'btn r2', disabled: going, mount: (el) => el.focus(), on: { click: go } }, going ? 'Stopping' : 'Stop everything now')));
}
