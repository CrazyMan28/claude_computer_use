import { h } from '../dom.js';
import { clock, enc, pairLink, toSeconds, visible } from '../view.js';
import { qr, qrPath } from '../qr.js';
import { btn, code, copyable, group, note, row, said, sure, text } from '../parts.js';

const RESET = 'ccu reset-phones', APP = 'https://github.com/CrazyMan28/claude_computer_use/releases/latest/download/ccu.apk';
const MOST = 6; // codes in a row. After that somebody has to press for the next one.

/** The phone that came in since the first code was made. */
export const added = (c) => c.ui.pair && c.st.phones.find((p) => !c.ui.pair.had.includes(p.id));
const fresh = (c) => { const p = c.ui.pair; return Boolean(p?.host) && !added(c) && toSeconds(p.expires) > c.now; };
/** Whether the pairing code is on the page now. */
export const codeShows = (c) => fresh(c) && !c.ui.getApp;

/** While somebody wants to pair, there is always a code that works. A first phone doesn't need a press for that. */
let asking = false;
export async function keepCode(c) {
  const p = c.ui.pair, wants = p || !c.st.phones.length;
  if (!wants || added(c) || fresh(c) || c.st.remote?.on || c.st.locked || asking || c.ui.codes >= MOST) return;
  if (p?.failed || (p && !p.host && c.now < p.again)) return;
  asking = true;
  try { await newCode(c); } finally { asking = false; }
}
async function newCode(c) {
  const had = c.ui.pair?.had || c.st.phones.map((x) => x.id), r = await c.s.ask('pair', 'POST', '/v1/pair/start');
  if (!r) return;
  // Without Tailscale there is no way in, so look again after a while. Those don't count.
  if (r.ok && r.body.host) c.ui.codes++;
  c.set({ pair: r.ok ? { ...r.body, had, again: c.now + 15 } : { had, failed: true } });
}
const begin = (c) => { c.ui.codes = 0; c.set({ pair: { had: c.st.phones.map((x) => x.id) } }); };

export default function phones(c) {
  const list = c.st.phones, now = added(c);
  return [list.length > 0 && h('div', { class: 'rows', key: 'phones' }, list.map((p) => phone(c, p, list.length === 1))), said(c, 'devices'),
    group('pair', list.length ? 'Pair another phone' : 'Pair your phone', list.length ? 'The phone you already paired has to approve the new one.' : 'Every one after the first needs the approval of this one.', now && paired(c, now)),
    h('div', { key: 'how' }, list.length && (!c.ui.pair || now) ? btn(now ? 'Pair one more' : 'Show the code', () => begin(c), { cls: 'w', disabled: c.offline || c.st.locked }) : pairing(c))];
}

function phone(c, p, only) {
  const key = `phone:${p.id}`, name = visible(p.name), wait = c.pending(key);
  return row({ key: p.id, title: text(p.name), sub: [toSeconds(p.added) && `Paired ${clock(p.added, c.now)}`, p.mark && ['. Check code ', code(p.mark)], only && '. To replace it, pair the new one first'] },
    !only && (wait ? btn('Waiting', () => c.waits(key, wait), { 'aria-label': `Take back: remove ${name}` }) : sure(c, { words: 'Remove', label: `Remove ${name}`, lost: `${name} can't approve anything any more.`, run: () => c.s.ask(key, 'POST', `/v1/devices/${enc(p.id)}/remove`) })));
}

/** Whoever could see the code may have been faster, so the owner gets to compare. */
export const paired = (c, p) => h('div', { class: 'done', key: 'done', role: 'status' }, h('p', {}, h('b', {}, text(p.name), ' is paired.'), p.mark && [' Its check code is ', code(p.mark), '.']),
  h('p', { class: 'ab' }, 'Not yours? ', c.st.phones.length > 1 ? 'Remove it.' : 'Then run this as administrator. It removes every phone and stops everything:'), c.st.phones.length === 1 && copyable(c, RESET, 'command'));

function square(c, link, label) {
  const m = link && qr(link), size = m && m.length + 8;
  return m ? h('svg', { key: label, class: 'qr', role: 'img', 'aria-label': label, viewBox: `-4 -4 ${size} ${size}`, 'shape-rendering': 'crispEdges' }, h('path', { d: qrPath(m) })) : h('div', { key: 'none', class: 'qr none' });
}

/** The square always has the same size, whatever it shows. The setup uses this too. */
export function pairing(c) {
  const p = c.ui.pair, get = c.ui.getApp, late = c.ui.codes >= MOST && !fresh(c), no = p && !p.host && !p.failed && p.again;
  if (c.st.remote?.on) return h('div', { class: 'pairing shut', key: 'shut' }, h('p', {}, 'Internet access is open. Close it before you pair a phone.'), btn('Close it now', () => c.s.ask('remote', 'POST', '/v1/remote', { on: false }), { cls: 'w', disabled: c.offline || c.s.busy.has('remote') }));
  return h('div', { class: 'pairing', key: 'pairing' },
    h('div', { class: 'qrs' }, get ? square(c, APP, 'Link to the ccu app') : late || p?.failed ? h('div', { class: 'qr none' }, btn('Show a new code', () => { c.s.notes.delete('pair'); begin(c); })) : no ? h('div', { class: 'qr none' }, h('p', {}, 'Turn on Tailscale on this computer')) : square(c, codeShows(c) && c.safe && pairLink(p), 'Pairing code'),
      h('p', { class: 'sb' }, get ? 'Scan it with the camera of your phone' : no ? 'The code shows up here by itself' : 'Scan it with the ccu app')),
    h('ol', { class: 'st' }, h('li', {}, h('span', {}, 'Turn on Tailscale on your phone, with the same account as here.')),
      h('li', {}, h('span', {}, get ? 'Install the app. If Android asks, allow it from this source.' : 'Open the ccu app and tap “Pair with a computer”.'), btn(get ? 'I have the app' : "I don't have the app", () => c.set({ getApp: !get }), { cls: 'sm', key: 'app' })),
      h('li', {}, h('span', {}, 'Point your phone at the code.')), c.st.phones.length > 0 && h('li', { key: 'ok' }, h('span', {}, 'Approve it on a phone you already paired.'))), said(c, 'pair'), said(c, 'remote'));
}
