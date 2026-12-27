// Starts the app's page: frame, routing, connection states, and what opens over it.

import { h, patch } from './dom.js';
import { createStore } from './store.js';
import { callers, connection, level, marks, missing, moreName } from './rules.js';
import { clock, enc, preview, requestTitle, timeLeft, visible, waitingNow, whoName } from './view.js';
import { btn, dot, icon, text } from './parts.js';
import { draw as sheets, forgeShows } from './sheets.js';
import activity, { finished } from './screens/activity.js';
import agent, { about as aboutAgent, more } from './screens/agent.js';
import agents from './screens/agents.js';
import approvals from './screens/approvals.js';
import home from './screens/home.js';
import { codeShows, keepCode, noteCode } from './screens/phones.js';
import run, { runTitle } from './screens/run.js';
import settings, { PARTS } from './screens/settings.js';
import setup from './screens/setup.js';

/** The computer sets things up, the phone says yes or no and changes rules. The first page is where each starts. */
const PAGES = {
  desktop: { home: ['Home', 'Who may message whom. Press an agent.'], activity: ['Activity', 'What was asked, allowed and done. Never what the messages say.'], settings: ['Settings', 'You need these once.'], agents: ['Agents'], setup: ['Set up ccu'] },
  phone: { approvals: ['Approvals'], agents: ['Agents'] },
};
const ALIAS = { phones: 'settings/phones', connections: 'home', forge: 'agents/forge', grok: 'agents/grok' }; // what the ccu command and old links say

const app = document.getElementById('app');
if (window.ccu) start(app, window.ccu);
else patch(app, [h('main', { class: 'pg' }, h('h1', { class: 'big0' }, 'Open this in the ccu app'), h('p', { class: 'lead' }, 'This page only works inside the ccu app on your computer or phone.'))]);

const SENT = 'Sent to your phone. Approve it there.';

