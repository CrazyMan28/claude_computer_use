import { h } from '../dom.js';
import { clock, enc, pairLink, toSeconds, visible } from '../view.js';
import { qr, qrPath } from '../qr.js';
import { btn, code, group, note, row, said, sure, text } from '../parts.js';

const RESET = 'ccu reset-phones', APP = 'https://github.com/CrazyMan28/claude_computer_use/releases/latest/download/ccu.apk';
const MOST = 6; // codes in a row. After that somebody has to press for the next one.

/** The phone that came in since the first code was made. */
export const added = (c) => c.ui.pair && c.st.phones.find((p) => !c.ui.pair.had.includes(p.id));
const fresh = (c) => { const p = c.ui.pair; return Boolean(p?.host) && !p.used && !c.offline && !added(c) && toSeconds(p.expires) > c.now; };
const asks = (c) => c.waiting.some((r) => r.kind === 'pair_phone');
/** A code works once, and ccu forgets it when it stops. So after either there has to be a new one. */
export function noteCode(c) { const p = c.ui.pair; if (p?.host && !p.used && (c.offline || asks(c))) c.ui.pair = { ...p, used: true }; }
/** Whether the pairing code is on the page now. */
export const codeShows = (c) => fresh(c) && !c.ui.getApp;

/** While somebody wants to pair, there is always a code that works. A first phone doesn't need a press for that. */
let asking = false;
export async function keepCode(c) {
  const p = c.ui.pair, wants = p || !c.st.phones.length;
  if (!wants || added(c) || fresh(c) || c.st.remote?.on || (c.st.locked && c.st.phones.length) || asks(c) || asking || c.ui.codes >= MOST) return; // stopped and without a phone, this is the only way back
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

/** Whoever could see the code may have been faster, so the owner gets to compare. The only phone can't be removed by itself: nobody could approve anything then. */
export const paired = (c, p) => h('div', { class: 'done', key: 'done' }, h('p', { role: 'status' }, h('b', {}, text(p.name), ' is paired.'), p.mark && [' Its check code is ', code(p.mark), '.']),
  c.st.phones.length > 1 ? sure(c, { words: 'Not my phone', 'aria-label': `Not my phone, remove ${visible(p.name)}`, label: `Remove ${visible(p.name)}`, lost: `${visible(p.name)} can't approve anything any more.`, cls: 'sm', run: () => c.s.ask(`phone:${p.id}`, 'POST', `/v1/devices/${enc(p.id)}/remove`) })
    : btn('Not my phone', () => c.open({ kind: 'command', title: 'Somebody else paired first', words: 'Open a terminal as administrator and run this. It removes every phone and stops everything. Then you can pair yours.', command: RESET }), { cls: 'sm' }));

function square(c, link, label) {
  const m = link && qr(link), size = m && m.length + 8;
  return m ? h('svg', { key: label, class: 'qr', role: 'img', 'aria-label': label, viewBox: `-4 -4 ${size} ${size}`, 'shape-rendering': 'crispEdges' }, h('path', { d: qrPath(m) })) : h('div', { key: 'none', class: 'qr none' });
}

/** The square always has the same size, whatever it shows. The setup uses this too. */
export function pairing(c) {
  const p = c.ui.pair, get = c.ui.getApp, late = c.ui.codes >= MOST && !fresh(c), no = p && !p.host && !p.failed && p.again, busy = asks(c);
  if (c.st.remote?.on) return h('div', { class: 'pairing shut', key: 'shut' }, h('p', {}, 'Grok bot can reach your computer now. Close that before you pair a phone.'), btn('Close it now', () => c.s.ask('remote', 'POST', '/v1/remote', { on: false }), { cls: 'w', disabled: c.offline || c.s.busy.has('remote') }));
  return h('div', { class: 'pairing', key: 'pairing' },
    h('div', { class: 'qrs' }, get ? square(c, APP, 'Link to the ccu app') : busy ? h('div', { class: 'qr none' }, h('p', {}, 'Approve it on a phone you already paired')) : late || p?.failed ? h('div', { class: 'qr none' }, btn('Show a new code', () => { c.s.notes.delete('pair'); begin(c); })) : no ? h('div', { class: 'qr none' }, h('p', {}, 'Open Tailscale on this computer and sign in')) : square(c, codeShows(c) && c.safe && pairLink(p), 'Pairing code'),
      h('p', { class: 'sb' }, get ? 'This one is for the camera of your phone' : no ? 'The code shows up here by itself' : 'Scan it with the ccu app')),
    get ? h('ol', { class: 'st alone', key: 'get' }, h('li', {}, h('span', {}, "Point your phone's camera at this code and install the app. If Android asks, allow it from this source."), btn('I installed it. Show the pairing code', () => c.set({ getApp: false }), { cls: 'w', key: 'app' })))
      : h('ol', { class: 'st', key: 'pair' }, h('li', {}, h('span', {}, 'Install Tailscale on your phone and sign in with the same account as on this computer. It connects the two.')),
      h('li', {}, h('span', {}, 'Open the ccu app and tap “Pair with a computer”.'), btn("I don't have the app", () => c.set({ getApp: true }), { cls: 'sm', key: 'app' })),
      h('li', {}, h('span', {}, 'Point your phone at the code.')), c.st.phones.length > 0 && h('li', { key: 'ok' }, h('span', {}, 'Approve it on a phone you already paired.'))), said(c, 'pair'), said(c, 'remote'));
}
