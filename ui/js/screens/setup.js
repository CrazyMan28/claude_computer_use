import { h } from '../dom.js';
import { clock, draftAgent, kindsToAdd, pairLink, steps as first, timeLeft, toolView, toSeconds, visible } from '../view.js';
import { qr, qrPath } from '../qr.js';
import { confirm, copyable, section, signal, status, text, toggle } from '../parts.js';

export default function setup(c) {
  return [h('h1', {}, 'Setup'), steps(c), phones(c), connections(c), c.phone ? section('tools', 'Tools', 'Installing and signing in happens in the ccu app on your computer.') : tools(c), !c.phone && app(c)];
}

function phones(c) {
  const list = c.st.phones;
  return section('phones', 'Phones', 'Only a paired phone can approve, with your fingerprint.',
    !list.length && h('p', {}, 'No phone is paired yet.'),
    list.map((p) => {
      const key = `phone:${p.id}`;
      return h('div', { class: 'line', key: p.id }, h('span', {}, h('b', {}, text(p.name)), toSeconds(p.added) && h('small', {}, `Paired ${clock(p.added, c.now)}`)),
        !c.phone && confirm(c, { key, ask: 'Remove', yes: `Remove ${visible(p.name)}`, run: () => c.s.ask(key, 'POST', `/v1/devices/${encodeURIComponent(p.id)}/remove`) }), status(c, key));
    }),
    c.phone ? h('button', { on: { click: () => c.ccu.pair() } }, 'Pair with a computer') : pairing(c, list.length));
}

function pairing(c, some) {
  const p = c.ui.pair, left = p && toSeconds(p.expires) - c.now;
  const done = p && c.st.phones.length > p.had;
  if (!p || done || left <= 0) {
    return [done ? h('p', { class: 'on', role: 'status' }, 'Your phone is paired') : p && h('p', { class: 'note bad', role: 'status' }, 'That code ran out. Make a new one.'),
      h('button', { class: some ? '' : 'main', disabled: c.offline || c.s.busy.has('pair'), on: { click: () => begin(c, some) } }, some ? 'Pair another phone' : 'Pair a phone'), status(c, 'pair')];
  }
  if (!p.host) return [h('p', { class: 'why' }, 'Tailscale is off, so your phone has no way to reach this computer. Turn it on here and on your phone, then try again.'), h('button', { on: { click: () => begin(c, some) } }, 'Try again')];
  const m = qr(pairLink(p)), size = m.length + 8;
  return h('div', { class: 'pairing' },
    h('svg', { class: 'qr', role: 'img', 'aria-label': 'Pairing code', viewBox: `-4 -4 ${size} ${size}`, 'shape-rendering': 'crispEdges' }, h('path', { d: qrPath(m) })),
    h('div', {}, h('ol', {}, h('li', {}, 'Open the ccu app on your phone.'), h('li', {}, 'Tap "Pair with a computer".'), h('li', {}, 'Point it at this code.'), some > 0 && h('li', {}, 'Approve it on a phone you already paired.')),
      h('p', { class: 'facts' }, h('span', {}, timeLeft(p.expires, c.now)), h('span', {}, 'Works once')),
      h('button', { class: 'quiet', on: { click: () => c.set({ pair: null }) } }, 'Hide the code')));
}
async function begin(c, had) {
  const r = await c.s.ask('pair', 'POST', '/v1/pair/start');
  if (r?.ok) c.set({ pair: { ...r.body, had } });
}

function steps(c) {
  const all = first(c.st), next = all.find((x) => !x.done), add = c.st.hub && Object.keys(c.st.hub.agents).length;
  if (!next) return null;
  const go = (screen, change) => () => { c.set(change || {}); location.hash = screen; };
  const act = {
    phone: () => (c.phone ? null : c.ui.pair ? h('p', {}, 'The code is under Phones, just below.') : h('button', { class: 'main', disabled: c.offline || c.s.busy.has('pair'), on: { click: () => begin(c, c.st.phones.length) } }, 'Pair a phone')),
    account: () => (c.phone ? h('p', {}, 'On your computer, open a terminal as administrator and run: ccu isolate') : [h('p', {}, 'Open a terminal as administrator and run:'), copyable(c, 'ccu isolate', 'command')]),
    agents: () => h('button', { on: { click: add ? go('agents') : go('agents', { agent: draftAgent(c.st, kindsToAdd(c.st)[0]) }) } }, add ? 'Turn an agent on' : 'Add an agent'),
    project: () => h('button', { on: { click: go('access', { project: { name: '', path: '', tests: '' } }) } }, 'Add a project'),
    pairs: () => (add ? h('button', { on: { click: go('agents') } }, 'Choose') : null),
  };
  return section('steps', 'First steps', 'What ccu needs before agents can work together. This goes away when all of it is done.',
    h('ol', { class: 'steps' }, all.map((x) => h('li', { key: x.id, class: x.done ? 'done' : x === next ? 'next' : null }, signal(x.done ? 'allow' : x === next ? 'ask' : 'off', 28),
      h('div', {}, h('b', {}, x.title), x.done ? h('p', {}, 'Done') : [h('p', {}, x.about), act[x.id]()])))));
}

