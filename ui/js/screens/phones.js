import { h } from '../dom.js';
import { clock, enc, pairLink, timeLeft, toSeconds, visible } from '../view.js';
import { qr, qrPath } from '../qr.js';
import { confirm, copyable, group, note, row, status, text } from '../parts.js';

const RESET = 'ccu reset-phones';
/** Whether the pairing code is on the page now. */
export const codeShows = (c) => { const p = c.ui.pair; return Boolean(p?.host) && !added(c) && toSeconds(p.expires) > c.now; };
/** The phone that came in since the code was made. */
const added = (c) => c.ui.pair && c.st.phones.find((p) => !c.ui.pair.had.includes(p.id));

export default function phones(c) {
  const list = c.st.phones;
  if (!list.length) return h('div', { class: 'one' }, pairing(c)); // one thing to do, so one thing on the page
  return h('div', { class: 'two' }, h('div', { class: 'cl' }, group('phones', 'Paired phones', null, list.map((p) => phone(c, p, list.length === 1)))), h('div', { class: 'cl' }, pairing(c)));
}

function phone(c, p, only) {
  const key = `phone:${p.id}`, name = visible(p.name);
  return row({ key: p.id, title: text(p.name), sub: [toSeconds(p.added) && `Paired ${clock(p.added, c.now)}`, p.mark && ['. Its check code is ', h('code', {}, text(p.mark))]],
    under: [status(c, key), only && h('p', { class: 'note', key: 'only' }, 'This is your only phone. To replace it, pair the new one first.')] },
  !only && confirm(c, { key, ask: 'Remove', label: `Remove ${name}`, lost: `${name} can't approve anything any more.`, run: () => c.s.ask(key, 'POST', `/v1/devices/${enc(p.id)}/remove`) }));
}

/** Whoever could see the code may have been faster, so the owner gets to compare. */
const paired = (c, p) => h('div', { class: 'time', key: 'done', role: 'status' }, h('p', {}, h('b', {}, text(p.name), ' is paired.'), p.mark && [' Its check code is ', h('code', {}, text(p.mark)), '.']),
  h('p', { class: 'ab' }, 'Not yours? ', c.st.phones.length > 1 ? 'Remove it.' : 'Then run this as administrator. It removes every phone and stops everything:'), c.st.phones.length === 1 && copyable(c, RESET, 'command'));

function pairing(c) {
  const p = c.ui.pair, some = c.st.phones.length > 0, now = added(c), title = some ? 'Pair another phone' : 'Pair your phone', shows = codeShows(c), late = p && !now && toSeconds(p.expires) <= c.now;
  const begin = async () => {
    const had = c.st.phones.map((x) => x.id), r = await c.s.ask('pair', 'POST', '/v1/pair/start');
    if (r?.ok) c.set({ pair: { ...r.body, had } });
  };
  const button = (words) => h('button', { class: 'btn w', disabled: c.offline || c.s.busy.has('pair'), on: { click: begin } }, words);
  const about = now ? null : some ? 'The phone you already paired has to approve the new one.' : 'Only a paired phone can approve, with your fingerprint. The first one pairs straight away.';
  if (c.st.remote?.on && !shows) {
    return group('pair', title, null, now && paired(c, now), h('p', { key: 'shut' }, 'Internet access is open. Close it before you pair a phone.'),
      h('div', { class: 'acts' }, h('button', { class: 'btn w', disabled: c.offline || c.s.busy.has('remote'), on: { click: () => c.s.ask('remote', 'POST', '/v1/remote', { on: false }) } }, 'Close it now')), status(c, 'remote'));
  }
  if (p && !p.host && !now && !late) return group('pair', title, 'Tailscale is off, so your phone has no way to reach this computer. Turn it on here and on your phone, then try again.', h('div', { class: 'acts' }, button('Try again')));
  const m = shows && c.safe && qr(pairLink(p)), size = m && m.length + 8;
  return group('pair', title, about, now && paired(c, now), late && note('late', 'bad', 'That code ran out. Make a new one.'), h('div', { class: 'pairing', key: 'how' },
    h('ol', { class: 'st' }, ['Install the ccu app on your phone first. The README says how. Turn Tailscale on there too.', 'Open the app and tap “Pair with a computer”.', 'Point it at the code on this page.', some && 'Approve it on a phone you already paired.'].filter(Boolean).map((x) => h('li', { key: x }, h('span', {}, x)))),
    h('div', { class: 'qrs', key: 'code' }, shows ? [
      m ? h('svg', { class: 'qr', role: 'img', 'aria-label': 'Pairing code', viewBox: `-4 -4 ${size} ${size}`, 'shape-rendering': 'crispEdges' }, h('path', { d: qrPath(m) })) : h('div', { class: 'qr none' }),
      h('p', { class: 'left' }, `${timeLeft(p.expires, c.now)}. Works once.`), h('button', { class: 'btn sm', on: { click: () => c.set({ pair: null }) } }, 'Hide the code'),
    ] : [button(now ? 'Pair one more' : 'Show QR code'), h('p', { class: 'sb' }, 'The code lasts 5 minutes.'), status(c, 'pair')])));
}
