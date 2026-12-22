import { h } from '../dom.js';
import { applyCommand, clock, diffLines, isLive, minutes, nameOf, runWord, splitRuns, timeLeft, toSeconds, whoName, whyWords } from '../view.js';
import { copyable, signal, status, text } from '../parts.js';

const arm = (r) => (r.status === 'awaiting_approval' ? 'ask' : isLive(r) ? 'allow' : 'off');
const begun = (c, r) => (toSeconds(r.started) === null ? `Asked for by ${whoName(c.st, r.caller)}` : `Started by ${whoName(c.st, r.caller)} at ${clock(r.started, c.now)}`);

export default function runs(c) {
  const { now, finished } = splitRuns(c.st.runs);
  const picked = c.ui.id && c.st.runs.find((r) => r.id === c.ui.id);
  const group = (title, list) => list.length > 0 && [h('h2', {}, title), h('ul', { class: 'runlist' }, list.map((r) => h('li', { key: r.id }, row(c, r))))];
  return [
    h('h1', {}, 'Runs'),
    !c.st.runs.length && !c.ui.id ? h('p', { class: 'lead' }, 'No runs yet. When one agent starts another, you can watch and stop it here.')
      : h('div', { class: `split${c.ui.id ? ' picked' : ''}` },
        h('div', { class: 'side' }, group('Going on now', now), group('Finished', finished)),
        c.ui.id ? h('div', { class: 'detail', key: c.ui.id }, h('a', { class: 'back', href: '#runs' }, 'All runs'), picked ? detail(c, picked) : h('p', { class: 'lead' }, 'That run is no longer listed.'))
          : h('p', { class: 'hint' }, 'Pick a run to read what the agent is doing.')),
  ];
}

function row(c, r) {
  return h('a', { href: `#runs/${encodeURIComponent(r.id)}`, 'aria-current': r.id === c.ui.id ? 'true' : null }, signal(arm(r), 28),
    h('span', { class: 'who' }, h('b', {}, `${nameOf(c.st, r.target)} on `, text(r.project)), h('span', {}, begun(c, r)),
      isLive(r) ? r.last && h('span', { class: 'last' }, text(r.last)) : r.why && h('span', { class: 'last' }, text(whyWords(r.why)))),
    h('span', { class: `how ${r.status === 'failed' ? 'refused' : ''}` }, runWord(c.st, r), isLive(r) && h('small', {}, timeLeft(r.ends, c.now))));
}

function detail(c, r) {
  const o = c.s.output.get(r.id), key = `stop:${r.id}`, live = isLive(r);
  const start = toSeconds(r.started), end = toSeconds(r.ends);
  return [
    h('div', { class: 'head' }, h('div', {}, h('h2', {}, `${nameOf(c.st, r.target)} on `, text(r.project)),
      h('p', { class: 'facts' }, h('span', { class: 'state' }, signal(arm(r), 22), runWord(c.st, r)), live && r.ends && h('span', {}, timeLeft(r.ends, c.now)), h('span', {}, begun(c, r)))),
    live && h('button', { class: 'danger', disabled: c.offline || c.s.busy.has(key), on: { click: () => c.s.ask(key, 'POST', `/v1/runs/${encodeURIComponent(r.id)}/stop`) } }, 'Stop this run')),
    status(c, key),
    r.why && h('p', { class: 'why' }, text(whyWords(r.why))),
    r.status === 'awaiting_approval' && h('p', { class: 'why' }, 'It starts once you approve it. ', h('a', { class: 'button', href: '#approvals' }, 'Go to the request')),
    r.text === 'awaiting_approval' && h('p', { class: 'why' }, `${whoName(c.st, r.caller)} wants to send it a message, which needs your OK.`),
    !live && r.changes > 0 && changes(c, r),
    live && start && end && h('progress', { max: Math.round(end - start), value: Math.max(0, Math.round(c.now - start)), 'aria-label': `Time used of ${minutes(Math.round((end - start) / 60))}` }),
    o?.cut && h('p', { class: 'note' }, 'Only the latest 2,000 lines are kept here.'),
    h('div', { class: 'output', role: 'log', 'aria-live': 'off', tabindex: '0', 'aria-label': 'Output' },
      !o || (!o.items.length && o.reading) ? h('p', { class: 'loading' }, 'Reading the output') : !o.items.length && !o.error && h('p', { class: 'loading' }, live ? 'Nothing written yet' : 'This run wrote nothing'),
      o?.items.map((i) => h('div', { class: `line ${i.kind === 'text' || !i.kind ? 'said' : 'did'}`, key: i.n }, i.kind && i.kind !== 'text' && h('b', {}, text(i.kind)), h('p', {}, text(i.text)))),
      o?.error && h('p', { class: 'note bad' }, text(o.error))),
  ];
}

/** Agents work on a copy, so this is how their work gets back into the project. */
function changes(c, r) {
  const n = `${r.changes} file${r.changes === 1 ? '' : 's'} changed.`, key = `patch:${r.id}`, p = c.ui.patch || {}, off = c.offline || c.s.busy.has(key);
  if (c.phone) return h('p', { class: 'changes', key: 'changes' }, `${n} Save them from the ccu app on your computer.`);
  const see = async () => { const a = await c.s.ask(key, 'POST', '/host/patch/read', { run: r.id }); if (a?.ok) c.set({ patch: { ...c.ui.patch, ...a.body } }); };
  const save = async () => { const a = await c.s.ask(key, 'POST', '/host/patch/save', { run: r.id, project: r.project }); if (a?.ok) c.set({ patch: { ...c.ui.patch, file: a.body.file || null } }); };
  const d = diffLines(p.text);
  return h('div', { class: 'changes', key: 'changes' }, h('p', {}, `${n} They are in the agent's own copy, not in your project yet.`),
    h('div', { class: 'row' }, p.text === undefined ? h('button', { key: 'see', disabled: off, on: { click: see } }, 'See the changes') : h('button', { key: 'hide', on: { click: () => c.set({ patch: { file: p.file } }) } }, 'Hide the changes'),
      h('button', { key: 'save', class: 'main', disabled: off, on: { click: save } }, 'Save the changes')),
    status(c, key),
    p.file && [h('p', { role: 'status' }, 'Saved. To put the changes in your project, open a terminal in its folder and run:'), copyable(c, applyCommand(p.file), 'command')],
    p.text !== undefined && h('section', { class: 'diff', 'aria-label': 'Changes', tabindex: '0' },
      d.lines.map((l, i) => h('div', { key: i, class: l.kind }, text(l.text || ' ')))),
    p.text !== undefined && (p.cut || d.more) && h('p', { class: 'note' }, 'This is only the first part. Save the changes to read all of them.'));
}
