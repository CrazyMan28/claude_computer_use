// The controls every page is built from. None of them know what a rule means.
// Nothing here may change its size when it is pressed: what has to be said shows up inside the control.

import { h } from './dom.js';
import { blocked, MODES, switchView } from './rules.js';
import { shown, visible, WORD } from './view.js';

const ICONS = {
  home: 'M3.5 9L10 3.5 16.5 9v7.5h-4.300V12H7.800v4.500H3.500z', activity: 'M3.5 5.5h.1M7 5.5h9.5M3.5 10h.1M7 10h9.5M3.5 14.5h.1M7 14.5h9.5',
  settings: 'M3 6h7M14.5 6H17M3 14h2.5M10 14h7M12.300 3.800v4.400M7.700 11.800v4.400', phone: 'M6 2.500h8v15H6zM9 15h2', net: 'M10 3a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM3 10h14M10 3c2.200 2 3.200 4.300 3.200 7S12.200 15 10 17c-2.200-2-3.200-4.300-3.200-7S7.800 5 10 3z',
  approvals: 'M10 2.8l6 2.2v5c0 3.6-2.5 6.1-6 7.2-3.5-1.1-6-3.6-6-7.2V5zM7.5 10l1.9 1.9 3.3-3.9',
  agents: 'M7 9a2.500 2.500 0 1 0 0-5 2.500 2.500 0 0 0 0 5zM2.500 16c.3-2.700 2-4.200 4.500-4.200s4.200 1.500 4.500 4.200M13 9.200a2.200 2.200 0 1 0-.6-4.300M14 12c2 .2 3.300 1.600 3.500 3.800',
  stop: 'M7 3h6l4 4v6l-4 4H7l-4-4V7zM8 8h4v4H8z', in: 'M4.5 10.5l3.7 3.7 7.3-8', no: 'M10 5v10M5 10h10', bad: 'M10 3.5l7 12.5H3zM10 8.2v3.6M10 13.8v.1',
  back: 'M12 4.500L6.500 10l5.500 5.500', go: 'M8 5l5 5-5 5', close: 'M5 5l10 10M15 5L5 15', spin: 'M10 3a7 7 0 1 1-7 7',
};
export const icon = (name, small) => h('svg', { class: small ? 's' : null, viewBox: '0 0 20 20', 'aria-hidden': 'true' }, h('path', { d: ICONS[name] }));
/** Two strokes that draw themselves: something is done. */
export const tick = () => h('svg', { class: 'tick', viewBox: '0 0 20 20', 'aria-hidden': 'true' }, h('circle', { cx: 10, cy: 10, r: 8 }), h('path', { d: 'M6.300 10.400l2.500 2.500 5-5.800' }));

/** Empty, half and full: the three can be told apart without colour. */
const GLYPH = { off: 'M6.7 10h6.6', ask: 'M10 3a7 7 0 0 1 0 14z', allow: 'M6.7 10.4l2.3 2.3 4.3-5', mix: 'M7 8h6M7 12h6' };
export const glyph = (mode) => h('svg', { viewBox: '0 0 20 20', 'aria-hidden': 'true' }, h('circle', { class: 'r', cx: 10, cy: 10, r: 7 }), h('path', { class: 'i', d: GLYPH[mode] }));

/** Words from outside. What ccu had to spell out is marked, so nobody can type the same and pass for it. */
export const text = (v) => h('bdi', {}, shown(v).map((p, i) => (p.hidden ? h('mark', { key: i }, p.text) : p.text)));
/** Somebody else's words after whose they are, so they can't be taken for ccu's. */
export const quote = (whose, words) => h('p', { class: 'quote', key: 'quote' }, `${whose}: `, h('q', {}, text(words)));
export const code = (v) => h('code', {}, text(v));

/** Words that can change, with room for the longest of `others`. So nothing under them moves when they do. */
const longest = (others) => others.flat().filter((x) => typeof x === 'string').sort((a, b) => b.length - a.length)[0] || null;
export const says = (cls, words, ...others) => h('span', { class: `${cls} says`, 'data-room': longest(others) }, h('span', {}, words));

