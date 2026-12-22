import { h } from '../dom.js';
import { clock, isLive, minutes, nameOf, RUN_WORDS, splitRuns, timeLeft, toSeconds, visible } from '../view.js';
import { signal, status, text } from '../parts.js';

const arm = (r) => (r.status === 'waiting' ? 'ask' : isLive(r) ? 'allow' : 'off');
const word = (r) => RUN_WORDS[r.status] || visible(r.status);

export default function runs(c) {
  const { now, finished } = splitRuns(c.st.runs);
  const picked = c.ui.id && c.st.runs.find((r) => r.id === c.ui.id);
  const group = (title, list) => list.length > 0 && [h('h2', {}, title), h('ul', { class: 'runlist' }, list.map((r) => h('li', { key: r.id }, row(c, r))))];
  return [
    h('h1', {}, 'Runs'),
    !c.st.runs.length && !c.ui.id ? h('p', { class: 'lead' }, 'No runs yet. When one agent starts another, you can watch and stop it here.')
      : h('div', { class: `split${c.ui.id ? ' picked' : ''}` },
        h('div', { class: 'side' }, group('Working now', now), group('Finished', finished)),
        c.ui.id ? h('div', { class: 'detail', key: c.ui.id }, h('a', { class: 'back', href: '#runs' }, 'All runs'), picked ? detail(c, picked) : h('p', { class: 'lead' }, 'That run is no longer listed.'))
          : h('p', { class: 'hint' }, 'Pick a run to read what the agent is doing.')),
  ];
}

function row(c, r) {
  return h('a', { href: `#runs/${encodeURIComponent(r.id)}`, 'aria-current': r.id === c.ui.id ? 'true' : null }, signal(arm(r), 28),
    h('span', { class: 'who' }, h('b', {}, `${nameOf(c.st, r.target)} on `, text(r.project)), h('span', {}, `Started by ${nameOf(c.st, r.caller)} at ${clock(r.started, c.now)}`),
      isLive(r) && r.last && h('span', { class: 'last' }, text(r.last))),
    h('span', { class: `how ${r.status === 'failed' ? 'refused' : ''}` }, word(r), isLive(r) && h('small', {}, timeLeft(r.ends, c.now))));
}

function detail(c, r) {
  const o = c.s.output.get(r.id), key = `stop:${r.id}`, live = isLive(r);
  const start = toSeconds(r.started), end = toSeconds(r.ends);
  return [
    h('div', { class: 'head' }, h('div', {}, h('h2', {}, `${nameOf(c.st, r.target)} on `, text(r.project)),
      h('p', { class: 'facts' }, h('span', { class: 'state' }, signal(arm(r), 22), word(r)), live && h('span', {}, timeLeft(r.ends, c.now)), h('span', {}, `Started by ${nameOf(c.st, r.caller)} at ${clock(r.started, c.now)}`))),
    live && h('button', { class: 'danger', disabled: c.offline || c.s.busy.has(key), on: { click: () => c.s.ask(key, 'POST', `/v1/runs/${encodeURIComponent(r.id)}/stop`) } }, 'Stop this run')),
    status(c, key),
    live && start && end && h('progress', { max: Math.round(end - start), value: Math.max(0, Math.round(c.now - start)), 'aria-label': `Time used of ${minutes(Math.round((end - start) / 60))}` }),
    o?.cut && h('p', { class: 'note' }, 'Only the latest 2,000 lines are kept here.'),
    h('div', { class: 'output', role: 'log', 'aria-live': 'off', tabindex: '0', 'aria-label': 'Output' },
      !o || (!o.items.length && o.reading) ? h('p', { class: 'loading' }, 'Reading the output') : !o.items.length && !o.error && h('p', { class: 'loading' }, live ? 'Nothing written yet' : 'This run wrote nothing'),
      o?.items.map((i) => h('div', { class: `line ${i.kind === 'text' || !i.kind ? 'said' : 'did'}`, key: i.n }, i.kind && i.kind !== 'text' && h('b', {}, text(i.kind)), h('p', {}, text(i.text)))),
      o?.error && h('p', { class: 'note bad' }, text(o.error))),
  ];
}
