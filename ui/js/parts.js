// The controls every page is built from. None of them know what a rule means.

import { h } from './dom.js';
import { blocked, MODES, switchView } from './rules.js';
import { own, shown, visible, WORD } from './view.js';

const ICONS = {
  connections: 'M7.5 12.5l5-5M8.5 5.5l1.6-1.6a3.5 3.5 0 0 1 5 5l-1.6 1.6M11.5 14.5l-1.6 1.6a3.5 3.5 0 0 1-5-5l1.6-1.6',
  permissions: 'M3 6h7M14.5 6H17M3 14h2.5M10 14h7M12.3 3.8v4.4M7.7 11.8v4.4',
  hooks: 'M12.5 3v8.5a3.75 3.75 0 0 1-7.5 0V9.5l2.5 2M12.5 3H15M12.5 3H10',
  phones: 'M6 2.5h8v15H6zM9 15h2',
  activity: 'M3.5 5.5h.1M7 5.5h9.5M3.5 10h.1M7 10h9.5M3.5 14.5h.1M7 14.5h9.5',
  setup: 'M16.5 5.2l-2.6 2.6-1.7-1.7 2.6-2.6a4 4 0 0 0-5.3 5L3.6 14.400a1.4 1.4 0 0 0 2 2l5.9-5.9a4 4 0 0 0 5-5.3z',
  approvals: 'M10 2.8l6 2.2v5c0 3.6-2.5 6.1-6 7.2-3.5-1.1-6-3.6-6-7.2V5zM7.5 10l1.9 1.9 3.3-3.9',
  stop: 'M7 3h6l4 4v6l-4 4H7l-4-4V7zM8 8h4v4H8z', stopped: 'M7 3h6l4 4v6l-4 4H7l-4-4V7z',
  in: 'M4.5 10.5l3.7 3.7 7.3-8', no: 'M10 5v10M5 10h10', bad: 'M10 3.5l7 12.5H3zM10 8.2v3.6M10 13.8v.1',
  wait: 'M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM10 6.2V10l2.600 1.700', other: 'M5.5 9h9v7h-9zM7.5 9V6.5a2.5 2.500 0 0 1 5 0V9',
  unknown: 'M7.6 7.700a2.400 2.400 0 1 1 3.500 2.100c-.75.4-1.100.85-1.100 1.700M10 14.200v.1',
  back: 'M12 4.500L6.500 10l5.500 5.500', fold: 'M8 5l5 5-5 5', down: 'M5 8l5 5 5-5',
};
ICONS.modes = ICONS.permissions; ICONS.off = ICONS.bad;
export const icon = (name, small) => h('svg', { class: small ? 's' : null, viewBox: '0 0 20 20', 'aria-hidden': 'true' }, h('path', { d: ICONS[name] }));

/** Empty and stopped, half and dashed, full and solid: the three can be told apart without colour. */
const GLYPH = { off: 'M6.7 10h6.6', ask: 'M10 3a7 7 0 0 1 0 14z', allow: 'M6.7 10.4l2.3 2.3 4.3-5' };
export const glyph = (mode) => h('svg', { viewBox: '0 0 20 20', 'aria-hidden': 'true' }, h('circle', { class: 'r', cx: 10, cy: 10, r: 7 }), h('path', { class: 'i', d: GLYPH[mode] }));

/** Words from outside. What ccu had to spell out is marked, so nobody can type the same and pass for it. */
export const text = (v) => h('bdi', {}, shown(v).map((p, i) => (p.hidden ? h('mark', { key: i }, p.text) : p.text)));
/** Somebody else's words after whose they are, so they can't be taken for ccu's. */
export const quote = (whose, words) => h('p', { class: 'quote', key: 'quote' }, `${whose}: `, h('q', {}, text(words)));
export const code = (v) => h('code', {}, text(v));
export const dot = (kind, ...words) => h('span', { class: 'stt' }, h('i', { class: `d ${kind}` }), h('span', {}, words));

/** What is waiting, or what went wrong, for one control. */
export function status(c, key) {
  const p = c.pending(key), n = c.s.notes.get(key);
  if (p) {
    return h('p', { class: 'wn', role: 'status', key: `w-${key}` }, `${own(WORD, p.mode) ? `${WORD[p.mode]} is waiting` : 'Waiting'} for your ${c.phone ? 'fingerprint' : 'phone'}`,
      c.phone && h('button', { class: 'btn sm', on: { click: () => c.ccu.openApproval(p.id) } }, 'Open the request'));
  }
  if (!n) return null;
  n.seen = true;
  return h('p', { class: `note ${n.tone}`, role: 'status', key: `n-${key}` }, text(n.text));
}