export const note = (key, tone, ...words) => h('p', { class: `note ${tone}`, key, role: 'status' }, words);

/** One subject with its rows. `first` goes between the title and the rows. */
export const group = (id, title, first, ...rows) => h('section', { class: 'grp', key: id, 'aria-labelledby': `h-${id}` },
  h('h2', { id: `h-${id}` }, title), [first].flat().filter(Boolean).map((a) => (typeof a === 'string' ? h('p', { class: 'ab' }, a) : a)), rows.flat(9).some(Boolean) && h('div', { class: 'rows' }, rows));

/** The one kind of row there is: what it is on the left, what it is set to on the right. With `on` or `href` all of it can be pressed. */
export function row({ key, id, title, sub, room, lead, on, href, label, cls = '', off }, ...right) {
  const kids = [lead, h('span', { class: 'tx' }, h('b', {}, title), sub && says('sb', sub, room)), right, (on || href) && h('span', { class: 'go' }, icon('go', true))];
  const props = { key, id, class: `row ${cls}`, 'aria-label': label };
  return href ? h('a', { ...props, href }, kids) : on ? h('button', { ...props, disabled: off, on: { click: on } }, kids) : h('div', props, kids);
}
export const dot = (kind) => h('i', { class: `dot ${kind}`, 'aria-hidden': 'true' });

const taken = (c) => (c.phone ? waitWords(c) : `${waitWords(c)}. Press to take it back`);
export const waitWords = (c) => (c.phone ? 'Waiting for your fingerprint' : 'Waiting for your phone');
/** What a row is set to. All of them are equally wide, so the words next to them never wrap in another place. */
export const val = (mode, wait) => (wait ? h('span', { class: 'val wait' }, icon('spin'), 'Waiting') : h('span', { class: `val ${mode}` }, glyph(mode), mode === 'mix' ? 'Mixed' : WORD[mode]));

/** The second half of a double press. It would undo what the first one just did. */
const again = (c, key) => { const was = c.ui.tapped, at = Date.now(); c.ui.tapped = { key, at }; return was?.key === key && at - was.at < 500; };

/** On only when the server says so. Pressing one that waits takes it back, or opens the request on the phone that approves.
 * One that is on stays on for the eye while it waits to go off. */
export function toggle(c, { key, label, on, flip, off }) {
  const p = c.pending(key), v = switchView({ on, pending: p, blocked: off, offline: c.offline, busy: c.s.busy.has(key) }), wait = v.waiting && (!v.on || p.mode === 'off');
  return h('button', {
    class: `sw${v.waiting && !v.on ? ' wt' : ''}`, role: 'switch', 'aria-label': label, 'aria-checked': String(v.on), key: `sw-${key}`,
    'aria-busy': c.s.busy.has(key) ? 'true' : null, title: wait ? taken(c) : null,
    // A busy switch stays focusable, so the keyboard doesn't lose its place.
    disabled: wait ? c.offline : v.disabled && !c.s.busy.has(key), on: { click: () => { if (!again(c, key)) { if (wait) c.waits(key, p); else flip(!v.on); } } },
  });
}
/** A row with a switch. While that waits to go on, the line under the title says so. */
export const switchRow = (c, { sub, room, ...r }, t, ...more) => row({ ...r, sub: !t.on && c.pending(t.key) ? waitWords(c) : sub, room: [sub, room, waitWords(c)].flat(9) }, ...more, toggle(c, t));

/** Off, ask or allow, each with what it means. The filled one is what the server says, the dashed one what waits for the phone.
 * Pressing the filled one takes back what waits. The pressed one says at once that it is being saved. */
