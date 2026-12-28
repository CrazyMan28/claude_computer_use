import { h } from '../dom.js';
import { details, filterLog, logLine } from '../log.js';
import { sentence } from '../rules.js';
import { dateOf, enc, isLive, isToday, nameOf, placeOf, runWord, splitRuns, timeLeft, timeOf, toSeconds, visible, whoName } from '../view.js';
import { glyph, group, icon, row, seg, text } from '../parts.js';

const day = (t, now) => {
  const d = new Date(t * 1000), days = Math.round((new Date(now * 1000).setHours(0, 0, 0, 0) - new Date(t * 1000).setHours(0, 0, 0, 0)) / 86400000);
  return days === 0 ? 'Today' : days === 1 ? 'Yesterday' : d.toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' });
};
const FEW = 3;

export default function activity(c) {
  const a = c.s.audit, all = filterLog(c.st, a?.entries || [], '', 'all'), shown = filterLog(c.st, all, c.ui.query, c.ui.show), { now, finished } = splitRuns(c.st.runs), waits = c.waiting.length;
  // New ones come in at the top, so two that look the same are counted from the bottom: a row that is there keeps its name, and the focus.
  const same = new Map(), names = new Map([...shown].reverse().map((e) => { const x = `${e.ts}-${e.client}-${e.tool}`, n = same.get(x) || 0; same.set(x, n + 1); return [e, `${x}-${n}`]; }));
  const days = Map.groupBy(shown, (e) => { const t = toSeconds(e.ts); return t === null ? 'No date' : day(t, c.now); });
  if (a?.entries && !all.length && !waits && !now.length && !finished.length) return h('section', { class: 'calm none' }, icon('activity'), h('h2', { class: 'big0' }, 'Nothing has happened yet'), h('p', { class: 'lead' }, 'Messages, approvals and changes show up here.'));
  const live = now.filter((r) => r.status !== 'awaiting_approval');
  return h('div', { class: 'one cl' },
    c.st.hub && !c.st.hub.enabled && h('p', { class: 'note', key: 'off' }, sentence(c.st, 'claude-code', c.now)),
    waits + live.length > 0 && group('now', 'Right now', null, waits > 0 && row({ key: 'waits', id: 'show-waits', title: `${waits} waiting on your phone`, sub: 'See what it is, or say no', on: () => c.open({ kind: 'waits' }) }), live.map((r) => work(c, r))),
    finished.length > 0 && group('runs', 'Finished work', null, finished.slice(0, FEW).map((r) => work(c, r)), finished.length > FEW && row({ key: 'all', title: `All ${finished.length}`, href: '#activity/finished' })),
    h('section', { class: 'grp', key: 'log', 'aria-labelledby': 'h-log' }, h('h2', { id: 'h-log' }, 'What happened'),
      h('div', { class: 'acts' }, h('input', { class: 'find', type: 'search', 'aria-label': 'Search what happened', placeholder: 'Search by name or word', value: c.ui.query, on: { input: (e) => c.set({ query: e.target.value }) } }),
        seg({ label: 'Show', value: c.ui.show, options: [['all', 'All'], ['allowed', 'Went ahead'], ['denied', 'Denied']], pick: (show) => c.set({ show }) })),
      a?.error && h('p', { class: 'note bad', role: 'status' }, text(a.error)), !a && h('p', { class: 'note', role: 'status' }, 'Reading what happened'),
      a?.entries && !shown.length && h('p', { class: 'ab', key: 'none', role: 'status' }, all.length ? 'Nothing matches. Try another word.' : 'Nothing has happened yet.'),
      [...days].map(([d, list]) => h('section', { class: 'day', key: d, 'aria-label': d }, h('h3', {}, d), h('div', { class: 'rows' }, list.map((e) => entry(c, e, names.get(e)))))), a?.entries && h('p', { class: 'ab', key: 'left' }, "Messages that your rules don't allow aren't listed. The page of the agent says what it may do.")));
}

export function finished(c) {
  const list = splitRuns(c.st.runs).finished;
  return list.length ? h('div', { class: 'one' }, h('div', { class: 'rows' }, list.map((r) => work(c, r)))) : h('p', { class: 'lead' }, 'Nothing is finished yet.');
}

function work(c, r) {
  const live = isLive(r), who = nameOf(c.st, r.target), began = toSeconds(r.started), files = r.changes > 0 && `${r.changes} file${r.changes === 1 ? '' : 's'} changed in its copy`;
  return row({ key: r.id, lead: h('span', { class: 'tm' }, began === null ? '' : isToday(began, c.now) ? timeOf(began) : dateOf(began)), title: [`${who} on `, text(placeOf(r.project))], label: null, href: `#activity/${enc(r.id)}`,
    sub: [runWord(c.st, r), live && timeLeft(r.ends, c.now), `asked by ${whoName(c.st, r.caller)}`, files].filter(Boolean).join(', ') });
}

function entry(c, e, key) {
  const w = logLine(c.st, e), t = toSeconds(e.ts), more = details(e), when = t === null ? '' : timeOf(t);
  const lead = [h('span', { class: 'tm' }, when), h('span', { class: `how ${w.mark || ''}`, 'aria-hidden': 'true' }, w.mark === 'bad' ? icon('bad') : w.mark && glyph(w.mark))];
  return row({ key, lead, title: w.title, sub: w.sub, on: more && (() => c.open({ kind: 'log', title: w.title, sub: w.sub, when: t === null ? '' : `${dateOf(t)}, ${when}`, more: JSON.stringify(more, null, 2) })) });
}