export const note = (key, tone, ...words) => h('p', { class: `note ${tone}`, key, role: 'status' }, words);

/** One subject with its rows. */
export const group = (id, title, about, ...rows) => h('section', { class: 'grp', key: id, 'aria-labelledby': `h-${id}` },
  h('h2', { id: `h-${id}` }, title), [about].flat().filter(Boolean).map((a) => h('p', { class: 'ab' }, a)), rows);

/** What it is on the left, its control on the right. `under` is what the control has to say. */
export const row = ({ key, title, sub, under, wrap, lead }, ...controls) => h('div', { class: `row${wrap ? ' wrap' : ''}`, key }, lead,
  h('div', { class: 'tx' }, h('b', {}, title), sub && h('span', { class: 'sb' }, sub), under), controls);

export function toggle(c, { key, label, on, flip }) {
  const v = switchView({ on, pending: c.pending(key), offline: c.offline, busy: c.s.busy.has(key) });
  return h('button', {
    class: 'sw', role: 'switch', 'aria-label': label, 'aria-checked': String(v.on), key: `sw-${key}`,
    // A busy switch stays focusable, so the keyboard doesn't lose its place.
    disabled: v.disabled && !c.s.busy.has(key), on: { click: () => flip(!v.on) },
  });
}

/** Off, ask or allow. The pressed one is always what the server says, the dotted one what waits for the phone.
 * Pressing the pressed one takes back what waits, or is still on its way. */
export function modes(c, { key, label, mode, pick, modes: list = MODES }) {
  const p = key && c.pending(key);
  return h('div', { class: 'mg', role: 'group', 'aria-label': label, key: `mg-${key || label}` }, list.map((m) => h('button', {
    class: `m ${m}${m === mode ? ' on' : p?.mode === m ? ' wt' : ''}`, 'aria-pressed': String(m === mode), disabled: c.offline || blocked(m, mode, p), on: { click: () => { if (m !== mode || p || c.s.busy.has(key)) pick(m); } },
  }, glyph(m), WORD[m])));
}

/** `disabled` can also be asked for each option. */
export const seg = ({ label, options, value, pick, disabled }) => h('div', { class: 'seg', role: 'group', 'aria-label': label, key: `seg-${label}` },
  options.map(([v, words]) => h('button', { 'aria-pressed': String(v === value), disabled: typeof disabled === 'function' ? disabled(v) : disabled, on: { click: () => { if (v !== value) pick(v); } } }, words)));

/** Something to copy: a command, an address, a key. */
export const copyable = (c, value, what) => h('div', { class: 'fact', key: `copy-${what}` }, h('code', { class: 'addr' }, text(value)),
  h('button', { class: 'btn', 'aria-label': `Copy the ${what}`, on: { click: () => c.copy(value, `The ${what} is copied`) } }, 'Copy'));

/** Ask once more before something that can't be undone. `lost` says what goes. The safe answer comes first and has the focus. */
export function confirm(c, { key, ask, label, lost, no = 'Keep it', run }) {
  if (c.ui.confirm !== key) return h('button', { class: 'btn sm r', 'aria-label': label, disabled: c.offline || c.s.busy.has(key) || Boolean(c.pending(key)), key: `c-${key}`, id: `ask-${key}`, on: { click: () => c.set({ confirm: key }) } }, ask);
  return h('div', { class: 'sure', key: `cc-${key}`, role: 'group', 'aria-label': `${label}?` }, h('p', {}, lost),
    h('button', { class: 'btn sm', mount: (el) => el.focus(), on: { click: () => c.set({ confirm: null }, `ask-${key}`) } }, no),
    h('button', { class: 'btn sm r2', disabled: c.offline, on: { click: () => { c.set({ confirm: null }); run(); } } }, `${label} now`));
}

export const dialog = ({ id, title, close }, ...kids) => h('dialog', { class: 'dlg', 'aria-labelledby': `${id}-title`, key: id, mount: (el) => el.showModal(), on: { cancel: (e) => { e.preventDefault(); close(); } } },
  h('h2', { id: `${id}-title` }, title), kids);
