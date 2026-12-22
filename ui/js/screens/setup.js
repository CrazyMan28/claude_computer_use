import { h } from '../dom.js';
import { clock, pairLink, timeLeft, toSeconds, visible } from '../view.js';
import { qr, qrPath } from '../qr.js';
import { confirm, section, signal, status, text, toggle } from '../parts.js';

export default function setup(c) {
  return [h('h1', {}, 'Setup'), phones(c), c.phone ? section('tools', 'Tools', 'Installing and signing in happens in the ccu app on your computer.') : tools(c), !c.phone && app(c)];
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
  if (p && c.st.phones.length > p.had) return h('p', { class: 'on', role: 'status' }, 'Your phone is paired');
  if (!p || left <= 0) {
    return [p && h('p', { class: 'note bad', role: 'status' }, 'That code ran out. Make a new one.'),
      h('button', { class: some ? '' : 'main', disabled: c.offline || c.s.busy.has('pair'), on: { click: () => begin(c, some) } }, some ? 'Pair a phone' : 'Pair a phone'), status(c, 'pair')];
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

function tools(c) {
  const v = c.s.setup;
  return section('tools', 'Tools', 'What ccu found on this computer. Installs run only the command shown.',
    v?.error && h('p', { class: 'note bad', role: 'status' }, text(v.error)),
    !v && h('p', { class: 'loading', role: 'status' }, 'Checking your tools'),
    v?.items?.map((i) => tool(c, v, i)));
}

function tool(c, v, i) {
  const actions = Array.isArray(i.actions) ? i.actions : [], busy = i.busy || (v.busy && actions.some((a) => a.id === v.busy));
  const result = i.last_result && (typeof i.last_result === 'object' ? i.last_result.text || i.last_result.detail || i.last_result.error : i.last_result);
  const facts = [i.type === 'app' ? 'App' : 'Command line', i.found ? (i.version ? `Version ${visible(i.version)}` : 'Installed') : 'Not installed', i.found && i.signed_in === true && 'Signed in', i.found && i.signed_in === false && 'Not signed in'].filter(Boolean);
  return h('div', { class: 'tool', key: i.id }, signal(!i.found ? 'off' : i.signed_in === false ? 'ask' : 'allow', 30),
    h('div', {}, h('b', {}, text(i.name)), h('p', { class: 'facts' }, facts.map((f) => h('span', { key: f }, f))), i.detail && h('p', {}, text(i.detail)),
      busy ? h('p', { class: 'loading', role: 'status' }, 'Working on it') : result && h('p', { class: 'note' }, text(result)),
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