/** Agents that connect to ccu themselves, so they can start others and use its tools. */
function connections(c) {
  const list = c.st.connect, key = (n) => `connect:${n}`;
  if (c.phone || !list.length) return null;
  const go = async (n) => { const r = await c.s.ask(key(n), 'POST', '/v1/connect', { name: n }); if (r?.ok && r.body.token) c.set({ forge: { url: r.body.url, token: r.body.token } }); };
  return section('connect', 'Agents that may use ccu', 'Connecting one lets it ask ccu to start other agents. What it may do is up to you, under Agents and Access.',
    list.map((x) => {
      const k = key(x.name), label = visible(x.label || x.name), wait = c.offline || c.s.busy.has(k) || Boolean(x.pending || c.pending(k));
      return h('div', { class: 'project', key: x.name }, h('div', { class: 'line' }, h('span', {}, h('b', {}, label), h('small', {}, x.connected ? 'Connected' : x.found ? 'Not connected' : 'Not on this computer')),
        x.connected ? confirm(c, { key: k, ask: `Disconnect ${label}`, yes: `Disconnect ${label} now`, no: 'Keep it connected', run: () => c.s.ask(k, 'POST', '/v1/connect', { name: x.name, on: false }) })
          : x.found && h('button', { disabled: wait, on: { click: () => go(x.name) } }, `Connect ${label}`)), status(c, k),
      x.name === 'forge' && c.ui.forge && h('div', { class: 'once', key: 'once', role: 'status' }, h('p', {}, 'In Forge, open Settings, Connectors, add one, and paste both of these. The key is shown only once.'),
        copyable(c, c.ui.forge.url, 'address'), copyable(c, c.ui.forge.token, 'key'), h('button', { class: 'main', on: { click: () => c.set({ forge: null }) } }, 'I have pasted both')));
    }));
}

function tools(c) {
  const v = c.s.setup, items = v?.items || [], spare = items.filter((i) => toolView(c.st, i).optional);
  return section('tools', 'Tools', 'What ccu found on this computer. Installs run only the command shown.',
    v?.error && h('p', { class: 'note bad', role: 'status' }, text(v.error)),
    !v && h('p', { class: 'loading', role: 'status' }, 'Checking your tools'),
    items.filter((i) => !spare.includes(i)).map((i) => tool(c, v, i)),
    spare.length > 0 && h('p', { class: 'facts', key: 'spare' }, `Not on this computer: ${spare.map((i) => visible(i.name)).join(', ')}.`));
}

function tool(c, v, i) {
  const actions = Array.isArray(i.actions) ? i.actions : [], busy = i.busy || (v.busy && actions.some((a) => a.id === v.busy));
  const result = i.last_result && (typeof i.last_result === 'object' ? i.last_result.text || i.last_result.detail || i.last_result.error : i.last_result);
  const t = toolView(c.st, i);
  return h('div', { class: 'tool', key: i.id }, signal(t.mode, 30),
    h('div', {}, h('b', {}, text(i.name)), h('p', { class: 'facts' }, t.facts.map((f) => h('span', { key: f }, f))), t.words && h('p', {}, text(t.words)), t.command && copyable(c, t.command, 'command'),
      busy ? h('p', { class: 'loading', role: 'status' }, 'Working on it') : result && h('p', { class: 'note' }, text(result)),
      t.add && h('div', { key: 'add', class: 'install' }, h('button', { on: { click: () => { c.set({ agent: draftAgent(c.st, t.add) }); location.hash = 'agents'; } } }, 'Add to ccu')),
      actions.map((a) => h('div', { class: 'install', key: a.id }, a.command && h('p', { class: 'code' }, text(a.command)),
        h('button', { disabled: c.offline || Boolean(busy) || c.s.busy.has(`setup:${a.id}`), on: { click: async () => { await c.s.ask(`setup:${a.id}`, 'POST', `/v1/setup/${encodeURIComponent(a.id)}`); c.s.readSetup(); } } }, text(a.label)), status(c, `setup:${a.id}`)))));
}

function app(c) {
  return section('app', 'This app', 'Closing the window keeps it in the tray, so you still hear about requests.',
    c.ui.login !== null && h('div', { class: 'line' }, h('span', {}, 'Open when I sign in to this computer'), toggle(c, { key: 'login', label: 'Open when I sign in to this computer', on: c.ui.login, flip: async (on) => {
      const r = await c.s.ask('login', 'POST', '/host/login-item', { on });
      if (r?.ok) c.set({ login: Boolean(r.body.on) });
    } })), status(c, 'login'),
    h('p', { class: 'facts' }, h('span', {}, 'ccu ', text(c.st.computer.version || 'version unknown'))));
}
