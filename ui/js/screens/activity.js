import { h } from '../dom.js';
import { details, filterLog, logLine } from '../log.js';
import { dateOf, enc, isLive, isToday, nameOf, requestTitle, runWord, splitRuns, timeLeft, timeOf, toSeconds, visible, whoName, whySaid } from '../view.js';
import { glyph, group, icon, quote, row, seg, status, text } from '../parts.js';

const day = (t, now) => {
  const d = new Date(t * 1000), days = Math.round((new Date(now * 1000).setHours(0, 0, 0, 0) - new Date(t * 1000).setHours(0, 0, 0, 0)) / 86400000);
  return days === 0 ? 'Today' : days === 1 ? 'Yesterday' : d.toLocaleDateString([], { weekday: 'long', day: 'numeric', month: 'long' });
};
const FEW = 5;

export default function activity(c) {
  const a = c.s.audit, all = filterLog(c.st, a?.entries || [], '', 'all'), shown = filterLog(c.st, all, c.ui.query, c.ui.show), { now, finished } = splitRuns(c.st.runs);
  const days = Map.groupBy(shown, (e) => { const t = toSeconds(e.ts); return t === null ? 'No date' : day(t, c.now); });
  const live = [...c.waiting.map((r) => ({ id: r.id, r })), ...now.filter((r) => r.status !== 'awaiting_approval').map((r) => ({ id: r.id, run: r }))], few = c.ui.allRuns ? finished : finished.slice(0, FEW);
  if (a?.entries && !all.length && !live.length && !finished.length) return h('section', { class: 'calm' }, h('h2', { class: 'big' }, 'Nothing has happened yet'), h('p', { class: 'lead' }, 'Messages, approvals and changes show up here.'));
  return h('div', { class: 'cl one' },
    live.length > 0 && group('now', 'Right now', null, live.map((x) => (x.r ? asked(c, x.r) : run(c, x.run)))),
    finished.length > 0 && group('runs', 'Finished work', null, few.map((r) => run(c, r)), finished.length > few.length && h('button', { class: 'btn sm', key: 'all', on: { click: () => c.set({ allRuns: true }) } }, `Show all ${finished.length}`)),
    h('section', { class: 'grp', key: 'log', 'aria-label': 'What happened' },
      h('div', { class: 'acts' }, h('input', { class: 'find', type: 'search', 'aria-label': 'Search what happened', placeholder: 'Search by name or word', value: c.ui.query, on: { input: (e) => c.set({ query: e.target.value }) } }),
        seg({ label: 'Show', value: c.ui.show, options: [['all', 'All'], ['allowed', 'Went ahead'], ['denied', 'Denied']], pick: (show) => c.set({ show }) })),
      a?.error && h('p', { class: 'note bad', role: 'status' }, text(a.error)),
      !a && h('p', { class: 'note', role: 'status' }, 'Reading what happened'),
      a?.entries && !shown.length && h('p', { class: 'ab', key: 'none', role: 'status' }, all.length ? 'Nothing matches. Try another word.' : 'Nothing has happened yet.')),
    [...days].map(([d, list]) => group(`day-${d}`, d, null, list.map((e, i) => entry(c, e, `${e.ts}-${e.client}-${e.tool}-${i}`)))));
}

function asked(c, r) {
  const title = requestTitle(c.st, r), key = `deny:${r.id}`, t = toSeconds(r.expires);
  return row({ key: r.id, lead: h('span', { class: 'tm' }, 'Now'), title, sub: `Waiting for your phone${t ? `, ${timeLeft(t, c.now)}` : ''}`, under: status(c, key) }, h('button', { class: 'btn sm', 'aria-label': `Deny: ${title}`, disabled: c.offline || c.s.busy.has(key), on: { click: () => c.deny(r) } }, 'Deny'));
}

function run(c, r) {
  const live = isLive(r), key = `stop:${r.id}`, who = nameOf(c.st, r.target), began = toSeconds(r.started), left = live && timeLeft(r.ends, c.now), files = r.changes > 0 && `${r.changes} file${r.changes === 1 ? '' : 's'} changed in its copy`, why = whySaid(live ? '' : r.why);
  return row({ key: r.id, lead: h('span', { class: 'tm' }, began === null ? '' : isToday(began, c.now) ? timeOf(began) : dateOf(began)), title: [`${who} on `, text(r.project)], under: [live && r.last && quote('Last said', r.last), why.said && quote(why.said.by, why.said.text), status(c, key)],
    sub: [[runWord(c.st, r), left, `asked by ${whoName(c.st, r.caller)}`, files].filter(Boolean).join(', '), '. ', why.words && text(why.words)] },
  h('div', { class: 'acts' }, h('a', { class: 'btn sm', href: `#activity/${enc(r.id)}`, 'aria-label': `Open: ${who} on ${visible(r.project)}` }, 'Open'),
    live && h('button', { class: 'btn sm r', 'aria-label': `Stop: ${who} on ${visible(r.project)}`, disabled: c.offline || c.s.busy.has(key), on: { click: () => c.stopRun(r.id) } }, 'Stop')));
}

function entry(c, e, key) {
  const w = logLine(c.st, e), t = toSeconds(e.ts), more = details(e), args = more && JSON.stringify(more, null, 2);
  return row({ key, lead: [h('span', { class: 'tm' }, t === null ? '' : timeOf(t)), h('span', { class: `how ${w.mark || ''}`, 'aria-hidden': 'true' }, w.mark === 'bad' ? icon('bad') : w.mark && glyph(w.mark))], title: w.title, sub: w.sub, under: args && h('details', { class: 'fold' }, h('summary', {}, 'Details'), h('pre', { tabindex: '0' }, text(args))) });
}
