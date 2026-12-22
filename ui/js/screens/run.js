import { h } from '../dom.js';
import { applyCommand, clock, diffLines, hm, isLive, nameOf, runWord, timeLeft, toSeconds, visible, whoName, whySaid } from '../view.js';
import { copyable, dot, group, note, quote, status, text } from '../parts.js';

export const runTitle = (c) => { const r = c.st?.runs.find((x) => x.id === c.ui.id); return r ? `${nameOf(c.st, r.target)} on ${visible(r.project)}` : 'Not listed any more'; };

/** One piece of work: what the agent is doing, and what it changed. */
export default function run(c) {
  const r = c.st.runs.find((x) => x.id === c.ui.id);
  if (!r) return h('p', { class: 'lead' }, 'ccu keeps only the latest ones.');
  const o = c.s.output.get(r.id), key = `stop:${r.id}`, live = isLive(r), start = toSeconds(r.started), by = whoName(c.st, r.caller), end = toSeconds(r.ends), why = whySaid(r.why);
  const facts = [start === null ? `Asked for by ${by}.` : `Asked for by ${by}, started ${clock(start, c.now)}.`, live && end && `${timeLeft(end, c.now)}${start ? ` of ${hm(end - start)}` : ''}.`, r.messages > 0 && `${r.messages} message${r.messages === 1 ? '' : 's'} with other agents.`].filter(Boolean).join(' ');
  return h('div', { class: 'cl one' },
    h('div', { class: 'ch' }, h('div', { class: 'tx' }, dot(live ? 'on' : 'off', runWord(c.st, r)), h('p', { class: 'lead' }, facts), why.words && h('p', { class: 'lead' }, text(why.words)), why.said && quote(why.said.by, why.said.text),
      r.status === 'awaiting_approval' && h('p', { class: 'lead' }, 'It starts once you approve it on your phone.'), r.text === 'awaiting_approval' && h('p', { class: 'lead' }, `${by} wants to send it a message, which needs your OK.`), status(c, key)),
    live && h('button', { class: 'btn r', disabled: c.offline || c.s.busy.has(key), on: { click: () => c.stopRun(r.id) } }, 'Stop it')),
    !live && r.changes > 0 && changes(c, r),
    group('output', 'What it wrote', null, o?.cut && note('cut', '', 'Only the latest 2,000 lines are kept here.'),
      h('div', { class: 'output', role: 'log', 'aria-live': 'off', tabindex: '0', 'aria-label': 'What it wrote' },
        !o || (!o.items.length && o.reading) ? h('p', { class: 'note' }, 'Reading') : !o.items.length && !o.error && h('p', { class: 'note' }, live ? 'Nothing written yet' : 'It wrote nothing'),
        o?.items.map((i) => h('div', { class: `line ${i.kind === 'text' || !i.kind ? 'said' : 'did'}`, key: i.n }, i.kind && i.kind !== 'text' && h('b', {}, text(i.kind), ' '), text(i.text))),
        o?.error && h('p', { class: 'note bad' }, text(o.error)))));
}

/** Agents work on a copy, so this is how their work gets back into the project. */
function changes(c, r) {
  const key = `patch:${r.id}`, p = c.ui.patch || {}, off = c.offline || c.s.busy.has(key), d = diffLines(p.text);
  const see = async () => { const a = await c.s.ask(key, 'POST', '/host/patch/read', { run: r.id }); if (a?.ok) c.set({ patch: { ...c.ui.patch, ...a.body } }); };
  const save = async () => { const a = await c.s.ask(key, 'POST', '/host/patch/save', { run: r.id, project: r.project }); if (a?.ok) c.set({ patch: { ...c.ui.patch, file: a.body.file || null } }); };
  return group('changes', 'What it changed', `${r.changes} file${r.changes === 1 ? '' : 's'} changed, in the agent's own copy. They are not in your project yet.`,
    h('div', { class: 'acts' }, p.text === undefined ? h('button', { class: 'btn', key: 'see', disabled: off, on: { click: see } }, 'See the changes') : h('button', { class: 'btn', key: 'hide', on: { click: () => c.set({ patch: { file: p.file } }) } }, 'Hide the changes'),
      h('button', { key: 'save', class: 'btn w', disabled: off, on: { click: save } }, 'Save the changes')),
    status(c, key),
    p.file && [note('saved', '', 'Saved. To put the changes in your project, open a terminal in its folder and run:'), copyable(c, applyCommand(p.file), 'command')],
    p.text !== undefined && h('section', { class: 'diff', key: 'diff', 'aria-label': 'Changes', tabindex: '0' }, d.lines.map((l, i) => h('div', { key: i, class: l.kind }, text(l.text || ' ')))),
    p.text !== undefined && (p.cut || d.more) && note('more', '', 'This is only the first part. Save the changes to read all of them.'));
}
