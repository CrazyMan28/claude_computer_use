import { h } from '../dom.js';
import { clock, pairLink, timeLeft, toSeconds, visible } from '../view.js';
import { qr, qrPath } from '../qr.js';
import { confirm, group, note, row, status, text } from '../parts.js';

export default function phones(c) {
  const list = c.st.phones;
  return h('div', { class: 'two' },
    h('div', { class: 'cl' }, !list.length ? group('phones', 'No phone is paired yet', 'Until you pair one, agents can only do what your rules already allow.')
      : group('phones', 'Paired phones', null, list.map((p) => {
        const key = `phone:${p.id}`, name = visible(p.name);
        return row({ key: p.id, title: text(p.name), sub: [toSeconds(p.added) && `Paired ${clock(p.added, c.now)}`, p.mark && ['. Its mark is ', h('code', {}, text(p.mark))]], under: status(c, key) },
          confirm(c, { key, ask: 'Remove', label: `Remove ${name}`, yes: `Remove ${name}`, run: () => c.s.ask(key, 'POST', `/v1/devices/${encodeURIComponent(p.id)}/remove`) }));
      }))),
    h('div', { class: 'cl' }, pairing(c, list.length)));
}

function pairing(c, some) {
  const p = c.ui.pair, left = p && toSeconds(p.expires) - c.now, done = p && c.st.phones.length > p.had, title = some ? 'Pair another phone' : 'Pair your phone';
  const button = (words) => h('button', { class: 'btn w', disabled: c.offline || c.s.busy.has('pair'), on: { click: () => begin(c, some) } }, words);
  if (!p || done || left <= 0) {
    return group('pair', title, some ? 'The phone you already paired has to approve the new one.' : 'The first phone pairs straight away. Later ones need its approval.',
      done ? note('done', '', 'Your phone is paired.') : p && note('late', 'bad', 'That code ran out. Make a new one.'),
      row({ key: 'code', title: 'QR code', sub: 'Lasts 5 minutes. Both devices need Tailscale.', under: status(c, 'pair') }, button('Show QR code')));
  }
  if (!p.host) return group('pair', title, 'Tailscale is off, so your phone has no way to reach this computer. Turn it on here and on your phone, then try again.', h('div', { class: 'acts' }, button('Try again')));
  const m = qr(pairLink(p)), size = m.length + 8;
  return group('pair', title, null, h('div', { class: 'pairing' },
    h('svg', { class: 'qr', role: 'img', 'aria-label': 'Pairing code', viewBox: `-4 -4 ${size} ${size}`, 'shape-rendering': 'crispEdges' }, h('path', { d: qrPath(m) })),
    h('div', {}, h('ol', { class: 'st' }, ['Open the ccu app on the new phone.', 'Tap “Pair with a computer”.', 'Point it at this code.', some > 0 && 'Approve it on a phone you already paired.'].filter(Boolean).map((x) => h('li', { key: x }, h('span', {}, x)))),
      h('p', { class: 'left' }, `${timeLeft(p.expires, c.now)}. Works once.`),
      h('button', { class: 'btn sm', on: { click: () => c.set({ pair: null }) } }, 'Hide the code'))));
}

async function begin(c, had) {
  const r = await c.s.ask('pair', 'POST', '/v1/pair/start');
  if (r?.ok) c.set({ pair: { ...r.body, had } });
}