function start(root, ccu) {
  const s = createStore(ccu), pages = PAGES[s.platform], first = Object.keys(pages)[0];
  const ui = { screen: first, id: null, part: null, way: 'sway', sheet: null, sel: null, minutes: 60, level: 'look', screenMinutes: 5, kept: [], news: '', fresh: new Set(), query: '', show: 'all', pair: null, codes: 0, patch: null, said: '', copied: null, pressing: null, shut: null, seen: null, updated: null, starting: null, install: null, installing: null, login: null, isolating: null, later: false, picked: null, folder: null, hand: null };
  let queued = false, theirs = false, opened = 0, ticks = 0, wish = null, unsay = null, drawn = null, known = null, hush = null, sentId = null, after = null, leaving = false, begun = false, dimmed = false;
  const spots = new Map(); // how far each page was scrolled
  const holds = {};
  document.documentElement.classList.add(s.platform === 'phone' ? 'ph' : 'dk');

  const c = {
    s, ui, ccu, phone: s.platform === 'phone', safe: false,
    get st() { return s.state; }, get offline() { return !s.conn.connected; }, now: s.now(), waiting: [], marks: new Map(),
    /** `focus` is the id of what should have the focus once this is drawn. */
    set(change, focus) { Object.assign(ui, change); wish = focus || wish; draw(true); },
    pending: (key) => c.marks.get(key) || s.pending.get(key) || null,
    say(words, copied = null) { c.set({ said: words, copied }); clearTimeout(unsay); unsay = setTimeout(() => c.set({ said: '', copied: null }), 4000); },
    /** On the phone the back gesture closes what is open, so it gets a place in the history. */
    open(sheet) { if (c.phone && !ui.sheet) { trail = [...trail, null]; history.pushState({ sheet: true, trail }, ''); } c.set({ sheet: { ...sheet, nr: ++opened }, kept: c.waiting }); hold(300); },
    /** For an answer that comes later: it may only change or close the sheet that asked for it. */
    mine() {
      const nr = ui.sheet?.nr, here = () => Boolean(nr) && ui.sheet?.nr === nr;
      return { here, set: (more) => { if (here()) c.set({ sheet: { ...ui.sheet, ...more } }); }, close: (focus) => { if (here()) c.close(focus); } };
    },
    close(focus) {
      if (!ui.sheet) return;
      hold(400); hold(400, 'held-menu'); // the second press of a double one would land on the page, or on the menu that the sheet covered
      if (ui.sheet.from) return c.set({ sheet: ui.sheet.from });
      if (leaving) return; // or closing it twice would leave the page too
      if (c.phone && history.state?.sheet) { after = focus; leaving = true; history.back(); } else c.set({ sheet: null }, focus);
    },
    async copy(value, words) {
      if (c.phone) ccu.copy(value); else if (!(await s.call('POST', '/host/copy', { text: value })).ok) return;
      c.say(words, value);
    },
    /** Pressing what waits: the phone opens the request, the computer takes it back. The second press of a double one does neither. */
    async waits(key, p) {
      if (Date.now() - (s.asked.get(p.id) || 0) < 500) return;
      if (c.phone) return ccu.openApproval(p.id);
      s.pending.delete(key);
      if ((await s.ask(key, 'POST', `/v1/requests/${enc(p.id)}/deny`))?.ok) c.say('Taken back');
    },
    deny: (r) => s.ask(`deny:${r.id}`, 'POST', `/v1/requests/${enc(r.id)}/deny`),
    stopRun: (id) => s.ask(`stop:${id}`, 'POST', `/v1/runs/${enc(id)}/stop`),
    /** Has the owner's agents get an account of their own, or one of them sign in there. Windows asks for it itself. */
    async isolate(agent) {
      c.set({ isolating: agent || true });
      const r = await s.call('POST', '/host/isolate', agent ? { agent } : {});
      c.set({ isolating: r.ok ? null : { problem: r.body.error || "It didn't finish. Try again.", agent: agent || true } });
      if (r.body.command) c.open({ kind: 'command', title: 'Run this in a terminal', words: 'It asks for your password once. This page goes on by itself when it is done.', command: r.body.command });
      await s.refresh();
    },
    /** Shuts Grok bot out, or takes the screen away from it. The bar that said it was open keeps its place. */
    async shut(key) {
      const was = openWords(c, key), r = await s.ask(key, 'POST', `/v1/${key}`, { on: false });
      if (r?.ok) c.set({ shut: { key, was } });
    },
    install, startServer, readInstall,
  };

  /** `mine` is a draw that the owner's own press or typing asked for. */
  function draw(mine) {
    theirs ||= mine !== true;
    if (queued) return;
    queued = true;
    queueMicrotask(() => {
      const page = location.hash, was = theirs && !ui.sheet && page === drawn && places();
      queued = theirs = false; drawn = page; c.now = s.now();
      const want = wish; wish = null;
      c.waiting = s.state ? waitingNow(s.state, c.now) : [];
      c.marks = s.state ? marks({ ...s.state, requests: c.waiting }) : new Map();
      const path = []; for (let e = document.activeElement; e && e !== document.body; e = e.parentElement) path.push(e);
      const out = root.querySelector('.output'), follow = !out || out.scrollHeight - out.scrollTop - out.clientHeight < 60;
      if (sentId && ![...s.pending.values()].some((p) => p.id === sentId)) { sentId = null; if (ui.said === SENT) ui.said = ''; } // the phone has answered
      if (s.state) { news(); if (ui.sheet?.kind === 'waits') ui.kept = [...ui.kept, ...c.waiting.filter((r) => !ui.kept.some((k) => k.id === r.id))]; }
      const pairing = !c.phone && ((ui.screen === 'setup' && Boolean(ui.hand || s.state?.locked)) || (ui.screen === 'settings' && ui.id === 'phones'));
      if (pairing) noteCode(c);
      cover(Boolean(s.state) && ((pairing && codeShows(c)) || forgeShows(c)));
      patch(root, shell(c));
      if (c.phone && dimmed !== Boolean(ui.sheet)) ccu.dim(dimmed = Boolean(ui.sheet)); // the app's own line above the page goes dark with it
      if (was && moved(was)) hold(500);
      bounds();
      if (pairing && s.state && !c.offline && !document.hidden) keepCode(c);
      const now = root.querySelector('.output');
      if (now && follow) now.scrollTop = now.scrollHeight;
      queueMicrotask(() => keepFocus(path, want)); // after anything new has taken it
    });
  }

  // A press that was on its way when the page moved, or changed, would land on something else. So for a
  // moment the pointer can't press anything on it. The menu stays where it is, so it goes on working. The keyboard can, because its focus doesn't move.
  const CONTROLS = ':is(button:not(#stop), a, select, input, summary)';
  function places() {
    const page = root.querySelector('.pg');
    if (!page || page.getAnimations().length) return null; // it is still sliding in
    return new Map([...root.querySelectorAll(`main ${CONTROLS}`)].map((e) => [e, e.getBoundingClientRect()]));
  }
  function moved(was) {
    const old = [...was.values()].filter((r) => r.width);
    return [...places() || []].some(([e, r]) => {
      const before = was.get(e);
      if (!r.width || r.bottom < 0 || r.top > innerHeight) return false;
      return before ? Math.abs(before.x - r.x) > 4 || Math.abs(before.y - r.y) > 4 : old.some((o) => o.left < r.right && o.right > r.left && o.top < r.bottom && o.bottom > r.top);
    });
  }
  function hold(ms, what = 'held') {
    root.classList.add(what);
    clearTimeout(holds[what]); holds[what] = setTimeout(() => root.classList.remove(what), ms);
  }

  /** Pictures of the screen, Grok bot's too, must not show a pairing code or a key. So the window is kept out of them first, and only then drawn with it. */
  let covered = false, turn = Promise.resolve();
  function cover(on) {
    if (covered === on) return;
    covered = on; c.safe = false;
    turn = turn.then(() => s.call('POST', '/host/private', { on })).then(() => { if (on && covered) { c.safe = true; draw(true); } });
  }

  /** Read out to who can't see it. Not what the owner asks for here, nor what already waited when the page opened. */
  function news() {
    const fresh = c.waiting.filter((r) => known && !known.has(r.id));
    known = new Set(s.state.requests.map((r) => r.id));
    fresh.forEach((r) => ui.fresh.add(r.id));
    const others = fresh.filter((r) => r.actor !== s.state.me);
    if (!others.length) return;
    ui.news = others.length > 1 ? `${others.length} new requests are waiting.` : `New request: ${requestTitle(s.state, others[0])}.${c.phone ? '' : ' Approve on your phone.'}`;
    clearTimeout(hush); hush = setTimeout(() => c.set({ news: '' }), 5000);
  }

  /** How much of the window the bars cover, so that nothing gets the focus behind them. */
  function bounds() {
    for (const name of ['top', 'dock']) {
      const el = root.querySelector(`.${name}`), px = `${el && getComputedStyle(el).position === 'sticky' ? el.offsetHeight : 0}px`, { style } = document.documentElement;
      if (style.getPropertyValue(`--${name}`) !== px) style.setProperty(`--${name}`, px);
    }
  }

  /** Never scrolls, unless what gets the focus can't be seen at all. */
  function focus(el) { el.focus({ preventScroll: true }); if (el !== document.activeElement) return; const r = el.getBoundingClientRect(); if (r.bottom < 0 || r.top > innerHeight) el.scrollIntoView({ block: 'nearest' }); }

  /** What had the focus may be gone now. Then the next row gets it, or else the nearest control that is still there. */
  function keepFocus(path, want) {
    const el = want && document.getElementById(want);
    if (el) return focus(el);
    if (document.activeElement !== document.body) return;
    const main = root.querySelector('main');
    if (path.length && ui.screen === 'setup' && !ui.sheet) return focus(main); // the setup went on, and a second Enter must not press something new
    for (const e of path) {
      for (let at = e.isConnected && !e.inert && e; at; at = e.dataset?.id ? at.nextElementSibling : null) {
        const next = at.querySelector('button:enabled, a[href], input:enabled, select:enabled, textarea:enabled');
        if (next) return focus(next);
      }
      if (e === main) return focus(main); // nothing left to press on this page
    }
  }

  /** The phone's way to this page, kept with each place in the history: the pages behind it, and null for what was open over one.
   *  A link to one of them goes back to it, or else the back gesture would walk through all of them once more. */
  let trail = history.state?.trail || [location.hash || `#${first}`];
  function walk() {
    if (!c.phone || history.state?.trail) return;
    trail = [...trail, location.hash || `#${first}`];
    history.replaceState({ trail }, '');
  }

  /** Page, what is open in it, and a part of that: #agents/codex/more, #activity/<run>, #settings/phones. */
  function route(start) {
    if (!start) { s.leave(); hold(500); }
    let hash = location.hash.slice(1);
    if (!c.phone && Object.hasOwn(ALIAS, hash)) hash = ALIAS[hash];
    const [page, id = null, part = null] = hash.split('/').map(decode), at = Object.hasOwn(pages, page) && (page !== 'agents' || c.phone || id) ? page : first, inner = at === page ? id : null;
    const depth = (x) => Object.keys(pages).indexOf(x.screen) * (c.phone ? 10 : 0) + (x.id ? 1 : 0) + (x.part ? 1 : 0), was = depth(ui), now = depth({ screen: at, id: inner, part });
    Object.assign(ui, { screen: at, id: inner, part: inner && part, way: start ? 'sway' : now > was ? 'fw' : now < was ? 'bk' : 'sway', sheet: null, patch: null, shut: null, updated: null, picked: null, folder: null, fresh: new Set(), pair: at === 'setup' ? ui.pair : null, codes: 0 });
    document.title = `${title(c).name} - ccu`;
    load();
    draw(true);
    if (start) return;
    scrollTo(0, 0);
    const back = ui.way === 'bk' && spots.get(page0());
    queueMicrotask(() => { root.querySelector('main')?.focus({ preventScroll: true }); if (back) scrollTo(0, back); });
  }

  const page0 = () => [ui.screen, ui.id, ui.part].join('/');
  addEventListener('scroll', () => { if (location.hash === drawn) spots.set(page0(), scrollY); }, { passive: true });

  function load() {
    if (ui.screen === 'activity') { if (ui.id && ui.id !== 'finished') s.readOutput(ui.id); else s.readAudit(); }
    if (ui.screen === 'settings') { readLogin(); s.readSetup(); }
    if (ui.screen === 'setup') s.readSetup();
  }
  async function readLogin() {
    const r = await s.call('GET', '/host/login-item');
    if (r.ok) c.set({ login: Boolean(r.body.on) });
  }

  s.watch(() => { begin(); draw(); });
  s.sent = (id) => { if (!c.phone && ui.screen !== 'setup') { sentId = id; c.say(SENT); } };
  s.listen();
  const room = (px) => { if (c.phone && px >= 0) { document.documentElement.style.setProperty('--room', `${px}px`); bounds(); } };
  room(ccu.room);
  ccu.onEvent((e) => { if (e?.type === 'room') room(e.bottom); });
  ccu.onEvent((e) => { if (e?.type === 'changed' && !(ui.screen === 'activity' && ui.id)) load(); else if (e?.type === 'page' && e.name === 'waits') { if (ui.sheet?.kind === 'waits') return; if (c.waiting.length) c.open({ kind: 'waits', from: ui.sheet }); else if (!ui.sheet) location.hash = '#home'; } else if (e?.type === 'page' && e.name === 'phones' && firstPhone()) { ui.hand = 'phone'; if (ui.screen === 'setup') draw(true); else location.hash = '#setup'; } else if (e?.type === 'page' && /^[a-z]+$/.test(e.name)) location.hash = `#${e.name}`; });
  addEventListener('hashchange', () => { walk(); route(false); });
  // A row with a switch is easier to hit than the switch alone.
  if (c.phone) root.addEventListener('click', (e) => {
    const to = e.target.closest('a[href^="#"]')?.getAttribute('href'), n = to ? trail.lastIndexOf(to) : -1;
    if (n >= 0) { e.preventDefault(); if (n < trail.length - 1) history.go(n - trail.length + 1); return; }
    const at = e.target.closest('.row'), all = at?.querySelectorAll('button') || [];
    if (at?.tagName === 'DIV' && all.length === 1 && all[0].role === 'switch' && !e.target.closest('button') && !root.classList.contains('held')) all[0].click();
  });
  addEventListener('popstate', () => { leaving = false; trail = history.state?.trail || trail; if (ui.sheet && !history.state?.sheet) { c.set({ sheet: null }, after); after = null; } });
  setInterval(() => {
    if (document.hidden) return;
    ticks++;
    // One failed call must not leave this offline, and nobody may tell us that a request ran out.
    if (ticks % 3 === 0 && (c.offline || c.waiting.length < (s.state?.requests.length || 0))) s.refresh();
    if (ui.screen === 'activity' && ui.id && s.state) {
      const run = s.state.runs.find((r) => r.id === ui.id), o = s.output.get(ui.id);
      if (!c.offline && run && !o?.done && (o?.more || ticks % 2)) s.readOutput(ui.id);
    }
    if (['settings', 'setup'].includes(ui.screen) && ticks % 2 && (s.setup?.busy || s.setup?.items?.some((i) => i.busy))) s.readSetup();
    draw();
  }, 1000);
  const measure = () => { document.documentElement.classList.toggle('big-text', textScale() >= 1.3); bounds(); };
  addEventListener('resize', measure);
  document.addEventListener('visibilitychange', measure); // the owner may come back from the phone's settings
  if (document.readyState === 'complete') measure(); else addEventListener('load', measure);
  if (c.phone) history.replaceState({ trail }, '');
  route(true);
  readInstall(c);
  s.refresh();

  /** The first phone is paired in the setup, so that it goes on from there. */
  function firstPhone() { return !c.phone && Boolean(s.state) && missing(s.state).includes('phone') && !s.state.locked; }

  /** Once ccu answers for the first time, also when it was only installed now. Nothing can be approved without a phone, so a new computer starts with the setup. */
  function begin() {
    if (begun || !s.state) return;
    begun = true;
    if (firstPhone() && ['', '#home', '#phones'].includes(location.hash)) { if (location.hash === '#phones') ui.hand = 'phone'; history.replaceState(null, '', '#setup'); route(true); }
    document.title = `${title(c).name} - ccu`;
  }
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
  const need = c.phone ? null : c.ui.install?.need, act = (words, main) => h('button', { key: 'install', class: `btn sm${main ? ' w' : ''}`, on: { click: () => install(c) } }, words);
  if (!c.phone && c.ui.installing === true) return { title: { update: 'Updating ccu', repair: 'Repairing ccu' }[need] || 'Installing ccu', about: 'This can take a few minutes.', acts: null, problem: null };
  if (need === 'install') return { title: "ccu isn't installed yet", about: 'It comes with this app. It is installed for your account only, and needs the internet for a few minutes.', acts: [act('Install ccu', true)], problem: failed(c) };
  if (need === 'repair') return { title: 'ccu is damaged', about: 'This app can put it right. Your settings stay as they are.', acts: [act('Repair ccu', true)], problem: failed(c) };
  const known = REASONS[c.s.conn.reason], [title, about, start] = known || (c.phone ? ["Can't reach your computer", "Check that Tailscale is on, here and on your computer. Until then you can't approve or change anything from this phone. Grok bot's access still closes on time."] : ["Can't reach ccu", c.s.conn.reason || 'It may have stopped. This page will catch up when it answers.']);
  return { title, about: start && c.phone ? 'Your agents are not running either. Start ccu on your computer.' : about, acts: [
    start && !c.phone && h('button', { key: 'start', class: 'btn sm w', disabled: c.ui.starting === true, on: { click: () => startServer(c) } }, c.ui.starting === true ? 'Starting ccu' : 'Start ccu'),
    need === 'update' && act('Update ccu'),
    h('button', { key: 'again', class: c.phone ? 'btn' : 'btn sm', on: { click: () => c.s.refresh() } }, 'Try again')],
  problem: failed(c) || typeof c.ui.starting === 'string' && h('p', { class: 'note bad', role: 'status' }, text(c.ui.starting)) };
}
const failed = (c) => typeof c.ui.installing === 'string' && h('p', { class: 'note bad', role: 'status' }, text(c.ui.installing));
/** Whether the app carries a ccu that this computer doesn't have yet. Only the desktop app does. */
async function readInstall(c) {
  if (c.phone) return;
  const r = await c.s.call('GET', '/host/install');
  if (r.ok) c.set({ install: r.body });
}
async function install(c) {
  const { need, offer } = c.ui.install || {};
  c.set({ installing: true });
  const r = await c.s.call('POST', '/host/install');
  if (r.ok && need === 'update') c.ui.updated = offer;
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

const calm = (title, about, ...more) => h('section', { class: 'calm', role: 'status' }, h('h2', { class: 'big0' }, title), h('p', { class: 'lead' }, about), more);
/** `ticks`: its time left counts down, and nobody wants every second read out. */
const bar = (key, tone, mark, title, about, act, ticks) => h('section', { class: `bar ${tone}`, key, ...(ticks ? { 'aria-label': title } : { role: 'status' }) }, icon(mark), h('p', { class: 'tx' }, h('b', {}, title), about && h('span', { class: 'sb' }, about)), act && h('div', { class: 'acts' }, act));

const problem = (c) => c.s.error && bar('error', 'bad', 'bad', 'ccu reported a problem', text(c.s.error), btn('Try again', () => c.s.refresh()));
/** What holds everywhere: ccu can't be reached, it is stopped, or Grok can come in. */
function bars(c) {
  const out = [], s = c.st, unlocking = c.pending('lock');
  if (c.offline) { const d = down(c); out.push(bar('down', 'bad', 'bad', d.title, [text(d.about), ` This is how things were at ${clock(c.s.seen, c.now)}.`, d.problem], d.acts)); }
  out.push(problem(c));
  const busy = c.ui.installing === true, done = c.ui.updated;
  if (!c.phone && !c.offline && (done || c.ui.install?.need === 'update')) out.push(bar('update', '', 'settings', done ? `ccu was updated to ${done}` : `ccu can be updated to ${c.ui.install.offer}`, [done ? 'Done. You can go on.' : 'Agents stop while it updates.', failed(c)], btn(done ? 'Updated' : busy ? 'Updating' : 'Update', () => install(c), { disabled: Boolean(done) || busy })));
  // Only a phone can unlock, so without one the way on is to pair it. The setup has that right under this.
  if (s.locked && !s.phones.length) out.push(bar('locked', 'bad', 'stop', 'Everything is stopped', 'Only a phone can unlock ccu, and none is paired yet.', c.ui.screen !== 'setup' && h('a', { class: 'btn y', href: '#setup' }, 'Pair your phone')));
  else if (s.locked) out.push(bar('locked', 'bad', 'stop', 'Everything is stopped', 'Nobody can message or use anything until you unlock ccu with your phone.', btn(unlocking ? 'Waiting for your phone' : 'Ask my phone', () => c.s.change('lock', { op: 'unlock' }), { cls: 'y', disabled: c.offline || Boolean(unlocking) })));
  out.push(access(c));
  return out;
}

const openWords = (c, key) => (key === 'remote' ? 'Grok bot can reach your computer' : c.st.screen?.level === 'control' ? `Grok bot can click and type on ${c.phone ? 'your' : 'this'} computer` : 'Grok bot can see your screen');
/** Grok's open access, on every page that doesn't show it anyway, with the way to close it. What was closed here keeps its place until the page changes.
 * If ccu had to close it, that is said until the owner went to see why. */
function access(c) {
  const { remote, screen } = c.st, at = c.ui.screen === 'agents' && c.ui.id === 'grok', on = screen?.on ? 'screen' : remote?.on ? 'remote' : null, why = !on && !c.ui.shut && remote?.problem !== c.ui.seen && remote?.problem;
  if (c.ui.shut && c.st[c.ui.shut.key]?.on) c.ui.shut = null; // it was let in again since
  if (at && remote?.problem) c.ui.seen = remote.problem;
  const key = at ? null : on || c.ui.shut?.key || (why && 'remote');
  if (!key) return null;
  if (why) return bar('open-remote', '', 'net', 'Grok bot is shut out', text(why), h('a', { class: 'btn', href: '#agents/grok' }, 'See'));
  const words = !on ? h('span', { class: 'says', 'data-room': c.ui.shut.was }, h('span', {}, key === 'screen' ? 'Screen access is closed' : 'Grok bot is shut out')) : openWords(c, key);
  return bar(`open-${key}`, on === 'screen' ? 'warn' : '', key === 'screen' ? 'bad' : 'net', words, on ? [timeLeft(c.st[key].until, c.now), remote?.problem && ['. ', text(remote.problem)]] : 'You closed it.',
    btn(on ? 'Close now' : 'Closed', () => c.shut(key), { disabled: !on || c.offline || c.s.busy.has(key) }), true);
}

/** The name of a page, one line about it, and the page it belongs to. */
function title(c) {
  const { screen, id, part } = c.ui, [name, about] = c.phone ? PAGES.phone[screen] : PAGES.desktop[screen];
  if (screen === 'agents' && id) {
    const who = c.st ? whoName(c.st, id) : name;
    if (part === 'more') return { name: c.st ? moreName(c.st, id) : 'More settings', about: `For ${who}. The one choice on its page leaves these alone.`, back: [`#agents/${enc(id)}`, who] };
    return { name: who, about: c.st && !(c.phone && c.offline) && aboutAgent(c, id), back: c.phone && ['#agents', name] };
  }
  if (screen === 'activity' && id) return { name: id === 'finished' ? 'Finished work' : c.st ? runTitle(c) : name, back: ['#activity', name] };
  if (screen === 'settings' && Object.hasOwn(PARTS, id ?? '')) return { name: PARTS[id].name, about: PARTS[id].about, back: ['#settings', name] };
  return { name, about };
}

function content(c) {
  const { screen, id, part } = c.ui;
  if (!c.st || (c.phone && c.offline)) {
    // A phone whose computer is gone for good has no other way to a new one.
    if (c.offline) { const d = down(c); return calm(d.title, text(d.about), h('div', { class: 'acts' }, d.acts, c.phone && btn('Pair with a computer', () => c.ccu.pair(), { key: 'pair' })), d.problem); }
    if (c.s.error) return calm('ccu reported a problem', text(c.s.error), btn('Try again', () => c.s.refresh()));
    return [h('p', { class: 'sr', role: 'status' }, 'Getting the latest'), h('div', { class: 'bones', 'aria-hidden': 'true' }, [1, 2, 3].map(() => h('div', {})))];
  }
  // The phone shows this instead of the page, except for what still waits: that may be the unlocking itself.
  if (c.phone && c.st.locked && !(screen === 'approvals' && c.waiting.length)) {
    const p = c.pending('lock');
    return calm('Everything is stopped', 'Nobody can message or use anything. Your rules are saved and count again once you unlock.', btn(p ? 'Waiting for your fingerprint' : 'Unlock', () => (p ? c.waits('lock', p) : c.s.change('lock', { op: 'unlock' })), { cls: 'y wide', disabled: c.s.busy.has('lock') }));
  }
  const view = { home, setup, approvals, settings, agents: id ? (part === 'more' ? more : agent) : agents, activity: !id ? activity : id === 'finished' ? finished : run }[screen];
  // The unlocking itself waits here, so what it is about stays above it.
  return [c.phone && c.st.locked && bar('locked', 'bad', 'stop', 'Everything is stopped', 'Nobody can message or use anything until you unlock it.'), view(c)];
}

/** What ended or went wrong, over the page instead of in it. In a sheet it is said there. */
function notice(c) {
  const [key, n] = [...c.s.notes].find(([, x]) => !x.here) || [];
  if (n) n.seen = true;
  return h('div', { class: 'toasts', key: 'toasts' }, h('p', { class: 'toast', role: 'status', key: 'said' }, c.ui.sheet ? null : visible(c.ui.said)),
    n && h('div', { class: 'toast long', key: `note-${key}` }, h('p', { role: 'status' }, text(n.text)), btn('OK', () => { c.s.notes.delete(key); c.set({}); })));
}

function menu(c, link) {
  const s = c.st, waits = c.waiting.length, count = waits > 0 && h('span', { class: 'count', key: 'count' }, waits, h('span', { class: 'sr' }, ' waiting'));
  if (c.phone) return ['approvals', 'agents'].map((id) => link(`#${id}`, id, PAGES.phone[id][0], id === c.ui.screen && !c.ui.id, id === 'approvals' && count, icon(id), id === c.ui.screen));
  const page = (id) => link(`#${id}`, id, PAGES.desktop[id][0], id === c.ui.screen && !c.ui.id, id === 'home' && count, icon(id), id === c.ui.screen);
  return [page('home'), s && h('p', { class: 'cap', key: 'cap' }, 'Agents'), s && callers(s).map((a) => link(`#agents/${enc(a)}`, `a-${a}`, whoName(s, a), c.ui.screen === 'agents' && c.ui.id === a && !c.ui.part, null, dot(connection(s, a, c.now).dot), c.ui.screen === 'agents' && c.ui.id === a)), h('span', { class: 'gap', key: 'gap' }), page('activity'), page('settings')];
}

function shell(c) {
  const t = title(c), { screen, id, part } = c.ui, locked = c.st?.locked, wizard = screen === 'setup' && c.st && !c.offline && !locked;
  c.s.notes.forEach((n) => { n.here = false; });
  const over = c.st || c.ui.sheet?.kind === 'stop' ? sheets(c) : null;
  if (c.ui.sheet && c.st && !over) queueMicrotask(() => c.close()); // what it was about is gone
  const stop = h('button', { class: c.phone ? 'ic' : 'nav stop', id: 'stop', key: 'stop', 'aria-label': c.phone ? 'Stop all' : 'Stop everything', on: { click: () => c.open({ kind: 'stop' }) } }, icon('stop'), h('span', {}, c.phone ? 'Stop all' : ['Stop', h('span', { class: 'rest' }, ' everything')]));
  const link = (href, key, words, here, extra, mark, within) => h('a', { href, class: c.phone ? null : 'nav', 'aria-current': here ? 'page' : within ? 'true' : null, key }, mark, h('span', {}, words), extra);
  const back = t.back && h('a', { class: 'back', href: t.back[0], key: 'back' }, icon('back', true), t.back[1]);
  return [
    h('a', { class: 'skip', href: '#main', key: 'skip', on: { click: (e) => { e.preventDefault(); document.querySelector('main').focus(); } } }, 'Skip to content'),
    !c.phone && !wizard && h('div', { class: 'side', key: 'side' }, h('p', { class: 'brand' }, 'ccu'), h('nav', { 'aria-label': 'Pages' }, menu(c, link)), stop),
    h('main', { id: 'main', tabindex: '-1', class: [locked && 'halt', wizard && 'wiz'].filter(Boolean).join(' ') || null, key: `${screen}/${id || ''}/${part || ''}` },
      !wizard && h('div', { class: 'top' }, back && (c.phone ? h('div', { class: 'line1', key: 'line1' }, back, !locked && stop) : back),
        h('header', { class: 'head' }, h('div', {}, h('h1', {}, t.name), t.about && h('p', {}, t.about)), c.phone && !back && !locked && stop)),
      h('div', { class: `pg ${c.ui.way}` }, wizard ? h('div', { class: 'wbars', key: 'bars' }, bars(c)) : c.st && !(c.phone && c.offline) && (c.phone ? [problem(c), !locked && access(c)] : bars(c)), content(c))),
    wizard && h('div', { class: 'out', key: 'out' }, missing(c.st).length > 0 && btn('Do this later', () => { location.hash = '#home'; }), stop),
    c.phone && h('nav', { class: 'dock', 'aria-label': 'Pages', key: 'dock', 'data-at': screen }, menu(c, link)),
    h('p', { class: 'sr', role: 'status', id: 'news', key: 'news' }, c.ui.news),
    over, notice(c),
  ];
}