export function choices(c, { key, label, mode, modes = MODES, means, pick }) {
  const p = key && c.pending(key), wait = taken(c), going = c.s.busy.has(key) && c.ui.pressing?.key === key ? c.ui.pressing.mode : null;
  const press = (m, mine) => {
    if (mine) return c.waits(key, p);
    if (going === m || (m === mode && !p && !c.s.busy.has(key))) return;
    c.ui.pressing = { key, mode: m };
    pick(m);
  };
  return h('div', { class: 'big', role: 'group', 'aria-label': label, key: `big-${key || label}` }, modes.map((m) => {
    const now = m === mode, saves = going === m, mine = !now && !saves && p?.mode === m, shut = mode === 'mix' ? Boolean(p) && m !== 'off' : blocked(m, mode, p);
    return h('button', { key: m, class: `${m}${mine ? ' wait' : saves ? ' saves' : ''}`, 'aria-pressed': String(now), disabled: c.offline || (shut && !mine), on: { click: () => press(m, mine) } },
      mine || saves ? icon('spin') : glyph(m), h('span', { class: 'tx' }, h('b', {}, WORD[m]), says('sb', mine ? wait : saves ? 'Saving' : means[m], means[m], key && wait)));
  }));
}

/** One of a few. `wait` is the one that waits for the phone. */
export const seg = ({ label, options, value, pick, disabled, wait }) => h('div', { class: 'seg', role: 'group', 'aria-label': label, key: `seg-${label}` },
  options.map(([v, words]) => h('button', { key: v, 'aria-pressed': String(v === value), class: v === wait ? 'wait' : null, disabled: typeof disabled === 'function' ? disabled(v) : disabled, on: { click: () => pick(v) } }, words, v === wait && h('span', { class: 'sr' }, ', waiting for your phone'))));

/** Something to copy: a command, an address, a key. */
export const copyable = (c, value, what) => h('div', { class: 'fact', key: `copy-${what}` }, h('code', { class: 'addr' }, text(value)),
  h('button', { class: 'btn', 'aria-label': `Copy the ${what}`, on: { click: () => c.copy(value, `The ${what} is copied`) } }, says('', c.ui.copied === value ? 'Copied' : 'Copy', 'Copied')));

export const btn = (words, click, { cls = '', ...props } = {}) => h('button', { class: `btn ${cls}`, on: { click }, ...props }, words);
/** Asks once more before something that can't be undone. `lost` says what goes. */
export const sure = (c, { words, label, lost, no = 'Keep it', run, cls = 'r', ...props }) => btn(words, () => c.open({ kind: 'sure', title: `${label}?`, lost, no, yes: `${label} now`, run, from: c.ui.sheet }), { cls, 'aria-label': label, ...props, disabled: c.offline || props.disabled });

export const field = ({ id, label, hint, tag = 'input', ...props }) => h('label', { class: 'field', key: id }, h('span', {}, label), h(tag, { name: id, 'aria-label': label, 'aria-describedby': hint && `hint-${id}`, autocomplete: 'off', spellcheck: 'false', ...props }), hint && h('small', { id: `hint-${id}` }, hint));

/** Over the page: from below on the phone, in the middle on the computer. A press next to it closes it, and that has to begin there too: selecting text can end outside. */
let outside = false;
export const sheet = (c, { id, title, wide }, ...kids) => h('dialog', { class: `sheet${wide ? ' wide' : ''}`, 'aria-labelledby': `${id}-title`, key: `sheet-${id}`, mount: (el) => el.showModal(),
  on: { cancel: (e) => { e.preventDefault(); c.close(); }, pointerdown: (e) => { outside = e.target === e.currentTarget; }, click: (e) => { if (outside && e.target === e.currentTarget) c.close(); } } },
h('div', { class: 'in' }, h('div', { class: 'hd' }, h('h2', { id: `${id}-title` }, title), h('div', { class: 'toasts', key: 'toasts' }, h('p', { class: 'toast', role: 'status' }, visible(c.ui.said))), h('button', { class: 'x', 'aria-label': 'Close', on: { click: () => c.close() } }, icon('close'))), kids));

/** What went wrong or ended for one control, in the sheet it was asked from. */
export function said(c, key) {
  const n = c.s.notes.get(key);
  if (!n) return null;
  n.seen = n.here = true;
  return h('p', { class: `note ${n.tone}`, role: 'status', key: `n-${key}` }, text(n.text));
}
