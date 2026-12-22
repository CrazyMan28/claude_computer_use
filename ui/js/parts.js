// The controls every screen is built from.

import { h } from './dom.js';
import { switchView, visible } from './view.js';

export const WORD = { off: 'Off', ask: 'Ask', allow: 'Allow' };

/** A railway signal: arm level is off, halfway is ask, straight up is allow. */
export function signal(mode, size = 24) {
  return h('svg', { class: `signal ${mode}`, viewBox: '0 -2 24 24', width: size, height: size, 'aria-hidden': 'true' },
    h('path', { class: 'post', d: 'M5 14v8' }),
    h('g', { class: 'arm' }, h('rect', { x: 5, y: 10.5, width: 17, height: 7, rx: 1 }), h('path', { class: 'stripe', d: 'M17.5 11v6' })),
    h('circle', { class: 'pivot', cx: 5, cy: 14, r: 3 }));
}

const ICONS = {
  approvals: 'M4 5h16v11H11l-5 4v-4H4zM9 10.5l2.2 2.2L15.5 8.5',
  runs: 'M4 6h9M4 12h6M4 18h9M15 9l5 3.5-5 3.5z',
  agents: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM3 20c0-3.5 2.5-6 6-6s6 2.5 6 6M16 5a3 3 0 0 1 0 6M18 14.5c1.9.9 3 2.9 3 5.5',
  access: 'M8 7h9a4 4 0 0 1 0 0M4 7h1.5M11 7h9M8.2 9.7a2.7 2.7 0 1 0 0-5.4 2.7 2.7 0 0 0 0 5.4zM4 17h9M18.5 17H20M15.8 19.7a2.7 2.7 0 1 0 0-5.4 2.7 2.7 0 0 0 0 5.4z',
  log: 'M5 4h14v16H5zM9 9h6M9 13h6',
  setup: 'M14.5 6.5a4 4 0 0 1 5-1.5l-2.7 2.7 1.5 1.5L21 6.5a4 4 0 0 1-5.5 5L8 19a2.1 2.1 0 0 1-3-3l7.5-7.5a4 4 0 0 1 2-2z',
};
export const icon = (name) => h('svg', { class: 'icon', viewBox: '0 0 24 24', 'aria-hidden': 'true' }, h('path', { d: ICONS[name] }));

export const text = (v) => h('bdi', {}, visible(v));

/** What is waiting, or what went wrong, for one control. */
export function status(c, key) {
  const p = c.pending(key), n = c.s.notes.get(key);
  if (p) {
    return h('div', { class: 'waiting', role: 'status', key: `w-${key}` }, signal('ask', 20),
      h('span', {}, c.phone ? 'Waiting for your fingerprint' : 'Waiting for your phone'),
      c.phone ? h('button', { class: 'quiet', on: { click: () => c.ccu.openApproval(p.id) } }, 'Open request')
        : h('button', { class: 'quiet', disabled: c.offline, on: { click: () => c.cancel(key, p.id) } }, 'Cancel request'));
  }
  return n && h('p', { class: `note ${n.tone}`, role: 'status', key: `n-${key}` }, text(n.text));
}

/** Something to copy: a command, an address, a key. */
export function copyable(c, value, what, { button = true } = {}) {
  return h('div', { class: 'copy', key: `copy-${what}` }, h('p', { class: 'code' }, text(value)),
    button && h('button', { on: { click: () => c.copy(value) } }, `Copy the ${what}`), c.ui.copied === value && h('span', { role: 'status' }, 'Copied'));
}

export function toggle(c, { key, label, on, blocked, flip }) {
  const v = switchView({ on, blocked, pending: c.pending(key), offline: c.offline, busy: c.s.busy.has(key) });
  return h('button', {
    class: `switch${v.waiting ? ' asked' : ''}`, role: 'switch', 'aria-label': label, 'aria-checked': String(v.on),
    // A busy switch stays focusable, so the keyboard doesn't lose its place.
    disabled: v.disabled && !c.s.busy.has(key), key: `sw-${key}`, on: { click: () => flip(!v.on) },
  }, h('span', { class: 'track' }, h('span', { class: 'knob' })), h('span', { class: 'word', 'aria-hidden': 'true' }, v.waiting ? 'Asked' : v.on ? 'On' : 'Off'));
}

/** Off, ask or allow. The pressed one is always what the server says. */
export function lever(c, { key, label, mode, pick, id, modes = Object.keys(WORD) }) {
  const p = c.pending(key), wanted = p?.mode ?? c.wanted.get(key);
  return h('div', { class: 'lever', role: 'group', 'aria-label': label, id, key: `lv-${key}` },
    modes.map((m) => h('button', {
      class: `${m}${p && m === wanted && m !== mode ? ' asked' : ''}`, 'aria-pressed': String(m === mode), disabled: c.offline || Boolean(p),
      on: { click: () => { if (m !== mode) { c.wanted.set(key, m); pick(m); } } },
    }, signal(m, 22), WORD[m])));
}

export function choice({ label, options, value, pick, disabled }) {
  return h('div', { class: 'choice', role: 'group', 'aria-label': label },
    options.map(([v, words, more]) => h('button', { 'aria-pressed': String(v === value), disabled, on: { click: () => pick(v) } },
      h('span', {}, words), more && h('small', {}, more))));
}

/** One subject: what it is on the left, the controls on the right. */
export function section(id, title, about, ...controls) {
  return h('section', { class: 'section', 'aria-labelledby': `h-${id}`, key: id },
    h('div', { class: 'about' }, h('h2', { id: `h-${id}` }, title), [about].flat().filter(Boolean).map((a) => (typeof a === 'string' ? h('p', {}, a) : a))),
    h('div', { class: 'controls' }, controls));
}

/** Ask once more before something that can't be undone. */
export function confirm(c, { key, ask, yes, no = 'Keep it', run }) {
  if (c.ui.confirm !== key) return h('button', { class: 'quiet', disabled: c.offline || Boolean(c.pending(key)), key: `c-${key}`, id: `ask-${key}`, on: { click: () => c.set({ confirm: key }) } }, ask);
  return h('div', { class: 'row', key: `cc-${key}` },
    h('button', { class: 'danger', disabled: c.offline, on: { click: () => { c.set({ confirm: null }); run(); } } }, yes),
    h('button', { class: 'quiet', mount: (el) => el.focus(), on: { click: () => c.set({ confirm: null }, `ask-${key}`) } }, no));
}
