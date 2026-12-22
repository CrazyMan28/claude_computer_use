import { h } from '../dom.js';
import { filterLog, isRefused, logWords, toSeconds, whoName } from '../view.js';
import { choice, text } from '../parts.js';

const day = (t) => new Date(t * 1000).toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' });
const time = (t) => new Date(t * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });

export default function log(c) {
  const a = c.s.audit, all = a?.entries || [], shown = filterLog(c.st, all, c.ui.query, c.ui.show);
  const days = Map.groupBy(shown, (e) => { const t = toSeconds(e.ts); return t === null ? 'No date' : day(t); });
  return [
    h('h1', {}, 'Log'),
    h('div', { class: 'filters' }, h('input', { type: 'search', 'aria-label': 'Search the log', placeholder: 'Agent, tool or reason', value: c.ui.query, on: { input: (e) => c.set({ query: e.target.value }) } }),
      choice({ label: 'Show', value: c.ui.show, options: [['all', 'All'], ['refused', 'Refused'], ['allowed', 'Went ahead']], pick: (show) => c.set({ show }) })),
    a?.error && h('p', { class: 'note bad', role: 'status' }, text(a.error)),
    !a && h('p', { class: 'loading', role: 'status' }, 'Reading the log'),
    a?.entries && !shown.length && h('p', { class: 'lead' }, all.length ? 'Nothing matches. Try another word.' : 'Nothing has happened yet.'),
    [...days].map(([d, list]) => h('section', { class: 'day', key: d }, h('h2', {}, d), h('ul', {}, list.map((e, i) => entry(c, e, `${e.ts}-${e.client}-${e.tool}-${i}`))))),
  ];
}

function entry(c, e, key) {
  const w = logWords(e), t = toSeconds(e.ts), args = e.args && Object.keys(e.args).length ? JSON.stringify(e.args, null, 2) : '';
  const head = [h('time', {}, t === null ? '' : time(t)), h('b', {}, whoName(c.st, e.client)), w.known ? h('span', {}, w.action) : h('code', {}, text(e.tool)), h('span', { class: isRefused(e) ? 'refused' : 'went' }, w.outcome), e.reason && h('span', { class: 'reason' }, text(e.reason))];
  return h('li', { key }, args ? h('details', {}, h('summary', {}, head), h('pre', { tabindex: '0' }, text(args))) : h('div', { class: 'entry' }, head));
}
